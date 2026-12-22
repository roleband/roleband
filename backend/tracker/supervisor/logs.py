"""Bounded log files that a child writes to directly.

A supervised child is detached: it outlives a supervisor restart. So it never
writes through a pipe to the supervisor, whose death would end it with SIGPIPE.
It writes to a file opened for append, and the supervisor rotates that file by
copying it aside and truncating it; the child's appends continue at the new end.
The few lines written between the copy and the truncate are lost, which is the
price of rotating a file another process holds open.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import sys
from contextlib import suppress
from pathlib import Path

logger = logging.getLogger(__name__)

#: The largest an active log may grow before it is rotated.
LIMIT_BYTES = 10 * 1024 * 1024
#: How much of the supervisor's own launchd stream is kept at start.
STREAM_KEEP_BYTES = 1024 * 1024
#: Logs whose last rotation failed: said once, not on every turn of the loop.
_unrotated: set[Path] = set()


def shared(data_dir: Path, pgdata: Path) -> tuple[Path, ...]:
    """The logs the supervisor bounds that belong to no job: its own, the alerts
    the health job appends one line at a time, and the embedded Postgres server's,
    which `pg_ctl -l` opens for append (absent with an external server)."""
    return (data_dir / "logs" / "supervisor.log", data_dir / "alerts.log", pgdata / "log")


def rotated(path: Path) -> Path:
    return path.with_name(path.name + ".1")


def open_append(path: Path) -> int:
    """A file descriptor for appending to `path`, readable by its owner only."""
    if sys.platform == "win32":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        from tracker.platform.windows_private import private_directory

        private_directory(path.parent)
        # The C runtime emulates O_APPEND in the opening process only: a child
        # inheriting that handle writes from offset 0. A handle opened for
        # append data appends for every process that holds it, including after
        # `rotate` truncates the file, and writes bytes untranslated.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        append_data, read_attributes, synchronize = 0x4, 0x80, 0x100000
        share_all, open_always, normal = 0x7, 4, 0x80
        handle = kernel.CreateFileW(str(path), append_data | read_attributes | synchronize, share_all, None,
                                    open_always, normal, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_APPEND)
        except BaseException:
            kernel.CloseHandle(handle)
            raise
    path.parent.mkdir(parents=True, exist_ok=True)
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)


def _say_once(path: Path, error: OSError) -> None:
    if path not in _unrotated:
        _unrotated.add(path)
        logger.warning("could not rotate %s (tried again on each look): %s", path, error)


def rotate(path: Path, limit: int = LIMIT_BYTES) -> bool:
    """Copy `path` to `<path>.1` and empty it when it is over `limit`. One
    rotated copy is kept, so a log never takes more than twice its limit.

    Never raises for the disk: a log that cannot be rotated stays as it is until
    the next look, since the loop that asks also serves the API, and ending it on
    a full disk would only start it again on the same full disk."""
    try:
        if path.stat().st_size <= limit:
            return False
    except FileNotFoundError:
        return False
    except OSError as error:
        _say_once(path, error)
        return False
    copied = False
    try:
        shutil.copyfile(path, rotated(path))
        copied = True
        os.truncate(path, 0)
    except OSError as error:
        if not copied:
            # Half a copy holds the space the disk may be short of.
            with suppress(OSError):
                rotated(path).unlink()
        _say_once(path, error)
        return False
    _unrotated.discard(path)
    return True


def trim(path: Path, keep: int = STREAM_KEEP_BYTES) -> bool:
    """Keep only the last `keep` bytes of `path`.

    For the file launchd points the supervisor's stdout and stderr at, opened
    write-only and appended to forever: launchd's descriptors append at the new
    end once the file is cut. A stream that cannot be cut is no reason not to start."""
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size <= keep:
            return False
        with open(path, "rb+") as stream:
            stream.seek(info.st_size - keep)
            tail = stream.read()
            stream.seek(0)
            stream.write(tail)
            stream.truncate()
    except FileNotFoundError:
        return False
    except OSError as error:
        logger.warning("could not trim %s: %s", path, error)
        return False
    return True
