"""Ask each posting the person tracks whether its provider still has it.

The roster reads a company's whole listing once a day, and a closing needs two
complete listings `closure_second_miss_min_hours` apart, so a posting that came
down is noticed between twenty and forty-eight hours later, and later still
when a scan fails: a failed listing read resets the miss count, so two further
complete readings have to miss the posting. The postings a person is actually
working on are few, and several providers answer about a single posting
directly, so those can be asked about several times a day for a fraction of a
listing read.

This pass asks, records the answer, and, once two answers from two different
sweeps agree that a posting is gone, acts on the claim. The claim never closes
a posting that a complete listing can speak for: it asks the scheduler to read
that company's listing next, and `close_missing` behind `scan_may_close`, the
one authority over a listing's postings, closes it. Only where no complete
listing reaches the posting (a company the person does not follow, a board
whose binding has not earned authority to close, a posting the binding does
not own, a posting outside the places a per-place listing asks about) does the
sweep close it itself, on the provider's own word
(`ClosureBasis.PROVIDER_STATED_NOT_LISTED`, `repo.close_provider_stated`).
Either way the person is told as a scan's closing tells them.

A provider's bad few hours must never reach the person as a closing, so the
safety rules are separate functions, each of which stops a claim alone:
nothing is acted on before it is settled (`is_settled`: two answers, two
sweeps, `posting_check_settle_hours` apart), a provider whose tracked postings
mostly answer gone at once is a provider's bad hour (`burst_providers`), a
company whose own board is flagged gone, empty or stale concludes nothing
(`flagged_companies`), and an answer we did not get never counts
(`apply_answer`). A withheld answer leaves the streak as it was; a burst
withholds a posting's answers only for `posting_check_burst_hours`, so a
provider that keeps answering gone is believed (`burst_expired`).

The closed ladder keeps the sweep from asking forever. A posting leaves the
queue when its ladder ends: closed by the roster and the provider agrees, or
a claim no listing has answered for two weeks. A posting the sweep itself
closed is asked about until two weeks after it closed, because it rests on one
provider's word: the same provider serving it again reopens it
(`repo.reopen_contradicted`). A posting a listing closed whose provider still
lists it is never reopened by this pass; its company is queued for a listing
read, the only authority that may reopen it.

The queue is the person's tracked postings (`notifications/tracked`), not the
follow roster. A posting at a company they no longer follow is in it: nothing
else reads that posting at all, which is the worst form of a role's state
going stale, and it is the person's own tracked role. The source policy still
decides every ask (`collection_access`), so a walled provider is asked only
with the user's consent and a denied one never.

Transactions: as the posting-page drain, no ask holds one. The due rows are
selected, the transaction ends, each company is asked, and its answers are
written and committed as they arrive. The conclusions are committed one
posting at a time, and a closing with its notification, so one never exists
without the other.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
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
from tracker.connectors.listing import location_manifest, planned_places
from tracker.db.binding import get_active_binding, resolve_closure_scope
from tracker.db.models import Job, PostingCheck, TrackedCompany
from tracker.db.queries.binding_attention import (
    attention_item,
    flagged,
    followed_bindings,
    is_outage_share,
)
from tracker.db.queries.companies import display_names
from tracker.db.repo import close_provider_stated, reopen_contradicted
from tracker.lineage.moved import LeftBehind, load_left_behind
from tracker.notifications.store import notify_sweep_events
from tracker.notifications.tracked import tracked_job_ids
from tracker.provider_pacing import WATCH_LANE
from tracker.schema import (
    CheckEvidence,
    CheckRequest,
    ClosureBasis,
    PostingAnswer,
    PostingLiveness,
    SettledClaim,
)
from tracker.source_policy import collection_access, scanned_automatically
from tracker.workflows.scheduler import queue_manual_reconciliation
from tracker.workflows.scope_filter import (
    PicksCollectionFilter,
    ScopeFilter,
    listing_places,
    load_picks_collection_filter,
    load_scope_filter,
    picks_for,
)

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


def _horizon(settings: Settings) -> timedelta:
    """How long after a closing, or after a claim began, nothing is asked."""
    return timedelta(days=settings.posting_check_horizon_days)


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
    #: The employer's own label for the job, where the listing recorded one.
    requisition: str | None = None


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
    settings = get_settings()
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
                Job.source_facts["requisition_label"].astext,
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
                # A lapsed claim stays out whatever the posting does next. A
                # posting the sweep itself closed stays in until the horizon:
                # its closing rests on one provider's word, so the same
                # provider's next live answer is the one thing that undoes it.
                or_(
                    PostingCheck.settled_at.is_(None),
                    and_(Job.status == "open", PostingCheck.settled_as != SETTLED_LAPSED),
                    and_(Job.status == "closed", PostingCheck.settled_as == SETTLED_CLOSED),
                ),
                # Nothing is asked about a closing after the horizon.
                or_(
                    Job.status != "closed",
                    Job.closed_at.is_(None),
                    Job.closed_at > at - _horizon(settings),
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
            requisition=requisition,
        )
        for job_id, company, posting_id, provider, tenant, status, enabled, company_status, _, requisition in (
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
    raises: an exception that reaches here (a body we could not read, a route
    the adapter does not survive) is an answer we did not get, which is UNKNOWN
    for every posting of the batch and touches no streak.

    The pacer's own two refusals do not reach here. An open circuit and a
    passed deadline end the read inside the adapter
    (`BaseAdapter.check_one_by_one`), which answers with what it had already
    collected and leaves the postings it never sent for out: a company with
    fifteen tracked postings whose circuit opens on the twelfth keeps eleven
    provider answers instead of throwing them away and asking again next pass.
    """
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
    they were, so it is neither a step toward a closing nor a failure. Its
    evidence says so (`CheckEvidence.WITHHELD`): the provider answered, which
    is not what a missing answer is.
    """
    row.checked_at = answer.observed_at
    if withheld:
        row.evidence = CheckEvidence.WITHHELD.value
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
    return frozenset(p for p, n in gone.items() if is_outage_share(n, answered[p]))


def burst_expired(since: datetime | None, at: datetime, settings: Settings) -> bool:
    """Whether a posting's gone answers have been held back by a burst for
    longer than an outage lasts (`posting_check_burst_hours`).

    A provider's bad hour ends; a provider that answers gone for the same
    posting after two days is not having one, and a person who tracks exactly
    the postings an employer filled in one week (five of five gone, every
    pass) would otherwise read them as open for ever. From then on the answers
    count like any other, and a LISTED answer or a pass with no burst starts
    the clock over (`sweep_postings`).
    """
    return since is not None and at - since >= timedelta(hours=settings.posting_check_burst_hours)


def is_withheld(
    *, in_burst: bool, flagged: bool, held_since: datetime | None, at: datetime, settings: Settings
) -> bool:
    """Whether a GONE answer is refused: its company's own board is flagged, or
    its provider is in a burst that has not outlasted an outage."""
    return flagged or (in_burst and not burst_expired(held_since, at, settings))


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


@dataclass(frozen=True)
class _Binding:
    status: str
    may_close: bool


class _Bindings:
    """Each company's active binding, read once for the pass: what routing a
    claim and asking for a listing read both need of it."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._memo: dict[str, _Binding | None] = {}

    async def of(self, company: str) -> _Binding | None:
        if company not in self._memo:
            binding = await get_active_binding(self._session, company)
            self._memo[company] = None if binding is None else _Binding(binding.status, binding.may_close)
        return self._memo[company]


@dataclass(frozen=True)
class _Places:
    """The scope a listing read is configured with, read once for the pass and
    before any posting is locked. With a provider's manifest it says which
    places that company's next listing asks about: the rule the read itself
    runs (`listing_places`, `picks_for`, `planned_places`), so a claim is
    routed by what `close_missing` will be held to."""

    board: ScopeFilter | None = None
    picks: PicksCollectionFilter | None = None
    left_behind: Mapping[str, LeftBehind] = field(default_factory=dict)

    @classmethod
    async def load(cls, session: AsyncSession, providers: Iterable[str]) -> _Places:
        """Read only when one of `providers` lists by place: a source that
        lists its whole board needs no scope to know what it reaches."""
        if all(location_manifest(provider) is None for provider in providers):
            return cls()
        board = await load_scope_filter(session)
        return cls(
            board, await load_picks_collection_filter(session, board),
            await load_left_behind(session, await tracked_job_ids(session)),
        )

    def of(self, company: str, provider: str) -> list[str] | None:
        """The location groups the company's listing is asked about, or None
        when it lists the whole board."""
        manifest = location_manifest(provider)
        if manifest is None:
            return None
        if self.board is None:
            raise LookupError(f"the pass's scope was not read for {provider}, which lists by place")
        return planned_places(manifest, listing_places(
            self.board, picks_for(self.picks, company), self.left_behind.get(company, LeftBehind()),
        ))


async def route_claim(
    session: AsyncSession,
    job: Job,
    *,
    on_roster: bool,
    bindings: _Bindings,
    queried_places: list[str] | None,
) -> Route:
    """Where a settled claim about `job` goes.

    A listing speaks for a posting only through a stable binding that has
    earned closure authority, or no binding at all, that owns the posting, and
    only where it reaches it: `resolve_closure_scope` with `queried_places`,
    the places the company's listing asks about (None for a whole board), is
    the scope `close_missing` is held to. A company outside the roster is read
    by nothing. Everything else, a binding withheld from closing, a posting
    another binding owns or one outside the places a per-place listing asks
    about, is a posting no complete listing reaches.
    """
    if not on_roster:
        return Route.CLOSE
    binding = await bindings.of(job.company)
    if binding is not None:
        if binding.status != "stable":
            return Route.HOLD
        if not binding.may_close:
            return Route.CLOSE
    scope = await resolve_closure_scope(
        session,
        job.company,
        open_jobs=[job],
        listing_is_authoritative=True,
        queried_places=queried_places,
    )
    return Route.ESCALATE if scope.may_close and job.id in scope.closable_job_ids else Route.CLOSE


async def listing_reads(job: Job, *, on_roster: bool, bindings: _Bindings) -> bool:
    """Whether a listing read of the company can reopen this posting.

    Reopening needs only a listing that sees the posting, not the authority to
    close by absence, so a stable binding withheld from closing still counts.
    A company outside the roster and a binding being reconciled are not read.
    """
    if not on_roster:
        return False
    binding = await bindings.of(job.company)
    return binding is None or binding.status == "stable"


@dataclass(frozen=True)
class Answered:
    """One posting's answer the pass counted, for `conclude_claims` to act on."""

    item: DuePosting
    answer: PostingAnswer


def _settle(row: PostingCheck, how: str, at: datetime) -> None:
    row.settled_at = at
    row.settled_as = how


def _restart(row: PostingCheck) -> None:
    """Start a posting's ladder over: what a reopened posting begins with."""
    row.settled_at = row.settled_as = row.escalated_at = row.withheld_since = None
    row.gone_streak, row.gone_since = 0, None


class _Conclusion:
    """One conclusion pass: what it reads once instead of per posting, and what
    it has decided so far."""

    def __init__(self, session: AsyncSession, settings: Settings, now: datetime, places: _Places) -> None:
        self.session = session
        self.settings = settings
        self.now = now
        self.counts = {"settled_closed": 0, "agreed": 0, "reopened": 0, "held": 0, "escalated": 0, "declined": 0}
        #: company -> the postings whose settled claim wants its listing read.
        self.wanting: dict[str, list[int]] = defaultdict(list)
        self.bindings = _Bindings(session)
        self.places = places
        self._may_ask: dict[str, bool] = {}
        self._tracked: set[int] | None = None
        self._names: dict[str, str] | None = None

    async def may_ask_again(self, company: str) -> bool:
        """Whether the company's listing may be asked for again: not while any
        of its postings was escalated inside the window, so a board is read
        once per closing window however its postings settle across passes."""
        if company not in self._may_ask:
            latest = await self.session.scalar(
                select(func.max(PostingCheck.escalated_at))
                .join(Job, Job.id == PostingCheck.job_id)
                .where(Job.company == company)
            )
            window = timedelta(hours=self.settings.closure_second_miss_min_hours)
            self._may_ask[company] = latest is None or self.now - latest >= window
        return self._may_ask[company]

    async def want_listing(self, job: Job) -> None:
        if await self.may_ask_again(job.company):
            self.wanting[job.company].append(job.id)

    async def notify(self, event_id: int) -> None:
        if self._tracked is None or self._names is None:
            self._tracked = await tracked_job_ids(self.session)
            self._names = await display_names(self.session)
        await notify_sweep_events(self.session, [event_id], tracked=self._tracked, names=self._names)

    async def conclude(self, entry: Answered) -> None:
        """Act on one posting's answer, from the posting and the row as they are
        now (locked), not the snapshot the sweep took: another sweep may have
        recorded a later answer since. Commits nothing; the caller does."""
        item, answer = entry.item, entry.answer
        job = await self.session.get(Job, item.job_id, with_for_update=True, populate_existing=True)
        row = await self.session.get(PostingCheck, item.job_id, with_for_update=True, populate_existing=True)
        if job is None or row is None:
            return
        gone = answer.liveness is PostingLiveness.GONE
        if job.status == "closed":
            await self._closed(job, row, entry, gone=gone)
            return
        first = row.gone_since
        if job.status != "open" or not gone or first is None or row.liveness != PostingLiveness.GONE.value:
            return
        if not is_settled(
            streak=row.gone_streak, first_gone_at=first, last_gone_at=answer.observed_at, settings=self.settings
        ):
            return
        route = await self.route(job, item)
        if route is Route.ESCALATE:
            await self.want_listing(job)
        elif route is Route.HOLD or (job.last_seen is not None and job.last_seen > first):
            # A binding being reconciled, or a listing that saw the posting
            # after the provider first said it was gone: the two disagree, and
            # a closing needs one of them to be wrong in the person's disfavour.
            self.counts["held"] += 1
        else:
            claim = SettledClaim(
                job_id=job.id,
                provider=item.provider,
                evidence=answer.evidence,
                first_gone_at=first,
                last_gone_at=answer.observed_at,
                answers=row.gone_streak,
            )
            event = await close_provider_stated(self.session, job, claim)
            if event is not None:
                await self.notify(event.id)
                _settle(row, SETTLED_CLOSED, self.now)
                self.counts["settled_closed"] += 1

    async def route(self, job: Job, item: DuePosting) -> Route:
        """`route_claim` on the pass's scope, and, before a closing at a source
        that lists by place, on the scope as it is now: the pass read it before
        locking anything, and a place the person added since could put the
        posting back in its listing's reach. That listing then decides."""
        route = await route_claim(
            self.session,
            job,
            on_roster=item.on_roster,
            bindings=self.bindings,
            queried_places=self.places.of(job.company, item.provider),
        )
        if route is not Route.CLOSE or location_manifest(item.provider) is None:
            return route
        self.places = await _Places.load(self.session, [item.provider])
        return await route_claim(
            self.session,
            job,
            on_roster=item.on_roster,
            bindings=self.bindings,
            queried_places=self.places.of(job.company, item.provider),
        )

    async def _closed(self, job: Job, row: PostingCheck, entry: Answered, *, gone: bool) -> None:
        if row.settled_as == SETTLED_CLOSED and job.closure_basis == ClosureBasis.PROVIDER_STATED_NOT_LISTED.value:
            # The sweep's own closing, on one provider's word. The same provider
            # serving the posting again undoes it, wherever the company is read
            # by a listing or not; a gone answer repeats what it rested on and
            # changes nothing.
            if not gone:
                event = await reopen_contradicted(
                    self.session, job, evidence=entry.answer.evidence, observed_at=entry.answer.observed_at
                )
                if event is not None:
                    await self.notify(event.id)
                    _restart(row)
                    self.counts["reopened"] += 1
            return
        if gone:
            _settle(row, SETTLED_AGREED, self.now)
            self.counts["agreed"] += 1
        elif await listing_reads(job, on_roster=entry.item.on_roster, bindings=self.bindings):
            await self.want_listing(job)

    async def ask_listings(self) -> None:
        """One request per company per pass, however many of its postings
        settled: a board is never read twice for the same reason. A company the
        scheduler declines (its provider paused or denied) is counted apart and
        not stamped, so the request is made again as soon as it can be."""
        if not self.wanting:
            return
        queued = set(await queue_manual_reconciliation(self.session, sorted(self.wanting), now=self.now))
        for company, job_ids in self.wanting.items():
            if company not in queued:
                self.counts["declined"] += 1
                logger.warning("posting checks: the listing of %s was not queued; its claims wait", company)
                continue
            for job_id in job_ids:
                row = await self.session.get(PostingCheck, job_id, with_for_update=True, populate_existing=True)
                if row is not None:
                    row.escalated_at = self.now
            self.counts["escalated"] += 1
        await self.session.commit()


async def conclude_claims(
    session: AsyncSession, answered: list[Answered], settings: Settings, *, now: datetime
) -> dict[str, int]:
    """Act on this pass's answers, one posting at a time, each committed alone.

    The ladder: a posting the roster closed whose provider agrees leaves the
    queue; a claim that two sweeps settled closes (where no listing reaches the
    posting) or asks for the company's listing (where one does), at most once
    per company; a posting the sweep closed that its provider serves again is
    reopened; a closed posting the provider still lists is otherwise never
    reopened here and its company is queued for a listing read. Nothing here
    runs for an answer the pass withheld or did not get.

    Every path out of a posting commits, so no row lock outlives its posting.
    """
    places = await _Places.load(session, {entry.item.provider for entry in answered})
    conclusion = _Conclusion(session, settings, now, places)
    for entry in answered:
        await conclusion.conclude(entry)
        await session.commit()
    await conclusion.ask_listings()
    return conclusion.counts


async def _row_for(session: AsyncSession, item: DuePosting, answer: PostingAnswer) -> PostingCheck:
    """The posting's row, locked: made if it has none, and brought into line
    with what the posting is now."""
    row = await session.get(PostingCheck, item.job_id, with_for_update=True, populate_existing=True)
    if row is None:
        row = PostingCheck(
            job_id=item.job_id,
            provider=item.provider,
            liveness=PostingLiveness.UNKNOWN.value,
            evidence=CheckEvidence.NO_ANSWER.value,
            checked_at=answer.observed_at,
            next_due_at=answer.observed_at,
            # Written before the row is flushed, so the column defaults have
            # not run: `apply_answer` counts from here.
            gone_streak=0,
            failures=0,
        )
        session.add(row)
    elif row.provider != item.provider:
        # The posting is answered for by a different source than the one its
        # record was built from (a rebinding). A streak is one provider's
        # evidence about one route: it does not carry over, and leaving it
        # would also misattribute the measurement. The last liveness goes too,
        # so an answer the new source did not give is not reported under its
        # name.
        row.provider = item.provider
        row.gone_streak, row.gone_since, row.failures = 0, None, 0
        row.liveness = PostingLiveness.UNKNOWN.value
    if row.settled_at is not None and item.status == "open":
        # A listing reopened a posting this pass had finished with: its ladder
        # starts over, and the old streak says nothing about it.
        _restart(row)
    return row


def _lapse(row: PostingCheck, item: DuePosting, settings: Settings, began: datetime) -> bool:
    """End the ladder of a claim no listing answered for the whole horizon,
    whatever the latest answer was: the horizon is about the claim's age, and a
    failed ask is not evidence either way."""
    if (
        item.status == "open"
        and row.gone_since is not None
        and began - row.gone_since >= _horizon(settings)
    ):
        _settle(row, SETTLED_LAPSED, began)
        return True
    return False


async def sweep_postings(
    session: AsyncSession, *, limit: int | None = None, now: datetime | None = None
) -> dict[str, int]:
    """Ask about the due tracked postings, then conclude what two answers say.

    Each company's answers are written as they arrive, in one commit per
    company, except a GONE answer: the rules that need the whole pass (a
    provider-wide burst, a flagged board) have to see every answer before one
    of them is counted, so a GONE answer moves only the posting's next ask
    until then. A pass killed mid-way keeps every answer it wrote, and loses
    only the gone answers of the companies it had asked, which are asked again
    in the next pass. The pass-wide rules then judge the gone answers, each
    posting's row is written and committed on its own, and what two answers say
    is acted on.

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
        "reopened": 0,
        "lapsed": 0,
        "held": 0,
        "escalated": 0,
        "declined": 0,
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
    # asking it instead of spending every posting's retries on it. The pacer
    # claims in the watch lane: a check takes the next free instant on a busy
    # provider and a scan the one after (`platform.ratelimit`).
    limiter_pool, breaker_pool = RateLimiterPool(watch=WATCH_LANE), BreakerPool()
    answered: list[Answered] = []
    #: The gone answers the pass-wide rules have yet to judge.
    pending: list[Answered] = []
    #: (provider, gone) for each posting a provider answered that the roster
    #: still calls open: what a burst is read from.
    tally: list[tuple[str, bool]] = []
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
        if not asking:
            continue
        replies = await _ask(
            target,
            [
                CheckRequest(job_id=item.job_id, posting_id=item.posting_id, requisition=item.requisition)
                for item in asking
            ],
            limiter_pool=limiter_pool,
            breaker_pool=breaker_pool,
        )
        for item in asking:
            answer = replies.get(item.job_id)
            if answer is None:
                # The company was asked and this posting was not among the
                # answers (a whole batch that failed, or a provider that left
                # it out). Recorded as an answer we did not get, so the row
                # backs off: without it a provider having a bad day would take
                # the whole budget on the same postings every pass.
                counts["unanswered"] += 1
                answer = PostingAnswer.unknown(began)
            else:
                counts["asked"] += 1
                counts[answer.liveness.value] += 1
                if answer.liveness is not PostingLiveness.UNKNOWN and item.status == "open":
                    tally.append((item.provider, answer.liveness is PostingLiveness.GONE))
                if answer.liveness is PostingLiveness.GONE and item.status == "open":
                    counts["gone_while_open"] += 1
                    if not item.on_roster:
                        counts["gone_off_roster"] += 1
            row = await _row_for(session, item, answer)
            if answer.liveness is PostingLiveness.GONE:
                row.checked_at = answer.observed_at
                row.next_due_at = _next_due(answer, row.failures, settings, pass_began=began)
                pending.append(Answered(item, answer))
                continue
            if answer.liveness is PostingLiveness.LISTED:
                row.withheld_since = None
            apply_answer(row, answer, settings, pass_began=began)
            if _lapse(row, item, settings, began):
                counts["lapsed"] += 1
            elif answer.liveness is PostingLiveness.LISTED:
                answered.append(Answered(item, answer))
        await session.commit()
    burst = burst_providers(tally)
    if burst:
        logger.warning("posting checks: %s answered gone in a burst", sorted(burst))
    for entry in pending:
        item, answer = entry.item, entry.answer
        row = await _row_for(session, item, answer)
        in_burst = item.provider in burst
        if in_burst:
            row.withheld_since = row.withheld_since or answer.observed_at
        else:
            row.withheld_since = None
        withheld = is_withheld(
            in_burst=in_burst,
            flagged=item.company in flagged_boards,
            held_since=row.withheld_since,
            at=answer.observed_at,
            settings=settings,
        )
        counts["withheld"] += withheld
        apply_answer(row, answer, settings, pass_began=began, withheld=withheld)
        if _lapse(row, item, settings, began):
            counts["lapsed"] += 1
        elif not withheld:
            answered.append(entry)
        await session.commit()
    counts.update(await conclude_claims(session, answered, settings, now=began))
    logger.info("posting checks: %s", counts)
    return counts
