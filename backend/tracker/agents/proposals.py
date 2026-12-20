"""Proposals: a change to a role's interview rounds that someone other than
the person noticed, kept until the person accepts or dismisses it.

An assistant proposes from a recruiter's mail it read (`pursuits.propose`); the
calendar sync proposes a round from an invite that names a role's company
(`tracker.agents.calendar_sync`). Accepting applies the change through the
round writes the page uses and tells it in the role's History with the
proposal's source. Dismissing changes nothing but the proposal. Neither moves
the role's stage, and nothing applies a proposal on its own.
"""

from __future__ import annotations

from datetime import UTC, datetime, time
from typing import Any, Literal, cast

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.pursuits import (
    InterviewFormat,
    InterviewUpdate,
    InterviewWrite,
    RoundChange,
    RoundSource,
    _web_link,
    add_interview,
    lock_role_writes,
    record_round_change,
    update_interview,
)
from tracker.db.models import Pursuit, PursuitInterview, PursuitProposal
from tracker.platform.local_zone import local_zone

ProposalKind = Literal["round_add", "round_date", "round_cancel"]
ProposalActor = Literal["agent", "calendar"]
ProposalStatus = Literal["pending", "accepted", "dismissed", "withdrawn"]

#: How long a proposal's reason may be: a sentence or two of what the
#: message or the invite says.
REASON_MAX = 500

#: The longest meeting link a proposed round keeps.
LINK_MAX = 2_000

#: The longest `source_ref`: a calendar invite's carries its account before
#: the provider's own event id, which may itself be 512 characters.
SOURCE_REF_MAX = 1_024


class ProposedRound(BaseModel):
    """A new round's fields, as a `round_add` proposes them."""

    label: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=120)
    #: None for a round whose date the message does not give yet.
    scheduled_at: AwareDatetime | None = None
    all_day: bool = False
    format: InterviewFormat | None = None
    link: str | None = Field(default=None, max_length=LINK_MAX)

    _link_is_web = field_validator("link")(_web_link)

    @model_validator(mode="after")
    def _all_day_has_a_day(self) -> ProposedRound:
        if self.all_day and self.scheduled_at is None:
            raise ValueError("an all-day round needs its day")
        if self.all_day and self.scheduled_at is not None:
            self.scheduled_at = local_midnight(self.scheduled_at)
        return self


class ProposedDate(BaseModel):
    """A round's new date, as a `round_date` proposes it."""

    scheduled_at: AwareDatetime
    all_day: bool = False

    @model_validator(mode="after")
    def _all_day_is_its_day(self) -> ProposedDate:
        if self.all_day:
            self.scheduled_at = local_midnight(self.scheduled_at)
        return self


def local_midnight(at: datetime) -> datetime:
    """An all-day round's start as the dashboard keeps one: the start of its
    day in the person's zone. The day is the one `at` names in its own
    offset, so a writer that sends the day at midnight UTC, or at midnight
    where it runs, lands on that day wherever the person reads it."""
    return datetime.combine(at.date(), time(), tzinfo=local_zone())


class ProposalWrite(BaseModel):
    """One proposal as its writer sends it. `round` goes with `round_add`,
    `date` with `round_date`; `interview_id` names the round a `round_date` or
    a `round_cancel` is about."""

    kind: ProposalKind
    interview_id: int | None = Field(default=None, ge=1)
    round: ProposedRound | None = None
    date: ProposedDate | None = None
    reason: str | None = Field(default=None, max_length=REASON_MAX, json_schema_extra={"x-text": "content"})
    source_ref: str = Field(min_length=1, max_length=SOURCE_REF_MAX)

    @model_validator(mode="after")
    def _fits_its_kind(self) -> ProposalWrite:
        if self.kind == "round_add":
            if self.round is None or self.interview_id is not None or self.date is not None:
                raise ValueError("round_add takes round, and no interview_id or date")
        elif self.interview_id is None or self.round is not None:
            raise ValueError(f"{self.kind} takes interview_id, and no round")
        elif self.kind == "round_date" and self.date is None:
            raise ValueError("round_date takes date")
        elif self.kind == "round_cancel" and self.date is not None:
            raise ValueError("round_cancel takes no date")
        return self

    def stored_fields(self) -> dict[str, Any]:
        """The proposal's fields as the row keeps them: dates in UTC, ISO 8601."""
        if self.round is not None:
            return self.round.model_dump(mode="json") | {
                "scheduled_at": _utc(self.round.scheduled_at),
            }
        if self.date is not None:
            return {"scheduled_at": _utc(self.date.scheduled_at), "all_day": self.date.all_day}
        return {}


def _utc(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


class ProposalAnswered(ValueError):
    """The proposal was answered already, or withdrawn."""

    def __init__(self, status: str) -> None:
        super().__init__(f"the proposal is {status} already")
        self.status = status


class ProposalChanged(ValueError):
    """The proposal is no longer what the person was shown: the invite it
    came from moved since."""

    def __init__(self) -> None:
        super().__init__("the proposal changed since it was shown")


def _shows(stored: dict[str, Any], seen: dict[str, Any]) -> bool:
    """Whether the fields the person was shown are the proposal's own."""
    for key, value in stored.items():
        if key == "scheduled_at":
            value = _parsed(value)
        if seen.get(key) != value:
            return False
    return True


async def _pursuit_of(session: AsyncSession, job_id: int) -> Pursuit:
    pursuit = await session.scalar(select(Pursuit).where(Pursuit.job_id == job_id))
    if pursuit is None:
        raise LookupError("pursuit not found")
    return pursuit


#: What makes two proposals one, as `uq_pursuit_proposal_source` holds it
#: (nulls not distinct): the same message or event, the same kind, the same
#: round. A test keeps the two equal.
PROPOSAL_KEY = ("pursuit_id", "source", "source_ref", "kind", "interview_id")


async def propose(
    session: AsyncSession, job_id: int, write: ProposalWrite, *, actor: ProposalActor, source: RoundSource,
) -> tuple[PursuitProposal, bool]:
    """The proposal, and whether this call made it. The same message or
    event proposing the same kind of change to the same round of a role
    answers the proposal kept already, whatever its status: one delivered
    twice is one proposal, one moving two rounds is two, and a dismissed one
    is never raised again. A calendar invite
    that moved before the person answered refreshes the pending proposal it
    raised. `LookupError` when the role has no pursuit, or the round named is
    not one of its rounds."""
    await lock_role_writes(session, job_id)
    pursuit = await _pursuit_of(session, job_id)
    if write.interview_id is not None:
        owner = await session.scalar(
            select(PursuitInterview.pursuit_id).where(PursuitInterview.id == write.interview_id)
        )
        if owner != pursuit.id:
            raise LookupError("interview not found")
    key = {
        "pursuit_id": pursuit.id, "source": source, "source_ref": write.source_ref, "kind": write.kind,
        "interview_id": write.interview_id,
    }
    kept = await session.scalar(select(PursuitProposal).where(
        *(getattr(PursuitProposal, column).is_not_distinct_from(key[column]) for column in PROPOSAL_KEY)
    ))
    if kept is not None:
        if kept.status == "pending" and source == "calendar":
            kept.fields = write.stored_fields()
            await session.flush()
        return kept, False
    proposal = PursuitProposal(
        pursuit_id=pursuit.id,
        interview_id=write.interview_id,
        kind=write.kind,
        fields=write.stored_fields(),
        reason=write.reason,
        actor=actor,
        source=source,
        source_ref=write.source_ref,
        status="pending",
    )
    session.add(proposal)
    await session.flush()
    return proposal, True


async def withdraw(
    session: AsyncSession, source: RoundSource, source_ref: str, *, keep_job: int | None = None,
) -> int:
    """Withdraws the pending proposals one calendar invite raised, once it no
    longer stands for a round to add on that role: the calendar cancelled it,
    it moved into the past, or it now names another role (`keep_job`, whose
    own proposal stays). Answers how many it withdrew."""
    pending = (
        await session.execute(
            select(PursuitProposal, Pursuit.job_id)
            .join(Pursuit, Pursuit.id == PursuitProposal.pursuit_id)
            .where(
                PursuitProposal.source == source,
                PursuitProposal.source_ref == source_ref,
                PursuitProposal.status == "pending",
                *(() if keep_job is None else (Pursuit.job_id != keep_job,)),
            )
        )
    ).all()
    withdrawn = 0
    for proposal, job_id in pending:
        await lock_role_writes(session, job_id)
        await session.refresh(proposal)
        if proposal.status == "pending":
            proposal.status = "withdrawn"
            proposal.resolved_at = datetime.now(UTC)
            withdrawn += 1
    await session.flush()
    return withdrawn


async def _proposal_on(session: AsyncSession, job_id: int, proposal_id: int) -> PursuitProposal:
    proposal = await session.scalar(
        select(PursuitProposal)
        .join(Pursuit, Pursuit.id == PursuitProposal.pursuit_id)
        .where(PursuitProposal.id == proposal_id, Pursuit.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    if proposal is None:
        raise LookupError("proposal not found")
    return proposal


async def accept(
    session: AsyncSession, job_id: int, proposal_id: int, *, seen: dict[str, Any] | None = None,
) -> tuple[PursuitProposal, PursuitInterview]:
    """Applies a pending proposal as the person's own change to the round and
    tells it in History with the proposal's source. Answers the proposal and
    the round it added or changed. `ProposalAnswered` when it was answered
    already; `ProposalChanged` when `seen`, the fields the person was shown,
    are no longer the proposal's."""
    await lock_role_writes(session, job_id)
    proposal = await _proposal_on(session, job_id, proposal_id)
    if proposal.status != "pending":
        raise ProposalAnswered(proposal.status)
    if seen is not None and not _shows(proposal.fields, seen):
        raise ProposalChanged()
    fields = proposal.fields
    action: RoundChange
    if proposal.kind == "round_add":
        interview = await add_interview(
            session, job_id,
            InterviewWrite(
                label=fields["label"],
                scheduled_at=_parsed(fields.get("scheduled_at")),
                all_day=fields.get("all_day", False),
                format=fields.get("format"),
                link=fields.get("link"),
            ),
            actor="user",
        )
        action = "added"
    else:
        assert proposal.interview_id is not None  # ck_pursuit_proposal_round
        if proposal.kind == "round_date":
            change = InterviewUpdate(
                scheduled_at=_parsed(fields["scheduled_at"]), all_day=fields.get("all_day", False)
            )
            action = "dated"
        else:
            change = InterviewUpdate(outcome="cancelled")
            action = "cancelled"
        interview = await update_interview(session, job_id, proposal.interview_id, change)
    await record_round_change(session, interview, action=action, source=_source(proposal))
    _answer(proposal, "accepted")
    await session.flush()
    return proposal, interview


async def dismiss(session: AsyncSession, job_id: int, proposal_id: int) -> PursuitProposal:
    """Marks a pending proposal dismissed; nothing else changes."""
    await lock_role_writes(session, job_id)
    proposal = await _proposal_on(session, job_id, proposal_id)
    if proposal.status != "pending":
        raise ProposalAnswered(proposal.status)
    _answer(proposal, "dismissed")
    await session.flush()
    return proposal


def _answer(proposal: PursuitProposal, status: ProposalStatus) -> None:
    proposal.status = status
    proposal.resolved_at = datetime.now(UTC)


def _source(proposal: PursuitProposal) -> RoundSource:
    return cast(RoundSource, proposal.source)  # ck_pursuit_proposal_source


def _parsed(value: Any) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


async def pending_of(session: AsyncSession, pursuit_id: int) -> list[PursuitProposal]:
    """A role's pending proposals, oldest first."""
    return list(
        (
            await session.scalars(
                select(PursuitProposal)
                .where(PursuitProposal.pursuit_id == pursuit_id, PursuitProposal.status == "pending")
                .order_by(PursuitProposal.created_at, PursuitProposal.id)
            )
        ).all()
    )


def public_proposal(proposal: PursuitProposal) -> dict:
    return {
        "id": proposal.id,
        "kind": proposal.kind,
        "interview_id": proposal.interview_id,
        "fields": dict(proposal.fields),
        "reason": proposal.reason,
        "actor": proposal.actor,
        "source": proposal.source,
        "status": proposal.status,
        "created_at": proposal.created_at,
        "resolved_at": proposal.resolved_at,
    }
