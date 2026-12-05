"""Wake Windows network waits through Python's signal socket."""

from __future__ import annotations

import select
import signal
import socket
import sys
import threading
from collections.abc import Buffer, Iterator
from contextlib import contextmanager, suppress


class _Wakeup:
    def __init__(self) -> None:
        self.reader, self.writer = socket.socketpair(socket.AF_INET)
        self.reader.setblocking(False)
        self.writer.setblocking(False)

    def expire(self) -> None:
        with suppress(OSError):
            self.writer.send(b"\0")

    def close(self) -> None:
        self.reader.close()
        self.writer.close()


class _Socket(socket.socket):
    def __init__(self, connection: socket.socket, wakeup: _Wakeup) -> None:
        timeout = connection.gettimeout()
        super().__init__(connection.family, connection.type, connection.proto, fileno=connection.detach())
        self.settimeout(timeout)
        self.wakeup = wakeup

    def _wait(self, *, write: bool = False) -> None:
        readable, writable, _ = select.select([self.wakeup.reader] if write else [self, self.wakeup.reader],
                                               [self] if write else [], [], self.gettimeout())
        if self.wakeup.reader in readable:
            received = self.wakeup.reader.recv(64)
            if signal.SIGINT in received:
                raise KeyboardInterrupt
            raise TimeoutError("The request deadline passed")
        if not readable and not writable:
            raise TimeoutError("The socket did not become ready")

    def recv_into(self, buffer: Buffer, nbytes: int = 0, flags: int = 0) -> int:
        while True:
            self._wait()
            timeout = self.gettimeout()
            try:
                # Only this thread reads the socket. Nonblocking I/O closes the
                # race between readiness and a deadline shutdown in another thread.
                self.settimeout(0)
                return super().recv_into(buffer, nbytes, flags)
            except BlockingIOError:
                continue
            finally:
                self.settimeout(timeout)

    def sendall(self, data: Buffer, flags: int = 0) -> None:
        pending = memoryview(data).cast("B")
        while pending:
            self._wait(write=True)
            timeout = self.gettimeout()
            try:
                self.settimeout(0)
                sent = super().send(pending, flags)
                if sent == 0:
                    raise ConnectionError("The engine closed the connection")
                pending = pending[sent:]
            except BlockingIOError:
                continue
            finally:
                self.settimeout(timeout)


_active: _Wakeup | None = None


@contextmanager
def install() -> Iterator[None]:
    """The standalone CLI's Windows signal wakeup; an embedding host keeps its own."""
    global _active
    if sys.platform != "win32" or threading.current_thread() is not threading.main_thread() or _active is not None:
        yield
        return
    wakeup = _Wakeup()
    try:
        previous = signal.set_wakeup_fd(wakeup.writer.fileno(), warn_on_full_buffer=False)
    except BaseException:
        wakeup.close()
        raise
    if previous != -1:
        signal.set_wakeup_fd(previous)
        wakeup.close()
        yield
        return
    try:
        _active = wakeup
        yield
    finally:
        signal.set_wakeup_fd(previous)
        _active = None
        wakeup.close()


def wrap(connection: socket.socket) -> socket.socket:
    # Windows select needs the C signal handler's wakeup socket in the same
    # wait set; shutting down a socket from another thread does not wake that wait.
    return connection if _active is None else _Socket(connection, _active)


def expire(connection: socket.socket) -> None:
    if isinstance(connection, _Socket):
        connection.wakeup.expire()
