"""Persist generated notifications: dedupe-insert plus per-run generation queries."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, exists, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from tracker.connectors.recipes.outcome import STOPPED_BY_USER_NOTE
from tracker.db.models import Job, JobLifecycleEvent, Notification, ScrapeRun, TrackedCompany
from tracker.db.queries.companies import display_names
from tracker.lineage.detect import listed_again_as
from tracker.lineage.moved import moved_to
from tracker.lineage.place_sets import (
    PlaceSetReads,
    listed_in_place,
    relisted_in_place,
    still_listed_elsewhere,
)
from tracker.notifications.channels import deliver
from tracker.notifications.coverage import generate_coverage_notifications
from tracker.notifications.digest import generate_due_digests
from tracker.notifications.events import classify_event
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications
from tracker.notifications.run_result import (
    classify_sync_result,
    classify_sync_started,
    has_source_incident,
)
from tracker.notifications.top_picks import reconcile_picks_stalled
from tracker.notifications.tracked import tracked_job_ids


async def _insert_notification(session: AsyncSession, values: dict) -> None:
    """Run/job notifications: write once, never overwrite.

    No `refresh`, so a re-run cannot re-ring a notification the user has already
    read. Goes through the channel seam like every other write.
    """

    await deliver(session, values)


async def generate_sync_started_notification(
    session: AsyncSession, run: ScrapeRun, sources: list[str]
) -> int:
    """Create the durable "running" notification for a newly opened run."""

    # Sweep carriers left behind by runs that died without a terminal pass (a
    # crash, a kill, a reconciled stale run). Without this the one category that
    # is supposed to be transient is the one that leaks, and the feed slowly
    # refills with "Sync started" rows for runs that ended days ago.
    await session.execute(
        delete(Notification).where(
            Notification.source_type == "run",
            Notification.category == "sync_started",
            Notification.source_id.in_(
                select(ScrapeRun.id).where(ScrapeRun.status != "running")
            ),
        )
    )

    classified = classify_sync_started(run, sources, names=await display_names(session))
    await _insert_notification(
        session,
        {
            "created_at": run.started_at or datetime.now(UTC),
            "priority": classified.priority,
            "category": classified.category,
            "title": classified.title,
            "body": classified.body,
            "job_id": None,
            "run_id": run.id,
            "source_type": "run",
            "source_id": run.id,
            "meta": classified.meta or {},
        },
    )
    return 1


async def _retire_sync_started(session: AsyncSession, run_id: int) -> None:
    """Drop the run's `sync_started` row once the run has a terminal outcome.

    `sync_started` is not a feed entry: it is the carrier the live progress
    panel reads (`meta.progress`, written by `update_sync_progress`, rendered by
    `sync-progress/SyncProgressPanel.tsx`). It has to exist WHILE the run is in
    flight and has no reason to exist afterwards; left behind, it would stand in
    the feed for a run that had already finished.

    Deleting it here, rather than never writing it, is what keeps the progress
    panel working while taking the residue out of the feed.
    """
    await session.execute(
        delete(Notification).where(
            Notification.source_type == "run",
            Notification.source_id == run_id,
            Notification.category == "sync_started",
        )
    )


async def generate_sync_result_notification(
    session: AsyncSession,
    run: ScrapeRun,
    *,
    failure: str | None = None,
    names: dict[str, str] | None = None,
) -> int:
    """Create the terminal notification for a run outcome, if it warrants one.

    Returns 0 for a clean run: `classify_sync_result` yields None there, because
    a sync that did exactly what it was supposed to do is not news. The
    `sync_started` carrier is retired either way.

    `failure` is the pipeline exception when there was one, passed in rather
    than sniffed out of `run.notes`. A run whose SOURCES were fine
    and whose derivation blew up keeps its `ok`/`partial` status, so the
    status alone cannot tell the classifier that anything went wrong, and a
    derivation failure must not go silent.

    `names` is the register's `slug -> display` when the caller already read
    it (`generate_notifications`); otherwise the run's own companies are read.
    """

    await _retire_sync_started(session, run.id)
    if failure is None and run.notes != STOPPED_BY_USER_NOTE and has_source_incident(run.per_source or {}):
        # A provider report stays in scan history and Coverage while the
        # scheduler decides when another read is useful.
        return 0

    # The names the user knows its companies by, the ones Coverage copy uses.
    slugs = list(run.per_source or {})
    if names is None and slugs:
        rows = await session.execute(
            select(TrackedCompany.slug, TrackedCompany.display).where(TrackedCompany.slug.in_(slugs))
        )
        names = {slug: display for slug, display in rows.all() if display}
    classified = classify_sync_result(run, failure=failure, names=names)
    if classified is None:
        return 0
    await _insert_notification(
        session,
        {
            "created_at": run.finished_at or run.started_at or datetime.now(UTC),
            "priority": classified.priority,
            "category": classified.category,
            "title": classified.title,
            "body": classified.body,
            "job_id": None,
            "run_id": run.id,
            "source_type": "run",
            "source_id": run.id,
            "meta": classified.meta or {},
        },
    )
    return 1


async def update_sync_progress(session: AsyncSession, run_id: int, progress: dict) -> None:
    """Merge a live progress snapshot into the run's ``sync_started`` notification.

    JSONB ``||`` replaces only the ``progress`` key, so the sync_started meta
    written at run open (sources, started_at, sync_state) survives every update.
    A no-op when the notification is absent — progress is a display concern and
    must never fail a run.
    """
    await session.execute(
        text(
            "UPDATE notifications SET meta = meta || CAST(:payload AS jsonb) "
            "WHERE source_type = 'run' AND source_id = :run_id "
            "AND category = 'sync_started'"
        ),
        {"payload": json.dumps({"progress": progress}), "run_id": run_id},
    )


async def _notify_events(
    session: AsyncSession,
    selector,
    *,
    tracked: set[int],
    names: dict[str, str],
    run_id: int | None,
) -> int:
    """Classify the lifecycle events `selector` picks, and write a notification
    for each one a tracked role earns. The one place an event becomes a row,
    whichever way it was reached: a scan run's events as it saves them
    (`announce_run_events`) and once more at its end (`generate_notifications`),
    or the sweep's events no run saw (`notify_sweep_events`).

    An event is told once. One that has a row is left out here, not to the
    insert's own conflict: that includes the category, and a role can cross
    into another one (long open) between the two reads of a run.

    Per-role events are for tracked roles only (`classify_event`), so only
    theirs load, with only the columns a notification names: a first scan
    after Follow all opens thousands of roles and tracks a handful.
    """
    if not tracked:
        return 0
    rows = (
        await session.execute(
            select(JobLifecycleEvent, Job)
            .join(Job, Job.id == JobLifecycleEvent.job_id)
            .where(
                selector,
                JobLifecycleEvent.job_id.in_(sorted(tracked)),
                ~exists().where(
                    Notification.source_type == "event", Notification.source_id == JobLifecycleEvent.id
                ),
            )
            .options(load_only(Job.id, Job.company, Job.title, Job.total_days_open, Job.lineage_role))
            .order_by(JobLifecycleEvent.id.asc())
        )
    ).all()
    # A tracked posting that closed while its role stays listed at other places
    # is not a closed role. Asked once for the closings read.
    closing = {job.id for event, job in rows if event.event_type == "closed" and job.id in tracked}
    place_sets = PlaceSetReads()
    elsewhere = await still_listed_elsewhere(session, closing, reads=place_sets)
    in_place = await listed_in_place(session, elsewhere)
    # Nor is one listed again at its own place, or one that moved with its
    # company to another board: its closing announces the new posting, unless
    # that one has rung already. It may not have: linking writes no event, so a
    # posting linked after the scan that opened it was untracked when that scan
    # announced it. A role that only may have moved rings as closed. A scan
    # tells its closings as it saves them, before the pass that links the new
    # posting, so the detector is asked here. The place rule adds a role listed
    # again in the same words that the detector cannot tell from a sibling, and
    # gives way to it: a link names the one posting that follows.
    moved = (
        await relisted_in_place(session, elsewhere)
        | await listed_again_as(session, closing, place_sets=place_sets)
        | {job_id: to.job_id for job_id, to in (await moved_to(session, closing)).items() if to.certain}
    )
    # A new posting has rung (`rang`) when an event of its own told the repost.
    # The closing of another posting telling it (`told`) does not silence this
    # one, which the person saved as well or which has come back since. It does
    # silence the new posting's opening: one scan can open it and confirm the
    # old one's closing, and the opening is read again at the end of the run,
    # when the two are linked and so both tracked.
    opened = {job.id for event, job in rows if event.event_type == "opened"}
    told: set[int | None] = set()
    rang: set[int | None] = set()
    if moved or opened:
        for job_id, by_event in await session.execute(
            select(Notification.job_id, JobLifecycleEvent.event_type)
            .outerjoin(
                JobLifecycleEvent,
                (Notification.source_type == "event") & (Notification.source_id == JobLifecycleEvent.id),
            )
            .where(Notification.job_id.in_(sorted({*moved.values(), *opened})), Notification.category == "repost")
        ):
            told.add(job_id)
            if by_event != "closed":
                rang.add(job_id)
    attempted = 0
    for event, job in rows:
        relisted_as = moved.get(job.id) if event.event_type == "closed" else None
        if (event.event_type == "opened" and job.id in told) or (relisted_as is not None and relisted_as in rang):
            continue
        classified = classify_event(
            event.event_type,
            event.detail or {},
            job,
            job.id in tracked,
            lineage_role=job.lineage_role,
            listed_elsewhere=[
                (p.id, (p.cities or p.locations or ("",))[0])
                for p in elsewhere.get(job.id, ())
            ]
            if event.event_type == "closed"
            else (),
            same_place=in_place.get(job.id, ()),
            relisted_as=relisted_as,
            names=names,
        )
        if classified is None:
            continue
        attempted += 1
        if classified.category == "repost":
            target = classified.job_id or job.id
            told.add(target)
            if event.event_type != "closed":
                rang.add(target)
        await _insert_notification(
            session,
            {
                "created_at": event.created_at,
                "priority": classified.priority,
                "category": classified.category,
                "title": classified.title,
                "body": classified.body,
                "job_id": classified.job_id or job.id,
                "run_id": run_id,
                "source_type": "event",
                "source_id": event.id,
                "meta": classified.meta or {},
            },
        )
    return attempted


async def announce_run_events(session: AsyncSession, run_id: int, *, after: int) -> int:
    """Notify the events a scan wrote after event `after`, inside the
    transaction that wrote them, so a scan that never reaches its end has told
    what it saved. Returns the id to pass as `after` next time.

    Called before every commit of a scan's writer, so with nothing new it is
    one read of the ids past `after`.
    """
    fresh = (JobLifecycleEvent.id > after) & (JobLifecycleEvent.run_id == run_id)
    latest = await session.scalar(select(func.max(JobLifecycleEvent.id)).where(fresh))
    if latest is None:
        return after
    await _notify_events(
        session, fresh, tracked=await tracked_job_ids(session), names=await display_names(session), run_id=run_id
    )
    return latest


async def notify_sweep_events(
    session: AsyncSession,
    event_ids: Sequence[int],
    *,
    tracked: set[int] | None = None,
    names: dict[str, str] | None = None,
) -> int:
    """Notify the closings and reopenings that no scan run saw: the events the
    posting sweep wrote (`repo.close_provider_stated`, `repo.reopen_contradicted`),
    which carry no `run_id`.

    The same classification a scan's event gets, including the rule that a
    posting closing while its role stays listed elsewhere is not a closed role.
    Only those two kinds are taken, so no other kind can ride in on an id.

    `tracked` and `names` are what a caller notifying many events in one pass
    reads once and hands in (as `generate_notifications` does); left out, they
    are read here.
    """
    if not event_ids:
        return 0
    return await _notify_events(
        session,
        (JobLifecycleEvent.id.in_(list(event_ids)))
        & (JobLifecycleEvent.event_type.in_(("closed", "reopened"))),
        tracked=await tracked_job_ids(session) if tracked is None else tracked,
        names=await display_names(session) if names is None else names,
        run_id=None,
    )


async def generate_notifications(
    session: AsyncSession,
    run: ScrapeRun,
    *,
    include_run: bool = True,
    failure: str | None = None,
) -> int:
    """Materialize this run's notifications across the three channels.

    The channels, and why they are separate:

    * **Tracked** -- per-role events for saved/pursued roles only. Interrupts,
      because the user committed to these. Gated by `tracked_job_ids`.
    * **Discovery** -- one fit-ranked digest row per day. Ambient, because
      browsing has a daily rhythm, not a per-scrape one.
    * **Operations** -- the run's own outcome, and only when it was not clean,
      and whether the Top picks checks fell behind.

    Mixing an ambient signal into an interrupt channel makes the feed
    unreadable: it gets cleared in bulk rather than read.

    Discovery micro-runs set ``include_run=False``: the digest and tracked events
    still land, but the feed gets no operational row for a provider probe.
    """

    tracked = await tracked_job_ids(session)
    # Every row this pass writes names a company as the user follows it
    # (`tracked_company.display`), read once for the whole pass.
    names = await display_names(session)
    # What the writer has not told already (`announce_run_events`): events of
    # the post-passes, and of roles that became tracked since, by a save or by
    # the lineage pass linking a repost to the role it succeeds.
    attempted = await _notify_events(
        session, JobLifecycleEvent.run_id == run.id, tracked=tracked, names=names, run_id=run.id
    )

    # Discovery. Recomputed from the whole day, so this converges rather than
    # accumulating across the scheduler's runs of a day, and for every local
    # day with roles no digest pass has read, not just today: a scan can span
    # local midnight, or be killed before it.
    attempted += await generate_due_digests(session, run.id, tracked, names=names)

    # The follow-ups the user owes. Independent of what this run scraped, but
    # reconciled here because a scrape is the reliable heartbeat this tool has.
    attempted += await generate_pursuit_due_notifications(session, names=names)

    # Followed companies RoleBand cannot scan cleanly. Reconciled on
    # the same heartbeat: this run's per-company commits have already written
    # the health it reads.
    attempted += await generate_coverage_notifications(session)

    # Whether the person's assistant still checks new roles for their top
    # picks. The checks run on the assistant's own schedule, so a scan is the
    # heartbeat that notices when they stop.
    attempted += await reconcile_picks_stalled(session)

    if not include_run:
        return attempted

    attempted += await generate_sync_result_notification(session, run, failure=failure, names=names)
    return attempted
