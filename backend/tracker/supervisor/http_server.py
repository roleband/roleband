"""Serve an authenticated engine on an exclusively owned loopback socket.

On Windows the supervisor owns the engine's sockets and hands each API process duplicates of them, so
an API restart never frees the port. Loopback ports are shared by every account on the PC: a port that
went free while the API restarted could be taken by another account's process, which the browser would
then treat as the engine's own address. The supervisor lets a port go only after the engine has moved
to another one (decision 0041), and a browser key verifies only at the origin it was issued at.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import socket
import ssl
import sys
import time
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import uvicorn

from tracker.platform.local_http import Tls, origin, serve_tls, tls_host

logger = logging.getLogger(__name__)


class ServedIdentity(Protocol):
    """A TLS identity as this server uses it (`windows_tls.ServingIdentity`, which exists only on Windows)."""

    host: str
    context: ssl.SSLContext

    def issuer_pem(self) -> str: ...

    def refresh(self, now: datetime) -> None: ...

    def reload(self, now: datetime) -> bool: ...


#: Set by the supervisor: wait for its socket instead of binding the port.
SHARED_ENV = "ROLEBAND_HTTP_SHARED_LISTENER"
#: How long an API process waits for the supervisor's socket.
HANDOFF_SECONDS = 30.0
#: WSAPROTOCOL_INFOW, which `socket.share` produces, is well under this.
_HANDOFF_LIMIT = 4096
#: How often a serving API renews its leaf if due and takes it. Renewal starts a month before expiry.
RENEW_EVERY_SECONDS = 6 * 3600.0
_PAIR_PREFIX = b"RoleBand sockets 1\n"


def exclusive_socket(host: str, port: int) -> socket.socket:
    origin(host, port)
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind((host, port))
        return listener
    except BaseException:
        listener.close()
        raise


def handoff_path(data: Path, pid: int) -> Path:
    """Where the supervisor leaves the socket for one API process. Only that process can use it."""
    return data / "launcher" / f"api-listener-{pid}.bin"


def request_path(data: Path, pid: int) -> Path:
    """Where the API process `pid` asks for the socket. A virtualenv's python.exe and the interpreter it
    starts share one command line; only the process that will serve asks."""
    return data / "launcher" / f"api-listener-{pid}.request"


def hand_over(listener: socket.socket, data: Path, pid: int) -> None:
    """Share the supervisor's socket with the API process `pid`, which asked for it (Windows)."""
    if sys.platform != "win32":
        raise OSError("socket handover requires Windows")
    from tracker.platform.windows_fs import publish

    publish(handoff_path(data, pid), listener.share(pid))
    request_path(data, pid).unlink(missing_ok=True)


def hand_over_all(listeners: tuple[socket.socket, ...], data: Path, pid: int) -> None:
    if sys.platform != "win32":
        raise OSError("socket handover requires Windows")
    if len(listeners) == 1:
        hand_over(listeners[0], data, pid)
        return
    from tracker.platform.windows_fs import publish
    from tracker.platform.windows_ports import check_listeners

    check_listeners(listeners, listeners[0].getsockname()[1])
    payload = [base64.b64encode(listener.share(pid)).decode("ascii") for listener in listeners]
    publish(handoff_path(data, pid), _PAIR_PREFIX + json.dumps(payload).encode("ascii"))
    request_path(data, pid).unlink(missing_ok=True)


def _received(data: Path, host: str, port: int) -> socket.socket:
    """The supervisor's socket, once it has been handed to this process."""
    listeners = _received_all(data, host, port)
    if len(listeners) != 1:
        for listener in listeners:
            listener.close()
        raise ValueError("Expected one engine socket")
    return listeners[0]


def _received_all(data: Path, host: str, port: int) -> tuple[socket.socket, ...]:
    if sys.platform != "win32":
        raise OSError("socket handover requires Windows")
    from tracker.platform.windows_fs import publish, read_private
    from tracker.platform.windows_ports import check_listeners

    path = handoff_path(data, os.getpid())
    publish(request_path(data, os.getpid()), b"")
    deadline = time.monotonic() + HANDOFF_SECONDS
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError("the supervisor did not hand over the engine's socket")
        time.sleep(0.05)
    payload = read_private(path, _HANDOFF_LIMIT * 4)
    path.unlink()
    with ExitStack() as cleanup:
        blobs = [payload]
        paired = payload.startswith(_PAIR_PREFIX)
        if paired:
            encoded = json.loads(payload[len(_PAIR_PREFIX):])
            if not isinstance(encoded, list) or len(encoded) != 2 or any(not isinstance(item, str) for item in encoded):
                raise ValueError("Invalid engine socket handover")
            blobs = [base64.b64decode(item, validate=True) for item in encoded]
        listeners = []
        for blob in blobs:
            listener = socket.fromshare(blob)
            cleanup.callback(listener.close)
            listeners.append(listener)
        received = tuple(listeners)
        if paired:
            if host != "127.0.0.1":
                raise ValueError("The engine requires direct loopback")
            check_listeners(received, port)
        elif received[0].getsockname() != (host, port):
            raise ValueError("the handed-over socket is not the engine's address")
        for listener in received:
            _release_completion_port(listener)
        cleanup.pop_all()
        return received


def _release_completion_port(listener: socket.socket) -> None:
    """Detach the socket from the I/O completion port an earlier API process tied it to.

    A socket is tied to at most one completion port for its life, and every handle shares that tie: the
    proactor event loop of the next API process would otherwise fail to accept on it (WinError 87).
    FileReplaceCompletionInformation with no port removes the tie (Windows 8.1 and later).
    """
    if sys.platform != "win32":
        raise OSError("completion ports are a Windows mechanism")
    import ctypes
    from ctypes import wintypes

    class IoStatusBlock(ctypes.Structure):
        _fields_ = [("status", ctypes.c_void_p), ("information", ctypes.c_void_p)]

    class CompletionInformation(ctypes.Structure):
        _fields_ = [("port", wintypes.HANDLE), ("key", ctypes.c_void_p)]

    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtSetInformationFile.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(IoStatusBlock), ctypes.c_void_p, wintypes.ULONG, ctypes.c_int,
    ]
    ntdll.NtSetInformationFile.restype = ctypes.c_long
    replace_completion, status_success, status_invalid_parameter = 61, 0, 0xC000000D
    released = CompletionInformation(None, None)
    status = ntdll.NtSetInformationFile(
        listener.fileno(), ctypes.byref(IoStatusBlock()), ctypes.byref(released), ctypes.sizeof(released),
        replace_completion,
    ) & 0xFFFFFFFF
    # The first API process finds no tie to remove, which Windows reports as an invalid parameter.
    if status not in (status_success, status_invalid_parameter):
        raise OSError(f"could not detach the engine's socket from its earlier completion port (0x{status:08X})")


def server_config(host: str, port: int) -> uvicorn.Config:
    """The engine's server. Proxy headers stay off so the loopback boundary reads the socket's own
    peer, never an address a request names in `X-Forwarded-For` (`tracker/supervisor/api.py`)."""
    return uvicorn.Config("tracker.api.app:app", host=host, port=port, access_log=False, proxy_headers=False)


def tls_directory(data: Path) -> Path:
    """The account's TLS identity, kept with its retained state so updates and reinstalls keep the issuer it trusts."""
    return data / "tls"


def serving_identity(data: Path, now: datetime) -> ServedIdentity | None:
    """The identity this API process serves HTTPS with, or None for plain HTTP: when the native host asks for none or
    for a hostname this engine may not claim (`local_http.tls_host`), or the identity cannot be served now. Whatever
    the reason, the engine keeps answering."""
    if sys.platform != "win32":
        return None
    host = tls_host()
    if not host:
        return None
    from tracker.platform.windows_tls import ServingIdentity, Store

    try:
        return ServingIdentity(Store(tls_directory(data), host), now)
    except (OSError, ValueError, ssl.SSLError) as error:
        # The reasons are codes or paths, never key material.
        logger.warning("The engine serves plain HTTP: its TLS identity cannot be served (%s)", error)
        return None


async def keep_renewed(identity: ServedIdentity, every: float = RENEW_EVERY_SECONDS) -> None:
    """Renew the leaf when due and serve it from the same context, so no client sees the engine stop answering."""
    while True:
        await asyncio.sleep(every)
        try:
            now = datetime.now(UTC)
            await asyncio.to_thread(identity.refresh, now)
            # On the loop's own thread, between handshakes, which read the context.
            if identity.reload(now):
                logger.info("The engine serves its renewed TLS certificate")
        except (OSError, ValueError, ssl.SSLError):
            logger.warning("The engine's TLS certificate could not be renewed; it serves the current one", exc_info=True)


class RenewingServer(uvicorn.Server):
    """Uvicorn's server, which keeps its leaf renewed while it serves. `run` stays uvicorn's own, with the event loop
    it chooses."""

    def __init__(self, config: uvicorn.Config, identity: ServedIdentity) -> None:
        super().__init__(config)
        self.identity = identity

    async def serve(self, sockets: list[socket.socket] | None = None) -> None:
        renewal = asyncio.create_task(keep_renewed(self.identity))
        try:
            await super().serve(sockets=sockets)
        finally:
            renewal.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    os.environ["ROLEBAND_LOCAL_AUTH"] = "1"
    from tracker.config import get_settings
    from tracker.platform.paths import DATA_DIR

    settings = get_settings()
    if args.host != settings.api_host or args.port != settings.api_port:
        parser.error("HTTP endpoint must match the engine configuration")
    shared = sys.platform == "win32" and os.environ.get(SHARED_ENV) == "1"
    listeners = _received_all(DATA_DIR, args.host, args.port) if shared else (exclusive_socket(args.host, args.port),)
    with ExitStack() as cleanup:
        for listener in listeners:
            cleanup.callback(listener.close)
        from tracker.platform.browser_port import PORT_SESSION_ENV

        if os.environ.get(PORT_SESSION_ENV):
            from tracker.platform.windows_ports import check_listeners

            check_listeners(listeners, args.port)
        os.environ["ROLEBAND_HTTP_EXCLUSIVE"] = "1"
        config = server_config(args.host, args.port)
        identity = serving_identity(DATA_DIR, datetime.now(UTC))
        if identity is None:
            uvicorn.Server(config).run(sockets=list(listeners))
            return
        serve_tls(Tls(identity.host, identity.issuer_pem()))
        # Once loaded, the context is uvicorn's own: every listener serves it, and a renewal changes it in place.
        config.load()
        config.ssl = identity.context
        RenewingServer(config, identity).run(sockets=list(listeners))


if __name__ == "__main__":
    main()
