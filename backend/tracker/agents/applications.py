"""The application pipeline's reads: the board, one application, its activity.

An application is a role the user starred or gave a pursuit, keyed by its job
id. A star with no pursuit row is a card at Considering. A pursuit still at
Considering whose star was taken away is off the board; its notes and comments
stay and come back with the star.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, and_, exists, func, literal, or_, select, union
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from tracker.agents.cv_notes import notes_of, public_notes
from tracker.agents.proposals import pending_of, public_proposal
from tracker.agents.pursuits import (
    continues_notes,
    done_steps,
    priority_chosen,
    public_interview,
    steps_of,
)
from tracker.agents.role_documents import cvs_to_review, documents_of
from tracker.db.models import (
    ENDED_STAGES,
    OWES_NOTHING,
    PIPELINE_LEAVES,
    PURSUIT_UNDONE,
    Favorite,
    Job,
    Pursuit,
    PursuitComment,
    PursuitEvent,
    PursuitInterview,
    PursuitStep,
    shown_on_board,
    stage_changes,
    undone,
)
from tracker.db.queries.contact import last_contact
from tracker.db.queries.jobs import unfollowed_among
from tracker.lineage.moved import moved_to
from tracker.pay_disclosure import band_stated

#: An interview with no outcome stays the next one until this long after it
#: began, so a round that ran this morning still asks how it went.
NEXT_INTERVIEW_GRACE = timedelta(hours=12)

#: An all-day interview is stored at its day's local midnight, so it stays the
#: next one for the whole of that day. A clock change inside the day moves the
#: end by its hour.
ALL_DAY_SPAN = timedelta(days=1)

#: The longest span one calendar read covers: a month grid, six whole weeks
#: from local midnight to local midnight. When a clock goes back inside the
#: grid, those six weeks are an hour longer than 42 days of 24 hours.
CALENDAR_SPAN_MAX = timedelta(days=42, hours=1)

def _next_interview(now: datetime) -> Select[PursuitInterview]:
    """Each pursuit's soonest round with no outcome, kept until twelve hours
    after it began (an all-day round: until its day is over)."""
    return (
        select(PursuitInterview)
        .where(
            PursuitInterview.outcome.is_(None),
            or_(
                and_(PursuitInterview.all_day.is_(False), PursuitInterview.scheduled_at >= now - NEXT_INTERVIEW_GRACE),
                and_(PursuitInterview.all_day.is_(True), PursuitInterview.scheduled_at >= now - ALL_DAY_SPAN),
            ),
        )
        .ext(distinct_on(PursuitInterview.pursuit_id))
        .order_by(PursuitInterview.pursuit_id, PursuitInterview.scheduled_at, PursuitInterview.id)
    )


def _awaiting_outcome(now: datetime) -> Select[PursuitInterview]:
    """Each pursuit's latest round that has taken place with no outcome given:
    a timed round once it has begun, an all-day round once its day is over. A
    timed round is also the next one for its first twelve hours, so the two
    can be the same round."""
    return (
        select(PursuitInterview)
        .where(
            PursuitInterview.outcome.is_(None),
            or_(
                and_(PursuitInterview.all_day.is_(False), PursuitInterview.scheduled_at <= now),
                and_(PursuitInterview.all_day.is_(True), PursuitInterview.scheduled_at <= now - ALL_DAY_SPAN),
            ),
        )
        .ext(distinct_on(PursuitInterview.pursuit_id))
        .order_by(PursuitInterview.pursuit_id, PursuitInterview.scheduled_at.desc(), PursuitInterview.id.desc())
    )


def _unscheduled_round() -> Select[PursuitInterview]:
    """Each pursuit's first round in the sequence whose date is not known yet
    and which has no outcome."""
    return (
        select(PursuitInterview)
        .where(PursuitInterview.outcome.is_(None), PursuitInterview.scheduled_at.is_(None))
        .ext(distinct_on(PursuitInterview.pursuit_id))
        .order_by(PursuitInterview.pursuit_id, PursuitInterview.position)
    )


def card_interview(interview: PursuitInterview) -> dict[str, Any]:
    """A round as a card or a pursuit read names it."""
    return {
        "id": interview.id,
        "position": interview.position,
        "calendar_uid": interview.calendar_uid,
        "label": interview.label,
        "scheduled_at": interview.scheduled_at,
        "all_day": interview.all_day,
        "format": interview.format,
        "link": interview.link,
    }


async def pursuit_marks(
    session: AsyncSession, pursuit_ids: list[int], *, now: datetime
) -> dict[int, dict[str, Any]]:
    """What the board reads about each pursuit beyond its row (its open next
    steps, its next round, the round awaiting its outcome, whether its
    priority was ever chosen), for
    a read that is not the board's."""
    marks: dict[int, dict[str, Any]] = {
        pid: {
            "next_interview": None, "awaiting_outcome": None, "unscheduled_round": None,
            "priority_set": False, "steps": [],
        }
        for pid in pursuit_ids
    }
    if not pursuit_ids:
        return marks
    for pid, steps in (await steps_of(session, pursuit_ids)).items():
        marks[pid]["steps"] = steps
    for key, query in (
        ("next_interview", _next_interview(now)),
        ("awaiting_outcome", _awaiting_outcome(now)),
        ("unscheduled_round", _unscheduled_round()),
    ):
        for interview in (await session.scalars(query.where(PursuitInterview.pursuit_id.in_(pursuit_ids)))).all():
            marks[interview.pursuit_id][key] = card_interview(interview)
    chosen = await session.scalars(
        select(Pursuit.id).where(Pursuit.id.in_(pursuit_ids), priority_chosen(Pursuit.id))
    )
    for pid in chosen.all():
        marks[pid]["priority_set"] = True
    return marks


async def board(session: AsyncSession, *, now: datetime, job_id: int | None = None) -> list[dict]:
    """Every application on the board, or the one for `job_id`."""
    on_board = union(select(Favorite.job_id), select(Pursuit.job_id)).subquery()

    last_change = (
        select(PursuitEvent.pursuit_id, PursuitEvent.created_at)
        .where(stage_changes())
        .ext(distinct_on(PursuitEvent.pursuit_id))
        .order_by(PursuitEvent.pursuit_id, PursuitEvent.id.desc())
        .subquery()
    )
    # The stage an ending was reached from is the last one still moving: a
    # change from one ending to another (Declined, then Accepted) keeps it.
    ended_from = (
        select(PursuitEvent.pursuit_id, PursuitEvent.from_stage)
        .where(
            PursuitEvent.from_stage.not_in(sorted(ENDED_STAGES)),
            PursuitEvent.to_stage.in_(sorted(ENDED_STAGES)),
            # A restore and an Undo put an ended role back where it was, not
            # into its ending.
            PursuitEvent.event_type.not_in(sorted(PIPELINE_LEAVES | {PURSUIT_UNDONE})),
            ~undone(),
        )
        .ext(distinct_on(PursuitEvent.pursuit_id))
        .order_by(PursuitEvent.pursuit_id, PursuitEvent.id.desc())
        .subquery()
    )
    comments = (
        select(
            PursuitComment.pursuit_id,
            func.count().label("n"),
            func.max(PursuitComment.created_at).label("last_at"),
        )
        .group_by(PursuitComment.pursuit_id)
        .subquery()
    )
    next_interview = aliased(PursuitInterview, _next_interview(now).subquery(), name="next_interview")
    awaiting = aliased(PursuitInterview, _awaiting_outcome(now).subquery(), name="awaiting")
    unscheduled = aliased(PursuitInterview, _unscheduled_round().subquery(), name="unscheduled")
    interview_touched = (
        select(PursuitInterview.pursuit_id, func.max(PursuitInterview.updated_at).label("last_at"))
        .group_by(PursuitInterview.pursuit_id)
        .subquery()
    )
    contact = last_contact(now)

    stmt = (
        select(
            Job,
            Pursuit,
            Favorite.created_at.label("starred_at"),
            ended_from.c.from_stage.label("ended_from"),
            last_change.c.created_at.label("stage_since"),
            func.coalesce(comments.c.n, 0).label("comment_count"),
            comments.c.last_at.label("last_comment_at"),
            interview_touched.c.last_at.label("last_interview_at"),
            contact.c.at.label("last_contact_at"),
            next_interview,
            awaiting,
            unscheduled,
            priority_chosen(Pursuit.id).label("priority_set"),
        )
        .select_from(on_board)
        .join(Job, Job.id == on_board.c.job_id)
        .outerjoin(Pursuit, Pursuit.job_id == Job.id)
        .outerjoin(Favorite, Favorite.job_id == Job.id)
        .outerjoin(last_change, last_change.c.pursuit_id == Pursuit.id)
        .outerjoin(ended_from, ended_from.c.pursuit_id == Pursuit.id)
        .outerjoin(comments, comments.c.pursuit_id == Pursuit.id)
        .outerjoin(next_interview, next_interview.pursuit_id == Pursuit.id)
        .outerjoin(awaiting, awaiting.pursuit_id == Pursuit.id)
        .outerjoin(unscheduled, unscheduled.pursuit_id == Pursuit.id)
        .outerjoin(interview_touched, interview_touched.c.pursuit_id == Pursuit.id)
        .outerjoin(contact, contact.c.pursuit_id == Pursuit.id)
        .where(or_(Favorite.id.is_not(None), Pursuit.stage != "saved"))
    )
    if job_id is not None:
        stmt = stmt.where(Job.id == job_id)

    rows = (await session.execute(stmt)).all()
    pursuit_ids = [row.Pursuit.id for row in rows if row.Pursuit is not None]
    steps = await steps_of(session, pursuit_ids)
    to_review = await cvs_to_review(session, pursuit_ids)
    # The board holds roles at companies the person has since stopped
    # following, whose postings nothing checks any more: read in one query,
    # by the rule the job rows read it by.
    unfollowed = await unfollowed_among(session, {row.Job.company for row in rows})
    moved = await moved_to(session, {row.Job.id for row in rows})
    cards = []
    for row in rows:
        job: Job = row.Job
        pursuit: Pursuit | None = row.Pursuit
        stage = pursuit.stage if pursuit is not None else "saved"
        touched = [
            t for t in (
                row.starred_at,
                pursuit.updated_at if pursuit is not None else None,
                row.last_comment_at,
                row.last_interview_at,
            ) if t is not None
        ]
        cards.append({
            "job_id": job.id,
            "pursuit_id": pursuit.id if pursuit is not None else None,
            "stage": stage,
            "priority": pursuit.priority if pursuit is not None else 3,
            "priority_set": bool(row.priority_set),
            "starred": row.starred_at is not None,
            "company": job.company,
            "title": job.title,
            "level_band": job.level_band,
            "posting_status": job.status,
            "pay_currency": (
                job.disclosed_currency if band_stated(job.disclosed_base_min, job.disclosed_base_max) else None
            ),
            "company_unfollowed": job.company in unfollowed,
            "moved_to": (
                {"job_id": to.job_id, "certain": to.certain} if (to := moved.get(job.id)) is not None else None
            ),
            "next_action": pursuit.next_action if pursuit is not None else None,
            "next_action_due": pursuit.next_action_due if pursuit is not None else None,
            "steps": steps[pursuit.id] if pursuit is not None else [],
            "cv_to_review": to_review.get(pursuit.id) if pursuit is not None else None,
            "next_interview": card_interview(row.next_interview) if row.next_interview is not None else None,
            "awaiting_outcome": card_interview(row.awaiting) if row.awaiting is not None else None,
            "unscheduled_round": card_interview(row.unscheduled) if row.unscheduled is not None else None,
            "comment_count": row.comment_count,
            "stage_since": row.stage_since or row.starred_at,
            "last_activity_at": max(touched) if touched else None,
            "last_contact_at": row.last_contact_at,
            "ended_at_stage": row.ended_from if stage in ENDED_STAGES else None,
        })
    return cards


async def application(session: AsyncSession, job_id: int, *, now: datetime) -> dict | None:
    """One application: its card, every interview in its place in the
    sequence, when it reached each stage,
    the steps ticked done, which the card leaves out, and the CV kept with it.

    `None` when the role is not on the board."""
    cards = await board(session, now=now, job_id=job_id)
    if not cards:
        return None
    card = cards[0]
    interviews: list[dict[str, Any]] = []
    proposals: list[dict[str, Any]] = []
    reached: list[dict[str, Any]] = []
    done: list[dict[str, Any]] = []
    if card["pursuit_id"] is not None:
        done = await done_steps(session, card["pursuit_id"])
        proposals = [public_proposal(p) for p in await pending_of(session, card["pursuit_id"])]
        rows = await session.scalars(
            select(PursuitInterview)
            .where(PursuitInterview.pursuit_id == card["pursuit_id"])
            .order_by(PursuitInterview.position)
        )
        interviews = [public_interview(i) for i in rows.all()]
        # The latest time the application entered each stage: a stage it left
        # and came back to shows its return, the latest by event id.
        entered = await session.execute(
            select(PursuitEvent.to_stage, PursuitEvent.created_at)
            .where(PursuitEvent.pursuit_id == card["pursuit_id"], stage_changes())
            .ext(distinct_on(PursuitEvent.to_stage))
            .order_by(PursuitEvent.to_stage, PursuitEvent.id.desc())
        )
        reached = [{"stage": stage, "at": at} for stage, at in entered.all()]
    starred_at = await session.scalar(select(Favorite.created_at).where(Favorite.job_id == job_id))
    if starred_at is not None and not any(r["stage"] == "saved" for r in reached):
        reached.append({"stage": "saved", "at": starred_at})
    reached.sort(key=lambda r: r["at"])
    return {
        "application": card, "interviews": interviews, "proposals": proposals, "stages_reached": reached,
        "done_steps": done,
        "documents": await documents_of(session, card["pursuit_id"]),
        "cv_notes": await _cv_notes(session, card["pursuit_id"]),
    }


async def _cv_notes(session: AsyncSession, pursuit_id: int | None) -> dict | None:
    """An assistant's notes on the role's CV, without what the person told it:
    that is for its next conversation."""
    kept = await notes_of(session, pursuit_id)
    return None if kept is None else {key: value for key, value in public_notes(kept).items() if key != "told"}


# Ids per hydrating read: asyncpg binds at most 32,767 parameters in one
# statement, and a whole history can hold more entries of one kind.
_HYDRATE_CHUNK = 10_000


async def _rows_by_id[Row: (PursuitEvent, PursuitComment)](
    session: AsyncSession, model: type[Row], ids: list[int]
) -> dict[int, Row]:
    rows: dict[int, Row] = {}
    for start in range(0, len(ids), _HYDRATE_CHUNK):
        chunk = ids[start : start + _HYDRATE_CHUNK]
        rows.update((row.id, row) for row in (await session.scalars(select(model).where(model.id.in_(chunk)))).all())
    return rows


#: The most earlier versions of the notes the page lists.
NOTES_VERSIONS_MAX = 50


async def notes_versions(session: AsyncSession, job_id: int) -> list[dict] | None:
    """The notes as each writing session left them, newest first, leaving
    out the notes as they are now and any session that left them empty. A
    session's first event keeps the text it replaced, which is what the
    session before it ended with; the last session ended with the notes as
    they are. `None` when the role is not on the board."""
    if await activity(session, job_id, limit=1) is None:
        return None
    pursuit = await session.scalar(select(Pursuit).where(Pursuit.job_id == job_id))
    if pursuit is None:
        return []
    rows = (
        await session.execute(
            select(PursuitEvent.id, PursuitEvent.actor, PursuitEvent.created_at, PursuitEvent.detail)
            .where(PursuitEvent.pursuit_id == pursuit.id, PursuitEvent.detail["changed"].contains(["notes"]))
            .order_by(PursuitEvent.id)
        )
    ).all()
    sessions: list[dict] = []
    by_start: dict[int, dict] = {}
    for event_id, actor, at, detail in rows:
        start = (detail or {}).get("session")
        if start in by_start:
            by_start[start]["at"] = at
            continue
        found = {"at": at, "actor": actor, "replaced": ((detail or {}).get("before") or {}).get("notes")}
        by_start[event_id] = found
        sessions.append(found)
    versions = [
        {"at": earlier["at"], "actor": earlier["actor"], "text": later["replaced"]}
        for earlier, later in zip(sessions, sessions[1:], strict=False)
        if later["replaced"] and later["replaced"] != pursuit.notes
    ]
    return versions[::-1][:NOTES_VERSIONS_MAX]


async def activity(
    session: AsyncSession, job_id: int, *, offset: int = 0, limit: int | None = None
) -> list[dict] | None:
    """Comments and events on one application, newest first: the whole
    history unless `limit` asks for a slice. The page shows every entry, so
    any comment can be read, edited and deleted however long the history.

    `None` when the role is not on the board (no star, and no pursuit past
    Considering); an empty list when it has a star and nothing has happened
    yet. A slice pages by position, not by time: rows
    written in one transaction share its `now()`, so a time cursor would skip
    the rest of a tie a page ended inside. The order breaks every tie."""
    on_board = await session.scalar(
        select(
            or_(
                exists().where(Favorite.job_id == job_id),
                exists().where(Pursuit.job_id == job_id, Pursuit.stage != "saved"),
            )
        )
    )
    if not on_board:
        return None
    pursuit_id = await session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id))
    if pursuit_id is None:
        return []

    # A notes writing session is one entry, its first event, at the time of
    # its last save by id, the save `notes_versions` ends the session with.
    later = aliased(PursuitEvent)
    session_end = (
        select(later.created_at)
        .where(later.pursuit_id == pursuit_id, later.detail["session"].as_integer() == PursuitEvent.id)
        .order_by(later.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    events = select(
        literal("event").label("kind"),
        PursuitEvent.id,
        func.coalesce(session_end, PursuitEvent.created_at).label("created_at"),
    ).where(PursuitEvent.pursuit_id == pursuit_id, ~continues_notes())
    notes = select(
        literal("comment").label("kind"),
        PursuitComment.id,
        PursuitComment.created_at,
    ).where(PursuitComment.pursuit_id == pursuit_id)
    feed = union(events, notes).subquery()
    ordered = (
        select(feed.c.kind, feed.c.id, feed.c.created_at)
        .order_by(feed.c.created_at.desc(), feed.c.kind, feed.c.id.desc())
        .offset(max(0, offset))
    )
    if limit is not None:
        ordered = ordered.limit(max(1, limit))
    page = (await session.execute(ordered)).all()

    event_rows = await _rows_by_id(session, PursuitEvent, [i for kind, i, _ in page if kind == "event"])
    comment_rows = await _rows_by_id(session, PursuitComment, [i for kind, i, _ in page if kind == "comment"])

    items: list[dict] = []
    for kind, i, at in page:
        if kind == "event":
            e = event_rows[i]
            detail = e.detail or {}
            items.append({
                "kind": "event",
                "id": e.id,
                "created_at": at,
                "actor": e.actor,
                "source": e.source,
                "event_type": e.event_type,
                "from_stage": e.from_stage,
                "to_stage": e.to_stage,
                "changed": _event_changed(detail.get("changed", [])),
                "step": _event_step(detail.get("step")),
                "documents": _event_documents(detail),
                "interview": _event_round(detail.get("interview")),
            })
        else:
            c = comment_rows[i]
            items.append({
                "kind": "comment",
                "id": c.id,
                "created_at": c.created_at,
                "actor": c.actor,
                "source": c.source,
                "body": c.body,
                "edited_at": c.edited_at,
            })
    return items


def _event_step(step: Any) -> dict | None:
    """The step an event wrote, as History reads it."""
    if not isinstance(step, dict):
        return None
    return {
        "id": step["id"], "action": step["action"], "text": step["text"], "kind": step.get("kind"),
        "due": step.get("due"),
    }


def _event_round(said: Any) -> dict | None:
    """The round an event added, re-dated or cancelled, as History reads it."""
    if not isinstance(said, dict):
        return None
    return {
        "id": said["id"], "action": said["action"], "label": said["label"],
        "scheduled_at": said.get("scheduled_at"), "all_day": said.get("all_day", False),
    }


def _event_changed(changed: list[str]) -> list[str]:
    """The fields an event changed. `cv`, one change to the role's CV, reads
    as `documents`, the field of every change to the role's documents."""
    return sorted({"documents" if field == "cv" else field for field in changed})


def _event_documents(detail: dict) -> list[dict]:
    """The changes to the role's documents an event told, as History reads
    them: `documents` is a list of changes, `cv` one change to the CV."""
    told = detail.get("documents")
    if told is None and isinstance(detail.get("cv"), dict):
        told = [{"kind": "cv", **detail["cv"]}]
    if not isinstance(told, list):
        return []
    return [{"kind": d["kind"], "action": d["action"], "filename": d["filename"]} for d in told]


async def calendar(session: AsyncSession, *, start: datetime, end: datetime) -> list[dict]:
    """Every interview and dated next step from `start` up to `end`, on an
    application the board shows, soonest first.

    An interview stays on its day whatever its outcome, so a past week reads
    as it ran; a cancelled one is left out, and one with no date yet is on no
    day. A step is on its day while it is open; a ticked one leaves the
    calendar."""
    interviews = await session.execute(
        select(PursuitInterview, Pursuit.job_id)
        .join(Pursuit, Pursuit.id == PursuitInterview.pursuit_id)
        .where(
            PursuitInterview.scheduled_at >= start,
            PursuitInterview.scheduled_at < end,
            PursuitInterview.outcome.is_distinct_from("cancelled"),
            shown_on_board(),
        )
    )
    steps = await session.execute(
        select(PursuitStep, Pursuit.job_id)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(
            PursuitStep.done_at.is_(None),
            PursuitStep.due >= start,
            PursuitStep.due < end,
            Pursuit.stage.not_in(sorted(OWES_NOTHING)),
            shown_on_board(),
        )
    )
    items: list[dict] = [
        {
            "kind": "interview",
            "job_id": job_id,
            "at": interview.scheduled_at,
            "interview_id": interview.id,
            "label": interview.label,
            "all_day": interview.all_day,
            "format": interview.format,
            "link": interview.link,
            "outcome": interview.outcome,
        }
        for interview, job_id in interviews.all()
    ]
    items += [
        {"kind": "step", "job_id": job_id, "step_id": step.id, "at": step.due, "step": step.text, "step_kind": step.kind}
        for step, job_id in steps.all()
    ]
    items.sort(key=lambda item: (item["at"], item["job_id"], item["kind"], item.get("step_id", 0)))
    return items
