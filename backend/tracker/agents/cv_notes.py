"""An assistant's notes on the CV it makes for one role.

A person leaves a CV half done and comes back days later, often in a new
conversation that read none of the last one. The notes are what both read then:
the questions only the person can settle, how each thing the posting asks
stands in the CV, and a score. One set per role, replaced whole by each save
against the revision read, so two conversations never overwrite each other
unseen.

What the person told the assistant is not part of the set: it is true for every
role, so a save hands each line to `tracker.agents.told`, which no later save
empties.

The engine judges none of it. It checks what can be checked: every quote of the
posting is in the posting, and every quote of the CV is in the file the notes
are about, whose page it then names. A quote that is not there refuses the save.
A file whose words cannot be read is kept as not checked, never as checked.

The score says how well a CV shows what the posting asks, as a reader that did
not write it judged. It is that of one file: a draft that takes the file's place
has none until it is read too.

Nothing here commits: the caller owns the transaction.
"""

from __future__ import annotations

import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import role_documents, told
from tracker.agents.document_text import DocumentText, read_text
from tracker.agents.pursuits import lock_role_writes
from tracker.agents.receipts import RevisionConflict
from tracker.db.models import Job, PursuitCvNotes, PursuitDocument

Standing = Literal["strong", "thin", "missing"]
#: Whether the CV's quotes were found in its file: `not_checked` when the file's
#: words cannot be read, or when the notes are about no file yet.
Quotes = Literal["checked", "not_checked"]

#: Rounded to fives: two readers of one CV differ by about that much.
Score = Annotated[int, Field(ge=0, le=100, multiple_of=5)]


#: One thing the person told their assistant.
Told = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600), AfterValidator(told.storable),
    Field(json_schema_extra={"x-text": "content"}),
]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OpenQuestion(_Part):
    question: str = Field(min_length=1, max_length=400, json_schema_extra={"x-text": "content"})
    why: str = Field(default="", max_length=400, json_schema_extra={"x-text": "content"})


class CvLine(_Part):
    text: str = Field(min_length=1, max_length=800, json_schema_extra={"x-text": "content"})
    #: The employer or section the line stands under, as the CV writes it.
    place: str = Field(default="", max_length=200, json_schema_extra={"x-text": "content"})


class Point(_Part):
    asks: str = Field(min_length=1, max_length=800, json_schema_extra={"x-text": "content"})
    standing: Standing = Field(json_schema_extra={"x-text": "code"})
    lines: list[CvLine] = Field(default_factory=list, max_length=4)
    note: str = Field(default="", max_length=400, json_schema_extra={"x-text": "content"})

    @model_validator(mode="after")
    def _missing_has_no_line(self) -> Point:
        if self.standing == "missing" and self.lines:
            raise ValueError("a missing point has no line of the CV; one with a line is thin or strong")
        return self


class CvNotes(NamedTuple):
    """One set of notes, of parts already checked. The operation's input states
    how many of each there may be."""

    open: list[OpenQuestion]
    told: list[Told]
    points: list[Point]
    score: Score | None
    usual_score: Score | None


class Misquote(NamedTuple):
    """Where a quote stands in the notes, as `points[2].lines[0].text`: never
    the words themselves, which a refusal would carry out of the notes."""

    field: str
    source: Literal["posting", "cv"]


class QuoteNotFound(ValueError):
    def __init__(self, missing: list[Misquote]) -> None:
        super().__init__("a quote is not in its source")
        self.missing = missing


class NotInPipeline(LookupError):
    """The person does not pursue the role, or took it out of the pipeline."""


class NeedsFile(ValueError):
    """The notes quote a CV, or score a draft, and name no file. `field` says which."""

    def __init__(self, field: str) -> None:
        super().__init__(f"{field} is about a CV on the role, and the notes name none")
        self.field = field


class _Letters(NamedTuple):
    """The letters and digits of a text, in one case: what a line break, a
    hyphenation, a joined letter or a quote mark never changes. A number also
    keeps the point or comma inside it and the minus before it, so 4.0 is not 40.
    `gaps` holds where something between two kept characters was left out, and
    each side of a minus: before a number it may be a list's dash. `signs` holds
    where what was left out between two digits is a sign, so 3-5 is not 35."""

    text: str
    gaps: frozenset[int]
    signs: frozenset[int]


def _letters(*parts: str) -> _Letters:
    kept: list[str] = []
    gaps: set[int] = set()
    signs: set[int] = set()
    for part in parts:
        folded = unicodedata.normalize("NFKC", part).casefold()
        gaps.add(len(kept))
        for at, char in enumerate(folded):
            before, after = folded[at - 1:at], folded[at + 1:at + 2]
            if char.isalnum() or (char in ".," and before.isdigit() and after.isdigit()):
                kept.append(char)
            elif char in "-\N{MINUS SIGN}" and after.isdigit() and not before.isalnum():
                gaps.add(len(kept))
                kept.append("-")
                gaps.add(len(kept))
            else:
                gaps.add(len(kept))
                if unicodedata.category(char)[0] in "PS":
                    signs.add(len(kept))
    between = (at for at in signs if 0 < at < len(kept) and kept[at - 1].isdigit() and kept[at].isdigit())
    return _Letters("".join(kept), frozenset(gaps), frozenset(between))


def _find(source: _Letters, quote: str) -> int:
    """Where the quote starts in the source, -1 when it is not there. A number at
    either end of the quote is the whole number there, never a part of one, and
    a quote may start after its minus. Two numbers with a sign between them are
    never one number on the other side. A word there may be a part of a longer
    one: the text of a PDF can run two words together."""
    wanted, gaps, signs = _letters(quote)
    if not any(char.isalnum() for char in wanted):
        return -1
    at = source.text.find(wanted)
    while at >= 0:
        end = at + len(wanted)
        cut = (wanted[0].isdigit() and at > 0 and at not in source.gaps and not source.text[at - 1].isalpha()) or (
            wanted[-1].isdigit() and end < len(source.text) and end not in source.gaps and not source.text[end].isalpha()
        )
        joined = any(at + inside not in source.gaps for inside in signs) or any(
            at < sign < end and sign - at not in gaps for sign in source.signs
        )
        if not cut and not joined:
            return at
        at = source.text.find(wanted, at + 1)
    return -1


class _Source:
    def __init__(self, *pages: str) -> None:
        self._pages = [_letters(page).text for page in pages]
        self._whole = _letters(*pages)

    def page_of(self, quote: str) -> int | None:
        """The page the quote starts on, 1 for the first; None when it is not there."""
        at = _find(self._whole, quote)
        if at < 0:
            return None
        for number, page in enumerate(self._pages, start=1):
            if at < len(page):
                return number
            at -= len(page)
        return None


def _checked(notes: CvNotes, posting: str, cv: DocumentText | None) -> list[dict[str, Any]]:
    """The points as they are kept: each line with its page where the file has
    pages. Raises `QuoteNotFound` with every quote that is not in its source."""
    asked = _Source(posting)
    held = _Source(*cv.pages) if cv is not None else None
    missing: list[Misquote] = []
    kept = []
    for index, point in enumerate(notes.points):
        if asked.page_of(point.asks) is None:
            missing.append(Misquote(f"points[{index}].asks", "posting"))
        lines = []
        for at, line in enumerate(point.lines):
            page = held.page_of(line.text) if held is not None else None
            where = f"points[{index}].lines[{at}]"
            if held is not None and page is None:
                missing.append(Misquote(f"{where}.text", "cv"))
            if held is not None and line.place and held.page_of(line.place) is None:
                missing.append(Misquote(f"{where}.place", "cv"))
            lines.append({**line.model_dump(), "page": page if cv is not None and cv.paged else None})
        kept.append({**point.model_dump(exclude={"lines"}), "lines": lines})
    if missing:
        raise QuoteNotFound(missing)
    return kept


async def _file_of(session: AsyncSession, job_id: int, document_id: int) -> PursuitDocument:
    """The CV of this role the notes may be about: one an assistant made, not
    sent yet. A file of the person's own is never read (docs/decisions/0076)."""
    row = await role_documents.document_on(session, job_id, document_id)
    if row.kind != role_documents.CV or not (row.awaiting_review or row.chosen_at is not None):
        raise LookupError("document not found")
    if row.submission_id is not None:
        raise role_documents.DocumentSent("the document went with an application")
    return row


async def _in_pipeline(session: AsyncSession, job_id: int) -> int:
    """The pursuit of a role the board shows. One the person took out keeps its
    notes to read, and takes no new ones."""
    pursuit_id = await role_documents.pursuit_in_pipeline(session, job_id)
    if pursuit_id is None:
        raise NotInPipeline
    return pursuit_id


async def save_notes(
    session: AsyncSession, job_id: int, notes: CvNotes, *, document_id: int | None, expected_revision: int,
    now: datetime, host: str | None = None, directory: Path | None = None,
) -> PursuitCvNotes:
    """Keep these notes as the role's, in place of the last, and what the
    person told beside everything they told before. `document_id` is
    the CV on the role they are about, null before there is one; notes about no
    file quote none and score no draft (`NeedsFile`). `expected_revision` is the
    revision read (`revision_of`); other notes since, or something the person told
    and has deleted since, are a `RevisionConflict`. A role not in the pipeline is `NotInPipeline`, a file not its own a
    `LookupError`, and a copy that was sent `DocumentSent`."""
    if document_id is None:
        quoting = next((i for i, point in enumerate(notes.points) if point.lines), None)
        if quoting is not None:
            raise NeedsFile(f"points[{quoting}].lines")
        if notes.score is not None:
            raise NeedsFile("score")
    job = await session.get(Job, job_id)
    if job is None:
        raise NotInPipeline
    await _in_pipeline(session, job_id)
    text: DocumentText | None = None
    if document_id is not None:
        await _file_of(session, job_id, document_id)
        # Read before the lock: a file never changes under its id, and reading one takes a while.
        row, content = await role_documents.read_document(session, job_id, document_id, directory=directory)
        text = await read_text(content, row.media_type)
    points = _checked(notes, "\n".join(filter(None, (job.title, job.description_text))), text)

    await lock_role_writes(session, job_id)
    if document_id is not None:
        await _file_of(session, job_id, document_id)
    # Asked under the lock: the person may have taken the role out while the file was read.
    pursuit_id = await _in_pipeline(session, job_id)
    # Before the revision is read: a delete in the app holds this lock while it moves
    # the revision on, and takes the row after it.
    await told.lock(session)
    kept = await notes_of(session, pursuit_id)
    current = await revision_of(session, kept)
    if current != expected_revision:
        raise RevisionConflict(expected=expected_revision, current=current)
    if kept is None:
        kept = PursuitCvNotes(pursuit_id=pursuit_id, told=[])
        session.add(kept)
    kept.revision = current + 1
    kept.about_draft = document_id is not None
    kept.document_id = document_id
    kept.open_questions = [question.model_dump() for question in notes.open]
    kept.points = points
    kept.score, kept.usual_score = notes.score, notes.usual_score
    kept.quotes_checked = text is not None
    kept.saved_at = now
    await session.flush()
    await told.keep_lines(session, job_id, notes.told, now=now, host=host)
    return kept


async def notes_of(session: AsyncSession, pursuit_id: int | None) -> PursuitCvNotes | None:
    if pursuit_id is None:
        return None
    return await session.scalar(
        select(PursuitCvNotes).where(PursuitCvNotes.pursuit_id == pursuit_id).execution_options(populate_existing=True)
    )


async def revision_of(session: AsyncSession, kept: PursuitCvNotes | None) -> int:
    """What a save of a role's notes must name. Before the first notes it moves on
    with each thing the person deletes, as the revision of kept notes does."""
    return kept.revision if kept is not None else await told.deletions(session)


def public_notes(row: PursuitCvNotes) -> dict[str, Any]:
    return {
        "revision": row.revision,
        "saved_at": row.saved_at,
        "document_id": row.document_id,
        # The draft they were about gave its place to another, which nobody has read yet.
        "of_earlier_draft": row.about_draft and row.document_id is None,
        "quotes": "checked" if row.quotes_checked else "not_checked",
        "open": row.open_questions,
        "points": row.points,
        "score": row.score,
        "usual_score": row.usual_score,
    }
