"""What a person's removal takes from an assistant's records.

An assistant write keeps its whole answer in its receipt and lists what it
changed, before and after, on the Activity screen, so text the person removes
can live on in both. Each removal here names the writes whose records can hold
what it took away, and drops those records for that role only. The Activity
rows go first: a row whose subject does not name its role is found through
its write's receipt, so the receipts go last, and the rows a removal keeps
are first given their role (`activity.attribute`), so the next removal on
the role still finds them.

A write whose receipt is gone runs anew on a retry under its key
(`receipts.forget`)."""

from __future__ import annotations

from collections.abc import Collection, Iterable

from sqlalchemy import ColumnElement, and_, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import activity, receipts
from tracker.agents.pursuits import lock_role_writes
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
    """A step's words, read before it is deleted; None when the role has no
    such step. Takes the role's write lock first, so no write changes the
    step between this read and the deletion."""
    await lock_role_writes(session, opportunity_id)
    return await session.scalar(
        select(PursuitStep.text)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(PursuitStep.id == step_id, Pursuit.job_id == opportunity_id)
    )


def _texts(row: AgentActivity) -> set[str]:
    """The step words a step write's row names: its step, and its words before and after."""
    found = {row.subject.get("step")}
    for change in row.changes or []:
        if change.get("field") == "step_text":
            found |= {change.get("before"), change.get("after")}
    return {text for text in found if isinstance(text, str) and text}


async def _wordings(session: AsyncSession, opportunity_id: int, step_id: int, words: str) -> set[str]:
    """Every wording the step had, as the role's Activity rows tell it: the
    words its own rows name, then, from the rows that name no step, each
    wording an edit changed into one already known, back to the first."""
    known = {words}
    for row in await activity.rows(
        session, STEP_WRITES, opportunity_id=opportunity_id,
        where=AgentActivity.subject["step_id"].as_integer() == step_id,
    ):
        known |= _texts(row)
    edits = [
        (change.get("before"), change.get("after"))
        for row in await activity.rows(
            session, STEP_WRITES, opportunity_id=opportunity_id, where=not_(AgentActivity.subject.has_key("step_id")),
        )
        for change in row.changes or []
        if change.get("field") == "step_text"
    ]
    grew = True
    while grew:
        grew = False
        for before, after in edits:
            if after in known and isinstance(before, str) and before and before not in known:
                known.add(before)
                grew = True
    return known


def _named(field: str, wordings: Iterable[str]) -> ColumnElement[bool]:
    return or_(*(_changed(field, words) for words in wordings))


async def forget_step(session: AsyncSession, opportunity_id: int, step_id: int, words: str) -> None:
    """After the person deletes a step: the step writes' rows about that step
    (by its id, or, for a row that names no id, by any wording the step had),
    the field writes' rows that made one of its wordings the first open step,
    and every answer that listed the open steps. The rows of the role's other
    steps stay; a row that names no step and holds the same words as another
    step goes too, as nothing else tells the two apart."""
    wordings = await _wordings(session, opportunity_id, step_id, words)
    this_step = or_(
        AgentActivity.subject["step_id"].as_integer() == step_id,
        and_(
            not_(AgentActivity.subject.has_key("step_id")),
            or_(AgentActivity.subject["step"].as_string().in_(sorted(wordings)), _named("step_text", wordings)),
        ),
    )
    await activity.forget(session, STEP_WRITES, opportunity_id=opportunity_id, where=this_step)
    await activity.forget(session, FIELD_WRITES, opportunity_id=opportunity_id, where=_named("next_action", wordings))
    await activity.attribute(session, APPLICATION_WRITES, opportunity_id=opportunity_id)
    await receipts.forget(session, APPLICATION_WRITES, opportunity_id=opportunity_id)


async def forget_round(session: AsyncSession, opportunity_id: int) -> None:
    """After the person deletes a round: what was proposed for the role's
    rounds, and every answer that listed its coming rounds."""
    await activity.attribute(session, APPLICATION_WRITES | PROPOSAL_WRITES, opportunity_id=opportunity_id)
    await receipts.forget(session, APPLICATION_WRITES | PROPOSAL_WRITES, opportunity_id=opportunity_id)


async def forget_notes(session: AsyncSession, opportunity_id: int) -> None:
    """After the person clears the notes: the field writes' rows that changed
    them, and every answer that held them."""
    await activity.forget(session, FIELD_WRITES, opportunity_id=opportunity_id, where=_changed("notes"))
    await activity.attribute(session, APPLICATION_WRITES, opportunity_id=opportunity_id)
    await receipts.forget(session, APPLICATION_WRITES, opportunity_id=opportunity_id)
