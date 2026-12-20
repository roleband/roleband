"""`pursuits.propose`: the person's assistant proposes a change to a role's
interview rounds from a recruiter's mail it read.

The proposal waits on the role's page until the person accepts or dismisses
it; nothing changes before then, and no proposal moves a role's stage. The
same message proposing the same kind of change to the same round of a role
is one proposal, whatever the person answered: a message read twice answers
the proposal kept, with `created` false, a message moving two rounds is two
proposals, and a dismissed one is never raised again
(`tracker.agents.proposals`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, Said
from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    EVERY_TIER,
    EngineEffects,
    OperationDescriptor,
    Shape,
)
from tracker.agents.operations.envelope import OperationError
from tracker.agents.proposals import REASON_MAX, ProposalKind, ProposalWrite, propose
from tracker.agents.pursuits import InterviewFormat
from tracker.db.models import Job, PursuitProposal

_ALL_DAY = (
    "true when the message gives the day and no time: send that day in scheduled_at, at any time and offset that "
    "keep it that day, and the round is kept on it in the person's zone."
)


class ProposedRoundInput(Shape):
    label: str = Field(min_length=1, max_length=120, json_schema_extra=CONTENT, description="The round's name, as the message gives it.")
    scheduled_at: AwareDatetime | None = Field(
        default=None, description="When it starts, with its UTC offset. Leave it out when the message gives no date yet."
    )
    all_day: bool = Field(default=False, description=_ALL_DAY)
    format: InterviewFormat | None = Field(default=None, description="video, phone or onsite, when the message says.")
    link: str | None = Field(default=None, max_length=2_000, description="The call's web address, when the message gives one.")


class ProposedDateInput(Shape):
    scheduled_at: AwareDatetime = Field(description="The round's new start, with its UTC offset.")
    all_day: bool = Field(default=False, description=_ALL_DAY)


class ProposalAddInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the pursuit is about.")
    kind: ProposalKind = Field(
        description="round_add proposes a new round; round_date a new date for a round; round_cancel that a round is cancelled."
    )
    message_id: str = Field(
        min_length=1, max_length=512,
        description="The mail's own id (its Message-ID header, or the mail app's id for it): the same message is one proposal of each kind for each round.",
    )
    interview_id: int | None = Field(
        default=None, ge=1, description="The round a round_date or a round_cancel is about, from the pursuit's rounds (pursuits.get)."
    )
    round: ProposedRoundInput | None = Field(default=None, description="The new round, for round_add.")
    date: ProposedDateInput | None = Field(default=None, description="The round's new date, for round_date.")
    reason: str | None = Field(
        default=None, max_length=REASON_MAX, json_schema_extra=CONTENT,
        description="What the message says, in a sentence or two, for the person to decide on.",
    )

    @model_validator(mode="after")
    def _fits_its_kind(self) -> ProposalAddInput:
        self.write()
        return self

    def _source_ref(self) -> str:
        """The message, and for a new round the round's name in it too: one
        message that adds two rounds is two proposals, and the same round
        delivered twice is one. The message's length leads, so no other
        message and name read as the same pair. A moved or cancelled round is
        told apart by `interview_id`."""
        if self.kind == "round_add" and self.round is not None:
            label = " ".join(self.round.label.split()).casefold()
            return f"{len(self.message_id)}:{self.message_id} {label}"
        return self.message_id

    def write(self) -> ProposalWrite:
        try:
            return ProposalWrite.model_validate({
                "kind": self.kind,
                "interview_id": self.interview_id,
                "round": None if self.round is None else self.round.model_dump(),
                "date": None if self.date is None else self.date.model_dump(),
                "reason": self.reason,
                "source_ref": self._source_ref(),
            })
        except ValidationError as error:
            raise ValueError("; ".join(str(e["msg"]) for e in error.errors())) from None


class ProposalItem(BaseModel):
    """A proposal as it is kept."""

    id: int
    opportunity_id: int
    kind: ProposalKind = Field(json_schema_extra=CODE)
    interview_id: int | None
    fields: dict[str, Any] = Field(description="What it proposes: the new round's fields, or the round's new date.")
    reason: str | None = Field(json_schema_extra=CONTENT)
    status: Literal["pending", "accepted", "dismissed", "withdrawn"] = Field(
        json_schema_extra=CODE, description=(
            "pending until the person accepts or dismisses it on the role's page; withdrawn when the "
            "calendar invite it came from was cancelled first."
        ),
    )
    created: bool = Field(description="false when this message had proposed this already.")
    created_at: datetime


PURSUITS_PROPOSE = OperationDescriptor(
    id="pursuits.propose",
    summary=(
        "Propose a change to a role's interview rounds from a recruiter's mail you read: a new round, a new date "
        "or a cancellation. The person accepts or dismisses it; nothing changes before then."
    ),
    input=ProposalAddInput,
    result=ProposalItem,
    access="write",
    action_group="tracking_progress",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit",),
    examples=(
        {
            "opportunity_id": 4821, "kind": "round_add", "message_id": "<CAF8x2@mail.example.com>",
            "round": {"label": "Technical interview", "scheduled_at": "2026-12-03T15:00:00Z", "format": "video"},
            "reason": "The recruiter asks to meet the team on Thursday at 3pm.",
        },
        {
            "opportunity_id": 4821, "kind": "round_date", "message_id": "<CAF9a1@mail.example.com>",
            "interview_id": 12, "date": {"scheduled_at": "2026-12-04T10:00:00Z"},
        },
    ),
)
OPERATIONS: tuple[OperationDescriptor, ...] = (PURSUITS_PROPOSE,)


def _item(proposal: PursuitProposal, opportunity_id: int, *, created: bool) -> ProposalItem:
    return ProposalItem(
        id=proposal.id,
        opportunity_id=opportunity_id,
        kind=proposal.kind,  # type: ignore[arg-type]  # ck_pursuit_proposal_kind
        interview_id=proposal.interview_id,
        fields=dict(proposal.fields),
        reason=proposal.reason,
        status=proposal.status,  # type: ignore[arg-type]  # ck_pursuit_proposal_status
        created=created,
        created_at=proposal.created_at,
    )


async def add(session: AsyncSession, params: ProposalAddInput) -> ProposalItem:
    try:
        proposal, created = await propose(session, params.opportunity_id, params.write(), actor="agent", source="mail")
    except LookupError as missing:
        if "interview" in str(missing):
            raise OperationError(
                "not_found", "This pursuit has no round with this id. pursuits.get lists its rounds.",
                details={"opportunity_id": params.opportunity_id, "interview_id": params.interview_id},
            ) from None
        raise OperationError(
            "not_found", "This opportunity has no pursuit: a proposal is about a role the person is pursuing.",
            details={"opportunity_id": params.opportunity_id},
        ) from None
    return _item(proposal, params.opportunity_id, created=created)


@dataclass(frozen=True)
class ProposalActivity:
    """What a proposal lists on the Activity screen: the role and what was proposed."""

    opportunity_id: int

    async def before(self, session: AsyncSession) -> dict[str, Any] | None:
        job = (await session.execute(select(Job.title, Job.company).where(Job.id == self.opportunity_id))).first()
        return None if job is None else {"title": job.title, "company": job.company}

    def entry(self, before: Any, result: BaseModel) -> Changed:
        if not isinstance(result, ProposalItem):
            raise TypeError(f"pursuits.propose answers ProposalItem, not {type(result).__name__}")
        facts: dict[str, Any] = dict(before or {})
        at = f" on {facts['title']} at {facts['company']}" if facts else ""
        english = {
            "round_add": f"Proposed an interview round{at}",
            "round_date": f"Proposed a new date for an interview round{at}",
            "round_cancel": f"Proposed cancelling an interview round{at}",
        }[result.kind]
        if not result.created:
            english += " (proposed already)"
        return Changed(Said(
            "pursuit.proposal", english,
            {**facts, "opportunity_id": self.opportunity_id, "kind": result.kind, "created": result.created},
        ))
