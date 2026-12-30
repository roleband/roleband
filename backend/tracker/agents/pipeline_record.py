"""The pipeline's history read back to the person: the funnel and the week.

Both read one record per application, built here and nowhere else, by the
rules of decision 0054:

- An application starts at Considering when it joins the board: its star, or
  its pursuit's creation, whichever came first. Every application reached
  Considering.
- Each write that changes the stage starts a stay in the new stage. A write
  that leaves the stage as it was starts nothing.
- An application recorded straight at a later stage reached that stage and
  Considering, never the stages between, which its record does not name; its
  clock in the later stage starts when it was recorded.
- An application counts once at a stage however often it came back. Its time
  in a stage is the sum of its finished stays there, and an application still
  in the stage gives no time to it until it leaves.
- An ended application stopped at the last moving stage before its latest
  ending; a change from one ending to another keeps that stage, and an
  application that reopens is open again.
- An application taken out of the pipeline is away from its removal until it
  returns: the stay it left ends at the removal, and its return starts a
  stay at Considering that no move led into. A removal undone (restored)
  never happened for its stays.
- A move undone never happened: neither it nor its Undo starts a stay.

The population is the applications the board shows: a pursuit past
Considering, or a starred role.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.applications import ALL_DAY_SPAN, NEXT_INTERVIEW_GRACE
from tracker.db.models import (
    ENDED_STAGES,
    OWES_NOTHING,
    PIPELINE_LEAVES,
    PURSUIT_REMOVED,
    PURSUIT_RESTORED,
    PURSUIT_RETURNED,
    Favorite,
    Job,
    Pursuit,
    PursuitEvent,
    PursuitInterview,
    PursuitStep,
    stage_changes,
    undone,
)

Actor = Literal["user", "agent"]

#: The stages an application moves through, in the board's order.
MOVING_STAGES: tuple[str, ...] = ("saved", "researching", "networking", "applied", "interviewing", "offer")
#: Every stage, the endings after the moving ones in the board's order.
STAGE_ORDER: tuple[str, ...] = (*MOVING_STAGES, "accepted", "declined", "withdrawn", "rejected", "role_closed")
#: The moving stages past Considering: an application at one is being worked on.
WORKED_STAGES: frozenset[str] = frozenset(MOVING_STAGES) - {"saved"}

#: The longest week a review reads: seven days from local midnight, an hour
#: longer when a clock goes back inside it.
WEEK_SPAN_MAX = timedelta(days=7, hours=1)
#: How far past the reviewed week "due" looks.
DUE_AHEAD = timedelta(days=7)

DAY_SECONDS = 86_400


@dataclass(frozen=True)
class Stay:
    """One time an application was in one stage."""

    stage: str
    start: datetime
    #: When it left, or was taken out of the pipeline; None while it is there now.
    end: datetime | None
    #: Who moved it in: None for the star or creation that started the record,
    #: and for the star that brought it back.
    actor: Actor | None
    #: The stage it came from; None for the first stay and for one after time
    #: out of the pipeline.
    from_stage: str | None


@dataclass
class Record:
    job_id: int
    company: str
    title: str
    stays: list[Stay] = field(default_factory=list)

    @property
    def stage(self) -> str:
        return self.stays[-1].stage

    def stopped(self) -> tuple[str, Stay] | None:
        """For an ended application, the moving stage it stopped at and the
        first stay of its latest run of endings, which says when it stopped."""
        if self.stage not in ENDED_STAGES:
            return None
        first_ending = len(self.stays) - 1
        while first_ending > 0 and self.stays[first_ending - 1].stage in ENDED_STAGES:
            first_ending -= 1
        before = self.stays[first_ending - 1].stage if first_ending > 0 else "saved"
        return before, self.stays[first_ending]


def _on_board():
    return or_(Favorite.id.is_not(None), and_(Pursuit.id.is_not(None), Pursuit.stage != "saved"))


async def records(session: AsyncSession) -> list[Record]:
    """Every application the board shows, with its stays oldest first."""
    rows = (
        await session.execute(
            select(
                Job.id, Job.company, Job.title, Favorite.created_at, Pursuit.id, Pursuit.stage,
                Pursuit.created_at,
            )
            .select_from(Job)
            .outerjoin(Favorite, Favorite.job_id == Job.id)
            .outerjoin(Pursuit, Pursuit.job_id == Job.id)
            .where(_on_board())
            .order_by(Job.id)
        )
    ).all()
    events = (
        await session.execute(
            select(
                PursuitEvent.pursuit_id, PursuitEvent.to_stage, PursuitEvent.created_at, PursuitEvent.actor,
                PursuitEvent.event_type, PursuitEvent.detail,
            )
            .join(Pursuit, Pursuit.id == PursuitEvent.pursuit_id)
            .outerjoin(Favorite, Favorite.job_id == Pursuit.job_id)
            .where(
                or_(stage_changes(), and_(PursuitEvent.event_type.in_(sorted(PIPELINE_LEAVES)), ~undone())),
                or_(Favorite.id.is_not(None), Pursuit.stage != "saved"),
            )
            .order_by(PursuitEvent.pursuit_id, PursuitEvent.id)
        )
    ).all()
    moves: dict[int, list[tuple[str, datetime, Actor | None, str | None]]] = {}
    # A removal keeps the date of the star it took away: a role saved again
    # wears a new star, and its first stay still starts at the first one.
    first_starred: dict[int, datetime] = {}
    for pursuit_id, to_stage, at, actor, kind, detail in events:
        moves.setdefault(pursuit_id, []).append((to_stage, at, actor, kind))
        kept = (detail or {}).get("starred_at") if kind == PURSUIT_REMOVED else None
        if isinstance(kept, str):
            starred = datetime.fromisoformat(kept)
            first_starred[pursuit_id] = min(starred, first_starred.get(pursuit_id, starred))

    found: list[Record] = []
    for job_id, company, title, starred_at, pursuit_id, stage, created_at in rows:
        record = Record(job_id=job_id, company=company, title=title)
        theirs = moves.get(pursuit_id, []) if pursuit_id is not None else []
        if pursuit_id is not None and not theirs and stage != "saved":
            # A pursuit with no event naming its stage: recorded at its creation.
            theirs = [(stage, created_at, "user", None)]
        kept_star = first_starred.get(pursuit_id) if pursuit_id is not None else None
        joined = min(
            t for t in (starred_at, kept_star, created_at, *(at for _, at, _, _ in theirs[:1])) if t is not None
        )
        entries: list[tuple[str, datetime, Actor | None, str | None]] = [("saved", joined, None, None), *theirs]
        away: datetime | None = None
        for to, at, actor, kind in entries:
            if kind == PURSUIT_REMOVED:
                away = at
                continue
            if kind == PURSUIT_RESTORED:
                away = None
                continue
            if away is not None:
                last = record.stays[-1]
                record.stays[-1] = Stay(last.stage, last.start, away, last.actor, last.from_stage)
                # A person's return is a save, which names no one; an
                # assistant's write that brings the role back is the assistant's.
                back_by = None if kind == PURSUIT_RETURNED and actor != "agent" else actor
                record.stays.append(Stay(to, at, None, back_by, None))
                away = None
                continue
            if record.stays and record.stays[-1].stage == to:
                continue
            if record.stays:
                last = record.stays[-1]
                record.stays[-1] = Stay(last.stage, last.start, at, last.actor, last.from_stage)
            record.stays.append(
                Stay(to, at, None, actor, record.stays[-1].stage if record.stays else None)
            )
        found.append(record)
    return found


def _within(moment: datetime, start: datetime | None, end: datetime | None) -> bool:
    return (start is None or moment >= start) and (end is None or moment < end)


def entered(
    found: Iterable[Record], stage: str, *, start: datetime | None = None, end: datetime | None = None
) -> set[int]:
    """The applications (by job id) that entered `stage` inside the span, or
    ever: one each, however often they came back."""
    return {
        record.job_id
        for record in found
        if any(stay.stage == stage and _within(stay.start, start, end) for stay in record.stays)
    }


def _time_in(record: Record, stage: str, *, start: datetime | None, end: datetime | None) -> float | None:
    """Seconds the application spent in `stage` over its finished stays
    there that ended inside the span; None while it is in the stage now or
    when no such stay ended in the span. A stay whose stamps run backwards
    (events stamped before they were committed in order) has no measurable
    length and is left out."""
    if record.stage == stage:
        return None
    spent = [
        (stay.end - stay.start).total_seconds()
        for stay in record.stays
        if stay.stage == stage and stay.end is not None and stay.end >= stay.start and _within(stay.end, start, end)
    ]
    return sum(spent) if spent else None


def funnel(found: list[Record], *, start: datetime | None = None, end: datetime | None = None) -> dict:
    """Per stage: how many applications reached it, how many are there now,
    how long the ones that left it stayed, and how many stopped there."""
    stopped: dict[str, dict[str, int]] = {stage: {} for stage in MOVING_STAGES}
    for record in found:
        stop = record.stopped()
        if stop is None:
            continue
        before, when = stop
        if _within(when.start, start, end):
            ending = stopped[before]
            ending[record.stage] = ending.get(record.stage, 0) + 1
    stages = []
    for stage in STAGE_ORDER:
        moving = stage in MOVING_STAGES
        times = (
            [t for t in (_time_in(r, stage, start=start, end=end) for r in found) if t is not None] if moving else []
        )
        stages.append({
            "stage": stage,
            "reached": len(entered(found, stage, start=start, end=end)),
            "here_now": sum(1 for r in found if r.stage == stage),
            "time_in_stage": (
                {"median_days": round(statistics.median(times) / DAY_SECONDS, 1), "measured": len(times)}
                if times else None
            ),
            "stopped": [
                {"ending": ending, "count": n}
                for ending in STAGE_ORDER
                if (n := stopped.get(stage, {}).get(ending, 0))
            ],
        })
    return {"applications": len(found), "stages": stages}


async def read_funnel(session: AsyncSession) -> dict:
    return funnel(await records(session))


async def week(session: AsyncSession, *, start: datetime, end: datetime, now: datetime) -> dict:
    """One week of the pipeline: what moved inside [start, end), what is
    being worked on and did not move, and what is due before a week past
    `end`, soonest first, so the steps already past lead. Moves read newest first; one role's moves
    stamped with one instant (a single write can make two) keep their
    record order reversed, so the later move still leads."""
    found = await records(session)
    moved = [
        (
            (stay.start, record.job_id, place),
            {
                "job_id": record.job_id,
                "company": record.company,
                "title": record.title,
                "from_stage": stay.from_stage,
                "to_stage": stay.stage,
                "at": stay.start,
                "actor": stay.actor,
            },
        )
        for record in found
        for place, stay in enumerate(record.stays)
        if _within(stay.start, start, end)
    ]
    moved.sort(key=lambda m: m[0], reverse=True)
    still = [
        {
            "job_id": record.job_id,
            "company": record.company,
            "title": record.title,
            "stage": record.stage,
            "since": record.stays[-1].start,
        }
        for record in found
        if record.stage in WORKED_STAGES and record.stays[-1].start < start
    ]
    still.sort(key=lambda s: (s["since"], s["job_id"]))
    return {
        "start": start,
        "end": end,
        "moved": [move for _, move in moved],
        "still": still,
        "due": await _due(session, {r.job_id: r for r in found}, until=end + DUE_AHEAD, now=now),
    }


async def _due(session: AsyncSession, by_job: dict[int, Record], *, until: datetime, now: datetime) -> list[dict]:
    """Open dated steps due before `until`, overdue ones included, and the
    rounds coming before it, on applications that still owe something."""
    open_ids = [job_id for job_id, r in by_job.items() if r.stage not in OWES_NOTHING]
    if not open_ids:
        return []
    steps = await session.execute(
        select(PursuitStep, Pursuit.job_id)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(
            Pursuit.job_id.in_(open_ids),
            PursuitStep.done_at.is_(None),
            PursuitStep.due.is_not(None),
            PursuitStep.due < until,
        )
    )
    rounds = await session.execute(
        select(PursuitInterview, Pursuit.job_id)
        .join(Pursuit, Pursuit.id == PursuitInterview.pursuit_id)
        .where(
            Pursuit.job_id.in_(open_ids),
            PursuitInterview.outcome.is_(None),
            # As the board's next round: a timed one for twelve hours after it
            # began, an all-day one, stored at its local midnight, all day.
            or_(
                and_(PursuitInterview.all_day.is_(False), PursuitInterview.scheduled_at >= now - NEXT_INTERVIEW_GRACE),
                and_(PursuitInterview.all_day.is_(True), PursuitInterview.scheduled_at >= now - ALL_DAY_SPAN),
            ),
            PursuitInterview.scheduled_at < until,
        )
    )

    def named(job_id: int) -> dict:
        return {"job_id": job_id, "company": by_job[job_id].company, "title": by_job[job_id].title}

    items: list[dict] = [
        {
            "kind": "step", **named(job_id), "at": step.due, "step_id": step.id, "text": step.text,
            "step_kind": step.kind,
        }
        for step, job_id in steps.all()
    ]
    items += [
        {
            "kind": "interview", **named(job_id), "at": round_.scheduled_at, "interview_id": round_.id,
            "text": round_.label, "all_day": round_.all_day,
        }
        for round_, job_id in rounds.all()
    ]
    items.sort(key=lambda item: (item["at"], item["job_id"], item["kind"]))
    return items
