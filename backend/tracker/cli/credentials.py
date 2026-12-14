"""The credentials a host's app calls the engine with, kept in that host's folder.

One file per host (`agent_hosts.credentials_path`), readable by the account
only, holds a credential per workspace and the workspace each context last
answered with (decision 0048):

    {"format": 1,
     "workspaces": {"ws_...": {"id": "<32 hex>", "secret": "<64 hex>", "registered": true}},
     "contexts": {"app": "ws_..."}}

A credential is saved before it is registered, so the engine never accepts one
the command did not keep; `registered` says the engine answered the
registration, and only a registered credential is sent. Every change happens
under the file's lock (`Store.locked`), so two commands starting at once
register one credential, not two. A file this module cannot read counts as
empty, and one it cannot write leaves the call to go without a credential.

The host's folder is the host's, and on Windows it may grant other accounts
access, so the file carries its own account-only ACL from the moment it is
created, and a file that grants another account access counts as empty: its
secret may be known, so the next call makes a new credential, which waits for
the person, and the write replaces the file with a private one.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tracker.platform import filelock
from tracker.platform.agent_hosts import Host, credentials_path

_FORMAT = 1
_ID = re.compile(r"[0-9a-f]{32}")
_SECRET = re.compile(r"[0-9a-f]{64}")
_WORKSPACE = re.compile(r"ws_[0-9a-f]{32}")
_LOCK_SECONDS = 5.0


@dataclass(frozen=True)
class Saved:
    id: str
    secret: str
    registered: bool

    @property
    def header(self) -> str:
        return f"{self.id}.{self.secret}"


def make() -> Saved:
    return Saved(secrets.token_hex(16), secrets.token_hex(32), registered=False)


class Store:
    """One host's credentials file. Read it with `read`; change it only inside `locked`."""

    def __init__(self, host: Host, path: Path | None = None) -> None:
        self.host = host
        self.path = credentials_path(host) if path is None else path

    def read(self) -> dict[str, Any]:
        try:
            if self.path.is_symlink():
                return _empty()
            if sys.platform == "win32" and self.path.exists():
                from tracker.platform.windows_private import require_private

                require_private(self.path)
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            return _empty()
        if not isinstance(document, dict) or document.get("format") != _FORMAT:
            return _empty()
        workspaces = document.get("workspaces")
        contexts = document.get("contexts")
        if not isinstance(workspaces, dict):
            workspaces = {}
        if not isinstance(contexts, dict):
            contexts = {}
        return {
            "format": _FORMAT,
            "workspaces": {
                workspace: entry for workspace, entry in workspaces.items()
                if _WORKSPACE.fullmatch(str(workspace)) and _entry(entry) is not None
            },
            "contexts": {
                name: workspace for name, workspace in contexts.items()
                if isinstance(name, str) and isinstance(workspace, str) and _WORKSPACE.fullmatch(workspace)
            },
        }

    def for_workspace(self, workspace_id: str) -> Saved | None:
        return _entry(self.read()["workspaces"].get(workspace_id))

    def for_context(self, context: str) -> tuple[str, Saved] | None:
        document = self.read()
        workspace = document["contexts"].get(context)
        saved = None if workspace is None else _entry(document["workspaces"].get(workspace))
        return None if saved is None or workspace is None else (workspace, saved)

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Hold the file's lock. Raises OSError when it cannot be taken in time."""
        lock_path = self.path.with_name(self.path.name + ".lock")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            deadline = time.monotonic() + _LOCK_SECONDS
            while True:
                try:
                    filelock.lock(descriptor, blocking=False)
                    break
                except filelock.LockHeld:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Another roleband command holds the credentials file") from None
                    time.sleep(0.02)
            yield
        finally:
            os.close(descriptor)

    def save(self, workspace_id: str, saved: Saved, *, context: str | None = None) -> None:
        """Keep `saved` for the workspace, and map `context` to it. Raises OSError."""
        document = self.read()
        document["workspaces"][workspace_id] = {"id": saved.id, "secret": saved.secret,
                                                "registered": saved.registered}
        if context is not None:
            document["contexts"][context] = workspace_id
        self._write(document)

    def remember(self, context: str, workspace_id: str) -> None:
        """Map `context` to the workspace it answered with. Raises OSError."""
        document = self.read()
        if document["contexts"].get(context) != workspace_id:
            document["contexts"][context] = workspace_id
            self._write(document)

    def _write(self, document: dict[str, Any]) -> None:
        data = (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
        partial = self.path.with_name(f".{self.path.name}.{os.getpid()}.partial")
        try:
            if sys.platform == "win32":
                from tracker.platform.windows_private import create_private_file

                descriptor = create_private_file(partial)
            else:
                descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
            if sys.platform != "win32":
                os.chmod(partial, 0o600)
            # A rename on one volume keeps the file's own ACL.
            os.replace(partial, self.path)
        finally:
            partial.unlink(missing_ok=True)


def _empty() -> dict[str, Any]:
    return {"format": _FORMAT, "workspaces": {}, "contexts": {}}


def _entry(value: object) -> Saved | None:
    if not isinstance(value, dict):
        return None
    identifier, secret, registered = value.get("id"), value.get("secret"), value.get("registered")
    if (not isinstance(identifier, str) or not isinstance(secret, str) or not isinstance(registered, bool)
            or not _ID.fullmatch(identifier) or not _SECRET.fullmatch(secret)):
        return None
    return Saved(identifier, secret, registered)
