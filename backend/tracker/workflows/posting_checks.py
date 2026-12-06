"""Ask each posting the person tracks whether its provider still has it.

The roster reads a company's whole listing once a day, and a closing needs two
complete listings `closure_second_miss_min_hours` apart, so a posting that came
down is noticed between twenty and forty-eight hours later, and later still
when a scan fails: a failed listing read resets the miss count, so two further
complete readings have to miss the posting. The postings a person is actually
working on are few, and three providers answer about a single posting
directly, so those can be asked about several times a day for a fraction of a
listing read.

This pass asks, records the answer, and, once two answers from two different
sweeps agree that a posting is gone, acts on the claim. The claim never closes
a posting that a complete listing can speak for: it asks the scheduler to read
that company's listing next, and `close_missing` behind `scan_may_close`, the
one authority over a listing's postings, closes it. Only where no complete
listing reaches the posting (a company the person does not follow, a board
whose binding has not earned authority to close, a posting the binding does
not own) does the sweep close it itself, on the provider's own word
(`ClosureBasis.PROVIDER_STATED_NOT_LISTED`, `repo.close_provider_stated`).
Either way the person is told as a scan's closing tells them.

A provider's bad few hours must never reach the person as a closing, so the
safety rules are separate functions, each of which stops a claim alone:
nothing is acted on before it is settled (`is_settled`: two answers, two
sweeps, `posting_check_settle_hours` apart), a provider whose tracked postings
mostly answer gone at once is a provider's bad hour (`burst_providers`), a
company whose own board is flagged gone, empty or stale concludes nothing
(`flagged_companies`), and an answer we did not get never counts
(`apply_answer`). A withheld answer leaves the streak as it was.

The closed ladder keeps the sweep from asking forever. A posting leaves the
queue when its ladder ends: closed by the sweep, or closed by the roster and
the provider agrees. A closed posting whose provider still lists it is never
reopened by this pass; its company is queued for a listing read, the only
authority that may reopen. Nothing is asked about a closed posting two weeks
after it closed, nor about a claim no listing has answered two weeks after it
began.

The queue is the person's tracked postings (`notifications/tracked`), not the
follow roster. A posting at a company they no longer follow is in it: nothing
else reads that posting at all, which is the worst form of a role's state
going stale, and it is the person's own tracked role. The source policy still
decides every ask (`collection_access`), so a walled provider is asked only
with the user's consent and a denied one never.

Transactions: as the posting-page drain, no ask holds one. The due rows are
selected, the transaction ends, each company is asked, and each posting's row
is written and committed on its own, once the pass-wide rules have seen every
answer. A closing is committed with its notification, so one never exists
without the other.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.config import Settings, get_settings
from tracker.connectors import (
    ADAPTER_REGISTRY,
    BaseAdapter,
    BreakerPool,
    RateLimiterPool,
    build_adapter,
)
from tracker.db.binding import get_active_binding, resolve_closure_scope
from tracker.db.models import Job, PostingCheck, TrackedCompany
from tracker.db.queries.binding_attention import (
    OUTAGE_MIN,
    attention_item,
    flagged,
    followed_bindings,
)
from tracker.db.repo import close_provider_stated
from tracker.notifications.store import notify_closings
from tracker.notifications.tracked import tracked_job_ids
from tracker.schema import (
    CheckEvidence,
    CheckRequest,
    PostingAnswer,
    PostingLiveness,
    SettledClaim,
)
from tracker.source_policy import collection_access, scanned_automatically
from tracker.workflows.scheduler import queue_manual_reconciliation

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


#: How a posting's ladder ended (`PostingCheck.settled_as`).
SETTLED_CLOSED = "closed"
SETTLED_AGREED = "agreed"
SETTLED_LAPSED = "lapsed"


def _horizon() -> timedelta:
    return timedelta(days=get_settings().posting_check_horizon_days)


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
                # The ladder: a posting whose ladder ended is not asked again,
                # unless a listing has since reopened it, which starts it over.
                # A lapsed claim stays out whatever the posting does next.
                or_(
                    PostingCheck.settled_at.is_(None),
                    and_(Job.status == "open", PostingCheck.settled_as != SETTLED_LAPSED),
                ),
                # Nothing is asked about a closing after the horizon.
                or_(
                    Job.status != "closed",
                    Job.closed_at.is_(None),
                    Job.closed_at > at - _horizon(),
                ),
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
    row: PostingCheck,
    answer: PostingAnswer,
    settings: Settings,
    *,
    pass_began: datetime,
    withheld: bool = False,
) -> None:
    """Write one answer into the posting's row.

    An answer we did not get records the failure and moves the next ask, and
    leaves the streak exactly as it was: UNKNOWN is a fact about us, and a
    streak is what a closing would rest on. A LISTED answer ends a streak,
    which is how a posting that came back is not closed by a stale one.

    A `withheld` answer is a GONE one the pass-wide rules refuse to count (a
    provider-wide burst, a company whose own board is flagged): it moves the
    posting's next ask and leaves the streak, the liveness and the failures as
    they were, so it is neither a step toward a closing nor a failure.
    """
    row.checked_at = answer.observed_at
    if withheld:
        row.evidence = CheckEvidence.NO_ANSWER.value
        row.next_due_at = _next_due(answer, row.failures, settings, pass_began=pass_began)
        return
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


# --------------------------------------------------------------------------- #
# The safety rules. Each stops a claim by itself, so each is a function that is
# tested on its own, and the sweep composes them.
# --------------------------------------------------------------------------- #


def is_settled(
    *, streak: int, first_gone_at: datetime | None, last_gone_at: datetime, settings: Settings
) -> bool:
    """Whether the gone answers say it twice, from two different sweeps.

    One answer is a counter and nothing more. Two settle only when they are at
    least `posting_check_settle_hours` apart, which is longer than a provider's
    bad few hours: a posting is asked once per sweep, so a streak of two is two
    sweeps, and the gap is what keeps two sweeps run close together from being
    one stretch of one outage. A pass that began a few minutes short of the
    gap waits for the next one.
    """
    if streak < 2 or first_gone_at is None:
        return False
    return last_gone_at - first_gone_at >= timedelta(hours=settings.posting_check_settle_hours)


def burst_providers(answers: Iterable[tuple[str, bool]]) -> frozenset[str]:
    """The providers whose answers this pass are a provider's bad hour.

    From (provider, gone) for each posting a provider answered (listed or
    gone, never unknown) that the roster still calls open: a provider that
    answers gone for `OUTAGE_MIN` or more of them, and for at least half, is
    more likely failing than the employer closing that many tracked roles on
    one day, as `binding_attention._burst` reads a run of missing boards. The
    pass then concludes nothing for that provider: its gone answers are
    withheld (`apply_answer`), so no streak moves.
    """
    answered: Counter[str] = Counter()
    gone: Counter[str] = Counter()
    for provider, is_gone in answers:
        answered[provider] += 1
        gone[provider] += is_gone
    return frozenset(p for p, n in gone.items() if n >= OUTAGE_MIN and 2 * n >= answered[p])


async def flagged_companies(session: AsyncSession, now: datetime) -> frozenset[str]:
    """The followed companies whose own board is in trouble: its address gone,
    its listing proven empty, or no full read for `coverage_stale_after_days`.
    What a provider says about a posting of such a company is as likely to be
    the trouble as the posting, so the pass concludes nothing for it. A company
    the person does not follow has no board to be flagged and is never here."""
    stale_after = timedelta(days=get_settings().coverage_stale_after_days)
    rows = await followed_bindings(session, automatic=scanned_automatically)
    return frozenset(
        row.company_slug for row in rows if flagged(attention_item(row, now, stale_after=stale_after))
    )


class Route(str, Enum):
    """What a settled claim does: ask the listing, close, or wait."""

    #: A complete listing can speak for the posting: ask the scheduler for that
    #: company's read, and let the single authority close.
    ESCALATE = "escalate"
    #: No complete listing reaches the posting.
    CLOSE = "close"
    #: The company is mid-change (a binding being reconciled): conclude nothing.
    HOLD = "hold"


async def route_claim(session: AsyncSession, job: Job, *, on_roster: bool) -> Route:
    """Where a settled claim about `job` goes.

    A listing speaks for a posting only through a stable binding that has
    earned closure authority and owns the posting (`resolve_closure_scope`,
    the scope `close_missing` is held to). A company outside the roster is read
    by nothing. Everything else, a binding withheld from closing or a posting
    another binding owns, is a posting no complete listing reaches.
    """
    if not on_roster:
        return Route.CLOSE
    binding = await get_active_binding(session, job.company)
    if binding is None:
        # No binding row: the listing closes company-wide.
        return Route.ESCALATE
    if binding.status != "stable":
        return Route.HOLD
    if not binding.may_close:
        return Route.CLOSE
    scope = await resolve_closure_scope(
        session, job.company, open_jobs=[job], listing_is_authoritative=True
    )
    return Route.ESCALATE if scope.may_close and job.id in scope.closable_job_ids else Route.CLOSE


async def listing_reads(session: AsyncSession, job: Job, *, on_roster: bool) -> bool:
    """Whether a listing read of the company can reopen this posting.

    Reopening needs only a listing that sees the posting, not the authority to
    close by absence, so a stable binding withheld from closing still counts.
    A company outside the roster and a binding being reconciled are not read.
    """
    if not on_roster:
        return False
    binding = await get_active_binding(session, job.company)
    return binding is None or binding.status == "stable"


@dataclass
class Answered:
    """One posting's answer as the pass wrote it, with the streak it left."""

    item: DuePosting
    answer: PostingAnswer
    streak: int
    first_gone_at: datetime | None


async def _may_ask_again(session: AsyncSession, company: str, now: datetime, window: timedelta) -> bool:
    """Whether the company's listing may be asked for again: not while any of
    its postings was escalated inside the window, so a board is read once per
    closing window however its postings settle across passes."""
    latest = await session.scalar(
        select(func.max(PostingCheck.escalated_at))
        .join(Job, Job.id == PostingCheck.job_id)
        .where(Job.company == company)
    )
    return latest is None or now - latest >= window


def _settle(row: PostingCheck, how: str, at: datetime) -> None:
    row.settled_at = at
    row.settled_as = how


async def conclude_claims(
    session: AsyncSession, answered: list[Answered], settings: Settings, *, now: datetime
) -> dict[str, int]:
    """Act on this pass's answers, one posting at a time, each committed alone.

    The ladder: a posting the roster closed whose provider agrees leaves the
    queue; a claim that two sweeps settled closes (where no listing reaches the
    posting) or asks for the company's listing (where one does), at most once
    per company; a closed posting the provider still lists is never reopened
    here and its company is queued for a listing read; a claim two weeks old
    that no listing answered is left alone. Nothing here runs for an answer
    the pass withheld or did not get.
    """
    counts = {"settled_closed": 0, "agreed": 0, "held": 0, "escalated": 0}
    wanting: dict[str, list[int]] = defaultdict(list)
    re_ask = timedelta(hours=settings.closure_second_miss_min_hours)
    for entry in answered:
        job_id = entry.item.job_id
        job = await session.get(Job, job_id, with_for_update=True, populate_existing=True)
        row = await session.get(PostingCheck, job_id, with_for_update=True)
        if job is None or row is None:
            continue
        gone = entry.answer.liveness is PostingLiveness.GONE
        if job.status == "closed":
            if gone:
                _settle(row, SETTLED_AGREED, now)
                counts["agreed"] += 1
            elif await listing_reads(session, job, on_roster=entry.item.on_roster):
                if await _may_ask_again(session, job.company, now, re_ask):
                    wanting[job.company].append(job_id)
            await session.commit()
            continue
        # Decided from the locked row, not the snapshot the sweep took: another
        # sweep may have recorded a later answer since.
        first = row.gone_since
        if job.status != "open" or not gone or first is None or row.liveness != PostingLiveness.GONE.value:
            continue
        if not is_settled(
            streak=row.gone_streak, first_gone_at=first, last_gone_at=entry.answer.observed_at, settings=settings
        ):
            continue
        route = await route_claim(session, job, on_roster=entry.item.on_roster)
        if route is Route.ESCALATE:
            if await _may_ask_again(session, job.company, now, re_ask):
                wanting[job.company].append(job_id)
        elif route is Route.HOLD or (job.last_seen is not None and job.last_seen > first):
            # A listing saw the posting after the provider first said it was
            # gone: the two disagree, and a closing needs one of them to be
            # wrong in the person's disfavour.
            counts["held"] += 1
        else:
            claim = SettledClaim(
                job_id=job_id,
                provider=entry.item.provider,
                evidence=entry.answer.evidence,
                first_gone_at=first,
                last_gone_at=entry.answer.observed_at,
                answers=row.gone_streak,
            )
            event = await close_provider_stated(session, job, claim)
            if event is not None:
                await notify_closings(session, [event.id])
                _settle(row, SETTLED_CLOSED, now)
                counts["settled_closed"] += 1
        await session.commit()
    if wanting:
        # One request per company per pass, however many of its postings
        # settled: a board is never read twice for the same reason.
        queued = await queue_manual_reconciliation(session, sorted(wanting), now=now)
        for company in queued:
            for job_id in wanting[company]:
                row = await session.get(PostingCheck, job_id, with_for_update=True)
                if row is not None:
                    row.escalated_at = now
            counts["escalated"] += 1
        await session.commit()
    return counts


async def sweep_postings(
    session: AsyncSession, *, limit: int | None = None, now: datetime | None = None
) -> dict[str, int]:
    """Ask about the due tracked postings, then conclude what two answers say.

    Every company is asked first and the rules that need the whole pass (a
    provider-wide burst, a flagged board) judge the answers together, so a
    provider's bad hour is seen before one of its answers is written. Each
    posting's row is then written and committed on its own.

    The counts it returns include the measurement the sweep began with: how
    many postings a provider says are gone while the roster still has them
    open, and how many of those sit at a company no listing read reaches.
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
        "withheld": 0,
        "settled_closed": 0,
        "agreed": 0,
        "lapsed": 0,
        "held": 0,
        "escalated": 0,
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
    flagged_boards = await flagged_companies(session, began)
    # Nothing is held across the asks below (see the module docstring).
    await session.commit()
    # One pacer and one breaker per host for the whole sweep, as the scans and
    # the page drain: a streak of failures at one provider stops the sweep
    # asking it instead of spending every posting's retries on it.
    limiter_pool, breaker_pool = RateLimiterPool(), BreakerPool()
    replies: list[tuple[DuePosting, PostingAnswer | None]] = []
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
        replies.extend((item, answers.get(item.job_id)) for item in items)
    burst = burst_providers(
        (item.provider, answer.liveness is PostingLiveness.GONE)
        for item, answer in replies
        if answer is not None and answer.liveness is not PostingLiveness.UNKNOWN and item.status == "open"
    )
    if burst:
        logger.warning("posting checks: %s answered gone in a burst; none counted", sorted(burst))
    asked_at = datetime.now(UTC)
    answered: list[Answered] = []
    for item, answer in replies:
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
        withheld = answer.liveness is PostingLiveness.GONE and (
            item.provider in burst or item.company in flagged_boards
        )
        counts["withheld"] += withheld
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
        if row.settled_at is not None and item.status == "open":
            # A listing reopened a posting this pass had finished with: its
            # ladder starts over, and the old streak says nothing about it.
            row.settled_at = row.settled_as = row.escalated_at = None
            row.gone_streak, row.gone_since = 0, None
        apply_answer(row, answer, settings, pass_began=began, withheld=withheld)
        lapsed = (
            item.status == "open"
            and row.gone_since is not None
            and began - row.gone_since >= timedelta(days=settings.posting_check_horizon_days)
        )
        if lapsed:
            # A claim no listing answered for two weeks is left alone, whatever
            # the latest answer was: the horizon is about the claim's age, and
            # a failed ask is not evidence either way.
            _settle(row, SETTLED_LAPSED, began)
            counts["lapsed"] += 1
        # Read before the commit expires the row.
        standing = Answered(item, answer, row.gone_streak, row.gone_since)
        await session.commit()
        if not lapsed and not withheld and answer.liveness is not PostingLiveness.UNKNOWN:
            answered.append(standing)
    counts.update(await conclude_claims(session, answered, settings, now=began))
    logger.info("posting checks: %s", counts)
    return counts
