"""Atomic account-private TLS snapshots; no trust-store or startup side effects."""

from __future__ import annotations

import json
import os
import ssl
import sys
import uuid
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

    def _save(self, identity: Identity) -> None:
        payload = json.dumps({"format": 1, "hostname": self.host, "account_sid": account_sid(),
                              "material": identity.material()}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        if len(payload) > MAX_RECORD:
            raise ValueError("TLS identity exceeds its record limit")
        windows_fs.publish(self.record, payload)

    def create(self, now: datetime) -> Identity:
        """Explicit first setup only; an existing record, including damage, is preserved."""
        windows_fs.checked_path(self.directory)
        private_directory(self.directory)
        with lease(self.directory / "identity.lock"):
            if self.record.exists():
                raise FileExistsError("A TLS identity already exists; repair must be explicit")
            identity = Identity.create(self.host, now)
            self._save(identity)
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

    def server_context(self, now: datetime) -> ssl.SSLContext:
        identity = self.load()
        identity.require_current(now)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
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
        return context
