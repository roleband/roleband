"""What a person's removal takes from an assistant's records.

An assistant write keeps its whole answer in its receipt and lists what it
changed, before and after, on the Activity screen, so text the person removes
can live on in both. Each removal here names the writes whose records can hold
what it took away, and drops those records for that role only. The Activity
rows go first: a row whose subject does not name its role is found through
its write's receipt, so the receipts go last.

A write whose receipt is gone runs anew on a retry under its key
(`receipts.forget`)."""

from __future__ import annotations

from collections.abc import Collection

from sqlalchemy import ColumnElement, and_, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import activity, receipts
from tracker.db.models import AgentActivity, Pursuit, PursuitStep

#: The steps' own writes, whose Activity rows name a step's words.
STEP_WRITES = frozenset({"steps.add", "steps.done", "steps.edit", "steps.undo"})
#: The writes that list the application's own fields as they changed: the
#: notes, and the first open step's words as `next_action`.
FIELD_WRITES = frozenset({"pursuits.patch", "pursuits.save"})
#: The writes that answer with the whole application (its notes, its open
#: steps and its coming rounds), so any of their receipts holds what a
#: removal takes.
APPLICATION_WRITES = STEP_WRITES | FIELD_WRITES
#: A round an assistant proposed: its receipt holds the round's name, day and
#: link; its Activity row names only the kind of proposal.
PROPOSAL_WRITES = frozenset({"pursuits.propose"})


async def forget_writes(
    session: AsyncSession, operations: Collection[str], *, opportunity_id: int | None = None,
) -> None:
    """Drop the Activity rows, then the receipts, of `operations`; with
    `opportunity_id`, only that role's."""
    await activity.forget(session, operations, opportunity_id=opportunity_id)
    await receipts.forget(session, operations, opportunity_id=opportunity_id)


def _changed(field: str, value: str | None = None) -> ColumnElement[bool]:
    """A row whose changes name `field`; with `value`, as it was or became."""
    if value is None:
        return AgentActivity.changes.contains([{"field": field}])
    return or_(
        AgentActivity.changes.contains([{"field": field, "before": value}]),
        AgentActivity.changes.contains([{"field": field, "after": value}]),
    )


async def step_words(session: AsyncSession, opportunity_id: int, step_id: int) -> str | None:
    """A step's words, read before it is deleted; None when the role has no such step."""
    return await session.scalar(
        select(PursuitStep.text)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(PursuitStep.id == step_id, Pursuit.job_id == opportunity_id)
    )


async def forget_step(session: AsyncSession, opportunity_id: int, step_id: int, words: str) -> None:
    """After the person deletes a step: the step writes' rows about that step
    (by its id, or by its words for a row that names no id), the field
    writes' rows that made it or took it as the first open step, and every
    answer that listed the open steps. The rows of the role's other steps stay."""
    this_step = or_(
        AgentActivity.subject["step_id"].as_integer() == step_id,
        and_(
            not_(AgentActivity.subject.has_key("step_id")),
            or_(AgentActivity.subject["step"].as_string() == words, _changed("step_text", words)),
        ),
    )
    await activity.forget(session, STEP_WRITES, opportunity_id=opportunity_id, where=this_step)
    await activity.forget(session, FIELD_WRITES, opportunity_id=opportunity_id, where=_changed("next_action", words))
    await receipts.forget(session, APPLICATION_WRITES, opportunity_id=opportunity_id)


async def forget_round(session: AsyncSession, opportunity_id: int) -> None:
    """After the person deletes a round: what was proposed for the role's
    rounds, and every answer that listed its coming rounds."""
    await receipts.forget(session, APPLICATION_WRITES | PROPOSAL_WRITES, opportunity_id=opportunity_id)


async def forget_notes(session: AsyncSession, opportunity_id: int) -> None:
    """After the person clears the notes: the field writes' rows that changed
    them, and every answer that held them."""
    await activity.forget(session, FIELD_WRITES, opportunity_id=opportunity_id, where=_changed("notes"))
    await receipts.forget(session, APPLICATION_WRITES, opportunity_id=opportunity_id)
