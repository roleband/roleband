"""Asking Apple whether a tracked posting is still there.

Apple answers about one posting on `GET /api/v1/jobDetails/{id}`, the route the
adapter already hydrates from: 200 with the position under `res` for a posting
the listing serves, 404 for an id that is not one. The 404 body is one generic
string (`jobsite.general.serviceError`) that a failing service sends as well, so
the sweep reads the status and never the text. These tests hold that reading,
and the half that silently does nothing when it is wrong: the facts a listing
read records, without which `due_postings` never reaches an Apple posting.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from tests.factories import make_job
from tracker.company_store import ensure_builtins
from tracker.config import get_settings
from tracker.connectors import build_adapter
from tracker.db.models import Favorite, Job, PostingCheck, TrackedCompany
from tracker.platform.breaker import BreakerPool
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    CheckRequest,
    PostingLiveness,
)
from tracker.workflows.posting_checks import (
    CHECK_PROVIDERS,
    check_company,
    due_postings,
    sweep_postings,
)

pytestmark = pytest.mark.usefixtures("no_escape")

#: Two positions as the listing serves them. The second is a pipeline role, whose
#: `reqId` carries a prefix the route does not take.
ENGINEER = {"positionId": "200698017", "reqId": "200698017-3956", "title": "Systems Software Engineer"}
PIPELINE = {"positionId": "114438158", "reqId": "PIPE-114438158", "title": "US - Specialist"}

SERVICE_ERROR = {"error": "jobsite.general.serviceError"}


def _position(position_id: str, req_id: str | None = None, title: str = "Systems Software Engineer") -> dict:
    """The body the route sends for a position, as measured: the position is
    under `res` and names its own bare id."""
    return {
        "res": {
            "id": f"PIPE-{position_id}",
            "positionId": position_id,
            "jobNumber": position_id,
            "reqId": req_id or f"{position_id}-3956",
            "postingTitle": title,
            "jobSummary": "Build the systems software behind a product line.",
            "description": "You will design and ship low-level software.",
            "minimumQualifications": "5+ years of systems programming.",
            "preferredQualifications": "Experience with real-time operating systems.",
            "locations": [{"name": "Cupertino", "countryName": "United States"}],
            "homeOffice": False,
            "postDateInGMT": "2026-12-01T00:00:00.000Z",
            "selectedLocale": "en_US",
        }
    }


class Apple:
    """Apple's two routes, recorded. `answer(position_id)` is what the detail
    route says; by default a position in `live` is served and any other id is
    the generic 404."""

    def __init__(self, live=(), *, answer: Callable[[str], httpx.Response] | None = None):
        self.live = set(live)
        self.answer = answer
        self.detail: list[tuple[str, str]] = []  # (position id, CSRF token sent)
        self.handshakes = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.lower().endswith("csrftoken"):
            self.handshakes += 1
            return httpx.Response(200, headers={"x-apple-csrf-token": f"token-{self.handshakes}"})
        position_id = path.rsplit("/", 1)[-1]
        self.detail.append((position_id, request.headers.get("x-apple-csrf-token", "")))
        if self.answer is not None:
            return self.answer(position_id)
        if position_id in self.live:
            return httpx.Response(200, json=_position(position_id))
        return httpx.Response(404, json=SERVICE_ERROR)


def _use(apple: Callable[[httpx.Request], httpx.Response], monkeypatch) -> None:
    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(apple)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)


async def _ask(apple, monkeypatch, *positions: str):
    """The adapter's answers for these position ids, keyed by their job id (the
    index in the list), through the same entry the sweep uses."""
    _use(apple, monkeypatch)
    adapter = build_adapter("apple", "apple")
    async with adapter:
        return await adapter.check_postings(
            [CheckRequest(job_id=i, posting_id=pid) for i, pid in enumerate(positions)]
        )


def _outcome(answer) -> tuple[PostingLiveness, CheckEvidence]:
    return answer.liveness, answer.evidence


# --------------------------------------------------------------------------- #
# The reading
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_a_position_the_route_serves_answers_listed(monkeypatch):
    apple = Apple(live={ENGINEER["positionId"]})
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])

    assert _outcome(answers[0]) == (PostingLiveness.LISTED, CheckEvidence.API_SERVED)
    # The route takes the bare position number, with the handshake's token.
    assert apple.detail == [("200698017", "token-1")]


@pytest.mark.asyncio
async def test_a_pipeline_position_is_asked_by_its_number_not_its_prefixed_id(monkeypatch):
    # The body names itself `PIPE-114438158`; the route takes `114438158`. Asking
    # with the body's own id would 404 a posting that is up.
    apple = Apple(live={PIPELINE["positionId"]})
    answers = await _ask(apple, monkeypatch, PIPELINE["positionId"])

    assert _outcome(answers[0]) == (PostingLiveness.LISTED, CheckEvidence.API_SERVED)
    assert [pid for pid, _ in apple.detail] == ["114438158"]


@pytest.mark.asyncio
async def test_the_route_serves_a_position_for_a_requisition_too_and_only_the_position_matches(
    monkeypatch,
):
    # The route is lenient: it serves the position's body for the requisition a
    # listing row carries. The body names the position and its own `PIPE-` id,
    # never that requisition, so an ask made with one cannot be checked against
    # its answer. Asking by requisition therefore answers nothing at all, which
    # is why the facts record the position. It never reads as a posting gone.
    apple = Apple(answer=lambda pid: httpx.Response(200, json=_position(ENGINEER["positionId"])))
    answers = await _ask(apple, monkeypatch, ENGINEER["reqId"])

    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.asyncio
async def test_rows_sharing_one_position_are_answered_for_alike(monkeypatch):
    # A position is posted per location, so several tracked rows carry one
    # `positionId`. The route speaks for the position, so each row's ask gets
    # the same answer: no row is closed while a sibling advertisement is up.
    live = Apple(live={ENGINEER["positionId"]})
    listed = await _ask(live, monkeypatch, ENGINEER["positionId"], ENGINEER["positionId"])
    assert {a.liveness for a in listed.values()} == {PostingLiveness.LISTED}
    assert len(live.detail) == 2, "one ask per row, as the sweep makes them"

    gone = await _ask(Apple(live=set()), monkeypatch, ENGINEER["positionId"], ENGINEER["positionId"])
    assert {a.liveness for a in gone.values()} == {PostingLiveness.GONE}


@pytest.mark.asyncio
async def test_a_position_the_route_does_not_know_answers_gone(monkeypatch):
    answers = await _ask(Apple(live=set()), monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.GONE, CheckEvidence.API_GONE)


@pytest.mark.asyncio
async def test_each_posting_in_a_batch_is_answered_for_itself(monkeypatch):
    apple = Apple(live={ENGINEER["positionId"]})
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"], PIPELINE["positionId"])

    assert answers[0].liveness is PostingLiveness.LISTED
    assert answers[1].liveness is PostingLiveness.GONE


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(json.dumps(SERVICE_ERROR), id="the generic error string"),
        pytest.param("", id="empty"),
        pytest.param("<html><body>Not Found</body></html>", id="a page"),
        pytest.param(json.dumps({"error": "something else entirely"}), id="another error"),
    ],
)
@pytest.mark.asyncio
async def test_a_404_is_gone_whatever_its_body_says(body, monkeypatch):
    apple = Apple(answer=lambda pid: httpx.Response(404, text=body))
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.GONE, CheckEvidence.API_GONE)


@pytest.mark.parametrize("status", [500, 502, 503, 429, 400, 422, 410])
@pytest.mark.asyncio
async def test_the_service_error_string_on_any_other_status_is_not_a_gone_posting(status, monkeypatch):
    # The negative control. `jobsite.general.serviceError` is what a failing
    # service says too, so a reading that took the TEXT for "gone" would close
    # postings during every Apple outage. Only the status of a 404 may.
    apple = Apple(answer=lambda pid: httpx.Response(status, json=SERVICE_ERROR))
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.asyncio
async def test_the_service_error_string_on_a_200_is_not_a_listed_posting(monkeypatch):
    apple = Apple(answer=lambda pid: httpx.Response(200, json=SERVICE_ERROR))
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.parametrize(
    "response",
    [
        pytest.param(lambda: httpx.Response(200, text="<html>shell</html>"), id="a page"),
        pytest.param(lambda: httpx.Response(200, text=""), id="empty"),
        pytest.param(lambda: httpx.Response(200, json={}), id="no res"),
        pytest.param(lambda: httpx.Response(200, json={"res": None}), id="null res"),
        pytest.param(lambda: httpx.Response(200, json={"res": []}), id="res is not a position"),
        pytest.param(lambda: httpx.Response(200, json=[_position("200698017")]), id="a list"),
        pytest.param(lambda: httpx.Response(200, json={"res": {"postingTitle": "No id"}}), id="no id"),
        pytest.param(
            lambda: httpx.Response(200, json=_position("200000001")), id="another position",
        ),
    ],
)
@pytest.mark.asyncio
async def test_a_200_that_is_not_the_position_asked_for_says_nothing(response, monkeypatch):
    # Reading any of these as LISTED would end a genuine streak of gone answers.
    apple = Apple(answer=lambda pid: response())
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.asyncio
async def test_a_timeout_answers_nothing_and_the_next_posting_is_still_asked(monkeypatch):
    def answer(position_id: str) -> httpx.Response:
        if position_id == ENGINEER["positionId"]:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(404, json=SERVICE_ERROR)

    answers = await _ask(Apple(answer=answer), monkeypatch, ENGINEER["positionId"], PIPELINE["positionId"])

    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)
    assert answers[1].liveness is PostingLiveness.GONE


@pytest.mark.asyncio
async def test_an_open_circuit_keeps_the_answers_already_given_and_asks_no_further(monkeypatch):
    # The pacer refuses to send once a backend has failed its threshold, and it
    # refuses by raising, not by answering. Were that raise to leave the batch,
    # the sweep would lose every answer the ask had already collected for this
    # company and re-ask them all next pass. A posting never asked is left out
    # of the answers, which is not the same fact as an ask that failed.
    live = ENGINEER["positionId"]

    def answer(position_id: str) -> httpx.Response:
        return httpx.Response(200, json=_position(live)) if position_id == live else httpx.Response(503)

    apple = Apple(answer=answer)
    _use(apple, monkeypatch)
    monkeypatch.setattr(get_settings(), "scraper_breaker_threshold", 1)
    adapter = build_adapter("apple", "apple", breaker_pool=BreakerPool())
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(job_id=1, posting_id=live),
            CheckRequest(job_id=2, posting_id="200000002"),
            CheckRequest(job_id=3, posting_id="200000003"),
            CheckRequest(job_id=4, posting_id="200000004"),
        ])

    assert answers[1].liveness is PostingLiveness.LISTED, "a real answer survives the refusal"
    assert _outcome(answers[2]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)
    assert 3 not in answers and 4 not in answers, "never asked, so nothing is reported for them"
    # And the refusal cost no request: the breaker was not asked to send again.
    assert [pid for pid, _ in apple.detail] == [live, "200000002"]


@pytest.mark.asyncio
async def test_a_posting_whose_own_request_was_sent_is_an_ask_that_failed(monkeypatch):
    # The pacer's two refusals are usually raised before anything is sent, but
    # both can also refuse a retry: a posting whose 503 arrived with no time
    # left to back off was asked, and the provider did not answer. Reported as
    # never asked, it would leave the pass counting an ask it paid for among the
    # ones it never made, and the posting's own row timed by the sweep rather
    # than by the request. Only the postings behind it were never sent for.
    apple = Apple(answer=lambda position_id: httpx.Response(503))
    _use(apple, monkeypatch)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 1)
    adapter = build_adapter("apple", "apple", deadline=time.monotonic() + 0.3)
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(job_id=1, posting_id="200000001"),
            CheckRequest(job_id=2, posting_id="200000002"),
        ])

    assert _outcome(answers[1]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)
    assert 2 not in answers, "the one behind it was never sent for"
    assert [pid for pid, _ in apple.detail] == ["200000001"]


@pytest.mark.asyncio
async def test_a_dropped_connection_answers_nothing(monkeypatch):
    def answer(position_id: str) -> httpx.Response:
        raise httpx.ConnectError("reset")

    answers = await _ask(Apple(answer=answer), monkeypatch, ENGINEER["positionId"])
    assert _outcome(answers[0]) == (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.asyncio
async def test_an_expired_token_is_refreshed_once_and_the_ask_retried(monkeypatch):
    seen: list[str] = []

    def answer(position_id: str) -> httpx.Response:
        seen.append(position_id)
        if len(seen) == 1:
            return httpx.Response(401, json=SERVICE_ERROR)
        return httpx.Response(200, json=_position(position_id))

    apple = Apple(answer=answer)
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"])

    assert answers[0].liveness is PostingLiveness.LISTED
    assert [token for _, token in apple.detail] == ["token-1", "token-2"]


@pytest.mark.asyncio
async def test_a_route_that_keeps_refusing_is_left_alone_for_the_rest_of_the_batch(monkeypatch):
    apple = Apple(answer=lambda pid: httpx.Response(401, json=SERVICE_ERROR))
    answers = await _ask(
        apple, monkeypatch, ENGINEER["positionId"], PIPELINE["positionId"], "200000002"
    )

    assert {_outcome(a) for a in answers.values()} == {(PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)}
    assert len(answers) == 3, "every posting is answered, none as gone"
    # Two requests (the ask and its retry after the refresh), then no more:
    # a block is not a reason to challenge Apple for each posting.
    assert len(apple.detail) == 2


@pytest.mark.asyncio
async def test_a_forbidden_route_is_left_alone_for_the_rest_of_the_batch(monkeypatch):
    apple = Apple(answer=lambda pid: httpx.Response(403, text="Access Denied"))
    answers = await _ask(apple, monkeypatch, ENGINEER["positionId"], PIPELINE["positionId"])

    assert {a.liveness for a in answers.values()} == {PostingLiveness.UNKNOWN}
    assert len(apple.detail) == 1


# --------------------------------------------------------------------------- #
# The facts a listing read records, and the queue they reach
# --------------------------------------------------------------------------- #


def _search_row(position: dict) -> dict:
    return {
        "positionId": position["positionId"],
        "reqId": position["reqId"],
        "postingTitle": position["title"],
        "locations": [{"name": "Cupertino"}],
        "postDateInGMT": "2026-12-01T00:00:00.000Z",
    }


async def _read_listing(rows: list[dict], monkeypatch) -> list:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.lower().endswith("csrftoken"):
            return httpx.Response(200, headers={"x-apple-csrf-token": "t"})
        return httpx.Response(200, json={"res": {"totalRecords": len(rows), "searchResults": rows}})

    _use(handler, monkeypatch)
    adapter = build_adapter("apple", "apple")
    async with adapter:
        return [job async for job in adapter.fetch()]


@pytest.mark.asyncio
async def test_a_sighting_records_the_id_the_detail_route_takes(monkeypatch):
    jobs = {job.req_id: job for job in await _read_listing(
        [_search_row(ENGINEER), _search_row(PIPELINE)], monkeypatch,
    )}

    for position in (ENGINEER, PIPELINE):
        job = jobs[position["reqId"]]
        facts = job.source_facts
        assert facts is not None
        assert facts.provider == "apple"
        assert facts.access_surface is AccessSurface.UNDOCUMENTED_ENDPOINT
        assert facts.posting_id == position["positionId"]
        # The id the adapter reads the posting's text with is the id the sweep asks with.
        assert job.url.split("/details/")[1].split("/")[0] == facts.posting_id
        assert facts.posting_id != job.req_id
        assert facts.source_job_id is None


@pytest.mark.asyncio
async def test_a_row_with_no_position_id_records_nothing_to_ask_with(monkeypatch):
    row = _search_row(ENGINEER)
    del row["positionId"]
    [job] = await _read_listing([row], monkeypatch)
    assert job.source_facts is None


def _apple_company(**over) -> TrackedCompany:
    row = {
        "slug": "apple", "display": "Apple", "adapter": "apple", "board_token": None,
        "status": "active", "enabled": True,
    }
    row.update(over)
    return TrackedCompany(**row)


async def _stored(session, raw) -> Job:
    """A sighting as the writer keeps it, starred so the sweep tracks it."""
    job = make_job(
        raw.req_id, company="apple", url=raw.url, source_facts=raw.source_facts.as_dict(),
        dedupe_key=f"apple:{raw.req_id}",
    )
    session.add(job)
    await session.flush()
    session.add(Favorite(job_id=job.id))
    await session.commit()
    return job


@pytest.mark.asyncio
async def test_the_row_the_app_seeds_for_apple_names_no_board(db_session):
    # What the recorded tenant rests on. `due_postings` admits a posting whose
    # tenant is null or exactly the company's `board_token`, and Apple's is
    # neither declared in the blueprint nor held in the catalog. Were one ever
    # given to Apple, this constant would stop matching it and the sweep would
    # quietly skip every Apple posting, so the assumption is asserted rather
    # than left to be discovered that way.
    await ensure_builtins(db_session)
    row = (await db_session.scalars(
        select(TrackedCompany).where(TrackedCompany.slug == "apple")
    )).one()
    assert (row.adapter, row.board_token) == ("apple", None)


def test_apple_is_one_of_the_sources_the_sweep_asks():
    assert "apple" in CHECK_PROVIDERS
    assert check_company(_apple_company()) is True


@pytest.mark.asyncio
async def test_a_real_sighting_reaches_the_queue_under_the_position_id(db_session, monkeypatch):
    # The part that does nothing, silently, when the facts are wrong:
    # `due_postings` joins on the provider, a non-empty posting id that is not
    # the underlying job's, and a tenant that is null or the company's token.
    db_session.add(_apple_company())
    raw = {job.req_id: job for job in await _read_listing(
        [_search_row(ENGINEER), _search_row(PIPELINE)], monkeypatch,
    )}
    stored = {req: await _stored(db_session, job) for req, job in raw.items()}

    due = await due_postings(db_session, limit=10, now=datetime.now(UTC))

    assert {item.job_id: item.posting_id for item in due} == {
        stored[ENGINEER["reqId"]].id: "200698017",
        stored[PIPELINE["reqId"]].id: "114438158",
    }
    assert {item.provider for item in due} == {"apple"}


@pytest.mark.asyncio
async def test_the_sweep_asks_apple_about_a_sighted_posting_by_its_position_id(db_session, monkeypatch):
    # End to end: a listing read, a stored row, a sweep. A broken fact (the
    # `reqId`, the prefixed body id) is a 404 on Apple's side and would read as
    # a posting taken down, so the live position must come back listed.
    db_session.add(_apple_company())
    sighted = await _read_listing([_search_row(ENGINEER), _search_row(PIPELINE)], monkeypatch)
    jobs = {job.req_id: await _stored(db_session, job) for job in sighted}

    apple = Apple(live={ENGINEER["positionId"]})
    _use(apple, monkeypatch)
    counts = await sweep_postings(db_session, limit=10, now=datetime.now(UTC))

    assert (counts["asked"], counts["listed"], counts["gone"]) == (2, 1, 1)
    assert sorted(pid for pid, _ in apple.detail) == ["114438158", "200698017"]
    checks = {
        row.job_id: row for row in (await db_session.scalars(select(PostingCheck))).all()
    }
    assert checks[jobs[ENGINEER["reqId"]].id].liveness == "listed"
    assert checks[jobs[PIPELINE["reqId"]].id].liveness == "gone"
    # Asking closes nothing: that takes two answers from two sweeps.
    for job in jobs.values():
        row = await db_session.get(Job, job.id, populate_existing=True)
        assert row.status == "open"


@pytest.mark.asyncio
async def test_a_refused_ask_never_moves_a_streak(db_session, monkeypatch):
    db_session.add(_apple_company())
    [sighted] = await _read_listing([_search_row(ENGINEER)], monkeypatch)
    job = await _stored(db_session, sighted)
    began = datetime.now(UTC)
    db_session.add(PostingCheck(
        job_id=job.id, provider="apple", checked_at=began - timedelta(hours=7),
        liveness=PostingLiveness.GONE.value, evidence=CheckEvidence.API_GONE.value,
        gone_streak=1, gone_since=began - timedelta(hours=7), failures=0,
        next_due_at=began - timedelta(hours=1),
    ))
    await db_session.commit()

    _use(Apple(answer=lambda pid: httpx.Response(500, json=SERVICE_ERROR)), monkeypatch)
    counts = await sweep_postings(db_session, limit=10, now=began)

    assert counts["gone"] == 0 and counts["listed"] == 0
    row = await db_session.get(PostingCheck, job.id, populate_existing=True)
    assert (row.gone_streak, row.liveness) == (1, "gone"), "a 500 neither extends nor ends a streak"
    assert row.failures == 1
