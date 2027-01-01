"""Files the engine keeps for the person beside the database: a CV, a
document. Written for this account only, and tied to the transaction whose
row names them."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import SessionTransaction

logger = logging.getLogger(__name__)

#: The data folder's directory of the files behind the person's background.
DOCUMENTS = "documents"
#: The data folder's directory of the CVs and letters roles keep.
ROLE_DOCUMENTS = "role-documents"
#: The subfolder a file no row names waits in before it is deleted. A database
#: restored back, or a write that commits late, can name it again in that time.
HELD = "unnamed"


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
    """Delete the file at `path` unless the transaction that names it commits,
    so no file stays on disk without the row that finds it."""
    _unlink_when_ended(session, path, committed=False)


def unlink_once_committed(session: AsyncSession, path: Path) -> None:
    """Delete the file at `path` once the transaction that stops naming it
    commits, and keep it if that transaction ends any other way: a row put in
    another's place leaves the old file until the new row is kept."""
    _unlink_when_ended(session, path, committed=True)


def _unlink_when_ended(session: AsyncSession, path: Path, *, committed: bool) -> None:
    """Delete the file at `path` when the session's transaction ends, if it
    ended committed or not as `committed` says. A session closed with the
    transaction open ends it as a rollback does, and fires no rollback event,
    so the end of the transaction is what is watched. A savepoint inside it
    fires the commit and end events too, and is neither the commit nor the
    end."""
    sync = session.sync_session
    root = sync.get_transaction() or sync.begin()
    kept = False
    ended = False

    def keep(_session: object) -> None:
        nonlocal kept
        if sync.get_transaction() is root and not sync.in_nested_transaction():
            kept = True

    def end(_session: object, transaction: SessionTransaction) -> None:
        nonlocal ended
        if ended or transaction is not root:
            return
        ended = True
        if kept != committed:
            return
        # The transaction has already ended: a file that will not go is left
        # in the private folder with no row naming it, never a failed write.
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            logger.warning("could not remove %s: %s", path.name, error)

    event.listen(sync, "after_commit", keep)
    event.listen(sync, "after_transaction_end", end)
