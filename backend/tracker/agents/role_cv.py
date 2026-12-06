"""The CV the person keeps with one role: one file per role, the one they
send with the application.

The file is stored beside the database in the data folder's `role-documents`
directory under a name the engine makes, and the engine never parses it. It
is written before its row commits, and a write that rolls back removes it.
Discarding deletes the file before its row, so a CV is never left on disk by a
discard that then failed: such a row names a file that is gone, and
discarding again clears it.

The person's own dashboard reads the file back (docs/decisions/0033); no
agent operation reads or writes it. Nothing here commits: the caller owns the
transaction.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import secrets
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.pursuits import lock_role_writes, record_cv_change, tick_tailor_step
from tracker.db.models import Pursuit, PursuitDocument
from tracker.picks.background import DOCUMENT_TYPES, MAX_DOCUMENT_BYTES
from tracker.platform.paths import DATA_DIR
from tracker.platform.stored_files import unlink_unless_committed, write_new

CV = "cv"
#: The longest base64 text that can hold a file of `MAX_DOCUMENT_BYTES`.
MAX_CV_BASE64 = 4 * -(-MAX_DOCUMENT_BYTES // 3)


class CvWrite(BaseModel):
    """A CV the person made, given to one role: the file's name and its bytes."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=255)
    #: The file, base64: the API takes JSON bodies only.
    content_base64: str = Field(min_length=1, max_length=MAX_CV_BASE64)


class CvSentWrite(BaseModel):
    """The person says whether the role's CV went with their application."""

    model_config = ConfigDict(extra="forbid")

    sent: bool


class CvRefused(ValueError):
    """A file the engine does not keep as a role's CV. `code` is
    `unsupported_type`, `empty`, `too_large` or `not_base64`."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CvHeld(Exception):
    """The role has a CV already: discard it before giving another."""


def role_documents_dir() -> Path:
    return DATA_DIR / "role-documents"


async def _pursuit_of(session: AsyncSession, job_id: int) -> Pursuit:
    pursuit = await session.scalar(select(Pursuit).where(Pursuit.job_id == job_id))
    if pursuit is None:
        raise LookupError("the role is not in the pipeline")
    return pursuit


async def cv_of(session: AsyncSession, pursuit_id: int) -> PursuitDocument | None:
    return await session.scalar(
        select(PursuitDocument).where(PursuitDocument.pursuit_id == pursuit_id, PursuitDocument.kind == CV)
    )


async def _cv_on(session: AsyncSession, job_id: int, cv_id: int) -> PursuitDocument:
    """The CV, if it is this role's. `LookupError` otherwise, so an id from
    another role is never reached through this one's route."""
    row = await session.scalar(
        select(PursuitDocument)
        .join(Pursuit, Pursuit.id == PursuitDocument.pursuit_id)
        .where(PursuitDocument.id == cv_id, Pursuit.job_id == job_id)
    )
    if row is None:
        raise LookupError("CV not found")
    return row


def public_cv(row: PursuitDocument) -> dict:
    return {
        "id": row.id,
        "filename": row.filename,
        "media_type": row.media_type,
        "size_bytes": row.size_bytes,
        "attached_at": row.attached_at,
        "sent_at": row.sent_at,
    }


def _bytes_of(payload: CvWrite) -> bytes:
    try:
        return base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise CvRefused("not_base64", "content_base64 is not base64") from error


async def attach_cv(
    session: AsyncSession, job_id: int, payload: CvWrite, *, now: datetime, directory: Path | None = None,
) -> PursuitDocument:
    """Keep a CV the person made with the role, and tick its Tailor your CV
    step: the role has its CV. It is kept unsent at any stage: only the
    person's move that applies to the role marks it sent. A role with a CV
    already refuses another (`CvHeld`); a role not in the pipeline is a
    `LookupError`."""
    name = Path(payload.filename.replace("\\", "/")).name.strip()
    suffix = Path(name).suffix.lower()
    media_type = DOCUMENT_TYPES.get(suffix)
    if not name or media_type is None:
        raise CvRefused("unsupported_type", f"A CV is one of {', '.join(sorted(DOCUMENT_TYPES))}.")
    content = _bytes_of(payload)
    if not content:
        raise CvRefused("empty", "The file is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise CvRefused("too_large", f"The file is larger than {MAX_DOCUMENT_BYTES // (1024 * 1024)} MiB.")
    await lock_role_writes(session, job_id)
    pursuit = await _pursuit_of(session, job_id)
    if await cv_of(session, pursuit.id) is not None:
        raise CvHeld("the role has a CV already")
    digest = hashlib.sha256(content).hexdigest()
    stored_name = f"{digest[:16]}-{secrets.token_hex(4)}{suffix}"
    path = write_new(directory or role_documents_dir(), stored_name, content)
    unlink_unless_committed(session, path)
    row = PursuitDocument(
        pursuit_id=pursuit.id, kind=CV, filename=name, media_type=media_type, size_bytes=len(content),
        sha256=digest, stored_name=stored_name, attached_at=now,
    )
    session.add(row)
    try:
        await session.flush()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    await tick_tailor_step(session, job_id, actor="user", cv={"action": "added", "filename": name})
    return row


async def read_cv(
    session: AsyncSession, job_id: int, cv_id: int, *, directory: Path | None = None,
) -> tuple[PursuitDocument, bytes]:
    """The CV's row and its bytes. A row whose file is gone is a `LookupError`."""
    row = await _cv_on(session, job_id, cv_id)
    try:
        content = ((directory or role_documents_dir()) / row.stored_name).read_bytes()
    except FileNotFoundError as error:
        raise LookupError("the CV's file is gone") from error
    return row, content


async def mark_cv_sent(session: AsyncSession, job_id: int, cv_id: int, *, sent: bool, now: datetime) -> PursuitDocument:
    """Mark the role's CV sent, or not, as the person says, and tell History
    when that changed it. A CV already sent keeps the day it went."""
    await lock_role_writes(session, job_id)
    row = await _cv_on(session, job_id, cv_id)
    if sent == (row.sent_at is not None):
        return row
    row.sent_at = now if sent else None
    await session.flush()
    await record_cv_change(session, job_id, {"action": "sent" if sent else "unsent", "filename": row.filename}, actor="user")
    return row


async def discard_cv(
    session: AsyncSession, job_id: int, cv_id: int, *, directory: Path | None = None,
) -> None:
    """Delete the role's CV, the file first, and tell History. The step it
    ticked stays ticked."""
    await lock_role_writes(session, job_id)
    row = await _cv_on(session, job_id, cv_id)
    ((directory or role_documents_dir()) / row.stored_name).unlink(missing_ok=True)
    await session.delete(row)
    await session.flush()
    await record_cv_change(session, job_id, {"action": "discarded", "filename": row.filename}, actor="user")
