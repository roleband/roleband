"""Atomic account-private TLS snapshots; no trust-store or startup side effects."""

from __future__ import annotations

import json
import os
import ssl
import sys
import uuid
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from tracker.platform import windows_fs
from tracker.platform.local_tls import Identity, IdentityUnavailable, hostname
from tracker.platform.windows_leases import lease
from tracker.platform.windows_private import account_sid, private_directory, require_private

if sys.platform != "win32":
    raise ImportError("Windows TLS storage requires Windows")

MAX_RECORD = 32 * 1024
_FIELDS = {"format", "hostname", "account_sid", "material"}


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("Repeated identity field")
    return dict(pairs)


class Store:
    def __init__(self, directory: Path, host: str) -> None:
        if not directory.is_absolute():
            raise ValueError("TLS storage requires an explicit absolute directory")
        self.directory = windows_fs.checked_path(directory)
        self.host = hostname(host)
        self.record = self.directory / "identity.json"

    def load(self) -> Identity:
        """Read only the committed snapshot; absence and damage never create an issuer."""
        try:
            value = json.loads(windows_fs.read_private(self.record, MAX_RECORD), object_pairs_hook=_object)
        except FileNotFoundError:
            raise IdentityUnavailable("identity_missing") from None
        except (ValueError, UnicodeError):
            raise IdentityUnavailable("invalid_identity_record") from None
        if (not isinstance(value, dict) or set(value) != _FIELDS or type(value["format"]) is not int
                or value["format"] != 1 or value["hostname"] != self.host or value["account_sid"] != account_sid()
                or not isinstance(value["material"], dict)):
            raise IdentityUnavailable("identity_scope_mismatch")
        return Identity.from_material(self.host, value["material"])

    def _save(self, identity: Identity, record: Path | None = None) -> None:
        payload = json.dumps({"format": 1, "hostname": self.host, "account_sid": account_sid(),
                              "material": identity.material()}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if len(payload) > MAX_RECORD:
            raise ValueError("TLS identity exceeds its record limit")
        windows_fs.publish(record or self.record, payload)

    def create(self, now: datetime) -> Identity:
        """Explicit first setup only; an existing directory, with or without a record, is preserved.

        The identity is written into a private sibling directory, which is renamed into place once its record is
        complete: the directory exists only with a committed record. A creation that fails or is killed leaves no
        directory, so the next start creates the identity again rather than asking for a repair."""
        windows_fs.checked_path(self.directory)
        if self.directory.exists():
            raise FileExistsError("A TLS identity already exists; repair must be explicit")
        staging = self.directory.with_name(f".{self.directory.name}-{uuid.uuid4().hex}")
        private_directory(staging, exist_ok=False)
        try:
            # The lease file goes into place with the record, as the one later writers take.
            with lease(staging / "identity.lock"):
                identity = Identity.create(self.host, now)
                self._save(identity, staging / self.record.name)
            # Fails, leaving the directory there untouched, if another creation committed first.
            windows_fs.move(staging, self.directory)
        except BaseException:
            _discard(staging)
            raise
        return identity

    def refresh(self, now: datetime) -> Identity:
        """Renew a due leaf offline under the same issuer, or refuse for explicit repair."""
        windows_fs.checked_path(self.directory)
        require_private(self.directory)
        with lease(self.directory / "identity.lock"):
            previous = self.load()
            renewed = previous.renew(now)
            if renewed is not previous:
                self._save(renewed)
            return renewed

    def load_chain(self, context: ssl.SSLContext, identity: Identity) -> None:
        """Load the identity's leaf and key into `context` through a private file that goes once OpenSSL has read it.

        A live server context takes them too: handshakes after the load present the new leaf."""
        path = self.directory / (".server-" + uuid.uuid4().hex + ".pem")
        try:
            with path.open("xb") as stream:
                require_private(path)
                stream.write(identity.server_pem())
                stream.flush()
                os.fsync(stream.fileno())
            context.load_cert_chain(path)
        finally:
            path.unlink(missing_ok=True)


def _discard(staging: Path) -> None:
    """Remove an uncommitted creation. What cannot be removed stays private, and nothing reads it."""
    with suppress(OSError):
        for path in staging.iterdir():
            path.unlink()
        staging.rmdir()


def prepare(store: Store, now: datetime) -> Identity:
    """The identity an engine starts with: created on the account's first start, otherwise renewed if due.

    The directory exists only once a creation committed its record (`Store.create`). A record missing or damaged
    inside it needs explicit repair, so a browser that trusts the issuer is never handed a new one silently."""
    if not store.directory.exists():
        return store.create(now)
    return store.refresh(now)


class ServingIdentity:
    """The TLS context one API process serves with, and the identity loaded into it. A renewed leaf is taken into the
    same context, so the engine keeps answering through a renewal."""

    def __init__(self, store: Store, now: datetime) -> None:
        self.store = store
        self.host = store.host
        self.identity = store.load()
        self.identity.require_current(now)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_2
        store.load_chain(self.context, self.identity)

    def reload(self, now: datetime) -> bool:
        """Take the committed leaf if it is not the one served; whether it changed. Clients pin the issuer, so a
        different one is refused rather than served."""
        identity = self.store.load()
        identity.require_current(now)
        if identity.issuer_fingerprint != self.identity.issuer_fingerprint:
            raise IdentityUnavailable("issuer_changed")
        if identity.leaf_fingerprint == self.identity.leaf_fingerprint:
            return False
        self.store.load_chain(self.context, identity)
        self.identity = identity
        return True

    def refresh(self, now: datetime) -> None:
        """Renew the committed leaf if due; `reload` serves it."""
        self.store.refresh(now)

    def issuer_pem(self) -> str:
        return self.identity.material()["issuer_certificate"]
