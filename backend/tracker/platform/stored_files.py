"""Files the engine keeps for the person beside the database: a CV, a
document. Written for this account only, and tied to the transaction whose
row names them."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession


def _inside(folder: Path, name: str) -> Path:
    """`name` as a file in `folder`, refused if it would reach out of it. The
    engine makes every stored name, so a refusal is a bug, never a person's
    input; the check keeps a name built from a request's file name inside."""
    base = os.path.normpath(folder)
    path = os.path.normpath(os.path.join(base, name))
    if not path.startswith(base + os.sep):
        raise ValueError(f"a stored file stays in its folder: {name!r}")
    return Path(path)


def write_new(folder: Path, name: str, content: bytes) -> Path:
    """Write `content` to a new file `name` in `folder`, created for this
    account only and never over a file already there; a write that fails
    leaves no part of it behind. Returns the file's path."""
    path = _inside(folder, name)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def unlink_unless_committed(session: AsyncSession, path: Path) -> None:
    """Delete the file at `path` if the transaction that names it rolls back,
    so no file stays on disk without the row that finds it."""
    committed = False

    def keep(_session: object) -> None:
        nonlocal committed
        committed = True

    def drop(_session: object) -> None:
        if not committed:
            path.unlink(missing_ok=True)

    event.listen(session.sync_session, "after_commit", keep, once=True)
    event.listen(session.sync_session, "after_rollback", drop, once=True)
