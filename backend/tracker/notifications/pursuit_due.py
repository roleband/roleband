"""Overdue next steps on active pursuits (`pursuit_steps.due`).

The one notification whose absence costs the user an opportunity: a follow-up
they owe and forgot.

Reconciled, not appended. Each pass rewrites the set of open `pursuit_due` rows
to match reality: each overdue open step gets a row, and a step that is not
overdue any more (ticked, rescheduled, removed, or its pursuit advanced to a
terminal stage) loses its own. That is
what makes it safe to run on every scrape -- the alternative, insert-and-dedupe,
would leave a stale "3d overdue" row standing after the user had already done the
thing, and an alert that outlives its cause is worse than no alert.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, tzinfo
from typing import Any

from pydantic import BaseModel
from sqlalchemy import DateTime, and_, cast, delete, not_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import (
    OWES_NOTHING,
    Job,
    Notification,
    Pursuit,
    PursuitOffer,
    PursuitStep,
    shown_on_board,
)
from tracker.db.queries.companies import display_names
from tracker.db.queries.contact import last_contact, round_is_set
from tracker.notifications import say as S
from tracker.notifications.channels import deliver
from tracker.notifications.events import ClassifiedNotif, _said
from tracker.notifications.offer_expiry import reconcile_offer_expiry
from tracker.notifications.render import company_namer
from tracker.platform.local_zone import local_zone
from tracker.platform.locks import advisory_xact_lock


def classify_pursuit_due(
    company: str,
    title: str,
    stage: str,
    next_action: str | None,
    days_overdue: int,
    *,
    names: Mapping[str, str] | None = None,
) -> ClassifiedNotif:
    """The follow-up you owe on a role you are actively pursuing.

    The highest-value notification in a job-seeker tool: a missed follow-up
    (`pursuits.next_action_due`) is the expensive failure mode in this
    product.
    """
    return ClassifiedNotif(
        priority="high",
        category="pursuit_due",
        meta={
            "company": company,
            "stage": stage,
            "days_overdue": days_overdue,
            "next_action": next_action,
            "say": _said(
                S.say(
                    "notif-follow-up",
                    company=company_namer(names)(company),
                    when=S.say("notif-due-today") if days_overdue <= 0 else S.say("notif-overdue", days=days_overdue),
                ),
                S.say(
                    "notif-follow-up-body",
                    action=next_action or S.say("notif-no-next-action"),
                    title=title,
                    stage=stage,
                ),
            ),
        },
    )


def classify_pursuit_quiet(
    company: str,
    title: str,
    stage: str,
    days_quiet: int,
    *,
    names: Mapping[str, str] | None = None,
) -> ClassifiedNotif:
    """A pursuit whose company has gone quiet: no contact for as long as its
    stage waits (`pursuit_due.QUIET_AFTER_DAYS`), and no follow-up date.
    A reminder, like an overdue follow-up, and filed with them."""
    return ClassifiedNotif(
        priority="normal",
        category="pursuit_due",
        meta={
            "company": company,
            "stage": stage,
            "days_quiet": days_quiet,
            "say": _said(
                S.say("notif-gone-quiet", company=company_namer(names)(company), days=days_quiet),
                S.say("notif-gone-quiet-body", title=title, stage=stage),
            ),
        },
    )


def overdue_pursuit_clause(now: datetime):
    """One definition of "a follow-up is owed", for every surface that counts
    pursuits that owe one.

    Three decisions live in here and none of them is obvious enough to restate:
    a pursuit with no `next_action_due` (or no words) owes nothing; `<=` means a follow-up due
    exactly now IS owed; and `offer` is not terminal. `next_action_due` is the
    pursuit's soonest open step, so a pursuit owes one exactly when any of its
    open steps is overdue. Every counter, the agent radar summary included,
    reads it here, so none can miss the overdue follow-up the product
    considers most expensive.
    """
    return and_(
        # A day with no words is not a step, so it is never owed.
        Pursuit.next_action.isnot(None),
        Pursuit.next_action != "",
        Pursuit.next_action_due.isnot(None),
        Pursuit.next_action_due <= now,
        Pursuit.stage.not_in(OWES_NOTHING),
        # A role taken out of the pipeline owes nothing until it returns.
        shown_on_board(),
    )


#: How many days after the last contact a company has gone quiet. Only at these
#: stages is the next move the company's. The Board counts by the same days
#: (`tests/fixtures/pipeline_rules.json` holds the two equal).
QUIET_AFTER_DAYS: dict[str, int] = {"applied": 14, "interviewing": 7}


#: No stage goes quiet sooner: a weekend must not use one up.
QUIET_FLOOR_DAYS = 5


def quiet_after(stage: str) -> int | None:
    days = QUIET_AFTER_DAYS.get(stage)
    return max(QUIET_FLOOR_DAYS, days) if days is not None else None


def _days_since(at: datetime, now: datetime, zone: tzinfo) -> int:
    """Calendar days in the person's zone, as the Board counts them: a late
    evening is yesterday just after midnight."""
    return (now.astimezone(zone).date() - at.astimezone(zone).date()).days


#: One reconcile at a time: the run's finalization, a pursuit write
#: (dashboard or agent) and the idle tick all reconcile, and two of them
#: touching the reminder rows in opposite orders would deadlock.
PURSUIT_DUE_LOCK_KEY = 91246


async def generate_pursuit_due_notifications(
    session: AsyncSession, *, names: dict[str, str] | None = None
) -> int:
    """Reconcile `pursuit_due` rows against the open steps now overdue, one row
    per step (`source_type` "step"), and the offers near their deadline
    (`source_type` "offer", `offer_expiry`).

    Callers: every run's finalization, every write of a pursuit, its comments
    or its rounds (in the write's transaction, so ending a pursuit, or hearing
    from the company, retracts its reminder with the write), and the
    scheduler's idle tick, so a follow-up
    that falls due rings with no scan. Serialized by `PURSUIT_DUE_LOCK_KEY`.
    `names` is the register's `slug -> display`, read here when not passed.
    """
    await advisory_xact_lock(session, PURSUIT_DUE_LOCK_KEY)
    now = datetime.now(UTC)

    rows = (
        await session.execute(
            select(PursuitStep, Pursuit, Job)
            .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
            .join(Job, Job.id == Pursuit.job_id)
            .where(
                PursuitStep.done_at.is_(None),
                PursuitStep.due.isnot(None),
                PursuitStep.due <= now,
                Pursuit.stage.not_in(OWES_NOTHING),
                # A role taken out of the pipeline owes nothing until it returns.
                shown_on_board(),
            )
            .order_by(PursuitStep.due.asc(), PursuitStep.id.asc())
        )
    ).all()

    overdue_ids = {step.id for step, _, _ in rows}
    if names is None and rows:
        names = await display_names(session)

    # Retract first. A step that was actioned since the last pass must lose
    # its row in the same transaction that would otherwise re-assert it.
    stale = delete(Notification).where(Notification.source_type == "step")
    if overdue_ids:
        stale = stale.where(Notification.source_id.not_in(overdue_ids))
    await session.execute(stale)
    # A reminder raised for a whole pursuit, before steps had rows of their own,
    # and not carried onto a step: it stands for no step, so it is retracted.
    await session.execute(
        delete(Notification).where(Notification.source_type == "pursuit", Notification.category == "pursuit_due")
    )

    written = 0
    for step, pursuit, job in rows:
        # In UTC, as the database answers it: a step written in this
        # transaction still holds the offset its writer sent, and the same
        # instant must give the same `due_at` on every pass.
        due = step.due.astimezone(UTC) if step.due else None
        days_overdue = max(0, (now - due).days) if due else 0
        classified = classify_pursuit_due(
            job.company, job.title, pursuit.stage, step.text, days_overdue, names=names
        )
        # A row that stands for an EARLIER due time of this step is not this
        # one: delete it, so the new debt rings unread instead of inheriting
        # the read or dismissed state the person gave the old one. The same
        # due time keeps its row, and the person's word. Compared as instants:
        # a row may hold the same moment written with another offset.
        await session.execute(
            delete(Notification).where(
                Notification.source_type == "step",
                Notification.source_id == step.id,
                Notification.category == classified.category,
                cast(Notification.meta["due_at"].astext, DateTime(timezone=True)).is_distinct_from(due),
            )
        )
        # Refreshed in place so the row ages with the debt ("2d overdue" becomes
        # "3d overdue") without re-ringing: `created_at` and `read_at` are not
        # refreshable, so one forgotten follow-up is one notification, not one
        # a day.
        await deliver(
            session,
            {
                "created_at": now,
                "priority": classified.priority,
                "category": classified.category,
                "title": classified.title,
                "body": classified.body,
                "job_id": job.id,
                "run_id": None,
                "source_type": "step",
                "source_id": step.id,
                "meta": {
                    **(classified.meta or {}),
                    "due_at": due.isoformat() if due else None,
                },
            },
            refresh=("title", "body", "meta"),
        )
        written += 1
    written += await reconcile_offer_expiry(session, now, names)
    return written + await _reconcile_quiet(session, now, names)


#: What one reminder stands for, among the rows its source raises over time: a
#: step's due time, a silence's start, an offer's deadline and whether it passed.
_STANDS_FOR = ("due_at", "since", "expires_at", "lapsed")


class Reminder(BaseModel):
    """A reminder of one pursuit, with what the person did with it."""

    id: int
    source_type: str
    source_id: int
    category: str
    stands_for: dict[str, Any]
    created_at: datetime
    read_at: datetime | None
    dismissed_at: datetime | None


async def reminders_of(session: AsyncSession, pursuit_id: int) -> list[Reminder]:
    """The reminders a pursuit has now, for a write that may retract them and
    can be undone (`give_back`)."""
    row = Notification
    found = await session.execute(
        select(
            row.id, row.source_type, row.source_id, row.category, row.meta, row.created_at, row.read_at, row.dismissed_at
        ).where(
            or_(
                and_(row.source_type == "quiet", row.source_id == pursuit_id),
                and_(
                    row.source_type == "step",
                    row.source_id.in_(select(PursuitStep.id).where(PursuitStep.pursuit_id == pursuit_id)),
                ),
                and_(
                    row.source_type == "offer",
                    row.source_id.in_(select(PursuitOffer.id).where(PursuitOffer.pursuit_id == pursuit_id)),
                ),
            )
        )
    )
    return [
        Reminder(
            id=one.id, source_type=one.source_type, source_id=one.source_id, category=one.category,
            stands_for=_stands_for(one.meta), created_at=one.created_at, read_at=one.read_at,
            dismissed_at=one.dismissed_at,
        )
        for one in found.all()
    ]


async def give_back(session: AsyncSession, kept: list[Reminder], *, standing: set[int]) -> None:
    """After the write that retracted `kept` is undone and the reminders are
    reconciled: one raised again for the same thing is the row it was, with
    its age and the person's word, so an Undo rings nothing. A reminder that
    stands for something else by now is left, and so is one that stood before
    the Undo (`standing`, by id): what the person did with it since is newer."""
    table = Notification.__table__
    for one in kept:
        raised = (await session.execute(
            select(table.c.id, table.c.meta).where(
                table.c.source_type == one.source_type, table.c.source_id == one.source_id,
                table.c.category == one.category,
            )
        )).first()
        if raised is None or raised.id in standing or _stands_for(raised.meta) != one.stands_for:
            continue
        await session.execute(
            update(table).where(table.c.id == raised.id).values(
                id=one.id, created_at=one.created_at, read_at=one.read_at, dismissed_at=one.dismissed_at
            )
        )


def _stands_for(meta: Mapping[str, Any] | None) -> dict[str, Any]:
    return {key: (meta or {})[key] for key in _STANDS_FOR if key in (meta or {})}


async def _reconcile_quiet(session: AsyncSession, now: datetime, names: dict[str, str] | None) -> int:
    """Reconcile the quiet-pursuit rows (`source_type` "quiet"): a pursuit whose company has had no
    contact with the person (`last_contact`) for as long as its stage waits,
    with no round set. One with a follow-up date is left to that date's own
    reminder: the person has already planned what to do. One row per silence:
    keyed by the last contact, so it rings once, and again only after a new
    contact has gone quiet in turn; a contact, a round, a follow-up date or
    another stage retracts it."""
    contact = last_contact(now)
    rows = (
        await session.execute(
            select(Pursuit, Job, contact.c.at)
            .join(Job, Job.id == Pursuit.job_id)
            .join(contact, contact.c.pursuit_id == Pursuit.id)
            .where(
                Pursuit.stage.in_(list(QUIET_AFTER_DAYS)),
                Pursuit.next_action_due.is_(None),
                ~round_is_set(),
            )
        )
    ).all()
    zone = local_zone()
    quiet = [
        (p, j, at) for p, j, at in rows
        if (after := quiet_after(p.stage)) is not None and _days_since(at, now, zone) >= after
    ]
    since = {p.id: at.isoformat() for p, _, at in quiet}

    current = delete(Notification).where(Notification.source_type == "quiet")
    if since:
        # A row stands only for the silence it was raised for.
        keep = [
            (Notification.source_id == pid) & (Notification.meta["since"].astext == at)
            for pid, at in since.items()
        ]
        current = current.where(not_(or_(*keep)))
    await session.execute(current)

    if quiet and names is None:
        names = await display_names(session)
    for pursuit, job, at in quiet:
        classified = classify_pursuit_quiet(
            job.company, job.title, pursuit.stage, _days_since(at, now, zone), names=names
        )
        await deliver(
            session,
            {
                "created_at": now,
                "priority": classified.priority,
                "category": classified.category,
                "title": classified.title,
                "body": classified.body,
                "job_id": job.id,
                "run_id": None,
                "source_type": "quiet",
                "source_id": pursuit.id,
                "meta": {**(classified.meta or {}), "since": since[pursuit.id]},
            },
            refresh=("title", "body", "meta"),
        )
    return len(quiet)
