"""Files the engine keeps for the person beside the database: a CV, a
document. Written for this account only, and tied to the transaction whose
row names them."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession


def write_new(path: Path, content: bytes) -> None:
    """Write `content` to a file created for this account only, never over a
    file already there; a write that fails leaves no part of it behind."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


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
