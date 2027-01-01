"""The CV and cover letter the person keeps with one role, and the copies of
them that went with each application.

A role holds at most one draft of each kind, the one to send next. Sending,
by the person's move that applies or by Mark as sent, makes the drafts the
copies of a new submission: those never change, and a later draft is a new
file beside them. Taking a send back returns its copies to drafts.

A CV the person's assistant made waits for them beside that draft, at most one,
each taking the place of the last. It is never sent and never puts a CV the
person chose aside: they choose it, and it becomes the draft to send, or
discard it.

Each file is stored beside the database in the data folder's
`role-documents` directory under a name the engine makes. The engine reads the
words of an assistant's CV that waits or was chosen, to check a quote of its
notes (`cv_notes`), and parses no other. A new file is written before its row
commits, and a write that rolls back removes it. A draft replaced by another
keeps its file until the replacement commits, and a discarded draft's file goes
once the discard commits, so a failure keeps the row and the file it finds. A stop between that
commit and the delete, or a delete that fails, leaves a file no row names;
`sweep_unnamed`, run when the engine starts, holds it for `HOLD_FOR` and then
deletes it, and gives it back to a row that names it again.

The person's own dashboard reads the files back (docs/decisions/0033), and an
assistant reads them (docs/decisions/0053). The one agent write is `draft_cv`,
a CV that waits (docs/decisions/0074); choosing, sending and discarding are the
person's.
Nothing here commits: the caller owns the transaction.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import os
import re
import secrets
import stat
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ARRAY, String, any_, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.pursuits import (
    REVIEW_CV,
    TAILOR_CV,
    DocumentChange,
    DocumentKind,
    DraftHeld,
    cv_step_done_at,
    lock_role_writes,
    record_document_change,
    reopen_review_step,
    return_drafts,
    submit_drafts,
    tick_cv_step,
    turn_cv_step,
)
from tracker.db.models import (
    Pursuit,
    PursuitDocument,
    PursuitStep,
    PursuitSubmission,
    draft_to_send,
    shown_on_board,
)
from tracker.picks.background import DOCUMENT_TYPES, MAX_DOCUMENT_BYTES
from tracker.picks.background import newest as newest_reading
from tracker.picks.lock import lock_picks
from tracker.platform.paths import DATA_DIR
from tracker.platform.stored_files import unlink_once_committed, unlink_unless_committed, write_new

logger = logging.getLogger(__name__)

CV = "cv"
#: Every name `keep_draft` gives a file: sixteen hex digits of its digest, eight
#: random ones and a document suffix. A file of any other name in the folder was
#: not made by the engine, and the sweep never touches it.
_STORED_NAME = re.compile(
    r"[0-9a-f]{16}-[0-9a-f]{8}(?:" + "|".join(re.escape(suffix) for suffix in DOCUMENT_TYPES) + ")"
)
#: What no file name shows: Postgres keeps no NUL, and a line break would break a row.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
#: A file is written before the row that names it commits, so a younger one may
#: still be waiting for its row.
SWEEP_GRACE = timedelta(hours=1)
#: The subfolder a file no row names waits in before it is deleted. A database
#: restored back, or a write that commits late, can name it again in that time.
HELD = "unnamed"
#: How long a file is held. A restore keeps the database it displaced until the
#: person drops it, so a held file outlives the usual time to notice a wrong dump.
HOLD_FOR = timedelta(days=30)
#: The longest base64 text that can hold a file of `MAX_DOCUMENT_BYTES`.
MAX_DOCUMENT_BASE64 = 4 * -(-MAX_DOCUMENT_BYTES // 3)


class DocumentWrite(BaseModel):
    """A CV or cover letter the person made, given to one role as its draft:
    the kind, the file's name and its bytes."""

    model_config = ConfigDict(extra="forbid")

    kind: DocumentKind
    filename: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=255)
    #: The file, base64: the API takes JSON bodies only.
    content_base64: str = Field(min_length=1, max_length=MAX_DOCUMENT_BASE64)
    #: The draft of this kind the file takes the place of. A role holding a
    #: draft of the kind refuses a file that does not name it.
    replaces: int | None = None


class DraftChoice(BaseModel):
    """The person's choice of the draft that waits."""

    model_config = ConfigDict(extra="forbid")

    #: The CV they saw it take the place of, or null when they saw none. The
    #: choice deletes that file, so a role holding another refuses it.
    replaces: int | None


class DocumentRefused(ValueError):
    """A file the engine does not keep as a role's document. `code` is
    `unsupported_type`, `empty`, `too_large` or `not_base64`."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DocumentHeld(Exception):
    """The role holds a draft of this kind that the write did not name."""


class DocumentSent(Exception):
    """The document went with an application: the copy that was sent stays
    as it is."""


class NothingToSend(Exception):
    """The role holds no draft to send."""


def role_documents_dir() -> Path:
    return DATA_DIR / "role-documents"


class Swept(NamedTuple):
    """What one sweep did: files it began to hold, files it put back because a
    row names them again, and held files it deleted."""

    held: int
    returned: int
    deleted: int


def stored_file(directory: Path, stored_name: str) -> Path:
    """The path of the file a row names. A file the sweep holds goes back into
    the folder first, so a row that names it again, after a database is
    restored back or a write commits late, reads its bytes."""
    path = directory / stored_name
    held = directory / HELD / stored_name
    if not path.exists() and held.is_file():
        try:
            held.replace(path)
        except FileNotFoundError:
            pass
    return path


def _engine_files(folder: Path) -> list[Path]:
    """The regular files in `folder` with a name the engine makes; none when
    the folder is missing or cannot be listed."""
    try:
        entries = list(folder.iterdir())
    except FileNotFoundError:
        return []
    except OSError as error:
        logger.warning("could not list %s: %s", folder, error)
        return []
    found = []
    for entry in entries:
        if not _STORED_NAME.fullmatch(entry.name):
            continue
        try:
            if stat.S_ISREG(entry.lstat().st_mode):
                found.append(entry)
        except OSError:
            continue
    return found


async def sweep_unnamed(session: AsyncSession, *, now: datetime, directory: Path | None = None) -> Swept:
    """Hold each file in the folder that no document row names and that is
    older than `SWEEP_GRACE`, put back each held file a row names again, and
    delete each file held for `HOLD_FOR`. Holding moves the file into the
    folder's `HELD` subfolder and dates it then. Only regular files with a name
    the engine makes are read; a file that cannot be moved or deleted is left
    and logged. Writes nothing to the database."""
    folder = directory or role_documents_dir()
    hold = folder / HELD
    loose, kept = _engine_files(folder), _engine_files(hold)
    if not loose and not kept:
        return Swept(0, 0, 0)
    names = [entry.name for entry in (*loose, *kept)]
    named = set(
        await session.scalars(
            select(PursuitDocument.stored_name).where(
                PursuitDocument.stored_name == any_(literal(names, ARRAY(String)))
            )
        )
    )
    held = returned = deleted = 0
    cutoff = (now - SWEEP_GRACE).timestamp()
    expired = (now - HOLD_FOR).timestamp()
    for entry in kept:
        try:
            if entry.name in named:
                if not (folder / entry.name).exists():
                    entry.replace(folder / entry.name)
                    returned += 1
            elif entry.lstat().st_mtime < expired:
                entry.unlink()
                deleted += 1
        except FileNotFoundError:
            continue
        except OSError as error:
            logger.warning("could not sweep held %s: %s", entry.name, error)
    for entry in loose:
        if entry.name in named:
            continue
        try:
            # A file exactly as old as the grace is kept.
            if entry.lstat().st_mtime >= cutoff:
                continue
            hold.mkdir(mode=0o700, exist_ok=True)
            entry.replace(hold / entry.name)
            os.utime(hold / entry.name, (now.timestamp(), now.timestamp()))
            held += 1
        except FileNotFoundError:
            continue
        except OSError as error:
            logger.warning("could not hold %s: %s", entry.name, error)
    return Swept(held, returned, deleted)


async def _pursuit_of(session: AsyncSession, job_id: int) -> Pursuit:
    pursuit = await session.scalar(select(Pursuit).where(Pursuit.job_id == job_id))
    if pursuit is None:
        raise LookupError("the role is not in the pipeline")
    return pursuit


async def pursuit_in_pipeline(session: AsyncSession, job_id: int) -> int | None:
    """The pursuit of a role the board shows. One the person took out of the
    pipeline keeps its pursuit, and any pursuit write would put it back."""
    return await session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id, shown_on_board()))


async def _draft_of(session: AsyncSession, pursuit_id: int, kind: str, *, waiting: bool = False) -> PursuitDocument | None:
    """The role's draft of the kind to send, or the one that waits for the
    person's review."""
    return await session.scalar(
        select(PursuitDocument).where(
            PursuitDocument.pursuit_id == pursuit_id, PursuitDocument.kind == kind,
            PursuitDocument.awaiting_review if waiting else draft_to_send(),
        )
    )


async def document_on(session: AsyncSession, job_id: int, document_id: int) -> PursuitDocument:
    """The document as it is now, if it is this role's: the session may hold it
    from before another one sent it. `LookupError` otherwise, so an id from
    another role is never reached through this one's route."""
    row = await session.scalar(
        select(PursuitDocument)
        .join(Pursuit, Pursuit.id == PursuitDocument.pursuit_id)
        .where(PursuitDocument.id == document_id, Pursuit.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise LookupError("document not found")
    return row


def public_document(row: PursuitDocument) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "filename": row.filename,
        "media_type": row.media_type,
        "size_bytes": row.size_bytes,
        "attached_at": row.attached_at,
    }


#: What a send kept of its posting: its words; its title alone, where the
#: posting's text had not been read; or nothing, on a send that kept none.
PostingKept = Literal["kept", "no_text", "not_kept"]


def _posting_kept(posting: bool, words: bool) -> PostingKept:
    if not posting:
        return "not_kept"
    return "kept" if words else "no_text"


class Send(NamedTuple):
    """One of a role's sends, and what it kept of the posting."""

    submission_id: int
    sent_at: datetime
    kept: PostingKept


class SentPosting(NamedTuple):
    """The posting as the engine held it when a send was recorded."""

    send: Send
    title: str | None
    text: str | None
    sections: list[dict[str, Any]]
    #: The role's other sends, the first one first.
    others: list[Send]


async def sent_posting(session: AsyncSession, job_id: int, submission_id: int | None = None) -> SentPosting:
    """The posting one of the role's sends kept, the first send's when none is
    named: the person applied with that one, and a later send, such as a letter
    marked as sent afterwards, may have kept words they never applied to. A send
    of another role, or a role that sent nothing, is a `LookupError`. A send
    that kept none says so: the job's text now is never given in its place."""
    sends = [
        Send(one, sent_at, _posting_kept(posting, words))
        for one, sent_at, posting, words in (await session.execute(
            select(
                PursuitSubmission.id, PursuitSubmission.sent_at,
                PursuitSubmission.posting_title.is_not(None), PursuitSubmission.posting_text.is_not(None),
            )
            .join(Pursuit, Pursuit.id == PursuitSubmission.pursuit_id)
            .where(Pursuit.job_id == job_id)
            .order_by(PursuitSubmission.sent_at, PursuitSubmission.id)
        )).all()
    ]
    named = next((one for one in sends if submission_id in (None, one.submission_id)), None)
    row = None if named is None else await session.get(PursuitSubmission, named.submission_id)
    if named is None or row is None:
        raise LookupError("submission not found")
    return SentPosting(
        send=named, title=row.posting_title, text=row.posting_text, sections=row.posting_sections or [],
        others=[one for one in sends if one is not named],
    )


async def documents_of(
    session: AsyncSession, pursuit_id: int | None, *, shape: Callable[[PursuitDocument], Any] = public_document,
) -> dict:
    """The role's drafts to send, the CV first; those that wait for the
    person's review; and every application it sent, the latest first, each
    with the copies that went with it, each document as `shape` gives it."""
    if pursuit_id is None:
        return {"drafts": [], "for_review": [], "submissions": []}
    # One statement, so the drafts and the sends are one moment's: a send
    # committed between two reads would list a copy as both. A submission
    # always holds a copy, so the documents name every one.
    rows = (await session.execute(
        select(
            PursuitDocument, PursuitSubmission.sent_at,
            PursuitSubmission.posting_title.is_not(None), PursuitSubmission.posting_text.is_not(None),
        )
        .outerjoin(PursuitSubmission, PursuitDocument.submission_id == PursuitSubmission.id)
        .where(PursuitDocument.pursuit_id == pursuit_id)
        .order_by(PursuitSubmission.sent_at.desc().nulls_first(), PursuitDocument.submission_id.desc(),
                  PursuitDocument.kind)
    )).all()
    submissions: dict[int, dict] = {}
    for row, sent_at, posting, words in rows:
        if row.submission_id is not None:
            submissions.setdefault(row.submission_id, {
                "id": row.submission_id, "sent_at": sent_at,
                "posting": _posting_kept(posting, words), "documents": [],
            })
            submissions[row.submission_id]["documents"].append(shape(row))
    return {
        "drafts": [shape(row) for row, *_ in rows if row.submission_id is None and not row.awaiting_review],
        "for_review": [shape(row) for row, *_ in rows if row.awaiting_review],
        "submissions": list(submissions.values()),
    }


async def cvs_to_review(session: AsyncSession, pursuit_ids: list[int]) -> dict[int, int]:
    """The id of the CV that waits for the person, for each pursuit that holds one."""
    if not pursuit_ids:
        return {}
    rows = await session.execute(
        select(PursuitDocument.pursuit_id, PursuitDocument.id).where(
            PursuitDocument.pursuit_id.in_(pursuit_ids), PursuitDocument.kind == CV, PursuitDocument.awaiting_review,
        )
    )
    return {pursuit_id: document_id for pursuit_id, document_id in rows.all()}


async def documents_of_role(session: AsyncSession, job_id: int) -> dict:
    """`documents_of` for the role of `job_id`."""
    return await documents_of(session, await session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id)))


def _bytes_of(payload: DocumentWrite) -> bytes:
    try:
        return base64.b64decode(payload.content_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise DocumentRefused("not_base64", "content_base64 is not base64") from error


def _change(row: PursuitDocument, action: str) -> DocumentChange:
    return cast(DocumentChange, {"kind": row.kind, "action": action, "filename": row.filename})


def _checked(filename: str, content: bytes) -> tuple[str, str, str]:
    """The file's own name with no control character, its suffix and its type,
    or `DocumentRefused`."""
    name = Path(_CONTROL.sub("", filename).replace("\\", "/")).name.strip()
    suffix = Path(name).suffix.lower()
    media_type = DOCUMENT_TYPES.get(suffix)
    if not name or media_type is None:
        raise DocumentRefused("unsupported_type", f"A document is one of {', '.join(sorted(DOCUMENT_TYPES))}.")
    if not content:
        raise DocumentRefused("empty", "The file is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise DocumentRefused("too_large", f"The file is larger than {MAX_DOCUMENT_BYTES // (1024 * 1024)} MiB.")
    return name, suffix, media_type


async def _lock_writes(session: AsyncSession, job_id: int) -> None:
    """The role's lock, then the picks lock. Removing the background deletes
    every reading under the picks lock, and clearing a draft's link waits on a
    draft a write replaces. Taken before any draft is touched and held to
    commit, it orders the two, and the reading named stays the one that
    stands."""
    await lock_role_writes(session, job_id)
    await lock_picks(session)


async def _put_aside(session: AsyncSession, row: PursuitDocument, directory: Path) -> None:
    """Delete a draft another takes the place of; its file goes once that commits."""
    await session.delete(row)
    await session.flush()
    unlink_once_committed(session, directory / row.stored_name)


async def _store(
    session: AsyncSession, pursuit_id: int, kind: DocumentKind, filename: str, content: bytes, *,
    now: datetime, directory: Path, replaced: PursuitDocument | None, waiting: bool,
) -> PursuitDocument:
    """Write the file and its row, in place of `replaced`. The caller holds
    both locks and tells History."""
    name, suffix, media_type = _checked(filename, content)
    digest = hashlib.sha256(content).hexdigest()
    stored_name = f"{digest[:16]}-{secrets.token_hex(4)}{suffix}"
    path = write_new(directory, stored_name, content)
    unlink_unless_committed(session, path)
    if replaced is not None:
        await _put_aside(session, replaced, directory)
    standing = await newest_reading(session)
    row = PursuitDocument(
        pursuit_id=pursuit_id, kind=kind, filename=name, media_type=media_type, size_bytes=len(content),
        sha256=digest, stored_name=stored_name, attached_at=now, awaiting_review=waiting,
        background_version=standing.version if standing is not None else None,
    )
    session.add(row)
    try:
        await session.flush()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return row


async def attach_document(
    session: AsyncSession, job_id: int, payload: DocumentWrite, *, now: datetime, directory: Path | None = None,
) -> PursuitDocument:
    """Keep a CV or letter the person made as the role's draft of its kind,
    in place of the draft `replaces` names. A CV ticks the role's CV step: the
    role has its CV. A draft is kept unsent at any stage: only the person's
    move that applies, or their Mark as sent, sends it. A draft of their
    assistant's that waits stays beside it. A role holding a draft of the kind
    refuses a file that does not name it (`DocumentHeld`); naming a copy that
    was sent is `DocumentSent`; a role not in the pipeline, or a `replaces`
    that is not its draft, is a `LookupError`."""
    content = _bytes_of(payload)
    _checked(payload.filename, content)
    await _lock_writes(session, job_id)
    pursuit = await _pursuit_of(session, job_id)
    held = await _draft_of(session, pursuit.id, payload.kind)
    replaced: PursuitDocument | None = None
    if payload.replaces is not None:
        named = await document_on(session, job_id, payload.replaces)
        if named.kind != payload.kind or named.awaiting_review:
            raise LookupError("document not found")
        if named.submission_id is not None:
            raise DocumentSent("the document went with an application")
        replaced = named
    elif held is not None:
        raise DocumentHeld(f"the role has a {payload.kind} draft already")
    row = await _store(
        session, pursuit.id, payload.kind, payload.filename, content, now=now,
        directory=directory or role_documents_dir(), replaced=replaced, waiting=False,
    )
    change = [_change(row, "added" if replaced is None else "replaced")]
    if payload.kind == CV:
        await tick_cv_step(session, job_id, documents=change)
    else:
        await record_document_change(session, job_id, change, actor="user")
    return row


class DraftedCv(NamedTuple):
    document: PursuitDocument
    #: It took the place of the last draft that waited.
    replaced_draft: bool
    #: The role keeps a CV the person chose beside it.
    chosen_cv_kept: bool


async def draft_cv(
    session: AsyncSession, job_id: int, *, filename: str, content: bytes, now: datetime, via: str,
    directory: Path | None = None,
) -> DraftedCv:
    """Put a CV the person's assistant made on the role, to wait for the
    person's review, in place of the last that waited. A CV the person chose
    stays as it is beside it, and the role stays at its stage. The open CV step
    becomes the one to review it. A role not in the pipeline is a
    `LookupError`: a draft that lands after the person took the role out does
    not bring it back."""
    _checked(filename, content)
    await _lock_writes(session, job_id)
    pursuit_id = await pursuit_in_pipeline(session, job_id)
    if pursuit_id is None:
        raise LookupError("the role is not in the pipeline")
    last = await _draft_of(session, pursuit_id, CV, waiting=True)
    chosen = await _draft_of(session, pursuit_id, CV)
    row = await _store(
        session, pursuit_id, "cv", filename, content, now=now,
        directory=directory or role_documents_dir(), replaced=last, waiting=True,
    )
    await turn_cv_step(session, job_id, REVIEW_CV, actor="agent", documents=[_change(row, "drafted")], via=via)
    return DraftedCv(row, replaced_draft=last is not None, chosen_cv_kept=chosen is not None)


async def choose_draft(
    session: AsyncSession, job_id: int, document_id: int, *, replaces: int | None, directory: Path | None = None,
) -> PursuitStep | None:
    """The person chooses the draft that waits: it is the one to send, in
    place of the one `replaces` names, whose file goes, and their CV step is
    done. A role holding a chosen file that `replaces` does not name is
    `DocumentHeld`: the person has not seen that it would go. A draft already
    chosen stays so, and nothing is told; a copy that was sent is
    `DocumentSent`. Answers the step this choice finished, as long as it is
    done: one opened again since is about another draft."""
    await _lock_writes(session, job_id)
    row = await document_on(session, job_id, document_id)
    if row.submission_id is not None:
        raise DocumentSent("the document went with an application")
    if not row.awaiting_review:
        return None if row.chosen_at is None else await cv_step_done_at(session, job_id, row.chosen_at)
    held = await _draft_of(session, row.pursuit_id, row.kind)
    if held is not None:
        if held.id != replaces:
            raise DocumentHeld(f"the role has another {row.kind} to send")
        await _put_aside(session, held, directory or role_documents_dir())
    row.awaiting_review = False
    await session.flush()
    await tick_cv_step(session, job_id, documents=[_change(row, "chosen")], chosen=row)
    return None if row.chosen_at is None else await cv_step_done_at(session, job_id, row.chosen_at)


async def unchoose_draft(session: AsyncSession, job_id: int, document_id: int) -> None:
    """The person takes the choice back: the draft waits for their review
    again, and the step that choosing it ticked is open. A file of their own
    was never a choice, and stays as it is. A newer draft that waits is
    `DraftHeld`; a copy that was sent is `DocumentSent`."""
    await lock_role_writes(session, job_id)
    row = await document_on(session, job_id, document_id)
    if row.submission_id is not None:
        raise DocumentSent("the document went with an application")
    chosen_at = row.chosen_at
    if chosen_at is None:
        return
    if await _draft_of(session, row.pursuit_id, row.kind, waiting=True) is not None:
        raise DraftHeld(f"another {row.kind} waits for review")
    row.awaiting_review, row.chosen_at = True, None
    await session.flush()
    await reopen_review_step(session, job_id, chosen_at=chosen_at, documents=[_change(row, "unchosen")])


async def read_document(
    session: AsyncSession, job_id: int, document_id: int, *, directory: Path | None = None,
) -> tuple[PursuitDocument, bytes]:
    """The document's row and its bytes. A row whose file is gone is a `LookupError`."""
    row = await document_on(session, job_id, document_id)
    try:
        content = stored_file(directory or role_documents_dir(), row.stored_name).read_bytes()
    except FileNotFoundError as error:
        raise LookupError("the document's file is gone") from error
    return row, content


async def discard_draft(
    session: AsyncSession, job_id: int, document_id: int, *, directory: Path | None = None,
) -> None:
    """Delete one of the role's drafts and tell History; its file goes once
    that commits, so a failure keeps the row and the file it finds. A copy
    that was sent is `DocumentSent`. The step a CV ticked stays ticked; the
    open step to review a draft is the step to make one again."""
    await lock_role_writes(session, job_id)
    row = await document_on(session, job_id, document_id)
    if row.submission_id is not None:
        raise DocumentSent("the document went with an application")
    await session.delete(row)
    await session.flush()
    unlink_once_committed(session, (directory or role_documents_dir()) / row.stored_name)
    change = [_change(row, "discarded")]
    if row.awaiting_review:
        await turn_cv_step(session, job_id, TAILOR_CV, actor="user", documents=change)
    else:
        await record_document_change(session, job_id, change, actor="user")


async def send_drafts(session: AsyncSession, job_id: int, *, now: datetime) -> PursuitSubmission:
    """The person says the role's drafts went with an application: they
    become the copies of a new submission, and History tells it. A role with
    no draft is `NothingToSend`."""
    await lock_role_writes(session, job_id)
    pursuit = await _pursuit_of(session, job_id)
    submitted = await submit_drafts(session, pursuit.id, now=now)
    if submitted is None:
        raise NothingToSend("the role holds no draft to send")
    submission, sent = submitted
    await record_document_change(session, job_id, sent, actor="user")
    return submission


async def take_back(session: AsyncSession, job_id: int, submission_id: int) -> None:
    """The person says a send did not happen: its copies are the role's
    drafts again, and the submission is gone. A role that holds a draft of a
    kind the send holds is `DraftHeld`; a submission of another role is a
    `LookupError`."""
    await lock_role_writes(session, job_id)
    pursuit_id = await session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id))
    returned = None if pursuit_id is None else await return_drafts(session, pursuit_id, submission_id)
    if returned is None:
        raise LookupError("submission not found")
    await record_document_change(session, job_id, returned, actor="user")
