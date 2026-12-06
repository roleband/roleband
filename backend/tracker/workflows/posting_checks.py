"""Ask each posting the person tracks whether its provider still has it.

The roster reads a company's whole listing once a day, and a closing needs two
complete listings `closure_second_miss_min_hours` apart, so a posting that came
down is noticed between twenty and forty-eight hours later, and later still
when a scan fails: a failed listing read resets the miss count, so two further
complete readings have to miss the posting. The postings a person is actually
working on are few, and three providers answer about a single posting
directly, so those can be asked about several times a day for a fraction of a
listing read.

This pass asks, and records the answer. It has no authority over a posting's
status: `jobs.status` has one writer (`close_missing`, behind a complete
listing), and nothing here touches it, nor the scan's bookkeeping, nor a
notification. What it writes is `posting_check`, one row per posting, so the
streak a later closing would rest on is already being gathered and measured
while a mistake is invisible to the person.

The queue is the person's tracked postings (`notifications/tracked`), not the
follow roster. A posting at a company they no longer follow is in it: nothing
else reads that posting at all, which is the worst form of a role's state
going stale, and it is the person's own tracked role. The source policy still
decides every ask (`collection_access`), so a walled provider is asked only
with the user's consent and a denied one never.

Transactions: as the posting-page drain, no ask holds one. The due rows are
selected, the transaction ends, each company is asked, and each posting's row
is written and committed on its own.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.config import Settings, get_settings
from tracker.connectors import (
    ADAPTER_REGISTRY,
    BaseAdapter,
    BreakerPool,
    RateLimiterPool,
    build_adapter,
)
from tracker.db.models import Job, PostingCheck, TrackedCompany
from tracker.notifications.tracked import tracked_job_ids
from tracker.schema import CheckEvidence, CheckRequest, PostingAnswer, PostingLiveness
from tracker.source_policy import collection_access

logger = logging.getLogger(__name__)

#: The sources that answer about one posting: every connector that overrides
#: `BaseAdapter.check_postings`. Derived, as `PAGE_PROVIDERS` is, so a
#: connector joins the sweep by implementing the ask.
CHECK_PROVIDERS: tuple[str, ...] = tuple(
    sorted(
        name
        for name, cls in ADAPTER_REGISTRY.items()
        if cls.check_postings is not BaseAdapter.check_postings
    )
)


def check_company(row: TrackedCompany | None) -> bool:
    """May this company be asked about one of its postings now?

    The source policy's one decision, and a connector that can answer. Unlike
    every scan gate, this does NOT require an enabled, active company: a
    tracked posting at a company the person stopped following is exactly the
    posting no listing read reaches, so leaving it out would leave the gap this
    pass exists to close. What the person still tracks is theirs; what the
    provider allows is `collection_access`'s to decide, as everywhere else.
    """
    if row is None or row.adapter not in CHECK_PROVIDERS:
        return False
    return not collection_access(
        row.adapter, company=row.slug, consent=row.consent_fingerprint
    ).denied


@dataclass(frozen=True)
class _Target:
    """What building the adapter needs, copied off the company row so no ask
    touches the ORM, or its transaction, across a request."""

    slug: str
    adapter: str
    board_token: str | None
    board_region: str | None
    consent: str | None

    @classmethod
    def of(cls, row: TrackedCompany) -> _Target:
        assert row.adapter is not None  # `check_company` admitted it
        return cls(row.slug, row.adapter, row.board_token, row.board_region, row.consent_fingerprint)


@dataclass(frozen=True)
class DuePosting:
    """One posting to ask about, and what the roster can say about it."""

    job_id: int
    company: str
    posting_id: str
    provider: str
    #: The board this posting was read from, as the listing read recorded it.
    #: A posting id belongs to that board, so it is asked for only where the
    #: ask would reach it again.
    tenant: str | None
    #: The row's status when it was selected, so a GONE answer about a posting
    #: the roster still calls open is counted as the gap it measures.
    status: str
    #: Whether a listing read reaches this company at all. False is the case
    #: no closure path can ever close, however long it waits.
    on_roster: bool


def _board_of(target: _Target) -> str | None:
    """The board an ask would really reach, or None where the source has no
    board to speak of.

    Resolved through the adapter's own `TenantMap` (`board_probe.tenants`, the
    same object the adapter resolves through), because a stored `board_token`
    is not the answer on its own: with none, resolution falls back to the
    adapter's module map and then to the company slug, and a posting recorded
    against a board the company has since left matches none of those.
    """
    probe = getattr(ADAPTER_REGISTRY[target.adapter], "board_probe", None)
    return None if probe is None else probe.tenants.resolve(target.slug, target.board_token)


def _asks_for(item: DuePosting, target: _Target, board: str | None) -> bool:
    """Whether the ask this target would make is an ask about this posting.

    A posting id belongs to the source and the board that issued it. A company
    rebound to another provider, or moved to another board of the same one,
    leaves its postings for a later pass: the new route answers 404 for an id
    it never issued, and that reads as a posting taken down. Where either side
    names no board there is nothing to compare, and the provider alone decides.
    """
    if item.provider != target.adapter:
        return False
    return board is None or item.tenant is None or item.tenant == board


async def _targets(session: AsyncSession) -> dict[str, _Target]:
    rows = (
        await session.scalars(
            select(TrackedCompany).where(TrackedCompany.adapter.in_(CHECK_PROVIDERS))
        )
    ).all()
    return {row.slug: _Target.of(row) for row in rows if check_company(row)}


async def due_postings(
    session: AsyncSession, *, limit: int, now: datetime | None = None
) -> list[DuePosting]:
    """The postings due an ask, oldest answer first, bounded by `limit`.

    Due is "never asked, or `next_due_at` has passed". A posting never asked
    goes first, so a set larger than one pass's budget is worked through
    instead of the same head being asked every time.
    """
    at = now or datetime.now(UTC)
    tracked = await tracked_job_ids(session)
    if not tracked:
        return []
    targets = await _targets(session)
    if not targets:
        return []
    rows = (
        await session.execute(
            select(
                Job.id,
                Job.company,
                Job.source_facts["posting_id"].astext,
                Job.source_facts["provider"].astext,
                Job.source_facts["tenant_identity"].astext,
                Job.status,
                TrackedCompany.enabled,
                TrackedCompany.status,
                PostingCheck.next_due_at,
            )
            .join(TrackedCompany, TrackedCompany.slug == Job.company)
            .outerjoin(PostingCheck, PostingCheck.job_id == Job.id)
            .where(
                Job.id.in_(tracked),
                Job.company.in_(list(targets)),
                # The posting's own provider, not the company's current
                # binding: a rebinding leaves rows whose id the new provider
                # would not recognise.
                Job.source_facts["provider"].astext == TrackedCompany.adapter,
                Job.source_facts["posting_id"].astext != "",
                # The recorded posting id must be the advertisement's own, not
                # a fallback to the underlying job: a source that records both
                # (`source_job_id`) answers 404 for the underlying id even
                # while the advertisement is up, which would read as gone.
                or_(
                    Job.source_facts["source_job_id"].astext.is_(None),
                    Job.source_facts["posting_id"].astext
                    != Job.source_facts["source_job_id"].astext,
                ),
                # And the posting must belong to the board the ask would use. A
                # company that moved to another board of the same provider
                # keeps its postings' recorded tenant until a listing read
                # refreshes them, and asking the new board for an old board's
                # posting id answers 404 for a posting that is still up.
                or_(
                    TrackedCompany.board_token.is_(None),
                    Job.source_facts["tenant_identity"].astext.is_(None),
                    Job.source_facts["tenant_identity"].astext == TrackedCompany.board_token,
                ),
                or_(PostingCheck.next_due_at.is_(None), PostingCheck.next_due_at <= at),
            )
            .order_by(PostingCheck.next_due_at.asc().nulls_first(), Job.id)
            .limit(limit)
        )
    ).all()
    return [
        DuePosting(
            job_id=job_id,
            company=company,
            posting_id=posting_id,
            provider=provider,
            tenant=tenant,
            status=status,
            on_roster=bool(enabled) and company_status == "active",
        )
        for job_id, company, posting_id, provider, tenant, status, enabled, company_status, _ in (
            rows
        )
    ]


async def _ask(
    target: _Target,
    postings: list[CheckRequest],
    *,
    limiter_pool: RateLimiterPool,
    breaker_pool: BreakerPool,
) -> dict[int, PostingAnswer]:
    """One company's postings, asked about behind the shared pacer. Never
    raises: an exception of ours (a transport error after retries, an open
    circuit, a body we could not read) is an answer we did not get, which is
    UNKNOWN for every posting in the batch and touches no streak."""
    try:
        adapter = build_adapter(
            target.slug,
            target.adapter,
            target.board_token,
            board_region=target.board_region,
            limiter_pool=limiter_pool,
            breaker_pool=breaker_pool,
            # The adapter re-checks the policy on entry: it must see the
            # consent the gate saw.
            consent=target.consent,
        )
        async with adapter:
            return await adapter.check_postings(postings)
    except Exception as exc:  # noqa: BLE001 - one company's ask is best effort
        logger.warning("posting check failed for %s: %s", target.slug, exc)
        return {}


# A deadline a whole cadence after this pass can land just after the next pass
# started, and the posting then waits a further cycle. Two reasons it can: the
# answer arrives later in the pass than the selection, and the pass itself
# begins after the instant the supervisor scheduled, by whatever its child
# process spends on start-up, which need not be the same twice. So the deadline
# sits short of the next pass by more than either gap, and by a tenth of the
# cadence where that is less, so a short cadence keeps a deadline in the future.
_PASS_START_SLACK = timedelta(minutes=5)


def _next_due(
    answer: PostingAnswer, failures: int, settings: Settings, *, pass_began: datetime
) -> datetime:
    """When this posting is asked about again: the cadence after an answer, and
    a failure's own backoff after none, so a source having a bad hour is not
    asked sixty times in it.

    Two controls, not one. The supervisor starts the lane every six hours
    (`supervisor/registry`), measured from its own last start;
    `posting_check_cadence_seconds` is this deadline, and shortening it makes a
    posting due sooner without making the lane run more often. The deadline
    counts from the pass rather than from the answer, less `_PASS_START_SLACK`.
    """
    cadence = timedelta(seconds=settings.posting_check_cadence_seconds)
    ceiling = pass_began + cadence - min(_PASS_START_SLACK, cadence / 10)
    if answer.liveness is not PostingLiveness.UNKNOWN:
        return ceiling
    backoff = timedelta(hours=settings.posting_check_retry_hours) * max(1, failures)
    return min(answer.observed_at + backoff, ceiling)


def apply_answer(
    row: PostingCheck, answer: PostingAnswer, settings: Settings, *, pass_began: datetime
) -> None:
    """Write one answer into the posting's row.

    An answer we did not get records the failure and moves the next ask, and
    leaves the streak exactly as it was: UNKNOWN is a fact about us, and a
    streak is what a closing would rest on. A LISTED answer ends a streak,
    which is how a posting that came back is not closed by a stale one.
    """
    row.checked_at = answer.observed_at
    row.evidence = answer.evidence.value
    if answer.liveness is PostingLiveness.UNKNOWN:
        row.failures += 1
        # The liveness column keeps the last thing we established, so a row
        # never reads as "gone" because an ask failed.
        row.liveness = row.liveness or PostingLiveness.UNKNOWN.value
    else:
        row.failures = 0
        row.liveness = answer.liveness.value
        if answer.liveness is PostingLiveness.GONE:
            row.gone_streak += 1
            row.gone_since = row.gone_since or answer.observed_at
        else:
            row.gone_streak = 0
            row.gone_since = None
    row.next_due_at = _next_due(answer, row.failures, settings, pass_began=pass_began)


async def sweep_postings(
    session: AsyncSession, *, limit: int | None = None, now: datetime | None = None
) -> dict[str, int]:
    """Ask about the due tracked postings, committing each row on its own.

    Answers nothing about any posting's status. The counts it returns are the
    measurement this stage exists for: how many postings a provider says are
    gone while the roster still has them open, and how many of those sit at a
    company no listing read reaches at all.
    """
    settings = get_settings()
    budget = settings.posting_checks_per_run if limit is None else limit
    counts = {
        "asked": 0,
        "listed": 0,
        "gone": 0,
        "unknown": 0,
        "unanswered": 0,
        "gone_while_open": 0,
        "gone_off_roster": 0,
    }
    if budget <= 0:
        return counts
    began = now or datetime.now(UTC)
    due = await due_postings(session, limit=budget, now=began)
    if not due:
        return counts
    targets = await _targets(session)
    by_company: dict[str, list[DuePosting]] = defaultdict(list)
    for item in due:
        by_company[item.company].append(item)
    # Nothing is held across the asks below (see the module docstring).
    await session.commit()
    # One pacer and one breaker per host for the whole sweep, as the scans and
    # the page drain: a streak of failures at one provider stops the sweep
    # asking it instead of spending every posting's retries on it.
    limiter_pool, breaker_pool = RateLimiterPool(), BreakerPool()
    for company, items in by_company.items():
        target = targets.get(company)
        if target is None:
            counts["unanswered"] += len(items)
            continue
        # The rows were selected against an earlier read of the targets, so a
        # company rebound or moved since then is caught here rather than asked
        # with an id its new route never issued. The query's own guards keep
        # such a posting out of the budget in the ordinary case; this is the
        # race, and the resolution a query cannot do (`_board_of`).
        board = _board_of(target)
        asking = [item for item in items if _asks_for(item, target, board)]
        counts["unanswered"] += len(items) - len(asking)
        items = asking
        if not items:
            continue
        answers = await _ask(
            target,
            [CheckRequest(job_id=item.job_id, posting_id=item.posting_id) for item in items],
            limiter_pool=limiter_pool,
            breaker_pool=breaker_pool,
        )
        asked_at = datetime.now(UTC)
        for item in items:
            answer = answers.get(item.job_id)
            if answer is None:
                # The company was asked and this posting was not among the
                # answers (a whole batch that failed, or a provider that left
                # it out). Recorded as an answer we did not get, so the row
                # backs off: without it a provider having a bad day would take
                # the whole budget on the same postings every pass.
                counts["unanswered"] += 1
                answer = PostingAnswer.unknown(asked_at)
            else:
                counts["asked"] += 1
                counts[answer.liveness.value] += 1
                if answer.liveness is PostingLiveness.GONE and item.status == "open":
                    counts["gone_while_open"] += 1
                    if not item.on_roster:
                        counts["gone_off_roster"] += 1
            row = await session.get(PostingCheck, item.job_id, with_for_update=True)
            if row is None:
                row = PostingCheck(
                    job_id=item.job_id,
                    provider=item.provider,
                    liveness=PostingLiveness.UNKNOWN.value,
                    evidence=CheckEvidence.NO_ANSWER.value,
                    checked_at=answer.observed_at,
                    next_due_at=answer.observed_at,
                    # Written before the row is flushed, so the column
                    # defaults have not run: `apply_answer` counts from here.
                    gone_streak=0,
                    failures=0,
                )
                session.add(row)
            elif row.provider != item.provider:
                # The posting is answered for by a different source than the
                # one its record was built from (a rebinding). A streak is one
                # provider's evidence about one route: it does not carry over,
                # and leaving it would also misattribute the measurement. The
                # last liveness goes too, so an answer the new source did not
                # give is not reported under its name.
                row.provider = item.provider
                row.gone_streak, row.gone_since, row.failures = 0, None, 0
                row.liveness = PostingLiveness.UNKNOWN.value
            apply_answer(row, answer, settings, pass_began=began)
            await session.commit()
    logger.info("posting checks: %s", counts)
    return counts
