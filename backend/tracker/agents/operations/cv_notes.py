"""An assistant's notes on the CV it makes for a role (`tracker.agents.cv_notes`).

`pursuits.cv_notes` reads them, so a new conversation goes on where the last
one stopped; `pursuits.save_cv_notes` keeps a whole new set in their place. The
person's CV tab shows them.

They hold the person's own words and lines of their CV, so both need the pursuit
and the background shared. A save answers none of those words, and neither do its
Activity row and its refusals, which name a quote by where it stands in the notes:
receipts and rows outlive the notes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import cv_notes, role_documents
from tracker.agents.activity import Changed, Said
from tracker.agents.cv_notes import (
    OpenQuestion,
    Point,
    Quotes,
    Score,
    Standing,
    Told,
)
from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    EVERY_TIER,
    EngineEffects,
    OperationDescriptor,
    Shape,
)
from tracker.agents.operations.documents import PURSUITS_DOCUMENTS
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.db.models import Job, Pursuit


class CvNotesInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the CV is for.")


class NotedLine(Shape):
    text: str = Field(json_schema_extra=CONTENT)
    place: str = Field(json_schema_extra=CONTENT)
    #: The page of the file it is on, 1 for the first; null when the file has no pages or was not read.
    page: int | None


class NotedPoint(Shape):
    asks: str = Field(json_schema_extra=CONTENT)
    standing: Standing = Field(json_schema_extra=CODE)
    lines: list[NotedLine]
    note: str = Field(json_schema_extra=CONTENT)


class NotedQuestion(Shape):
    question: str = Field(json_schema_extra=CONTENT)
    why: str = Field(json_schema_extra=CONTENT)


class CvNotesView(Shape):
    opportunity_id: int
    #: Pass it as `if_revision` to save over these notes; 0 when none were ever saved.
    revision: int = Field(ge=0)
    #: Null when none were ever saved, and then every other field is empty.
    saved_at: datetime | None = None
    #: The CV the points and the score are about; null before a draft, or when it is gone.
    document_id: int | None = None
    #: True when they are about a draft that gave its place to another since.
    of_earlier_draft: bool = False
    quotes: Quotes = Field(default="not_checked", json_schema_extra=CODE)
    open: list[NotedQuestion] = Field(default_factory=list)
    told: list[str] = Field(default_factory=list, json_schema_extra=CONTENT)
    points: list[NotedPoint] = Field(default_factory=list)
    score: int | None = None
    usual_score: int | None = None


class SaveCvNotesInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the CV is for. It must have a pursuit.")
    if_revision: int = Field(ge=0, description="The revision pursuits.cv_notes gave; 0 for the first notes.")
    document_id: int | None = Field(
        default=None, ge=1,
        description="The draft the points and the score are about, as pursuits.draft_cv answered it. Leave it out before there is one.",
    )
    open: list[OpenQuestion] = Field(
        default_factory=list, max_length=5, description="What only the person can settle: the question, and why it matters.",
    )
    told: list[Told] = Field(
        default_factory=list, max_length=60,
        description="Each fact the person told you that their files do not hold, in their words.",
    )
    points: list[Point] = Field(
        default_factory=list, max_length=24,
        description=(
            "What the posting asks, in its exact words; strong, thin or missing in the CV; the CV's exact lines that show "
            "it, with the employer or section they stand under; and what is lacking."
        ),
    )
    score: Score | None = Field(
        default=None, description="How well this draft shows what the posting asks, 0 to 100 in fives, from a reader that did not write it.",
    )
    usual_score: Score | None = Field(
        default=None, description="The same reader's score of the CV the person had before.",
    )


class CvNotesSaved(Shape):
    opportunity_id: int
    revision: int = Field(ge=1)
    #: `not_checked` when the draft's words could not be read, or the notes name no draft.
    quotes: Literal["checked", "not_checked"] = Field(json_schema_extra=CODE)


PURSUITS_CV_NOTES = OperationDescriptor(
    id="pursuits.cv_notes",
    summary=(
        "Read the notes on the CV for a pursuit: the open questions, what the person told, how each thing the "
        "posting asks stands in the CV, and the score."
    ),
    input=CvNotesInput,
    result=CvNotesView,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    examples=({"opportunity_id": 4821},),
)

PURSUITS_SAVE_CV_NOTES = OperationDescriptor(
    id="pursuits.save_cv_notes",
    summary=(
        "Keep your notes on the CV for a pursuit, in place of the last. Every quote is looked up in the posting and "
        "the draft, and one that is not there refuses them all. The lines of a draft whose words cannot be read are "
        "kept unchecked, and `quotes` answers `not_checked`."
    ),
    input=SaveCvNotesInput,
    result=CvNotesSaved,
    access="write",
    action_group="tracking_progress",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    expects_revision=True,
    examples=(
        {"opportunity_id": 4821, "if_revision": 0,
         "open": [{"question": "How many events a day go through the feed?", "why": "The posting asks for scale."}],
         "told": ["The ledger split took three quarters."]},
    ),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (PURSUITS_CV_NOTES, PURSUITS_SAVE_CV_NOTES)


def _no_pursuit(opportunity_id: int) -> OperationError:
    return OperationError(
        "not_found", "There is no pursuit for this opportunity.", details={"opportunity_id": opportunity_id},
    )


async def notes(session: AsyncSession, opportunity_id: int) -> CvNotesView:
    pursuit_id = await session.scalar(select(Pursuit.id).where(Pursuit.job_id == opportunity_id))
    if pursuit_id is None:
        raise _no_pursuit(opportunity_id)
    kept = await cv_notes.notes_of(session, pursuit_id)
    if kept is None:
        return CvNotesView(opportunity_id=opportunity_id, revision=0)
    return CvNotesView(opportunity_id=opportunity_id, **cv_notes.public_notes(kept))


async def save_notes(session: AsyncSession, params: SaveCvNotesInput, *, directory: Path | None = None) -> CvNotesSaved:
    written = cv_notes.CvNotes(
        open=params.open, told=params.told, points=params.points, score=params.score, usual_score=params.usual_score,
    )
    try:
        kept = await cv_notes.save_notes(
            session, params.opportunity_id, written, document_id=params.document_id, expected_revision=params.if_revision,
            now=datetime.now(UTC), directory=directory,
        )
    except cv_notes.QuoteNotFound as refused:
        raise OperationError(
            "invalid_input",
            "Some quotes are not in the posting or the draft. Copy each one exactly, and save again.",
            details={"reason": "quote_not_found", "quotes": [found._asdict() for found in refused.missing]},
        ) from None
    except cv_notes.NeedsFile as refused:
        raise OperationError(
            "invalid_input", "Name the draft with document_id: lines of a CV and its score are about one file on the role.",
            details={"field": refused.field, "reason": "needs_document"},
        ) from None
    except role_documents.DocumentSent:
        raise OperationError(
            "invalid_input", "That CV went with an application, so its notes stay as they are.",
            details={"field": "document_id", "reason": "sent"},
        ) from None
    except cv_notes.NotInPipeline:
        raise OperationError(
            "not_found", "This opportunity is not in the pipeline. Notes are kept for a role the person pursues.",
            details={"opportunity_id": params.opportunity_id},
        ) from None
    except LookupError:
        raise OperationError(
            "not_found", "This pursuit has no CV of yours with this id. pursuits.documents lists them.",
            details={"opportunity_id": params.opportunity_id, "document_id": params.document_id},
            next_actions=[NextAction(operation=PURSUITS_DOCUMENTS.id, arguments={"opportunity_id": params.opportunity_id})],
        ) from None
    return CvNotesSaved(
        opportunity_id=params.opportunity_id, revision=kept.revision, quotes="checked" if kept.quotes_checked else "not_checked",
    )


@dataclass(frozen=True)
class CvNotesActivity:
    """What saved notes list on the Activity screen: the role they are for,
    named only while the person shares postings, and none of their words."""

    opportunity_id: int
    postings: bool

    async def before(self, session: AsyncSession) -> dict[str, str] | None:
        job = await session.get(Job, self.opportunity_id)
        return {"title": job.title, "company": job.company} if job is not None and self.postings else None

    def entry(self, before: Any, result: BaseModel) -> Changed:
        facts: dict[str, Any] = {**(before or {}), "opportunity_id": self.opportunity_id}
        at = f" for {facts['title']} at {facts['company']}" if before else ""
        return Changed(Said("pursuit.cv_noted", f"Saved notes on your CV{at}", facts))
