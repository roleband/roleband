"""Serve an authenticated engine on an exclusively owned loopback socket.

On Windows the supervisor owns the socket for the engine's whole life and hands each API process a
duplicate of it. Loopback ports are shared by every account on the PC: a port that went free while
the API restarted could be taken by another account's process, which the browser would then treat
as the engine's own address.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import uvicorn

from tracker.platform.local_http import origin

#: Set by the supervisor: wait for its socket instead of binding the port.
SHARED_ENV = "ROLEBAND_HTTP_SHARED_LISTENER"
#: How long an API process waits for the supervisor's socket.
HANDOFF_SECONDS = 30.0
#: WSAPROTOCOL_INFOW, which `socket.share` produces, is well under this.
_HANDOFF_LIMIT = 4096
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

    _check_pair(listeners, listeners[0].getsockname()[1])
    payload = [base64.b64encode(listener.share(pid)).decode("ascii") for listener in listeners]
    publish(handoff_path(data, pid), _PAIR_PREFIX + json.dumps(payload).encode("ascii"))
    request_path(data, pid).unlink(missing_ok=True)


def _check_pair(listeners: tuple[socket.socket, ...], port: int) -> None:
    if (len(listeners) != 2 or listeners[0].family != socket.AF_INET or listeners[1].family != socket.AF_INET6
            or listeners[0].getsockname() != ("127.0.0.1", port)
            or listeners[1].getsockname() != ("::1", port, 0, 0)
            or listeners[1].getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) != 1):
        raise ValueError("The handed-over sockets are not the engine's two loopbacks")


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
            _check_pair(received, port)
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
        from tracker.platform.browser_port import SESSION_ENV

        if os.environ.get(SESSION_ENV):
            _check_pair(listeners, args.port)
        os.environ["ROLEBAND_HTTP_EXCLUSIVE"] = "1"
        uvicorn.Server(server_config(args.host, args.port)).run(sockets=list(listeners))


if __name__ == "__main__":
    main()
