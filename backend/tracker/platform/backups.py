"""Verified logical backups using the embedded server's matching client tools."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from tracker.platform.embedded_db import EmbeddedServer, ExternalServer, run_psql

#: How long one client tool may run.
TOOL_SECONDS = 1800


class BackupError(RuntimeError):
    """No verified backup could be published."""


def _run(server: EmbeddedServer | ExternalServer, tool: str, *args: str) -> str:
    # A Windows client writes its messages in the console's code page, which is not UTF-8.
    try:
        result = subprocess.run(
            [str(server.tool(tool)), *args], capture_output=True, text=True, errors="replace", timeout=TOOL_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise BackupError(f"{tool} did not finish in {TOOL_SECONDS} seconds") from error
    if result.returncode:
        raise BackupError(f"{tool} failed: {result.stderr.strip()[:500]}")
    return result.stdout


def _argument(path: Path) -> str:
    """An existing file as the bundled clients read it: on Windows their narrow argv
    cannot carry a name outside the code page, such as a user folder named in Chinese,
    so it goes by its short-path alias."""
    if os.name == "nt":
        from tracker.platform.windows_private import native_path

        return native_path(path)
    return str(path)


def _clear_partials(folder: Path) -> None:
    """Remove what interrupted backups left: a killed run cleans up nothing, and each
    file is up to the size of a dump. One written to within the time a run can go
    without writing (its verification) may belong to a run still going, so it stays."""
    for pattern in (".backup-*.partial", "roleband_*.dump.partial"):
        for path in folder.glob(pattern):
            with suppress(OSError):
                if time.time() - path.lstat().st_mtime > 2 * TOOL_SECONDS:
                    path.unlink()


def _had_postings(server: EmbeddedServer | ExternalServer, archive: Path) -> bool:
    """Whether the database a dump was made of ever stored a posting. The dump sets the
    counter behind `jobs.id` in its table of contents, so this reads no rows: `false`
    marks a counter no posting has used. An archive that does not answer may be all
    that is left of a populated database, so it counts."""
    try:
        counter = _run(server, "pg_restore", "--data-only", "--table=jobs_id_seq", "--file=-", _argument(archive))
    except BackupError:
        return True
    return re.search(r"setval\('[^']*jobs_id_seq', \d+, false\)", counter) is None


def dump_database(
    server: EmbeddedServer | ExternalServer, directory: Path, *, before_migration: bool = False, now: datetime | None = None,
) -> Path:
    """Publish only a fully readable dump, retain 14 dailies and every monthly.

    A cluster that was silently recreated is empty, and a fortnight of dumps of it would
    push out every good one. So an empty jobs table is refused while an archive is of a
    database that had postings. An install that has found none yet has no such archive
    and is backed up like any other. The backup `before_migration` is never refused, or
    an emptied database could take no update; it then removes nothing. The secret key
    stays outside the archive.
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
    for folder in (directory, monthly):
        _clear_partials(folder)
    empty = run_psql(server.dsn(), server.bin_dir, "SELECT EXISTS (SELECT FROM jobs)") != "t"
    emptied = empty and any(_had_postings(server, archive) for archive in (*directory.glob("*.dump"), *monthly.glob("*.dump")))
    if emptied and not before_migration:
        raise BackupError("jobs table is empty but prior backups had postings; refusing to supersede them")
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
        # A month's copy is kept for good, so an empty dump never takes its place.
        if not empty and not any(monthly.glob(f"roleband_{when:%Y%m}*.dump")):
            fd, name = tempfile.mkstemp(dir=monthly, prefix=".backup-", suffix=".partial")
            os.close(fd)
            copy = Path(name)
            try:
                shutil.copyfile(final, copy)
                copy.replace(monthly / final.name)
            finally:
                copy.unlink(missing_ok=True)
        if not emptied:
            for old in sorted(directory.glob("roleband_*.dump"), reverse=True)[14:]:
                old.unlink()
        return final
    finally:
        staged.unlink(missing_ok=True)
