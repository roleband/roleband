"""An offer about to expire (`pursuit_offers.expires_at`), filed with the
pursuit reminders.

Reconciled, not appended, as `pursuit_due` is: each pass rewrites the
`offer` rows to match the offers that are due a reminder now. An offer rings
from `NOTICE` before its deadline, and goes on ringing once it has passed,
until its application ends (accepted, declined or closed), the offer is
removed, or the role is taken out of the pipeline (`shown_on_board`); a role
saved again rings again. A changed deadline is a new reminder, and so is the deadline
passing: the row for the old state is deleted, so the new one rings unread
instead of inheriting the read or dismissed state the person gave the old.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import DateTime, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import ENDED_STAGES, Job, Notification, Pursuit, PursuitOffer, shown_on_board
from tracker.db.queries.companies import display_names
from tracker.notifications import say as S
from tracker.notifications.channels import deliver
from tracker.notifications.events import ClassifiedNotif, _said
from tracker.notifications.render import company_namer

#: How long before its deadline an offer starts ringing.
NOTICE = timedelta(days=3)
CATEGORY = "pursuit_due"
SOURCE = "offer"


def classify_offer_expiry(
    company: str,
    title: str,
    stage: str,
    expires_at: datetime,
    now: datetime,
    *,
    names: Mapping[str, str] | None = None,
) -> ClassifiedNotif:
    """The deadline of an offer the person holds: high, as a missed follow-up
    is, since a lapsed offer cannot be taken back."""
    left = expires_at - now
    body = "notif-offer-expires-body"
    if left <= timedelta(0):
        # A lapsed offer cannot be accepted as it stands; it can be asked about.
        when, body = S.say("notif-offer-expired"), "notif-offer-expired-body"
    elif left < timedelta(days=1):
        when = S.say("notif-offer-expires-soon")
    else:
        when = S.say("notif-offer-expires-in", days=left.days)
    return ClassifiedNotif(
        priority="high",
        category=CATEGORY,
        meta={
            "company": company,
            "stage": stage,
            "say": _said(
                S.say("notif-offer-expires", company=company_namer(names)(company), when=when),
                S.say(body, title=title),
            ),
        },
    )


async def reconcile_offer_expiry(
    session: AsyncSession, now: datetime, names: dict[str, str] | None = None
) -> int:
    """Reconcile the `offer` reminder rows. Runs inside the pursuit reminders'
    pass (`pursuit_due.generate_pursuit_due_notifications`), under its lock."""
    rows = (
        await session.execute(
            select(PursuitOffer, Pursuit, Job)
            .join(Pursuit, Pursuit.id == PursuitOffer.pursuit_id)
            .join(Job, Job.id == Pursuit.job_id)
            .where(
                PursuitOffer.expires_at.isnot(None),
                PursuitOffer.expires_at <= now + NOTICE,
                Pursuit.stage.not_in(ENDED_STAGES),
                shown_on_board(),
            )
            .order_by(PursuitOffer.expires_at.asc(), PursuitOffer.id.asc())
        )
    ).all()
    due = {offer.id for offer, _, _ in rows}
    stale = delete(Notification).where(Notification.source_type == SOURCE)
    if due:
        stale = stale.where(Notification.source_id.not_in(due))
    await session.execute(stale)
    if rows and names is None:
        names = await display_names(session)

    for offer, pursuit, job in rows:
        # Compared as instants, in UTC, as `pursuit_due` compares a step's due time.
        expires = offer.expires_at.astimezone(UTC)  # type: ignore[union-attr]
        lapsed = expires <= now
        # A new deadline, or the deadline passing, is a new reminder: the row
        # read or dismissed before rings again, unread.
        await session.execute(
            delete(Notification).where(
                Notification.source_type == SOURCE,
                Notification.source_id == offer.id,
                or_(
                    cast(Notification.meta["expires_at"].astext, DateTime(timezone=True)).is_distinct_from(expires),
                    func.coalesce(Notification.meta["lapsed"].astext, "false") != ("true" if lapsed else "false"),
                ),
            )
        )
        classified = classify_offer_expiry(job.company, job.title, pursuit.stage, expires, now, names=names)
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
                "source_type": SOURCE,
                "source_id": offer.id,
                "meta": {**(classified.meta or {}), "expires_at": expires.isoformat(), "lapsed": lapsed},
            },
            refresh=("title", "body", "meta"),
        )
    return len(rows)
