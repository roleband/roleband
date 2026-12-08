"""Verified logical backups using the embedded server's matching client tools."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from tracker.platform.embedded_db import EmbeddedServer, run_psql


class BackupError(RuntimeError):
    """No verified backup could be published."""


def _run(server: EmbeddedServer, tool: str, *args: str) -> None:
    # A Windows client writes its messages in the console's code page, which is not UTF-8.
    result = subprocess.run(
        [str(server.tool(tool)), *args], capture_output=True, text=True, errors="replace", timeout=1800,
    )
    if result.returncode:
        raise BackupError(f"{tool} failed: {result.stderr.strip()[:500]}")


def _argument(path: Path) -> str:
    """An existing file as the bundled clients read it: on Windows their narrow argv
    cannot carry a name outside the code page, such as a user folder named in Chinese,
    so it goes by its short-path alias."""
    if os.name == "nt":
        from tracker.platform.windows_private import native_path

        return native_path(path)
    return str(path)


def dump_database(server: EmbeddedServer, directory: Path, *, now: datetime | None = None) -> Path:
    """Publish only a fully readable dump, retain 14 dailies and every monthly.

    An empty jobs table may create a first baseline, but cannot replace evidence
    that a populated database existed. The secret key stays outside the archive.
    """
    monthly = directory / "monthly"
    for folder in (directory, monthly):
        if os.name == "nt":
            from tracker.platform.windows_private import private_directory

            private_directory(folder)
        else:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink():
            raise BackupError(f"backup directory is a symbolic link: {folder}")
        folder.chmod(0o700)
    for path in directory.rglob("*.dump"):
        if path.is_symlink():
            raise BackupError(f"backup is a symbolic link: {path}")
        path.chmod(0o600)
        if os.name == "nt":
            from tracker.platform.windows_private import require_private

            require_private(path)
    rows = int(run_psql(server.dsn(), server.bin_dir, "SELECT count(*) FROM jobs"))
    if rows == 0 and (any(directory.glob("*.dump")) or any(monthly.glob("*.dump"))):
        raise BackupError("jobs table is empty but prior backups exist; refusing to supersede them")
    when = now or datetime.now().astimezone()
    stamp = when.strftime("%Y%m%d_%H%M%S_%f")
    final = directory / f"roleband_{stamp}.dump"
    fd, name = tempfile.mkstemp(dir=directory, prefix=".backup-", suffix=".partial")
    os.close(fd)
    staged = Path(name)
    try:
        _run(server, "pg_dump", "-d", server.dsn(), "-Fc", "-f", _argument(staged))
        _run(server, "pg_restore", "--file", os.devnull, _argument(staged))
        staged.replace(final)
        if not any(monthly.glob(f"roleband_{when:%Y%m}*.dump")):
            fd, name = tempfile.mkstemp(dir=monthly, prefix=".backup-", suffix=".partial")
            os.close(fd)
            copy = Path(name)
            try:
                shutil.copyfile(final, copy)
                copy.replace(monthly / final.name)
            finally:
                copy.unlink(missing_ok=True)
        for old in sorted(directory.glob("roleband_*.dump"), reverse=True)[14:]:
            old.unlink()
        return final
    finally:
        staged.unlink(missing_ok=True)
