"""Asking a tracked posting's own provider whether it is still there.

The pass records answers and nothing else: no closing, no notification, no
touch of a scan's bookkeeping. These tests hold the three things that make it
safe to run while nobody sees it, then each provider's reading of its own
payloads.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from tests.factories import make_job
from tracker.config import get_settings
from tracker.connectors import BreakerPool, build_adapter
from tracker.db.models import Favorite, Job, JobLifecycleEvent, PostingCheck, TrackedCompany
from tracker.platform.clock import SourceClock
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    CheckRequest,
    PostingAnswer,
    PostingLiveness,
    SourceJobFacts,
)
from tracker.source_review import SOURCE_REVIEWS
from tracker.supervisor.results import summarize
from tracker.workflows import posting_checks
from tracker.workflows.posting_checks import (
    CHECK_PROVIDERS,
    apply_answer,
    check_company,
    due_postings,
    sweep_postings,
)

#: Several tests build a real adapter. The transport is mocked, and this
#: refuses an outbound request if ever one is not (`docs/testing.md`).
pytestmark = pytest.mark.usefixtures("no_escape")

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def _company(slug: str, adapter: str = "greenhouse", **over) -> TrackedCompany:
    row = {
        "slug": slug, "display": slug.title(), "adapter": adapter, "board_token": slug,
        "status": "active", "enabled": True,
    }
    row.update(over)
    return TrackedCompany(**row)


def _facts(posting_id: str, provider: str = "greenhouse", tenant: str = "figma") -> dict:
    return SourceJobFacts(
        provider=provider,
        access_surface=AccessSurface.PUBLIC_API,
        tenant_identity=tenant,
        posting_id=posting_id,
    ).as_dict()


def _job(slug: str, key: str, posting_id: str, *, provider: str = "greenhouse", **over) -> Job:
    return make_job(
        key, company=slug, dedupe_key=f"{slug}:{key}",
        source_facts=_facts(posting_id, provider, tenant=slug), **over,
    )


async def _tracked(session, *jobs: Job) -> None:
    """Star each posting, which is what puts it in the sweep's queue."""
    session.add_all(jobs)
    await session.flush()
    session.add_all([Favorite(job_id=job.id) for job in jobs])
    await session.commit()


# --------------------------------------------------------------------------- #
# What may be asked at all
# --------------------------------------------------------------------------- #


def test_the_sweep_asks_only_sources_that_answer_about_one_posting():
    assert CHECK_PROVIDERS == (
        "amazon", "apple", "ashby", "eightfold", "google", "greenhouse", "jibe", "lever",
        "microsoft", "smartrecruiters_api",
    )


def test_no_user_directed_source_is_asked_in_the_background():
    directed = [
        name for name in CHECK_PROVIDERS
        if (review := SOURCE_REVIEWS.get(name)) is not None and review.user_directed
    ]
    assert directed == [], (
        "a source a person must reach themselves cannot be read by a timer"
    )


def test_a_walled_company_without_consent_is_never_asked():
    walled = _company("google", adapter="greenhouse", consent_fingerprint=None)
    assert check_company(walled) is False, "the wall holds whatever the queue says"


def test_a_company_the_person_stopped_following_is_still_asked():
    # The case no listing read reaches: unfollowing ends every scan of the
    # company, so without this the posting's state would never change again.
    assert check_company(_company("figma", enabled=False)) is True
    assert check_company(_company("figma", status="paused")) is True
    assert check_company(_company("figma", adapter="workday")) is False
    assert check_company(None) is False


# --------------------------------------------------------------------------- #
# The queue
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_the_queue_is_what_the_person_tracks_including_at_an_unfollowed_company(db_session):
    db_session.add_all([_company("figma"), _company("opentable", enabled=False)])
    starred = _job("figma", "starred", "1001")
    unfollowed = _job("opentable", "unfollowed", "2001")
    await _tracked(db_session, starred, unfollowed)
    db_session.add(_job("figma", "not-tracked", "1002"))
    await db_session.commit()

    due = await due_postings(db_session, limit=10, now=NOW)
    assert {item.posting_id for item in due} == {"1001", "2001"}
    assert {item.on_roster for item in due} == {True, False}


@pytest.mark.asyncio
async def test_a_posting_asked_about_recently_waits_for_its_next_turn(db_session):
    db_session.add(_company("figma"))
    job = _job("figma", "asked", "1001")
    await _tracked(db_session, job)
    db_session.add(PostingCheck(
        job_id=job.id, provider="greenhouse", checked_at=NOW,
        liveness=PostingLiveness.LISTED.value, evidence=CheckEvidence.API_SERVED.value,
        gone_streak=0, failures=0, next_due_at=NOW + timedelta(hours=6),
    ))
    await db_session.commit()

    assert await due_postings(db_session, limit=10, now=NOW) == []
    assert len(await due_postings(db_session, limit=10, now=NOW + timedelta(hours=7))) == 1


@pytest.mark.asyncio
async def test_a_posting_whose_provider_changed_is_not_asked_with_the_old_id(db_session):
    db_session.add(_company("figma", adapter="ashby"))
    await _tracked(db_session, _job("figma", "rebound", "1001", provider="greenhouse"))
    assert await due_postings(db_session, limit=10, now=NOW) == []


# --------------------------------------------------------------------------- #
# What one answer does to a row
# --------------------------------------------------------------------------- #


def _row(**over) -> PostingCheck:
    row = {
        "job_id": 1, "provider": "greenhouse", "checked_at": NOW - timedelta(hours=6),
        "liveness": PostingLiveness.LISTED.value, "evidence": CheckEvidence.API_SERVED.value,
        "gone_streak": 0, "failures": 0, "next_due_at": NOW,
    }
    row.update(over)
    return PostingCheck(**row)


def test_a_gone_answer_starts_a_streak_and_dates_it():
    row = _row()
    apply_answer(row, PostingAnswer(PostingLiveness.GONE, CheckEvidence.API_GONE, NOW),
                 get_settings(), pass_began=NOW)
    assert (row.gone_streak, row.gone_since) == (1, NOW)

    later = NOW + timedelta(hours=6)
    apply_answer(row, PostingAnswer(PostingLiveness.GONE, CheckEvidence.API_GONE, later),
                 get_settings(), pass_began=later)
    assert (row.gone_streak, row.gone_since) == (2, NOW), (
        "the streak dates from its first answer, which is what a closing cites"
    )


def test_a_posting_that_is_back_ends_its_streak():
    row = _row(gone_streak=2, gone_since=NOW - timedelta(days=1), liveness=PostingLiveness.GONE.value)
    apply_answer(
        row, PostingAnswer(PostingLiveness.LISTED, CheckEvidence.LISTED_IN_FEED, NOW),
        get_settings(), pass_began=NOW,
    )
    assert (row.gone_streak, row.gone_since, row.liveness) == (0, None, "listed")


def test_an_answer_we_did_not_get_touches_no_streak_and_backs_off():
    row = _row(gone_streak=1, gone_since=NOW - timedelta(hours=6), liveness=PostingLiveness.GONE.value)
    apply_answer(row, PostingAnswer.unknown(NOW), get_settings(), pass_began=NOW)
    assert (row.gone_streak, row.gone_since) == (1, NOW - timedelta(hours=6))
    assert row.liveness == "gone", "a failed ask never reads as an answer"
    assert row.next_due_at == NOW + timedelta(hours=1)

    apply_answer(row, PostingAnswer.unknown(NOW), get_settings(), pass_began=NOW)
    assert (row.failures, row.next_due_at) == (2, NOW + timedelta(hours=2))


def test_the_backoff_never_passes_the_cadence():
    # Twenty failures at an hour each would be twenty hours. A backoff is a
    # source's bad hour, not a reason to stop asking for a day, so it never
    # outlasts one cadence from the pass.
    row = _row(failures=20)
    apply_answer(row, PostingAnswer.unknown(NOW), get_settings(), pass_began=NOW)
    cadence = timedelta(seconds=get_settings().posting_check_cadence_seconds)
    assert NOW + cadence - timedelta(minutes=10) < row.next_due_at < NOW + cadence


# --------------------------------------------------------------------------- #
# Each provider's reading of its own payload
# --------------------------------------------------------------------------- #


def _adapter(slug: str, adapter: str, handler, monkeypatch, breaker_pool=None, deadline=None):
    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    return build_adapter(
        slug, adapter, slug, consent="robots:agreed",
        breaker_pool=breaker_pool, deadline=deadline,
    )


def _stalled_clock(stall_seconds: float, *, silent_for: float = 0.0) -> SourceClock:
    """A read's own clock, so a deadline assertion never races the wall."""
    now = [1000.0]
    clock = SourceClock(
        stall_seconds=stall_seconds, hard_deadline=1_000_000.0, clock=lambda: now[0]
    )
    now[0] += silent_for
    return clock


def _one_then_pressure(served: object, *, retry_after: str | None = None):
    """A route that answers the first ask and applies pressure to every ask
    after it: with the breaker threshold at one, the second ask trips the
    circuit and the third is refused before it is sent. A `retry_after` the
    read's deadline cannot hold stops it at that second ask instead."""
    asked: list[str] = []
    headers = {"Retry-After": retry_after} if retry_after else {}

    async def handler(request):
        asked.append(str(request.url))
        if len(asked) == 1:
            return httpx.Response(200, json=served)
        return httpx.Response(503, json={}, headers=headers)

    return asked, handler


def _batch(*job_ids: int) -> list[CheckRequest]:
    return [CheckRequest(job_id=job_id, posting_id=str(1000 + job_id)) for job_id in job_ids]


@pytest.mark.parametrize(
    ("status", "liveness", "evidence"),
    [
        (404, PostingLiveness.GONE, CheckEvidence.API_GONE),
        (410, PostingLiveness.GONE, CheckEvidence.API_GONE),
        (200, PostingLiveness.LISTED, CheckEvidence.API_SERVED),
        (429, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
        (503, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
    ],
)
@pytest.mark.asyncio
async def test_greenhouse_reads_its_posting_route(status, liveness, evidence, monkeypatch):
    async def handler(request):
        return httpx.Response(status, json={"id": 1001} if status == 200 else {})

    adapter = _adapter("figma", "greenhouse", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id="1001")])
    assert (answers[7].liveness, answers[7].evidence) == (liveness, evidence)


@pytest.mark.asyncio
async def test_greenhouse_answers_nothing_when_the_body_is_not_the_posting(monkeypatch):
    async def handler(request):
        # A proxy's 200, or a board answering some other posting: neither says
        # this posting is still there, and reading it as LISTED would clear a
        # genuine streak.
        return httpx.Response(200, json={"id": 9999})

    adapter = _adapter("figma", "greenhouse", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id="1001")])
    assert answers[7].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize(
    ("body", "liveness", "evidence"),
    [
        ({"id": "abc", "active": False}, PostingLiveness.GONE, CheckEvidence.ACTIVE_FALSE),
        ({"id": "abc", "active": True}, PostingLiveness.LISTED, CheckEvidence.ACTIVE_TRUE),
        ({"id": "x"}, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
        # "false" is truthy in Python: read loosely it would answer LISTED for
        # a posting the provider just called inactive.
        ({"active": "false"}, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
        ({"active": 0}, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
    ],
)
@pytest.mark.asyncio
async def test_smartrecruiters_reads_the_active_field(body, liveness, evidence, monkeypatch):
    async def handler(request):
        return httpx.Response(200, json=body)

    adapter = _adapter("servicenow", "smartrecruiters_api", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id="abc")])
    assert (answers[7].liveness, answers[7].evidence) == (liveness, evidence)


@pytest.mark.asyncio
async def test_ashby_answers_for_a_whole_board_from_one_request(monkeypatch):
    asked = []

    async def handler(request):
        asked.append(str(request.url))
        return httpx.Response(200, json={"jobs": [
            {"id": "a", "title": "One"},
            # Not shown on the board, still reachable by its own link: there,
            # as far as the employer is concerned.
            {"id": "b", "title": "Two", "isListed": False},
        ]})

    adapter = _adapter("openai", "ashby", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(job_id=1, posting_id="a"),
            CheckRequest(job_id=2, posting_id="b"),
            CheckRequest(job_id=3, posting_id="c"),
        ])
    assert len(asked) == 1, "one board read answers for every posting on it"
    assert answers[1].liveness is PostingLiveness.LISTED
    assert answers[2].liveness is PostingLiveness.LISTED
    assert (answers[3].liveness, answers[3].evidence) == (
        PostingLiveness.GONE, CheckEvidence.ABSENT_FROM_FEED,
    )


@pytest.mark.asyncio
async def test_a_board_row_we_cannot_read_leaves_absence_unanswered(monkeypatch):
    async def handler(request):
        return httpx.Response(200, json={"jobs": [{"id": "a", "title": "One"}, None]})

    adapter = _adapter("openai", "ashby", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(job_id=1, posting_id="a"),
            CheckRequest(job_id=2, posting_id="b"),
        ])
    assert answers[1].liveness is PostingLiveness.LISTED, "what we read is still there"
    assert 2 not in answers, "the row we could not read could have been this posting"


@pytest.mark.parametrize("body", [{"nothing": []}, {}])
@pytest.mark.asyncio
async def test_a_board_body_we_cannot_read_concludes_nothing_about_any_posting(body, monkeypatch):
    async def handler(request):
        return httpx.Response(200, json=body)

    adapter = _adapter("openai", "ashby", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id="a")])
    assert answers == {}, "an unreadable feed must not read as a board of gone postings"


@pytest.mark.asyncio
async def test_an_empty_board_is_an_answer_about_its_postings(monkeypatch):
    async def handler(request):
        return httpx.Response(200, json={"jobs": []})

    adapter = _adapter("openai", "ashby", handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id="a")])
    assert answers[1].liveness is PostingLiveness.GONE


@pytest.mark.asyncio
async def test_a_board_that_does_not_answer_concludes_nothing(monkeypatch):
    async def handler(request):
        return httpx.Response(503, json={})

    adapter = _adapter("openai", "ashby", handler, monkeypatch)
    async with adapter:
        assert await adapter.check_postings([CheckRequest(job_id=1, posting_id="a")]) == {}


# --------------------------------------------------------------------------- #
# What a pacer that refuses to send does to a batch
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("slug", "adapter", "served"),
    [
        ("figma", "greenhouse", {"id": 1001}),
        ("servicenow", "smartrecruiters_api", {"id": "1001", "active": True}),
    ],
)
@pytest.mark.asyncio
async def test_an_open_circuit_keeps_the_answers_already_given_and_asks_no_further(
    slug, adapter, served, monkeypatch
):
    # One breaker per host serves the whole sweep, and it refuses to send by
    # raising. Were that raise to leave the batch, the sweep would lose every
    # answer this company had already given and ask for them all again next
    # pass; and a posting the pacer never sent for would be reported as an ask
    # that failed, which is a different fact.
    asked, handler = _one_then_pressure(served)
    monkeypatch.setattr(get_settings(), "scraper_breaker_threshold", 1)
    built = _adapter(slug, adapter, handler, monkeypatch, breaker_pool=BreakerPool())

    async with built:
        answers = await built.check_postings(_batch(1, 2, 3, 4))

    assert answers[1].liveness is PostingLiveness.LISTED, "a real answer survives the refusal"
    assert (answers[2].liveness, answers[2].evidence) == (
        PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER,
    ), "asked under pressure and did not answer"
    assert 3 not in answers and 4 not in answers, "never asked, so nothing is reported for them"
    assert len(asked) == 2, "the refusal cost no request of its own"


@pytest.mark.asyncio
async def test_a_deadline_that_stops_a_retry_records_the_posting_it_asked_about(monkeypatch):
    # The read's deadline refuses by raising as the circuit does, but it can
    # refuse with an answer already in hand: this posting was asked and came
    # back 503 with no time left to back off, which is a failed ask, not an ask
    # that never happened. Only the postings behind it were never sent for.
    asked, handler = _one_then_pressure({"id": 1001}, retry_after="30")
    built = _adapter(
        "figma", "greenhouse", handler, monkeypatch,
        deadline=_stalled_clock(10.0),
    )
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 2)

    async with built:
        answers = await built.check_postings(_batch(1, 2, 3, 4))

    assert answers[1].liveness is PostingLiveness.LISTED
    assert (answers[2].liveness, answers[2].evidence) == (
        PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER,
    ), "asked, and the deadline ran out before its retry"
    assert 3 not in answers and 4 not in answers
    assert len(asked) == 2


@pytest.mark.asyncio
async def test_a_deadline_already_gone_records_nothing_for_anyone(monkeypatch):
    # The other half of the same stop: the read is out of time before it sends
    # anything, so every posting is one that was never asked about.
    asked, handler = _one_then_pressure({"id": 1001})
    built = _adapter(
        "figma", "greenhouse", handler, monkeypatch,
        deadline=_stalled_clock(10.0, silent_for=30.0),
    )

    async with built:
        answers = await built.check_postings(_batch(1, 2))

    assert answers == {}, "nothing was asked, so nothing is reported"
    assert asked == []


@pytest.mark.asyncio
async def test_a_dropped_connection_answers_for_its_own_posting_only(monkeypatch):
    # A connection that dies under us is the opposite case to a refusal: this
    # posting was asked and did not answer, and the postings after it are still
    # worth asking about. Letting the error leave the batch would spend the
    # whole company's budget and record nothing.
    asked: list[str] = []

    async def handler(request):
        asked.append(str(request.url))
        if len(asked) == 1:
            raise httpx.ConnectError("reset")
        return httpx.Response(200, json={"id": 1002})

    built = _adapter("figma", "greenhouse", handler, monkeypatch)
    async with built:
        answers = await built.check_postings(_batch(1, 2))

    assert (answers[1].liveness, answers[1].evidence) == (
        PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER,
    )
    assert answers[2].liveness is PostingLiveness.LISTED


@pytest.mark.asyncio
async def test_a_board_read_the_pacer_refuses_answers_nothing_about_any_posting(
    db_session, monkeypatch
):
    # Ashby asks once for a whole board, so a refusal can never land mid-batch:
    # it arrives before any posting has an answer, and there is nothing to keep.
    # What matters is the other half, which the whole lane rests on: neither the
    # board that answered nothing nor the company the breaker then refused may
    # read as a board with none of its postings on it.
    asked: list[str] = []

    async def handler(request):
        asked.append(str(request.url))
        return httpx.Response(503, json={})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    monkeypatch.setattr(get_settings(), "scraper_breaker_threshold", 1)
    db_session.add_all([
        _company("openai", adapter="ashby"), _company("notion", adapter="ashby"),
    ])
    await _tracked(
        db_session,
        _job("openai", "one", "a", provider="ashby"),
        _job("notion", "two", "b", provider="ashby"),
    )

    counts = await sweep_postings(db_session, limit=10, now=NOW)

    # The host is shared, so the second company's board is never read at all.
    assert len(asked) == 1
    assert (counts["gone"], counts["unanswered"]) == (0, 2)
    rows = (await db_session.execute(select(PostingCheck))).scalars().all()
    assert [(row.liveness, row.gone_streak, row.failures) for row in rows] == [
        ("unknown", 0, 1), ("unknown", 0, 1),
    ]


@pytest.mark.asyncio
async def test_a_posting_the_pacer_never_sent_for_keeps_the_streak_it_had(db_session, monkeypatch):
    # A partial batch is the ordinary case now, so what the sweep does with the
    # answers it did not get has to hold for a streak already under way: the
    # posting nobody asked about must come back with its streak intact, because
    # a streak is what a closing rests on, while the posting that did answer
    # records its answer rather than being thrown away with the refusal.
    # The queue is ordered by `next_due_at`, nulls first, so the asks below run
    # in the order the postings are written here.
    asked: list[str] = []

    async def handler(request):
        posting_id = request.url.path.rsplit("/", 1)[-1]
        asked.append(posting_id)
        if posting_id == "1001":
            return httpx.Response(404, json={})
        return httpx.Response(503, json={})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    monkeypatch.setattr(get_settings(), "scraper_breaker_threshold", 1)
    db_session.add(_company("figma"))
    answers_first = _job("figma", "answers", "1001")
    under_pressure = _job("figma", "pressure", "2001")
    never_sent = _job("figma", "refused", "3001")
    await _tracked(db_session, answers_first, under_pressure, never_sent)
    db_session.add_all([
        _row(job_id=under_pressure.id, next_due_at=NOW - timedelta(hours=2)),
        _row(
            job_id=never_sent.id, next_due_at=NOW - timedelta(hours=1),
            liveness=PostingLiveness.GONE.value, evidence=CheckEvidence.API_GONE.value,
            gone_streak=1, gone_since=NOW - timedelta(days=1),
        ),
    ])
    await db_session.commit()

    await sweep_postings(db_session, limit=10, now=NOW)

    assert asked == ["1001", "2001"], "the third posting was refused before it was sent"
    answered = await db_session.get(PostingCheck, answers_first.id)
    assert (answered.liveness, answered.gone_streak) == ("gone", 1), (
        "the provider's own answer survived the refusal that followed it"
    )
    pressed = await db_session.get(PostingCheck, under_pressure.id)
    assert (pressed.liveness, pressed.gone_streak, pressed.failures) == ("listed", 0, 1)
    refused = await db_session.get(PostingCheck, never_sent.id)
    assert (refused.gone_streak, refused.gone_since) == (1, NOW - timedelta(days=1)), (
        "never asked, so the streak it had is neither advanced nor cleared"
    )
    # Recorded as an ask we did not get, which is all the count does: its one
    # reader is the backoff, clamped to this pass's cadence
    # (`test_the_backoff_never_passes_the_cadence`), so a refused posting is due
    # again by the next pass however often the pacer has refused it.
    assert refused.failures == 1


# --------------------------------------------------------------------------- #
# The sweep
# --------------------------------------------------------------------------- #


@pytest.fixture
def board(monkeypatch):
    """Greenhouse answering 404 for the postings named `gone`."""
    state = type("Board", (), {"asked": [], "gone": {"2001"}})()

    async def handler(request):
        posting_id = request.url.path.rsplit("/", 1)[-1]
        state.asked.append(posting_id)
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


@pytest.mark.asyncio
async def test_the_sweep_records_answers_and_changes_no_posting(db_session, board):
    db_session.add_all([_company("figma"), _company("opentable", enabled=False)])
    listed = _job("figma", "listed", "1001")
    gone = _job("opentable", "gone", "2001")
    await _tracked(db_session, listed, gone)

    counts = await sweep_postings(db_session, limit=10, now=NOW)
    assert counts["asked"] == 2
    assert (counts["listed"], counts["gone"]) == (1, 1)
    # The measurement this stage exists for: the roster still calls the
    # posting open, and at an unfollowed company it always will.
    assert (counts["gone_while_open"], counts["gone_off_roster"]) == (1, 1)

    for job in (listed, gone):
        row = await db_session.get(Job, job.id, populate_existing=True)
        assert (row.status, row.closed_at, row.closure_basis) == ("open", None, None)
    assert (await db_session.scalars(select(JobLifecycleEvent))).all() == []

    checks = {
        row.job_id: row
        for row in (await db_session.scalars(select(PostingCheck))).all()
    }
    assert checks[gone.id].liveness == "gone"
    assert checks[gone.id].gone_streak == 1 and checks[gone.id].gone_since == checks[gone.id].checked_at
    assert checks[listed.id].liveness == "listed" and checks[listed.id].gone_streak == 0
    # The cadence counts from the pass, not from the instant the provider
    # answered, and lands short of the next pass so that one finds it due.
    assert NOW + timedelta(hours=5) < checks[listed.id].next_due_at < NOW + timedelta(hours=6)


@pytest.mark.asyncio
async def test_the_sweep_asks_no_more_than_its_budget_and_works_through_the_queue(db_session, board):
    db_session.add(_company("figma"))
    jobs = [_job("figma", f"p{n}", f"10{n:02d}") for n in range(5)]
    await _tracked(db_session, *jobs)

    assert (await sweep_postings(db_session, limit=2, now=NOW))["asked"] == 2
    assert len(board.asked) == 2
    # The two answered are no longer due, so the next pass takes the others.
    assert (await sweep_postings(db_session, limit=2, now=NOW))["asked"] == 2
    assert len(set(board.asked)) == 4
    assert (await sweep_postings(db_session, limit=0, now=NOW))["asked"] == 0
    assert len(board.asked) == 4, "a budget of none sends no request"


@pytest.mark.asyncio
async def test_a_company_the_policy_refuses_is_not_asked(db_session, board):
    db_session.add(_company("google"))
    await _tracked(db_session, _job("google", "walled", "9001"))
    assert (await sweep_postings(db_session, limit=10, now=NOW))["asked"] == 0
    assert board.asked == []
    assert (await db_session.scalars(select(PostingCheck))).all() == []


@pytest.mark.asyncio
async def test_a_board_that_answers_nothing_still_backs_its_postings_off(db_session, monkeypatch):
    async def handler(request):
        return httpx.Response(503, json={})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    db_session.add(_company("openai", adapter="ashby"))
    job = _job("openai", "no-answer", "a", provider="ashby")
    await _tracked(db_session, job)

    # The sweep stamps its answers with the clock of the moment, so this pass
    # runs on that clock too. Given a fixed one, the deadline the pass sets
    # falls before the answer it is set from, and the question below stops
    # being about the back-off at all.
    began = datetime.now(UTC)
    counts = await sweep_postings(db_session, limit=10, now=began)
    assert (counts["asked"], counts["unanswered"]) == (0, 1)
    row = await db_session.get(PostingCheck, job.id)
    assert (row.failures, row.gone_streak) == (1, 0)
    # Without a row the posting would be due again at once, and a provider
    # having a bad day would take every pass's whole budget.
    assert await due_postings(db_session, limit=10, now=row.checked_at) == []


@pytest.mark.asyncio
async def test_a_posting_answered_for_by_another_source_starts_its_record_again(db_session, board):
    db_session.add(_company("figma"))
    job = _job("figma", "rebound", "2001")
    await _tracked(db_session, job)
    # A streak gathered while the posting was read at another source.
    db_session.add(PostingCheck(
        job_id=job.id, provider="ashby", checked_at=NOW - timedelta(days=1),
        liveness=PostingLiveness.GONE.value, evidence=CheckEvidence.ABSENT_FROM_FEED.value,
        gone_streak=2, gone_since=NOW - timedelta(days=2), failures=0,
        next_due_at=NOW - timedelta(hours=1),
    ))
    await db_session.commit()

    await sweep_postings(db_session, limit=10, now=NOW)
    row = await db_session.get(PostingCheck, job.id, populate_existing=True)
    assert row.provider == "greenhouse"
    assert row.liveness == "gone", "this source answered, so its own answer stands"
    assert (row.gone_streak, row.gone_since) == (1, row.checked_at), (
        "a streak is one source's evidence about one route and does not carry over"
    )


@pytest.mark.parametrize("startup_lead", [timedelta(0), timedelta(minutes=4, seconds=30)])
def test_a_posting_answered_in_one_pass_is_due_in_the_next(startup_lead):
    row = _row()
    # The provider answered two seconds into the pass, and the next pass's own
    # start-up was quicker than this one's by `startup_lead`, so it began that
    # much earlier than a cadence after this pass's clock.
    began = NOW
    apply_answer(
        row,
        PostingAnswer(PostingLiveness.LISTED, CheckEvidence.API_SERVED, NOW + timedelta(seconds=2)),
        get_settings(),
        pass_began=began,
    )
    next_pass = began + timedelta(hours=6) - startup_lead
    assert row.next_due_at <= next_pass, "the posting would wait a whole further cycle"
    assert row.next_due_at > began + timedelta(hours=5), "and it is not asked again early"


@pytest.mark.asyncio
async def test_a_posting_recorded_against_another_board_waits_for_a_listing_read(db_session):
    # The company moved to another board of the same provider; the posting's
    # recorded tenant is the old one until a listing read refreshes it, and the
    # new board would answer 404 for an id it never issued.
    db_session.add(_company("figma", board_token="figma-new"))
    moved = make_job(
        "moved", company="figma", dedupe_key="figma:moved",
        source_facts=_facts("1001", tenant="figma-old"),
    )
    await _tracked(db_session, moved)
    assert await due_postings(db_session, limit=10, now=NOW) == []


@pytest.mark.asyncio
async def test_a_tracked_job_put_up_again_under_another_position_is_not_gone(db_session, monkeypatch):
    """The stored position answers 404 while NVIDIA lists the same requisition
    under a new one: the job is up, and nothing may start closing it."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params.get("query") or request.url.params["position_id"])
        if request.url.path.endswith("/search"):
            row = {"id": 22, "atsJobId": "JR1", "name": "t"}
            return httpx.Response(200, json={"data": {"count": 1, "positions": [row]}})
        return httpx.Response(404, json={})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    db_session.add(_company("nvidia", adapter="eightfold", board_token=None))
    job = _job("nvidia", "JR1", "11", provider="eightfold")
    job.source_facts = {
        **job.source_facts, "tenant_identity": "jobs.nvidia.com|nvidia.com|pcsx", "requisition_label": "JR1",
    }
    await _tracked(db_session, job)

    counts = await sweep_postings(db_session, limit=10, now=datetime.now(UTC))
    assert asked == ["11", "JR1"]
    assert (counts["listed"], counts["gone"]) == (1, 0)
    assert (await db_session.get(PostingCheck, job.id)).gone_streak == 0


@pytest.mark.asyncio
async def test_a_posting_known_only_by_its_underlying_job_id_is_not_asked(db_session):
    db_session.add(_company("figma"))
    facts = SourceJobFacts(
        provider="greenhouse", access_surface=AccessSurface.PUBLIC_API,
        tenant_identity="figma", posting_id="4242", source_job_id="4242",
    ).as_dict()
    job = make_job("fallback", company="figma", dedupe_key="figma:fallback", source_facts=facts)
    await _tracked(db_session, job)
    # The posting route answers 404 for the underlying job id while the
    # advertisement is up, which would read as gone.
    assert await due_postings(db_session, limit=10, now=NOW) == []


@pytest.mark.asyncio
async def test_a_company_rebound_mid_pass_is_not_asked_with_the_old_id(db_session, board):
    db_session.add(_company("figma"))
    job = _job("figma", "rebinding", "1001")
    await _tracked(db_session, job)
    due = await due_postings(db_session, limit=10, now=NOW)
    assert len(due) == 1
    # The rebinding lands between selecting the rows and reading the targets.
    company = await db_session.get(TrackedCompany, "figma")
    company.adapter = "ashby"
    await db_session.commit()

    counts = await sweep_postings(db_session, limit=10, now=NOW)
    assert counts["asked"] == 0 and board.asked == []
    assert await db_session.get(PostingCheck, job.id) is None


@pytest.mark.asyncio
async def test_a_posting_from_a_board_the_company_no_longer_names_is_not_asked(db_session, board):
    # No stored token, so the ask resolves the board from the slug, and the
    # query's own guard (which compares against the stored token) cannot see
    # this. The posting was read from another board, which issued its id.
    db_session.add(_company("figma", board_token=None))
    job = make_job(
        "elsewhere", company="figma", dedupe_key="figma:elsewhere",
        source_facts=_facts("1001", tenant="figma-old"),
    )
    await _tracked(db_session, job)
    assert len(await due_postings(db_session, limit=10, now=NOW)) == 1, "the query admits it"

    counts = await sweep_postings(db_session, limit=10, now=NOW)
    assert (counts["asked"], counts["unanswered"]) == (0, 1)
    assert board.asked == []
    assert await db_session.get(PostingCheck, job.id) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [("board_token", "figma-new"), ("adapter", "ashby")],
    ids=["another board of the same provider", "another provider"],
)
@pytest.mark.asyncio
async def test_a_move_between_the_sweeps_two_reads_is_not_asked(
    db_session, board, monkeypatch, field, value
):
    db_session.add(_company("figma"))
    job = _job("figma", "moving", "1001")
    await _tracked(db_session, job)

    real = posting_checks._targets
    reads = 0

    async def moving(session):
        nonlocal reads
        reads += 1
        if reads == 2:
            # The company moves between selecting the rows and reading the
            # targets, so the rows were admitted against where it was and the
            # ask would be made against where it now is.
            company = await session.get(TrackedCompany, "figma")
            setattr(company, field, value)
            await session.commit()
        return await real(session)

    monkeypatch.setattr(posting_checks, "_targets", moving)
    counts = await sweep_postings(db_session, limit=10, now=NOW)

    assert reads == 2, "the sweep reads the targets again after selecting the rows"
    assert (counts["asked"], counts["unanswered"]) == (0, 1)
    assert board.asked == []
    assert await db_session.get(PostingCheck, job.id) is None


def test_a_pass_with_nothing_due_says_so_rather_than_reading_as_work():
    assert summarize("posting_checks", 0, {"asked": 0, "unanswered": 0})["kind"] == "nothing_due"
    assert summarize("posting_checks", 0, {"asked": 2, "gone": 1}) == {
        "kind": "ran", "links": {"asked": 2, "gone": 1},
    }
    assert summarize("posting_checks", 1, None)["kind"] == "failed"


@pytest.mark.asyncio
async def test_a_provider_having_a_bad_hour_is_recorded_as_no_answer(db_session, monkeypatch):
    async def handler(request):
        return httpx.Response(503, json={})

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    db_session.add(_company("figma"))
    job = _job("figma", "down", "1001")
    await _tracked(db_session, job)

    counts = await sweep_postings(db_session, limit=10, now=NOW)
    assert (counts["unknown"], counts["gone"]) == (1, 0)
    row = await db_session.get(PostingCheck, job.id)
    assert (row.liveness, row.gone_streak, row.failures) == ("unknown", 0, 1)


@pytest.mark.asyncio
async def test_the_sweep_claims_its_slots_in_the_watch_lane(db_session, board, monkeypatch, tmp_path):
    """Through the real sweep and the real slot file: the sweep leaves its demand
    marker, so a scan that reserves next leaves the check an instant."""
    import dataclasses

    from tracker.platform import ratelimit
    from tracker.platform.ratelimit import SharedSlot, _slot_path
    from tracker.provider_pacing import PROVIDER_PACING, WATCH_LANE

    monkeypatch.setitem(
        PROVIDER_PACING, "greenhouse",
        dataclasses.replace(PROVIDER_PACING["greenhouse"], min_delay_seconds=0.01),
    )
    ratelimit.enable_shared_pacing(tmp_path)
    try:
        db_session.add(_company("figma"))
        await _tracked(db_session, _job("figma", "listed", "1001"))
        await sweep_postings(db_session, limit=10, now=NOW)
    finally:
        ratelimit.enable_shared_pacing(None)

    slots = list(tmp_path.glob("*.slot"))
    assert len(slots) == 1 and slots[0] == _slot_path(tmp_path, "greenhouse")
    lane = slots[0].with_name(slots[0].name + ".lane")
    fields = dict(token.partition("=")[::2] for token in lane.read_text().split())
    assert float(fields["share"]) == WATCH_LANE.share and "until" in fields
    # The sweep's own last claim, read from the file it wrote, is the clock this
    # scan claims on: a wall-clock read here would expire the marker on a host
    # that stalled for `demand_seconds` between the sweep and this line.
    claimed = float(slots[0].read_text())
    after = SharedSlot(slots[0]).reserve(0.01, claimed)
    held = [float(v) for k, v in (t.partition("=")[::2] for t in lane.read_text().split()) if k == "held"]
    assert held and after == pytest.approx(held[0] + 0.01), (
        "the scan left the check the instant before its own"
    )
