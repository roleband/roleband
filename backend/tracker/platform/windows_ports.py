"""Own both browser loopbacks and commit a port only after native acceptance."""

from __future__ import annotations

import errno
import json
import socket
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import psutil

from tracker.platform.browser_port import (
    IDENTIFIER,
    PHASES,
    PREFERRED,
    WORKSPACE,
    PortConflict,
    PortError,
    ReadyProof,
    candidates,
    usable,
)
from tracker.platform.windows_fs import checked_path, publish, read_private
from tracker.platform.windows_leases import lease
from tracker.platform.windows_private import account_sid, private_directory

if sys.platform != "win32":
    raise ImportError("Windows retained ports require Windows")


#: What Windows answers when it has no IPv6 loopback to bind: the family is not
#: supported, or `::1` is not an address here. A `::1` someone else holds is busy.
_ABSENT = {10047, 10049}


def _absent(error: OSError) -> bool:
    return getattr(error, "winerror", None) in _ABSENT or error.errno in {errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL}


def ipv6_loopback() -> bool:
    """Whether this system has an IPv6 loopback. Without one no program can listen
    on `::1`, and a browser that finds no `::1` connects to `127.0.0.1` alone."""
    try:
        probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    except OSError as error:
        if _absent(error):
            return False
        raise
    with probe:
        try:
            probe.bind(("::1", 0))
        except OSError as error:
            if _absent(error):
                return False
            raise
    return True


def loopback_families() -> tuple[tuple[socket.AddressFamily, str], ...]:
    return ((socket.AF_INET, "127.0.0.1"), *(((socket.AF_INET6, "::1"),) if ipv6_loopback() else ()))


def loopback_listeners(port: int) -> tuple[socket.socket, ...]:
    """Exclusive listeners on every loopback a browser may connect to: both
    families, or IPv4 alone on a system with no IPv6 loopback."""
    _refuse_wildcard(port)
    with ExitStack() as cleanup:
        listeners = []
        for family, address in loopback_families():
            listener = socket.socket(family, socket.SOCK_STREAM)
            cleanup.callback(listener.close)
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            if family == socket.AF_INET6:
                listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            listener.bind((address, port))
            # A bound socket alone can still send loopback connections to a coexisting wildcard listener.
            listener.listen(socket.SOMAXCONN)
            port = listener.getsockname()[1]
            listeners.append(listener)
        _refuse_wildcard(port)
        cleanup.pop_all()
        return tuple(listeners)


def check_listeners(listeners: tuple[socket.socket, ...], port: int) -> None:
    """Refuse anything but this system's loopback listeners on `port`: a lone IPv4
    listener where `::1` exists would leave the IPv6 loopback to another program."""
    expected = [("127.0.0.1", port), *((("::1", port, 0, 0),) if ipv6_loopback() else ())]
    if ([listener.getsockname() for listener in listeners] != expected
            or listeners[0].family != socket.AF_INET
            or any(listener.family != socket.AF_INET6
                   or listener.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) != 1 for listener in listeners[1:])):
        raise ValueError("The handed-over sockets are not the engine's loopbacks")


def _refuse_wildcard(port: int) -> None:
    # A specific-address bind may succeed beside an existing wildcard server on Windows.
    if port and any(connection.status == psutil.CONN_LISTEN and connection.laddr.port == port
                    and connection.laddr.ip in {"0.0.0.0", "::"}
                    for connection in psutil.net_connections(kind="tcp")):
        raise OSError(errno.EADDRINUSE, "A wildcard server already uses the loopback port")


def _busy(error: OSError) -> bool:
    return getattr(error, "winerror", None) in {10013, 10048} or error.errno == errno.EADDRINUSE


def suggestion(after: int) -> int | None:
    for port in candidates(after):
        if not usable(port):
            continue
        try:
            listeners = loopback_listeners(port)
        except OSError as error:
            if not _busy(error):
                raise
        else:
            for listener in listeners:
                listener.close()
            return port
    return None


def record_path(data: Path) -> Path:
    return data / "launcher" / "browser-port.json"


def foreign_record_path(data: Path, workspace_id: str) -> Path:
    return data / "launcher" / f"browser-port.{workspace_id}.json"


def refusal_path(data: Path) -> Path:
    return data / "launcher" / "browser-port-move.json"


REFUSALS = frozenset({"busy", "failed"})


def read_refusal(data: Path, marker: str) -> dict[str, Any] | None:
    """Why this engine session did not make the last move the native host asked for.

    It only answers a request, so a file that cannot be read, or one from another
    engine session, answers nothing rather than stopping the engine's health.
    """
    try:
        value = json.loads(read_private(refusal_path(data), 1024), object_pairs_hook=_unique)
    except (OSError, ValueError, UnicodeError, PortError):
        return None
    if (not isinstance(value, dict) or set(value) != {"format", "marker", "request", "port", "suggested", "reason"}
            or type(value["format"]) is not int or value["format"] != 1 or value["marker"] != marker
            or not isinstance(value["request"], str) or not IDENTIFIER.fullmatch(value["request"])
            or not usable(value["port"]) or value["suggested"] is not None and not usable(value["suggested"])
            or not isinstance(value["reason"], str) or value["reason"] not in REFUSALS):
        return None
    return {"request": value["request"], "port": value["port"], "suggested": value["suggested"], "reason": value["reason"]}


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise PortError("Repeated port record field")
    return dict(pairs)


def validate(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, UnicodeError):
        raise PortError("The saved port record is unreadable") from None
    if (not isinstance(value, dict) or set(value) != {"format", "account_sid", "marker", "workspace_id", "selected", "attempt", "conflict"}
            or type(value["format"]) is not int or value["format"] != 1 or value["account_sid"] != account_sid()
            or not isinstance(value["marker"], str) or not IDENTIFIER.fullmatch(value["marker"])
            or not isinstance(value["workspace_id"], str) or not WORKSPACE.fullmatch(value["workspace_id"])
            or value["selected"] is not None and not usable(value["selected"])):
        raise PortError("The saved port record is incompatible or belongs to another account")
    attempt, conflict = value["attempt"], value["conflict"]
    if (attempt is None) == (conflict is None):
        raise PortError("The port record must describe one attempt or conflict")
    if attempt is not None:
        if (not isinstance(attempt, dict) or set(attempt) != {"id", "previous", "candidate", "phase"}
                or not isinstance(attempt["id"], str) or not IDENTIFIER.fullmatch(attempt["id"])
                or not usable(attempt["candidate"]) or attempt["previous"] is not None and not usable(attempt["previous"])
                or not isinstance(attempt["phase"], str) or attempt["phase"] not in PHASES
                or value["selected"] != (attempt["candidate"] if attempt["phase"] in {"committed", "acknowledged"} else attempt["previous"])):
            raise PortError("The port record's selection and attempt disagree")
    elif (not isinstance(conflict, dict) or set(conflict) != {"port", "suggested"}
          or not usable(conflict["port"]) or conflict["suggested"] is not None and not usable(conflict["suggested"])):
        raise PortError("The port conflict is invalid")
    return value


def read_record(data: Path) -> dict[str, Any] | None:
    try:
        return validate(read_private(record_path(data), 8192))
    except FileNotFoundError:
        return None


class PortSession:
    def __init__(self, data: Path, marker: str, workspace_id: str) -> None:
        if not data.is_absolute() or not IDENTIFIER.fullmatch(marker) or not WORKSPACE.fullmatch(workspace_id):
            raise PortError("Port adoption requires an absolute state, engine marker and workspace")
        self.data, self.marker, self.workspace_id = checked_path(data), marker, workspace_id
        self.path = record_path(data)
        self.held = ExitStack()
        self.record: dict[str, Any] | None = None
        self.raw: bytes | None = None
        self.listeners: tuple[socket.socket, ...] = ()
        self.active_id: str | None = None
        # While a move is unproven: the listeners, attempt id and attempt the engine served before it.
        self._settled: tuple[tuple[socket.socket, ...], str | None, dict[str, Any]] | None = None
        self.open = False

    def __enter__(self) -> PortSession:
        try:
            private_directory(self.data)
            private_directory(self.path.parent)
            self.held.enter_context(lease(self.path.parent / "port-adoption.lock"))
            self.raw = self._raw()
            self.record = validate(self.raw) if self.raw is not None else None
            if self.record and self.record["workspace_id"] != self.workspace_id:
                # Another workspace's choice is not this one's: it is kept beside the
                # record and this workspace starts as though nothing were saved.
                assert self.raw is not None
                publish(foreign_record_path(self.data, self.record["workspace_id"]), self.raw)
                self.record = None
            self.open = True
            return self
        except BaseException:
            self.held.close()
            raise

    def __exit__(self, *_: Any) -> None:
        self.open = False
        for listener in (*self.listeners, *(self._settled[0] if self._settled else ())):
            listener.close()
        self.listeners, self._settled = (), None
        self.held.close()

    def _raw(self) -> bytes | None:
        try:
            return read_private(self.path, 8192)
        except FileNotFoundError:
            return None

    @property
    def selected(self) -> int | None:
        return self.record["selected"] if self.record else None

    @property
    def moving(self) -> bool:
        return self._settled is not None

    @property
    def phase(self) -> str | None:
        return self.record["attempt"]["phase"] if self.active_id and self.record and self.record["attempt"] else None

    def _write(self, record: dict[str, Any]) -> None:
        if not self.open or self._raw() != self.raw:
            raise PortError("The port record changed outside this adoption")
        raw = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        validate(raw)
        try:
            publish(self.path, raw)
        except OSError:
            # The rename is the commit boundary: a failure after it has still
            # published this snapshot, and the next write compares against it.
            if self._raw() != raw:
                raise
        self.raw, self.record = raw, record

    def begin(self, *, preferred: int = PREFERRED, requested: int | None = None) -> int:
        if not self.open or self.listeners:
            raise PortError("One live candidate is allowed per port session")
        if not usable(preferred) or requested is not None and not usable(requested):
            raise PortError("The requested port is not browser usable")
        target = requested if requested is not None else self.selected if self.selected is not None else preferred
        choices = [target, *(port for port in candidates(target) if usable(port))] if self.selected is None and requested is None else [target]
        for port in choices:
            try:
                self.listeners = loopback_listeners(port)
            except OSError as error:
                if not _busy(error):
                    raise
            else:
                target = port
                break
        base = {"format": 1, "account_sid": account_sid(), "marker": self.marker,
                "workspace_id": self.workspace_id, "selected": self.selected}
        if not self.listeners:
            offered = suggestion(target) if self.selected is not None or requested is not None else None
            self._write({**base, "attempt": None, "conflict": {"port": target, "suggested": offered}})
            raise PortConflict(target, offered)
        try:
            self.active_id = uuid.uuid4().hex
            self._write({**base, "attempt": {"id": self.active_id, "previous": self.selected,
                         "candidate": target, "phase": "bound"}, "conflict": None})
        except BaseException:
            for listener in self.listeners:
                listener.close()
            self.listeners, self.active_id = (), None
            raise
        return target

    def _expect(self, proof: ReadyProof) -> dict[str, Any]:
        if (not self.open or not self.record or proof.marker != self.marker or proof.workspace_id != self.workspace_id
                or proof.attempt_id != self.active_id or self.record["attempt"] is None
                or self.record["attempt"]["candidate"] != proof.port or not self.listeners):
            raise PortError("The acceptance does not name this live port adoption")
        if any(listener.getsockname()[1] != proof.port for listener in self.listeners):
            raise PortError("The candidate is no longer owned")
        return self.record["attempt"]

    def published(self, proof: ReadyProof) -> None:
        attempt = self._expect(proof)
        assert self.record is not None
        if attempt["phase"] != "bound":
            raise PortError("The candidate is not awaiting publication")
        self._write({**self.record, "attempt": {**attempt, "phase": "published"}})

    def commit(self, proof: ReadyProof) -> None:
        attempt = self._expect(proof)
        assert self.record is not None
        if attempt["phase"] in {"committed", "acknowledged"}:
            return
        if attempt["phase"] != "published":
            raise PortError("Readiness must be verified before native acceptance")
        self._write({**self.record, "selected": proof.port, "attempt": {**attempt, "phase": "committed"}})
        if self._settled is not None:
            # The new port is the selection now; the one the engine moved from is let go only after that.
            for listener in self._settled[0]:
                listener.close()
            self._settled = None

    def acknowledge(self, proof: ReadyProof) -> None:
        attempt = self._expect(proof)
        assert self.record is not None
        if attempt["phase"] == "acknowledged":
            return
        if attempt["phase"] != "committed":
            raise PortError("The port must commit before acknowledgment")
        self._write({**self.record, "attempt": {**attempt, "phase": "acknowledged"}})

    def move(self, requested: int, request: str) -> int:
        """Bind `requested` beside the port the engine serves, as an attempt like
        any other: the selection changes only when the new port commits, and until
        then the engine keeps holding the port it moves from."""
        attempt = self.record["attempt"] if self.record else None
        if (not self.open or not self.listeners or self._settled is not None or attempt is None
                or attempt["id"] != self.active_id or attempt["phase"] not in {"committed", "acknowledged"}):
            raise PortError("Only the committed port of a serving engine can move")
        if not usable(requested) or not IDENTIFIER.fullmatch(request):
            raise PortError("The requested port is not browser usable")
        if requested == self.selected:
            raise PortError("The engine already serves that port")
        try:
            listeners = loopback_listeners(requested)
        except OSError as error:
            if not _busy(error):
                raise
            offered = suggestion(requested)
            self.refuse(request, requested, offered, "busy")
            raise PortConflict(requested, offered) from None
        assert self.record is not None
        moving = uuid.uuid4().hex
        try:
            self._write({**self.record, "attempt": {"id": moving, "previous": self.selected, "candidate": requested,
                                                    "phase": "bound"}, "conflict": None})
        except BaseException:
            for listener in listeners:
                listener.close()
            raise
        self._settled = (self.listeners, self.active_id, attempt)
        self.listeners, self.active_id = listeners, moving
        return requested

    def abandon_move(self) -> None:
        """Return to the port the engine served before a move that never committed."""
        if self._settled is None:
            return
        assert self.record is not None
        listeners, active_id, attempt = self._settled
        self._write({**self.record, "attempt": attempt, "conflict": None})
        for listener in self.listeners:
            listener.close()
        self.listeners, self.active_id, self._settled = listeners, active_id, None

    def refuse(self, request: str, port: int, suggested: int | None, reason: str) -> None:
        """Answer the native host's move request `request`: the engine stays where it is."""
        if reason not in REFUSALS or not IDENTIFIER.fullmatch(request):
            raise PortError("Invalid move refusal")
        publish(refusal_path(self.data), json.dumps(
            {"format": 1, "marker": self.marker, "request": request, "port": port, "suggested": suggested,
             "reason": reason}, sort_keys=True, separators=(",", ":")).encode())
