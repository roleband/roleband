"""An assistant's notes on the CV it makes for a role (`tracker.agents.cv_notes`).

`pursuits.cv_notes` reads them, so a new conversation goes on where the last
one stopped; `pursuits.save_cv_notes` keeps a whole new set in their place. The
person's CV tab shows them.

What the person told an assistant is kept for every role (`tracker.agents.told`),
so the read also hands over what they said on others: a new CV starts from it
without a search. The lines a save carries under `told` go to the same place.

They hold the person's own words and lines of their CV, so both need the pursuit
and the background shared; the other roles are named only while postings are. A save answers none of those words, and neither do its
Activity row and its refusals, which name a quote by where it stands in the notes:
receipts and rows outlive the notes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import cv_notes, role_documents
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
from tracker.agents.operations.pursuits import pursuit_not_found
from tracker.agents.operations.told import ToldBefore, handed_over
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
    #: Pass it as `if_revision` to save notes, also the first ones.
    revision: int = Field(ge=0)
    #: Null when none were ever saved.
    saved_at: datetime | None = None
    #: The CV the points and the score are about; null before a draft, or when it is gone.
    document_id: int | None = None
    #: True when they are about a draft that gave its place to another since.
    of_earlier_draft: bool = False
    quotes: Quotes = Field(default="not_checked", json_schema_extra=CODE)
    open: list[NotedQuestion] = Field(default_factory=list)
    #: What the person said about themselves for this role, in the order they said it.
    told: list[str] = Field(default_factory=list, json_schema_extra=CONTENT)
    #: What they said for other roles: what matters to nearly every role, then
    #: what is closest to this posting, then the newest.
    told_before: list[ToldBefore] = Field(default_factory=list)
    #: How many more there are. told.list finds them.
    told_before_left_out: int = Field(default=0, ge=0)
    points: list[NotedPoint] = Field(default_factory=list)
    score: int | None = None
    usual_score: int | None = None


class SaveCvNotesInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the CV is for. It must be in the person's pipeline.")
    if_revision: int = Field(ge=0, description="The revision pursuits.cv_notes gave, also for the first notes.")
    document_id: int | None = Field(
        default=None, ge=1,
        description="The draft the points and the score are about, as pursuits.draft_cv answered it. Leave it out before there is one.",
    )
    open: list[OpenQuestion] = Field(
        default_factory=list, max_length=5, description="What only the person can settle: the question, and why it matters.",
    )
    told: list[Told] = Field(
        default_factory=list, max_length=60,
        description=(
            "Each fact the person told you that their files do not hold, in their words. It is kept for every role, and "
            "leaving one out removes nothing. told.save keeps it with its topic, and corrects one."
        ),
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
        "Read the notes on the CV for a pursuit: the open questions, how each thing the posting asks stands in the CV, "
        "and the score; and what the person told an assistant about themselves, for this role and for others."
    ),
    input=CvNotesInput,
    result=CvNotesView,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate", "public_posting"),
    required_classes=2,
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


async def notes(session: AsyncSession, opportunity_id: int, *, postings: bool) -> CvNotesView:
    found = (await session.execute(
        select(Pursuit.id, Job).join(Job, Job.id == Pursuit.job_id).where(Pursuit.job_id == opportunity_id)
    )).first()
    if found is None:
        raise pursuit_not_found(opportunity_id)
    pursuit_id, job = found
    kept = await cv_notes.notes_of(session, pursuit_id)
    # Before the entries: a delete between the two reads then leaves a revision that no
    # longer saves, never a deleted entry beside one that does.
    revision = await cv_notes.revision_of(session, kept)
    here, before, left_out = await handed_over(session, job, postings=postings)
    return CvNotesView(
        opportunity_id=opportunity_id, told=here, told_before=before, told_before_left_out=left_out,
        **(cv_notes.public_notes(kept) if kept is not None else {"revision": revision}),
    )


async def save_notes(
    session: AsyncSession, params: SaveCvNotesInput, *, host: str, directory: Path | None = None,
) -> CvNotesSaved:
    written = cv_notes.CvNotes(
        open=params.open, told=params.told, points=params.points, score=params.score, usual_score=params.usual_score,
    )
    try:
        kept = await cv_notes.save_notes(
            session, params.opportunity_id, written, document_id=params.document_id, expected_revision=params.if_revision,
            now=datetime.now(UTC), host=host, directory=directory,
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
            "invalid_input",
            "That CV went with an application, so it takes no more notes. Notes saved without document_id replace the ones it has.",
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
