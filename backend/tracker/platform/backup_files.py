"""The CVs, letters and background documents beside the database, copied into the backups
folder and put back from it.

A dump holds the rows that name these files and never the files. A stored file never
changes under its name, so one copy of each serves every dump: `backups/files` holds a
folder for each folder it copies. No copy is ever deleted: a monthly dump is kept for good
and may name any of them, and a file the person discards keeps its copy too.

A stored name begins with the first 16 digits of its content's SHA-256, so a copy is
checked against its name with no database; putting one back checks the whole hash its row
holds.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
import time
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from typing import NamedTuple

from tracker.platform.embedded_db import run_psql
from tracker.platform.stored_files import DOCUMENTS, HELD, ROLE_DOCUMENTS

#: The folder in the backups folder that holds the copies.
COPIES = "files"
_STORED_NAME = re.compile(r"([0-9a-f]{16})-[0-9a-f]{8}\.[a-z]+")
_PARTIAL = ".file-*.partial"
#: A partial file older than this belongs to no run still going: one file is written in moments.
_PARTIAL_SECONDS = 3600
#: The rows that name a file, by the folder the file is in. A removed document has none.
_NAMED_BY = {
    DOCUMENTS: ("candidate_document", "removed_at IS NULL"),
    ROLE_DOCUMENTS: ("pursuit_documents", "true"),
}


class BackupError(RuntimeError):
    """No verified backup could be published."""


class FilesCopied(NamedTuple):
    """What one pass found, by `folder/name`: the files that are whole and have a whole copy,
    and why each other one is not or does not."""

    verified: frozenset[str]
    failed: dict[str, str]


class NamedFile(NamedTuple):
    """A file a row of the database names."""

    folder: str
    name: str
    sha256: str


class FilesRestored(NamedTuple):
    """The files the rows name: how many are in place, the ones put back, the ones with no
    copy, and what is wrong with each of the others."""

    present: int
    restored: list[str]
    missing: list[str]
    failed: dict[str, str]


def private_folder(folder: Path) -> None:
    """Make `folder`, or take the one there, for this account only."""
    if os.name == "nt":
        from tracker.platform.windows_private import private_directory

        private_directory(folder)
    else:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink():
        raise BackupError(f"backup directory is a symbolic link: {folder}")
    folder.chmod(0o700)


def _create_private(path: Path) -> int:
    if os.name == "nt":
        from tracker.platform.windows_private import create_private_file

        return create_private_file(path)
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)


def _publish(content: bytes, path: Path) -> None:
    """Write `content` to `path` for this account only, whole or not at all."""
    partial = path.with_name(f".file-{secrets.token_hex(8)}.partial")
    descriptor = _create_private(partial)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if partial.read_bytes() != content:
            raise OSError("what was written does not read back the same")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def _clear_partials(folder: Path) -> None:
    for path in folder.glob(_PARTIAL):
        with suppress(OSError):
            if time.time() - path.lstat().st_mtime > _PARTIAL_SECONDS:
                path.unlink()


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _holds_its_content(path: Path) -> bool:
    """Whether the file is there and its bytes are the ones its name was made from."""
    try:
        return not path.is_symlink() and _digest(path.read_bytes()).startswith(path.name[:16])
    except FileNotFoundError:
        return False


def _stored(folder: Path) -> list[Path]:
    """The files in `folder` with a name the engine makes. A link is not one of them, and
    is not followed."""
    found: list[Path] = []
    try:
        entries = list(folder.iterdir())
    except FileNotFoundError:
        return found
    for entry in entries:
        if _STORED_NAME.fullmatch(entry.name):
            with suppress(FileNotFoundError):
                if stat.S_ISREG(entry.lstat().st_mode):
                    found.append(entry)
    return found


def _sources(data_dir: Path, folder: str) -> list[Path]:
    """The files to copy. One no row names waits in `HELD`, and a dump made while a row still
    named it may be restored."""
    return _stored(data_dir / folder) + _stored(data_dir / folder / HELD)


def _size(path: Path) -> int | None:
    try:
        return path.lstat().st_size
    except FileNotFoundError:
        return None


def uncopied_bytes(data_dir: Path, backups: Path) -> int:
    """How much the files still to copy would add to the backups folder. A copy of another
    size than its file is damaged and is made again; one of the same size takes no more room
    when it is, so nothing is read to find it."""
    sizes = (
        (source.stat().st_size, _size(backups / COPIES / folder / source.name))
        for folder in (DOCUMENTS, ROLE_DOCUMENTS)
        for source in _sources(data_dir, folder)
    )
    return sum(size for size, copied in sizes if copied != size)


def copy_files(data_dir: Path, backups: Path, *, verified: frozenset[str] = frozenset()) -> FilesCopied:
    """Check each stored file against its name, and copy it if the backups folder has no good
    copy. `verified` names the ones an earlier pass of this backup saw. Never raises for a
    file or a folder: the database is backed up whatever happens here, and the caller reports
    what failed."""
    good, failed = set(verified), {}
    for folder in (DOCUMENTS, ROLE_DOCUMENTS):
        copies = backups / COPIES / folder
        try:
            # A partial file holds a CV as much as a whole one does, and the person may have
            # discarded every file since: both folders are cleared whatever is left to copy.
            _clear_partials(data_dir / folder)
            sources = _sources(data_dir, folder)
            if not sources and not copies.is_dir():
                continue
            for part in (backups, backups / COPIES, copies):
                private_folder(part)
            _clear_partials(copies)
        except (OSError, BackupError) as error:
            failed[folder] = str(error)
            continue
        for source in sources:
            key = f"{folder}/{source.name}"
            if key in good:
                continue
            try:
                try:
                    content = source.read_bytes()
                except FileNotFoundError:
                    continue  # Discarded since the folder was listed.
                copied = _holds_its_content(copies / source.name)
                if not _digest(content).startswith(source.name[:16]):
                    failed[key] = f"the file in the data folder is damaged; {'its copy is good' if copied else 'it has no good copy'}"
                    continue
                if not copied:
                    _publish(content, copies / source.name)
            except OSError as error:
                failed[key] = str(error)
                continue
            good.add(key)
    return FilesCopied(frozenset(good), failed)


def named_files(dsn: str, bin_dir: Path) -> list[NamedFile]:
    """The files the rows of a database name. An older schema may lack a table."""
    named = []
    for folder, (table, kept) in _NAMED_BY.items():
        if run_psql(dsn, bin_dir, f"SELECT to_regclass('public.{table}') IS NOT NULL") != "t":
            continue
        rows = run_psql(dsn, bin_dir, f"SELECT stored_name, sha256 FROM public.{table} WHERE {kept} ORDER BY id")
        named += [NamedFile(folder, *row.split("|", 1)) for row in rows.splitlines() if row]
    return named


def restore_files(
    data_dir: Path, backups: Path, named: Iterable[NamedFile], *, check: bool = False,
) -> FilesRestored:
    """Put back each named file that is missing from the data folder. A file that is there is
    never written over, and neither is one the sweep holds, which its row finds: one whose
    content is not its row's is in `failed`. `check` writes nothing, and opens the copy of
    every named file, also of one that is in place."""
    present = 0
    restored: list[str] = []
    missing: list[str] = []
    failed: dict[str, str] = {}
    for folder, name, sha256 in named:
        key = f"{folder}/{name}"
        if not _STORED_NAME.fullmatch(name):
            failed[key] = "not a name the engine makes"
            continue
        live = data_dir / folder
        there = next((path for path in (live / name, live / HELD / name) if os.path.lexists(path)), None)
        try:
            whole = there is None or _digest(there.read_bytes()) == sha256
            if there is not None and whole and not check:
                present += 1
                continue
            try:
                content = (backups / COPIES / folder / name).read_bytes()
                copy = "good" if _digest(content) == sha256 else "damaged"
            except FileNotFoundError:
                content, copy = b"", "missing"
            if not whole:
                failed[key] = f"the file in the data folder is damaged and is left as it is; its copy is {copy}"
            elif copy == "damaged":
                failed[key] = "its copy is damaged"
            elif copy == "missing":
                missing.append(key)
            elif there is not None:
                present += 1
            else:
                if not check:
                    live.mkdir(mode=0o700, parents=True, exist_ok=True)
                    _clear_partials(live)
                    _publish(content, live / name)
                restored.append(key)
        except OSError as error:
            failed[key] = str(error)
    return FilesRestored(present, restored, missing, failed)
