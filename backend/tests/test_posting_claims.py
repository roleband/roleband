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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from tests.factories import make_job
from tracker.config import get_settings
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
from tracker.db.repo import close_provider_stated
from tracker.notifications import notify_closings
from tracker.notifications.events import classify_event
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    ClosureBasis,
    PostingLiveness,
    SettledClaim,
    SourceJobFacts,
)
from tracker.workflows.posting_checks import (
    SETTLED_AGREED,
    SETTLED_CLOSED,
    SETTLED_LAPSED,
    burst_providers,
    due_postings,
    flagged_companies,
    is_settled,
    sweep_postings,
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
    assert await notify_closings(db_session, [event.id]) == 0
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
# Review: what the first version got wrong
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
async def test_a_sighting_without_source_facts_still_reopens_a_posting_the_sweep_closed_meanwhile(db_session):
    from tests.factories import make_enriched
    from tracker.db.models import ScrapeRun
    from tracker.db.repo import upsert_job

    enriched = make_enriched()
    enriched.raw.source_facts = None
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
