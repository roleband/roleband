"""A provider's settled word about a posting, and what the person is told.

The sweep (`workflows/posting_checks`) asks, and two gone answers from two
different sweeps, at least `posting_check_settle_hours` apart, settle a claim.
Then it forks: where a complete listing can speak for the posting the claim only
asks for that listing, and where none can the sweep closes the posting itself.
These tests hold the rules that keep a provider's bad few hours from reaching
the person as a closing, and the two ways a settled claim ends.

Times are real: an answer is stamped by the adapter when the provider answers,
so a streak that began "seven hours ago" is seeded against the real clock.
"""

from __future__ import annotations

import ast
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from tests.factories import make_job
from tracker.config import get_settings
from tracker.connectors.listing.greenhouse import GreenhouseAdapter
from tracker.db.models import (
    Favorite,
    Job,
    JobLifecycleEvent,
    Notification,
    PostingCheck,
    SourceBinding,
    SyncScheduleState,
    TrackedCompany,
)
from tracker.db.queries.binding_attention import is_outage, is_outage_share
from tracker.db.repo import close_provider_stated, reopen_contradicted
from tracker.notifications import notify_sweep_events
from tracker.notifications.events import classify_event
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    ClosureBasis,
    PostingLiveness,
    SettledClaim,
    SourceJobFacts,
)
from tracker.settings_store import set_enabled_locations
from tracker.workflows.posting_checks import (
    SETTLED_AGREED,
    SETTLED_CLOSED,
    SETTLED_LAPSED,
    Route,
    _Bindings,
    _Places,
    burst_expired,
    burst_providers,
    due_postings,
    flagged_companies,
    is_settled,
    route_claim,
    sweep_postings,
)
from tracker.workflows.scope_filter import (
    PicksCollectionFilter,
    listing_places,
    load_scope_filter,
    picks_for,
)

pytestmark = pytest.mark.usefixtures("no_escape")


def _now() -> datetime:
    return datetime.now(UTC)


def _company(slug: str, adapter: str = "greenhouse", **over) -> TrackedCompany:
    row = {
        "slug": slug, "display": slug.title(), "adapter": adapter, "board_token": slug,
        "status": "active", "enabled": True,
    }
    row.update(over)
    return TrackedCompany(**row)


def _facts(posting_id: str, slug: str) -> dict:
    return SourceJobFacts(
        provider="greenhouse",
        access_surface=AccessSurface.PUBLIC_API,
        tenant_identity=slug,
        posting_id=posting_id,
    ).as_dict()


def _job(slug: str, key: str, posting_id: str, **over) -> Job:
    return make_job(
        key, company=slug, dedupe_key=f"{slug}:{key}", source_facts=_facts(posting_id, slug), **over,
    )


async def _tracked(session, *jobs: Job) -> None:
    session.add_all(jobs)
    await session.flush()
    session.add_all([Favorite(job_id=job.id) for job in jobs])
    await session.commit()


def _earlier_gone(job: Job, *, hours: float = 7, streak: int = 1, **over) -> PostingCheck:
    """The row an earlier sweep left: the provider said gone `hours` ago, and is
    due again now."""
    at = _now() - timedelta(hours=hours)
    row = {
        "job_id": job.id, "provider": "greenhouse", "checked_at": at,
        "liveness": PostingLiveness.GONE.value, "evidence": CheckEvidence.API_GONE.value,
        "gone_streak": streak, "gone_since": at, "failures": 0,
        "next_due_at": _now() - timedelta(minutes=1),
    }
    row.update(over)
    return PostingCheck(**row)


@pytest.fixture
def board(monkeypatch):
    """Greenhouse answering 404 for the postings in `gone` and 503 for all of
    them while `down`."""
    state = type("Board", (), {"asked": [], "gone": set(), "down": False})()

    async def handler(request):
        posting_id = request.url.path.rsplit("/", 1)[-1]
        state.asked.append(posting_id)
        if state.down:
            return httpx.Response(503, json={})
        if posting_id in state.gone:
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"id": posting_id})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    return state


async def _refreshed(session, job: Job) -> Job:
    return await session.get(Job, job.id, populate_existing=True)


async def _check(session, job: Job) -> PostingCheck:
    return await session.get(PostingCheck, job.id, populate_existing=True)


# --------------------------------------------------------------------------- #
# The rules, each on its own
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("streak", "hours", "settled"),
    [
        (1, 0, False),    # one answer is a counter, however old
        (1, 30, False),
        (2, 1, False),    # two answers of one stretch are not two sweeps
        (2, 5, False),
        (2, 5.9, False),  # a pass a few minutes short of the gap waits for the next
        (2, 6, True),     # two sweeps six hours apart settle
        (3, 12, True),
    ],
)
def test_two_answers_settle_only_when_the_sweeps_are_hours_apart(streak, hours, settled):
    first = _now() - timedelta(hours=hours)
    got = is_settled(
        streak=streak, first_gone_at=first, last_gone_at=first + timedelta(hours=hours),
        settings=get_settings(),
    )
    assert got is settled


def test_a_streak_that_never_began_settles_nothing():
    assert not is_settled(streak=2, first_gone_at=None, last_gone_at=_now(), settings=get_settings())


@pytest.mark.parametrize(
    ("gone", "answered", "burst"),
    [
        (4, 4, False),     # a few postings gone is a company closing roles
        (5, 5, True),      # five of five is a provider
        (5, 12, False),    # five of twelve is under half
        (6, 12, True),     # half or more
    ],
)
def test_a_provider_answering_gone_for_most_of_what_it_serves_is_a_burst(gone, answered, burst):
    answers = [("greenhouse", True)] * gone + [("greenhouse", False)] * (answered - gone)
    assert (burst_providers(answers) == {"greenhouse"}) is burst


def test_a_burst_at_one_provider_says_nothing_of_another():
    answers = [("greenhouse", True)] * 5 + [("ashby", False)] * 5 + [("ashby", True)]
    assert burst_providers(answers) == {"greenhouse"}


@pytest.mark.asyncio
async def test_a_followed_company_whose_board_has_not_been_read_in_full_is_flagged(db_session):
    db_session.add_all([_company("figma"), _company("opentable")])
    await db_session.flush()
    old = _now() - timedelta(days=10)
    db_session.add_all([
        SourceBinding(
            company_slug="figma", connector_kind="adapter", connector_id="greenhouse",
            status="stable", closure_capability="authoritative", created_at=old,
        ),
        SourceBinding(
            company_slug="opentable", connector_kind="adapter", connector_id="greenhouse",
            status="stable", closure_capability="authoritative", created_at=_now(),
        ),
    ])
    await db_session.commit()

    flagged = await flagged_companies(db_session, _now())
    assert flagged == {"figma"}, "ten days with no full read is stale; a binding made today is not"


# --------------------------------------------------------------------------- #
# Nothing is said until it is settled
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_one_gone_answer_closes_nothing_and_tells_nobody(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["gone"], counts["settled_closed"]) == (1, 0)
    assert (await _refreshed(db_session, job)).status == "open"
    assert (await db_session.scalars(select(Notification))).all() == []
    assert (await db_session.scalars(select(JobLifecycleEvent))).all() == []


@pytest.mark.asyncio
async def test_a_second_pass_too_soon_after_the_first_settles_nothing(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=1))
    await db_session.commit()
    board.gone = {"2001"}

    await sweep_postings(db_session, limit=10, now=_now())
    assert (await _check(db_session, job)).gone_streak == 2
    assert (await _refreshed(db_session, job)).status == "open", "an hour apart is one bad stretch"


@pytest.mark.asyncio
async def test_a_failed_ask_never_settles_a_claim(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.down = True

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["unknown"], counts["settled_closed"]) == (1, 0)
    row = await _check(db_session, job)
    assert (row.gone_streak, row.failures, row.liveness) == (1, 1, "gone")
    assert (await _refreshed(db_session, job)).status == "open"


@pytest.mark.asyncio
async def test_a_provider_wide_burst_settles_nothing_and_leaves_every_streak(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    jobs = [_job("opentable", f"p{n}", f"20{n:02d}") for n in range(5)]
    await _tracked(db_session, *jobs)
    db_session.add_all([_earlier_gone(job, hours=7) for job in jobs])
    await db_session.commit()
    board.gone = {f"20{n:02d}" for n in range(5)}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["withheld"], counts["settled_closed"]) == (5, 0)
    for job in jobs:
        assert (await _refreshed(db_session, job)).status == "open"
        row = await _check(db_session, job)
        assert (row.gone_streak, row.failures) == (1, 0), "the burst's answer moved no streak"
        assert row.evidence == CheckEvidence.WITHHELD.value, "the provider answered; that is not no answer"
        assert row.withheld_since is not None
    assert (await db_session.scalars(select(Notification))).all() == []

    # The same postings, asked when the provider is itself again, settle.
    board.gone = {"2000"}
    for job in jobs[1:]:
        (await _check(db_session, job)).next_due_at = _now() - timedelta(minutes=1)
    (await _check(db_session, jobs[0])).next_due_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["withheld"], counts["settled_closed"]) == (0, 1)


@pytest.mark.asyncio
async def test_a_company_whose_board_is_flagged_concludes_nothing(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    db_session.add(SourceBinding(
        company_slug="figma", connector_kind="adapter", connector_id="greenhouse",
        status="stable", closure_capability="none", created_at=_now() - timedelta(days=10),
    ))
    job = _job("figma", "gone", "1001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"1001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["withheld"], counts["settled_closed"]) == (1, 0)
    assert (await _refreshed(db_session, job)).status == "open"
    assert (await _check(db_session, job)).gone_streak == 1


# --------------------------------------------------------------------------- #
# A settled claim where no complete listing can speak: the sweep closes
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_a_settled_claim_at_an_unfollowed_company_closes_with_its_basis_and_evidence(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    earlier = _earlier_gone(job, hours=7)
    db_session.add(earlier)
    await db_session.commit()
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 1

    closed = await _refreshed(db_session, job)
    assert closed.status == "closed" and closed.closed_at is not None
    assert closed.closure_basis == ClosureBasis.PROVIDER_STATED_NOT_LISTED.value
    assert closed.closure_run_id is None, "no scan run saw this closing"

    (event,) = (await db_session.scalars(select(JobLifecycleEvent))).all()
    assert event.event_type == "closed" and event.run_id is None
    assert event.detail["basis"] == "provider_stated_not_listed"
    assert event.detail["evidence"] == "api_gone" and event.detail["provider"] == "greenhouse"
    assert event.detail["answers"] == 2
    assert event.detail["first_gone_at"] == earlier.gone_since.isoformat()

    row = await _check(db_session, job)
    assert (row.settled_as, row.settled_at is not None) == (SETTLED_CLOSED, True)


@pytest.mark.asyncio
async def test_the_closing_notifies_as_a_scan_closing_does(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"2001"}

    await sweep_postings(db_session, limit=10, now=_now())

    (event,) = (await db_session.scalars(select(JobLifecycleEvent))).all()
    (note,) = (await db_session.scalars(select(Notification))).all()
    expected = classify_event(
        "closed", event.detail, await _refreshed(db_session, job), True,
        lineage_role=job.lineage_role, names={"opentable": "Opentable"},
    )
    assert expected is not None
    assert (note.category, note.priority) == ("closed", "high") == (expected.category, expected.priority)
    assert (note.title, note.body) == (expected.title, expected.body)
    assert (note.job_id, note.run_id, note.source_type, note.source_id) == (job.id, None, "event", event.id)


@pytest.mark.asyncio
async def test_a_closing_of_a_role_the_person_does_not_track_is_not_announced(db_session):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    db_session.add(job)
    await db_session.flush()
    event = await close_provider_stated(db_session, job, SettledClaim(
        job_id=job.id, provider="greenhouse", evidence=CheckEvidence.API_GONE,
        first_gone_at=_now() - timedelta(hours=7), last_gone_at=_now(), answers=2,
    ))
    await db_session.commit()
    assert event is not None
    assert await notify_sweep_events(db_session, [event.id]) == 0
    assert (await db_session.scalars(select(Notification))).all() == []


@pytest.mark.asyncio
async def test_a_posting_a_scan_closed_first_is_left_as_the_scan_wrote_it(db_session):
    job = _job("opentable", "gone", "2001", status="closed")
    db_session.add(job)
    await db_session.flush()
    claim = SettledClaim(
        job_id=job.id, provider="greenhouse", evidence=CheckEvidence.API_GONE,
        first_gone_at=_now() - timedelta(hours=7), last_gone_at=_now(), answers=2,
    )
    assert await close_provider_stated(db_session, job, claim) is None
    assert job.closure_basis is None
    assert (await db_session.scalars(select(JobLifecycleEvent))).all() == []


@pytest.mark.asyncio
async def test_a_listing_that_saw_the_posting_after_the_provider_first_denied_it_wins(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001", last_seen=_now())
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["held"], counts["settled_closed"]) == (1, 0)
    assert (await _refreshed(db_session, job)).status == "open"


@pytest.mark.asyncio
async def test_a_board_the_binding_has_not_earned_closing_by_is_closed_by_the_sweep(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    db_session.add(SourceBinding(
        company_slug="figma", connector_kind="adapter", connector_id="greenhouse",
        status="stable", closure_capability="none", created_at=_now(),
    ))
    job = _job("figma", "gone", "1001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"1001"}

    await sweep_postings(db_session, limit=10, now=_now())
    assert (await _refreshed(db_session, job)).closure_basis == "provider_stated_not_listed"
    assert await _schedule(db_session, "figma") is None, "no listing was asked for"


# --------------------------------------------------------------------------- #
# A settled claim where a complete listing can speak: it asks, and closes nothing
# --------------------------------------------------------------------------- #


async def _schedule(session, slug: str) -> SyncScheduleState | None:
    """The company's listing-read schedule, if the scheduler was ever asked
    about it (other companies' rows are the scheduler's own seeding)."""
    return await session.scalar(
        select(SyncScheduleState)
        .join(SourceBinding, SourceBinding.id == SyncScheduleState.binding_id)
        .where(SourceBinding.company_slug == slug)
    )


async def _authoritative(session, slug: str) -> None:
    session.add(SourceBinding(
        company_slug=slug, connector_kind="adapter", connector_id="greenhouse",
        status="stable", closure_capability="authoritative", created_at=_now(),
    ))
    await session.commit()


@pytest.mark.asyncio
async def test_a_settled_claim_at_a_followed_company_asks_for_its_listing_and_closes_nothing(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    first, second = _job("figma", "a", "1001"), _job("figma", "b", "1002")
    await _tracked(db_session, first, second)
    db_session.add_all([_earlier_gone(first, hours=7), _earlier_gone(second, hours=7)])
    await db_session.commit()
    board.gone = {"1001", "1002"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["settled_closed"], counts["escalated"]) == (0, 1), "one request for the company, not two"

    for job in (first, second):
        assert (await _refreshed(db_session, job)).status == "open"
        assert (await _check(db_session, job)).escalated_at is not None
    assert (await db_session.scalars(select(JobLifecycleEvent))).all() == []
    assert (await db_session.scalars(select(Notification))).all() == []
    schedule = await _schedule(db_session, "figma")
    assert schedule.manual_requested_at is not None, "the scheduler drains this ahead of everything else"


# --------------------------------------------------------------------------- #
# A listing that asks one place at a time speaks only for those places
# --------------------------------------------------------------------------- #

UK, ABROAD = ["uk"], ["silicon_valley"]


async def _tracking_sweden_and_the_uk(session) -> None:
    await set_enabled_locations(session, ["sweden", "uk"])
    await session.commit()


@pytest_asyncio.fixture
async def per_place_board(db_session, monkeypatch):
    """Greenhouse stood in for a source whose listing asks one place at a time,
    as Microsoft's and Apple's do, and the person tracking Sweden and the UK."""
    monkeypatch.setattr(
        GreenhouseAdapter, "location_queries", {"sweden": ["Stockholm"], "uk": ["London"], "united_states": ["US"]}
    )
    await _tracking_sweden_and_the_uk(db_session)


async def _followed(session, slug: str, *, bound: bool = True, adapter: str = "greenhouse") -> None:
    """A company the person follows, its binding authoritative unless `bound`
    is false, in which case it has no binding row at all."""
    session.add(_company(slug, adapter=adapter, board_token=slug if adapter == "greenhouse" else None))
    await session.flush()
    if bound:
        await _authoritative(session, slug)
    await session.commit()


async def _settled_claims(session, slug: str, *, places: list[list[str]], board) -> list[Job]:
    jobs = [
        _job(slug, f"p{n}", f"30{n:02d}", location_groups=groups) for n, groups in enumerate(places)
    ]
    await _tracked(session, *jobs)
    session.add_all([_earlier_gone(job, hours=7) for job in jobs])
    await session.commit()
    board.gone = {f"30{n:02d}" for n in range(len(jobs))}
    return jobs


@pytest.mark.asyncio
@pytest.mark.parametrize("bound", [True, False], ids=["authoritative binding", "no binding row"])
async def test_a_settled_claim_outside_the_places_a_followed_company_is_asked_about_closes_by_the_sweep(
    db_session, board, per_place_board, bound
):
    await _followed(db_session, "figma", bound=bound)
    abroad, here = await _settled_claims(db_session, "figma", places=[ABROAD, UK], board=board)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["settled_closed"], counts["escalated"]) == (1, 1)

    closed = await _refreshed(db_session, abroad)
    assert closed.status == "closed"
    assert closed.closure_basis == ClosureBasis.PROVIDER_STATED_NOT_LISTED.value
    assert closed.closure_run_id is None
    (event,) = (await db_session.scalars(select(JobLifecycleEvent))).all()
    assert (event.job_id, event.event_type, event.run_id) == (abroad.id, "closed", None)
    assert (await _check(db_session, abroad)).settled_as == SETTLED_CLOSED

    # The posting a listing does reach still waits for it.
    assert (await _refreshed(db_session, here)).status == "open"
    assert (await _check(db_session, here)).escalated_at is not None
    assert (await _schedule(db_session, "figma")).manual_requested_at is not None


@pytest.mark.asyncio
async def test_a_source_that_lists_its_whole_board_still_asks_for_a_posting_in_any_place(db_session, board):
    await _followed(db_session, "figma")
    await _tracking_sweden_and_the_uk(db_session)
    (abroad,) = await _settled_claims(db_session, "figma", places=[ABROAD], board=board)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["settled_closed"], counts["escalated"]) == (0, 1)
    assert (await _refreshed(db_session, abroad)).status == "open"


@pytest.mark.asyncio
async def test_an_unfollowed_company_closes_inside_or_outside_the_places_it_would_be_asked_about(
    db_session, board, per_place_board
):
    db_session.add(_company("opentable", enabled=False))
    jobs = await _settled_claims(db_session, "opentable", places=[ABROAD, UK], board=board)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 2
    assert {(await _refreshed(db_session, job)).status for job in jobs} == {"closed"}


@pytest.mark.asyncio
async def test_a_posting_outside_the_places_closes_only_on_a_settled_claim_the_provider_still_makes(
    db_session, board, per_place_board
):
    """The negative control: the places rule routes a claim, it never makes one."""
    await _followed(db_session, "figma")
    first, soon, listed, settled = [
        _job("figma", key, posting, location_groups=ABROAD)
        for key, posting in [("a", "4001"), ("b", "4002"), ("c", "4003"), ("d", "4004")]
    ]
    await _tracked(db_session, first, soon, listed, settled)
    db_session.add_all([
        _earlier_gone(soon, hours=1, streak=2),     # two answers of one stretch
        _earlier_gone(listed, hours=7),             # an earlier gone answer, listed now
        _earlier_gone(settled, hours=7),            # the one claim that is settled and still gone
    ])
    await db_session.commit()
    board.gone = {"4001", "4002", "4004"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 1, "only the claim that was settled and still gone closes"
    assert (await _refreshed(db_session, settled)).status == "closed"
    for job in (first, soon, listed):
        assert (await _refreshed(db_session, job)).status == "open"
    assert (await _check(db_session, first)).gone_streak == 1, "one answer is a counter"
    assert (await _check(db_session, listed)).gone_streak == 0, "a listed answer ends the streak"


@pytest.mark.asyncio
async def test_a_failed_ask_and_a_burst_close_nothing_outside_the_places(db_session, board, per_place_board):
    await _followed(db_session, "figma")
    jobs = await _settled_claims(db_session, "figma", places=[ABROAD] * 5, board=board)

    board.down = True
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 0, "an answer we did not get is never an answer"

    board.down = False
    for job in jobs:
        (await _check(db_session, job)).next_due_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["withheld"], counts["settled_closed"]) == (5, 0), "a provider's bad hour closes nothing"
    assert {(await _refreshed(db_session, job)).status for job in jobs} == {"open"}


@pytest.mark.asyncio
async def test_a_place_the_person_adds_during_a_pass_sends_the_claim_to_the_listing(
    db_session, board, per_place_board, monkeypatch
):
    """The pass reads the scope before it locks a posting; a closing is decided
    on the scope as it is when the posting is locked."""
    await _followed(db_session, "figma")
    (abroad,) = await _settled_claims(db_session, "figma", places=[ABROAD], board=board)
    await set_enabled_locations(db_session, ["sweden", "uk", "united_states"])
    await db_session.commit()
    real_load, reads = _Places.load, []

    async def read_before_the_save(session, providers):
        """The first read is the pass's, taken before the save above landed."""
        places = await real_load(session, providers)
        reads.append(places)
        if len(reads) > 1:
            return places
        return replace(places, board=replace(places.board, enabled_locations=frozenset({"sweden", "uk"})))

    monkeypatch.setattr(_Places, "load", read_before_the_save)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert len(reads) == 2, "the closing read the scope again"
    assert (counts["settled_closed"], counts["escalated"]) == (0, 1)
    assert (await _refreshed(db_session, abroad)).status == "open"


@pytest.mark.asyncio
async def test_a_pass_with_no_closing_reads_the_scope_once(db_session, board, per_place_board, monkeypatch):
    await _followed(db_session, "figma")
    await _settled_claims(db_session, "figma", places=[UK, UK], board=board)
    real_load, reads = _Places.load, []

    async def counting(session, providers):
        reads.append(providers)
        return await real_load(session, providers)

    monkeypatch.setattr(_Places, "load", counting)
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["escalated"] == 1
    assert len(reads) == 1


async def _route(session, job: Job, places: _Places) -> Route:
    return await route_claim(
        session, job, on_roster=True, bindings=_Bindings(session),
        queried_places=places.of(job.company, "microsoft"),
    )


@pytest.mark.asyncio
async def test_the_person_with_a_us_role_at_microsoft_while_tracking_sweden_and_the_uk(db_session):
    """Microsoft's listing runs one query per tracked place: its real manifest,
    the person's places, and a US posting no such listing reaches."""
    await _followed(db_session, "microsoft", adapter="microsoft")
    await _tracking_sweden_and_the_uk(db_session)
    us = _job("microsoft", "us", "5001", location_groups=["silicon_valley", "united_states"])
    stockholm = _job("microsoft", "se", "5002", location_groups=["sweden"])
    unplaced = _job("microsoft", "none", "5003", location_groups=[])
    await _tracked(db_session, us, stockholm, unplaced)

    places = await _Places.load(db_session, ["microsoft"])
    assert places.of("microsoft", "microsoft") == ["sweden", "uk"]
    routes = {job.id: await _route(db_session, job, places) for job in (us, stockholm, unplaced)}
    assert routes == {us.id: Route.CLOSE, stockholm.id: Route.ESCALATE, unplaced.id: Route.CLOSE}


@pytest.mark.asyncio
async def test_a_change_of_places_moves_where_a_claim_goes(db_session):
    await _followed(db_session, "microsoft", adapter="microsoft")
    us = _job("microsoft", "us", "5001", location_groups=["silicon_valley", "united_states"])
    await _tracked(db_session, us)

    await set_enabled_locations(db_session, ["united_states"])
    await db_session.commit()
    assert await _route(db_session, us, await _Places.load(db_session, ["microsoft"])) is Route.ESCALATE
    await _tracking_sweden_and_the_uk(db_session)
    assert await _route(db_session, us, await _Places.load(db_session, ["microsoft"])) is Route.CLOSE


@pytest.mark.asyncio
async def test_the_top_picks_places_reach_a_company_unless_it_is_hidden_from_them(db_session):
    await _followed(db_session, "microsoft", adapter="microsoft")
    us = _job("microsoft", "us", "5001", location_groups=["silicon_valley", "united_states"])
    await _tracked(db_session, us)
    board = replace(await load_scope_filter(db_session), enabled_locations=frozenset({"uk"}))
    picks = replace(board, enabled_locations=frozenset({"united_states"}))

    read_by_picks = _Places(board, PicksCollectionFilter(picks, None, frozenset()))
    assert read_by_picks.of("microsoft", "microsoft") == ["silicon_valley", "uk", "united_states"]
    assert await _route(db_session, us, read_by_picks) is Route.ESCALATE

    hidden = _Places(board, PicksCollectionFilter(picks, None, frozenset({"microsoft"})))
    assert hidden.of("microsoft", "microsoft") == ["uk"]
    assert await _route(db_session, us, hidden) is Route.CLOSE


@pytest.mark.asyncio
async def test_a_pass_reads_no_scope_when_no_provider_lists_by_place(db_session):
    places = await _Places.load(db_session, ["greenhouse", "lever"])
    assert places.board is None
    assert places.of("figma", "greenhouse") is None
    with pytest.raises(LookupError):
        places.of("microsoft", "microsoft")


def test_the_places_a_listing_is_asked_about_are_the_boards_and_the_picks_that_read_it():
    board = SimpleNamespace(enabled_locations=frozenset({"uk"}))
    picks = PicksCollectionFilter(
        SimpleNamespace(enabled_locations=frozenset({"germany"})), None, frozenset({"hidden-co"})
    )
    assert listing_places(board, None) == {"uk"}
    assert listing_places(board, picks_for(picks, "figma")) == {"uk", "germany"}
    assert listing_places(board, picks_for(picks, "hidden-co")) == {"uk"}


@pytest.mark.asyncio
async def test_a_company_is_not_asked_for_again_inside_one_closing_window(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    job = _job("figma", "a", "1001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7, escalated_at=_now() - timedelta(hours=2)))
    await db_session.commit()
    board.gone = {"1001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["escalated"] == 0
    assert (await _schedule(db_session, "figma")) is None


@pytest.mark.asyncio
async def test_a_closed_posting_the_provider_still_lists_is_not_reopened_and_its_company_is_queued(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    job = _job("figma", "wrongly-closed", "1001", status="closed", closed_at=_now() - timedelta(days=2))
    await _tracked(db_session, job)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["listed"], counts["escalated"]) == (1, 1)
    assert (await _refreshed(db_session, job)).status == "closed", "only a listing may reopen"
    assert (await _schedule(db_session, "figma")).manual_requested_at is not None
    assert (await _check(db_session, job)).settled_at is None, "the disagreement keeps being read"


# --------------------------------------------------------------------------- #
# The closed ladder
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_a_closing_the_provider_agrees_with_leaves_the_queue(db_session, board):
    db_session.add(_company("figma"))
    job = _job("figma", "closed", "1001", status="closed", closed_at=_now() - timedelta(days=1))
    await _tracked(db_session, job)
    board.gone = {"1001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["agreed"] == 1
    assert (await _check(db_session, job)).settled_as == SETTLED_AGREED
    assert await due_postings(db_session, limit=10, now=_now() + timedelta(days=1)) == []


@pytest.mark.asyncio
async def test_nothing_is_checked_two_weeks_after_a_closing(db_session):
    db_session.add(_company("figma"))
    recent = _job("figma", "recent", "1001", status="closed", closed_at=_now() - timedelta(days=13))
    old = _job("figma", "old", "1002", status="closed", closed_at=_now() - timedelta(days=15))
    await _tracked(db_session, recent, old)

    due = await due_postings(db_session, limit=10, now=_now())
    assert [item.job_id for item in due] == [recent.id]


@pytest.mark.asyncio
async def test_a_claim_no_listing_answered_for_two_weeks_is_left_alone(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "stuck", "2001", last_seen=_now())
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=15 * 24, streak=40))
    await db_session.commit()
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["lapsed"], counts["settled_closed"]) == (1, 0)
    assert (await _check(db_session, job)).settled_as == SETTLED_LAPSED
    assert (await _refreshed(db_session, job)).status == "open"
    assert await due_postings(db_session, limit=10, now=_now() + timedelta(days=1)) == []


@pytest.mark.asyncio
async def test_a_posting_a_listing_reopens_starts_its_ladder_over(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "back", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(
        job, hours=30, streak=2, settled_at=_now() - timedelta(hours=24), settled_as=SETTLED_CLOSED,
        next_due_at=_now() - timedelta(hours=24),
    ))
    await db_session.commit()
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["asked"] == 1, "an open posting is asked about again"
    row = await _check(db_session, job)
    assert (row.settled_at, row.gone_streak) == (None, 1), "the old streak says nothing about the new life"
    assert (await _refreshed(db_session, job)).status == "open"


# --------------------------------------------------------------------------- #
# One authority, and one caller
# --------------------------------------------------------------------------- #


def test_the_sweep_is_the_only_caller_of_the_provider_stated_closing():
    root = Path(__file__).resolve().parents[1] / "tracker"
    callers = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name == "close_provider_stated":
                    callers.add(path.relative_to(root).as_posix())
    assert callers == {"workflows/posting_checks.py"}, "a second caller is a third closure authority"


def test_the_two_closure_bases_are_the_only_ones():
    assert {basis.value for basis in ClosureBasis} == {
        "absent_from_complete_listing", "provider_stated_not_listed",
    }


# --------------------------------------------------------------------------- #
# What a pass keeps from one sweep to the next
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_a_company_is_read_once_however_its_postings_settle_across_passes(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    first, second = _job("figma", "a", "1001"), _job("figma", "b", "1002")
    await _tracked(db_session, first, second)
    # The first posting was escalated an hour ago; the second settles only now.
    db_session.add_all([
        _earlier_gone(first, hours=7, escalated_at=_now() - timedelta(hours=1), next_due_at=_now() + timedelta(days=1)),
        _earlier_gone(second, hours=7),
    ])
    await db_session.commit()
    board.gone = {"1002"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["escalated"] == 0, "the company's own window is open, whichever posting asked"
    assert await _schedule(db_session, "figma") is None


@pytest.mark.asyncio
async def test_a_binding_withheld_from_closing_still_has_its_listing_asked_to_reopen(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    db_session.add(SourceBinding(
        company_slug="figma", connector_kind="adapter", connector_id="greenhouse",
        status="stable", closure_capability="none", created_at=_now(),
    ))
    job = _job("figma", "wrongly-closed", "1001", status="closed", closed_at=_now() - timedelta(days=2))
    await _tracked(db_session, job)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["escalated"] == 1, "a listing reopens without the authority to close"
    assert (await _schedule(db_session, "figma")).manual_requested_at is not None


@pytest.mark.asyncio
async def test_a_claim_settles_on_the_row_as_it_is_now_not_the_answer_the_sweep_took(db_session, board, monkeypatch):
    from tracker.workflows import posting_checks

    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "gone", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"2001"}

    real = posting_checks.conclude_claims

    async def after_another_sweep_saw_it_listed(session, answered, settings, *, now):
        row = await session.get(PostingCheck, job.id)
        row.liveness, row.gone_streak, row.gone_since = "listed", 0, None
        await session.commit()
        return await real(session, answered, settings, now=now)

    monkeypatch.setattr(posting_checks, "conclude_claims", after_another_sweep_saw_it_listed)
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 0
    assert (await _refreshed(db_session, job)).status == "open"


@pytest.mark.asyncio
async def test_an_old_claim_lapses_even_when_every_answer_since_failed(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "stuck", "2001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=15 * 24, streak=40))
    await db_session.commit()
    board.down = True

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["unknown"], counts["lapsed"]) == (1, 1)
    assert (await _check(db_session, job)).settled_as == SETTLED_LAPSED
    assert await due_postings(db_session, limit=10, now=_now() + timedelta(days=1)) == []


@pytest.mark.asyncio
async def test_a_listing_that_reopens_a_posting_ends_the_ladder_of_its_last_closing(db_session):
    from tests.factories import make_enriched
    from tracker.db.models import ScrapeRun
    from tracker.db.repo import upsert_job

    enriched = make_enriched()
    job = make_job(
        enriched.raw.req_id, company=enriched.raw.company, dedupe_key=f"{enriched.raw.company}:{enriched.raw.req_id}",
        status="closed", closed_at=_now(), closure_basis="provider_stated_not_listed",
    )
    db_session.add(job)
    await db_session.flush()
    db_session.add(_earlier_gone(job, hours=30, streak=2, escalated_at=_now(), settled_at=_now(), settled_as=SETTLED_CLOSED))
    run = ScrapeRun(started_at=_now(), status="running")
    db_session.add(run)
    await db_session.commit()

    reopened, _ = await upsert_job(db_session, run, enriched, {job.dedupe_key: job})
    await db_session.commit()

    assert reopened.status == "open"
    row = await _check(db_session, job)
    assert (row.settled_at, row.settled_as, row.escalated_at, row.gone_streak) == (None, None, None, 0), (
        "a closing that follows must be asked about from a clean ladder"
    )


@pytest.mark.asyncio
async def test_a_sighting_that_carries_the_providers_facts_reopens_a_posting_the_sweep_closed_meanwhile(db_session):
    from tests.factories import make_enriched
    from tracker.db.models import ScrapeRun
    from tracker.db.repo import upsert_job

    enriched = make_enriched()
    enriched.raw.source_facts = SourceJobFacts(
        provider="greenhouse", access_surface=AccessSurface.PUBLIC_API,
        tenant_identity="opentable", posting_id="2001",
    )
    job = make_job(
        enriched.raw.req_id, company=enriched.raw.company, dedupe_key=f"{enriched.raw.company}:{enriched.raw.req_id}",
    )
    db_session.add(job)
    run = ScrapeRun(started_at=_now(), status="running")
    db_session.add(run)
    await db_session.commit()
    # Loaded whole, as the scan loads a company: the closing's fields are None.
    await db_session.refresh(job)

    # The scan loaded the company while the posting was open; the sweep, in
    # its own session, closes it and commits before the scan's write reaches it.
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    async with async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)() as sweep:
        stored = await sweep.get(Job, job.id)
        stored.status, stored.closed_at = "closed", _now()
        stored.closure_basis = ClosureBasis.PROVIDER_STATED_NOT_LISTED.value
        await sweep.commit()
    assert job.status == "open", "the scan's copy is stale"

    reopened, _ = await upsert_job(db_session, run, enriched, {job.dedupe_key: job})
    await db_session.commit()
    assert reopened.status == "open" and reopened.closed_at is None
    async with async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)() as fresh:
        stored = await fresh.get(Job, job.id)
        assert (stored.status, stored.closed_at, stored.closure_basis) == ("open", None, None), (
            "the committed row carries no closing's date or basis"
        )
    events = (await db_session.scalars(select(JobLifecycleEvent).where(JobLifecycleEvent.job_id == job.id))).all()
    assert "reopened" in {event.event_type for event in events}


@pytest.mark.asyncio
async def test_only_a_sighting_that_carries_the_providers_facts_takes_the_closing_fields_under_lock(db_session):
    from sqlalchemy import event

    from tests.factories import make_enriched
    from tracker.db.models import ScrapeRun
    from tracker.db.repo import upsert_job

    run = ScrapeRun(started_at=_now(), status="running")
    db_session.add(run)
    locking = []

    def count(state):
        if state.is_select and getattr(state.statement, "_for_update_arg", None) is not None:
            locking.append(state.statement)

    event.listen(db_session.sync_session, "do_orm_execute", count)
    try:
        for facts, expected in ((None, 0), (SourceJobFacts(
            provider="greenhouse", access_surface=AccessSurface.PUBLIC_API,
            tenant_identity="opentable", posting_id="2001",
        ), 1)):
            enriched = make_enriched()
            enriched.raw.source_facts = facts
            job = make_job(
                enriched.raw.req_id, company=enriched.raw.company,
                dedupe_key=f"{enriched.raw.company}:{enriched.raw.req_id}:{expected}",
            )
            enriched.raw.req_id = f"{enriched.raw.req_id}:{expected}"
            db_session.add(job)
            await db_session.commit()
            locking.clear()
            await upsert_job(db_session, run, enriched, {enriched.raw.dedupe_key(): job})
            assert len(locking) == expected, (
                "a posting with no provider facts is never asked about, so its copy is current"
            )
    finally:
        event.remove(db_session.sync_session, "do_orm_execute", count)


# --------------------------------------------------------------------------- #
# Review of the plumbing: locks, a clock, what is kept when a pass dies
# --------------------------------------------------------------------------- #


async def _another_session_may_lock(session, *jobs: Job) -> bool:
    """Whether a second connection can take the postings' rows right now."""
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    async with async_sessionmaker(bind=session.bind, expire_on_commit=False, class_=AsyncSession)() as other:
        try:
            await other.execute(
                select(Job.id).where(Job.id.in_([job.id for job in jobs])).with_for_update(nowait=True)
            )
            await other.execute(
                select(PostingCheck.job_id)
                .where(PostingCheck.job_id.in_([job.id for job in jobs]))
                .with_for_update(nowait=True)
            )
        except DBAPIError:
            return False
        return True


@pytest.mark.asyncio
async def test_a_pass_where_nothing_settles_leaves_no_row_locked(db_session, board):
    db_session.add(_company("opentable", enabled=False))
    jobs = [_job("opentable", f"p{n}", f"20{n:02d}") for n in range(3)]
    await _tracked(db_session, *jobs)
    # Gone for an hour: a second answer, but not a second sweep.
    db_session.add_all([_earlier_gone(job, hours=1) for job in jobs])
    await db_session.commit()
    board.gone = {f"20{n:02d}" for n in range(3)}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 0 and counts["gone"] == 3
    assert await _another_session_may_lock(db_session, *jobs), "a scan's write would wait on these"


@pytest.mark.asyncio
async def test_a_pass_that_dies_while_asking_keeps_what_the_earlier_companies_answered(db_session, board, monkeypatch):
    import asyncio

    from tracker.workflows import posting_checks

    db_session.add_all([_company("opentable", enabled=False), _company("figma", enabled=False)])
    live, stale = _job("opentable", "live", "2001"), _job("opentable", "stale", "2002")
    never = _job("figma", "never", "1001")
    await _tracked(db_session, live, stale, never)
    board.gone = {"2002"}
    real, calls = posting_checks._ask, []

    async def die_on_the_second_company(target, postings, **kwargs):
        calls.append(target.slug)
        if len(calls) == 2:
            raise asyncio.CancelledError
        return await real(target, postings, **kwargs)

    monkeypatch.setattr(posting_checks, "_ask", die_on_the_second_company)
    with pytest.raises(asyncio.CancelledError):
        await sweep_postings(db_session, limit=10, now=_now())
    await db_session.rollback()

    kept = await _check(db_session, live)
    assert (kept.liveness, kept.evidence) == ("listed", "api_served"), "a listed answer is kept the moment it arrives"
    assert kept.next_due_at > _now() + timedelta(hours=1)
    held = await _check(db_session, stale)
    assert (held.gone_streak, held.liveness) == (0, "unknown"), "a gone answer waits for the pass-wide rules"
    assert held.next_due_at > _now() + timedelta(hours=1), "but the ask is not made again at once"
    assert await db_session.get(PostingCheck, never.id) is None


@pytest.mark.asyncio
async def test_a_posting_the_provider_left_out_is_stamped_on_the_passs_own_clock(db_session, monkeypatch):
    from tracker.workflows import posting_checks

    db_session.add(_company("opentable", enabled=False))
    job = _job("opentable", "silent", "2001")
    await _tracked(db_session, job)

    async def nothing_answered(*a, **k):
        return {}

    monkeypatch.setattr(posting_checks, "_ask", nothing_answered)
    began = _now() - timedelta(days=3)
    await sweep_postings(db_session, limit=10, now=began)
    row = await _check(db_session, job)
    assert row.checked_at == began, "one clock for the pass, so a test that fixes it reasons about the ladder"
    assert row.next_due_at <= began + timedelta(seconds=get_settings().posting_check_cadence_seconds)


@pytest.mark.asyncio
async def test_a_settled_claim_the_scheduler_declines_is_counted_and_asked_again_when_it_can(db_session, board):
    from tracker.db.models import ProviderPressureState
    from tracker.workflows.scheduler import PAUSED

    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    db_session.add(ProviderPressureState(pressure_key="greenhouse", state=PAUSED))
    job = _job("figma", "a", "1001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"1001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["escalated"], counts["declined"]) == (0, 1), "a stuck claim shows in the counts"
    assert (await _refreshed(db_session, job)).status == "open"
    assert (await _check(db_session, job)).escalated_at is None, "no read was requested, so none is recorded"
    declined = await _schedule(db_session, "figma")
    assert declined is None or declined.manual_requested_at is None

    pressure = await db_session.get(ProviderPressureState, "greenhouse")
    pressure.state = "ready"
    (await _check(db_session, job)).next_due_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["escalated"], counts["declined"]) == (1, 0), "the request is made the pass it can be"
    assert (await _schedule(db_session, "figma")).manual_requested_at is not None


@pytest.mark.asyncio
async def test_a_binding_being_reconciled_holds_a_settled_claim(db_session, board):
    db_session.add(_company("figma"))
    await db_session.flush()
    db_session.add(SourceBinding(
        company_slug="figma", connector_kind="adapter", connector_id="greenhouse",
        status="reconciling", closure_capability="authoritative", created_at=_now(),
    ))
    job = _job("figma", "a", "1001")
    await _tracked(db_session, job)
    db_session.add(_earlier_gone(job, hours=7))
    await db_session.commit()
    board.gone = {"1001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["held"], counts["settled_closed"], counts["escalated"]) == (1, 0, 0)
    assert (await _refreshed(db_session, job)).status == "open"
    assert (await _schedule(db_session, "figma")) is None


@pytest.mark.asyncio
async def test_a_pass_reads_what_every_closing_needs_once(db_session, board, monkeypatch):
    from tracker.workflows import posting_checks

    db_session.add(_company("opentable", enabled=False))
    jobs = [_job("opentable", f"p{n}", f"20{n:02d}") for n in range(3)]
    await _tracked(db_session, *jobs)
    db_session.add_all([_earlier_gone(job, hours=7) for job in jobs])
    await db_session.commit()
    board.gone = {f"20{n:02d}" for n in range(3)}
    names, tracked = [], []
    real_names, real_tracked = posting_checks.display_names, posting_checks.tracked_job_ids

    async def counting_names(session):
        names.append(1)
        return await real_names(session)

    async def counting_tracked(session):
        tracked.append(1)
        return await real_tracked(session)

    monkeypatch.setattr(posting_checks, "display_names", counting_names)
    monkeypatch.setattr(posting_checks, "tracked_job_ids", counting_tracked)

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["settled_closed"] == 3
    assert len(names) == 1, "the name map is read once for the three closings"
    assert len(tracked) == 2, "once to choose the postings, once for every closing's notice"
    assert len((await db_session.scalars(select(Notification))).all()) == 3


@pytest.mark.asyncio
async def test_a_company_binding_is_read_once_however_many_of_its_postings_settle(db_session, board, monkeypatch):
    from tracker.workflows import posting_checks

    db_session.add(_company("figma"))
    await db_session.flush()
    await _authoritative(db_session, "figma")
    jobs = [_job("figma", f"p{n}", f"10{n:02d}") for n in range(3)]
    await _tracked(db_session, *jobs)
    db_session.add_all([_earlier_gone(job, hours=7) for job in jobs])
    await db_session.commit()
    board.gone = {f"10{n:02d}" for n in range(3)}
    reads, real = [], posting_checks.get_active_binding

    async def counting(session, company):
        reads.append(company)
        return await real(session, company)

    monkeypatch.setattr(posting_checks, "get_active_binding", counting)
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["escalated"] == 1
    assert reads == ["figma"]


def test_a_provider_burst_and_an_outage_of_ours_are_read_by_one_rule():
    for n, of in [(4, 4), (5, 5), (5, 10), (5, 11), (6, 12), (0, 0)]:
        provider_burst = bool(burst_providers([("p", True)] * n + [("p", False)] * (of - n)))
        ours = is_outage([{"automatic": True, "stale": True, "empty_since": None}] * n, of)
        assert provider_burst == is_outage_share(n, of) == ours, (n, of)


@pytest.mark.asyncio
async def test_the_horizon_is_one_setting_for_the_queue_and_for_a_lapse(db_session, board, monkeypatch):
    monkeypatch.setattr(get_settings(), "posting_check_horizon_days", 3.0)
    db_session.add(_company("opentable", enabled=False))
    closed = _job("opentable", "closed", "2001", status="closed", closed_at=_now() - timedelta(days=4))
    claim = _job("opentable", "claim", "2002")
    await _tracked(db_session, closed, claim)
    db_session.add(_earlier_gone(claim, hours=4 * 24, streak=9))
    await db_session.commit()
    board.gone = {"2002"}

    assert [item.job_id for item in await due_postings(db_session, limit=10, now=_now())] == [claim.id]
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["lapsed"] == 1, "a claim four days old outlasts a three-day horizon"


# --------------------------------------------------------------------------- #
# A burst is believed once it outlasts an outage
# --------------------------------------------------------------------------- #


def test_a_bursts_hold_on_a_posting_ends_after_the_hours_an_outage_lasts():
    settings, at = get_settings(), _now()
    hours = settings.posting_check_burst_hours
    assert not burst_expired(None, at, settings)
    assert not burst_expired(at - timedelta(hours=hours - 1), at, settings)
    assert burst_expired(at - timedelta(hours=hours), at, settings)


async def _five_filled_roles(session, *, held_for: float) -> list[Job]:
    session.add(_company("opentable", enabled=False))
    jobs = [_job("opentable", f"p{n}", f"20{n:02d}") for n in range(5)]
    await _tracked(session, *jobs)
    at = _now() - timedelta(hours=held_for)
    session.add_all([
        PostingCheck(
            job_id=job.id, provider="greenhouse", checked_at=at, liveness="listed",
            evidence=CheckEvidence.WITHHELD.value, gone_streak=0, failures=0,
            withheld_since=at, next_due_at=_now() - timedelta(minutes=1),
        )
        for job in jobs
    ])
    await session.commit()
    return jobs


@pytest.mark.asyncio
@pytest.mark.parametrize(("held_for", "withheld"), [(47, 5), (49, 0)])
async def test_five_roles_filled_in_one_week_are_not_withheld_for_ever(db_session, board, held_for, withheld):
    jobs = await _five_filled_roles(db_session, held_for=held_for)
    board.gone = {f"20{n:02d}" for n in range(5)}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["withheld"] == withheld
    for job in jobs:
        assert (await _check(db_session, job)).gone_streak == (0 if withheld else 1)


@pytest.mark.asyncio
async def test_roles_a_burst_stopped_withholding_close_on_the_next_sweep(db_session, board):
    jobs = await _five_filled_roles(db_session, held_for=49)
    board.gone = {f"20{n:02d}" for n in range(5)}
    await sweep_postings(db_session, limit=10, now=_now())

    for job in jobs:
        row = await _check(db_session, job)
        row.gone_since = _now() - timedelta(hours=7)
        row.next_due_at = _now() - timedelta(minutes=1)
    await db_session.commit()
    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["withheld"], counts["settled_closed"]) == (0, 5)


@pytest.mark.asyncio
async def test_a_listed_answer_starts_the_hold_over(db_session, board):
    (job, *_) = await _five_filled_roles(db_session, held_for=49)
    board.gone = set()

    await sweep_postings(db_session, limit=10, now=_now())
    assert (await _check(db_session, job)).withheld_since is None


# --------------------------------------------------------------------------- #
# A closing the sweep made on one word is undone by the same provider's next
# --------------------------------------------------------------------------- #


async def _sweep_closed(session, *, days: float = 1, slug: str = "opentable") -> Job:
    session.add(_company(slug, enabled=False))
    job = _job(slug, "closed", "2001")
    await _tracked(session, job)
    await session.refresh(job)
    event = await close_provider_stated(session, job, SettledClaim(
        job_id=job.id, provider="greenhouse", evidence=CheckEvidence.API_GONE,
        first_gone_at=_now() - timedelta(hours=7), last_gone_at=_now(), answers=2,
    ))
    assert event is not None
    job.closed_at = _now() - timedelta(days=days)
    session.add(_earlier_gone(
        job, hours=days * 24, streak=2, settled_at=_now() - timedelta(days=days), settled_as=SETTLED_CLOSED,
        next_due_at=_now() - timedelta(minutes=1),
    ))
    await session.commit()
    return job


@pytest.mark.asyncio
async def test_a_posting_the_sweep_closed_is_asked_about_until_the_horizon(db_session):
    fresh = await _sweep_closed(db_session, days=1)
    assert [item.job_id for item in await due_postings(db_session, limit=10, now=_now())] == [fresh.id]
    assert await due_postings(db_session, limit=10, now=_now() + timedelta(days=14)) == []


@pytest.mark.asyncio
async def test_a_provider_serving_a_posting_it_stated_gone_reopens_it_and_says_so(db_session, board):
    job = await _sweep_closed(db_session)
    board.gone = set()

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert counts["reopened"] == 1
    reopened = await _refreshed(db_session, job)
    assert (reopened.status, reopened.closed_at, reopened.closure_basis) == ("open", None, None)
    assert reopened.repost_count == 0, "the role never went away"
    row = await _check(db_session, job)
    assert (row.settled_at, row.settled_as, row.gone_streak) == (None, None, 0)
    event = (await db_session.scalars(
        select(JobLifecycleEvent).where(JobLifecycleEvent.event_type == "reopened")
    )).one()
    assert event.run_id is None and event.detail["evidence"] == "api_served"
    (note,) = (await db_session.scalars(select(Notification).where(Notification.source_id == event.id))).all()
    assert note.category == "repost"


@pytest.mark.asyncio
async def test_a_provider_that_still_says_gone_leaves_its_closing_as_it_is(db_session, board):
    job = await _sweep_closed(db_session)
    board.gone = {"2001"}

    counts = await sweep_postings(db_session, limit=10, now=_now())
    assert (counts["reopened"], counts["agreed"]) == (0, 0)
    assert (await _refreshed(db_session, job)).status == "closed"
    assert (await _check(db_session, job)).settled_as == SETTLED_CLOSED, "asked again until the horizon"


@pytest.mark.asyncio
async def test_a_provider_answer_never_reopens_a_posting_a_listing_closed(db_session):
    job = _job("opentable", "scan", "2001", status="closed", closed_at=_now(),
               closure_basis=ClosureBasis.ABSENT_FROM_COMPLETE_LISTING.value)
    db_session.add(job)
    await db_session.commit()
    assert await reopen_contradicted(
        db_session, job, evidence=CheckEvidence.API_SERVED, observed_at=_now()
    ) is None
    assert job.status == "closed" and job.closure_basis == ClosureBasis.ABSENT_FROM_COMPLETE_LISTING.value


def test_the_sweep_is_the_only_caller_of_the_provider_stated_reopening():
    root = Path(__file__).resolve().parents[1] / "tracker"
    callers = set()
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                if getattr(node.func, "id", getattr(node.func, "attr", None)) == "reopen_contradicted":
                    callers.add(path.relative_to(root).as_posix())
    assert callers == {"workflows/posting_checks.py"}
