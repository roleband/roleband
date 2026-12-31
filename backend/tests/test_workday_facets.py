"""Exercise CXS window and facet behavior over the normal adapter transport."""

from __future__ import annotations

import asyncio
import json
import logging
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

import httpx
import pytest
from sqlalchemy import select

from tracker.agents.operations.search import SearchInput, search
from tracker.company_store import add_company, record_consent
from tracker.config import get_settings
from tracker.connectors.listing import build_adapter, workday
from tracker.connectors.recipes.outcome import SourceOutcome, classify_source_outcome
from tracker.db.models import Job, JobObservation
from tracker.platform.breaker import BreakerPool
from tracker.platform.ratelimit import RateLimiter, RateLimiterPool
from tracker.platform.transport_tally import tally_transport
from tracker.settings_store import set_enabled_locations
from tracker.workflows import pipeline, post_passes
from tracker.workflows.collection_types import empty_stats, judge_listing

_PAGE = 2
_WINDOW = 6
_TERM = "Santa Clara"
_URL = "https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite"
_FACETS = json.loads((Path(__file__).parent / "fixtures/listings/workday/facets.json").read_text())
_COUNTRIES = {
    (("locationCountry", "ca"),): [2, 4, 5, 8],
    (("locationCountry", "us"),): [1, 2, 3, 7],
}
_REQUIRED = {1, 2, 3, 4, 5, 6, 7, 8}


class Search(NamedTuple):
    term: str
    facets: tuple[tuple[str, str], ...]
    offset: int


def posting(ident: int) -> dict:
    return {
        "title": "Staff Product Manager",
        "externalPath": f"/job/Santa-Clara/Staff-Product-Manager_JR{ident}",
        "bulletFields": [f"JR{ident}"],
        "locationsText": "Santa Clara, CA, USA",
    }


class CXS:
    def __init__(self, *, page_size: int = _PAGE, window: int = _WINDOW) -> None:
        self.page_size = page_size
        self.window = window
        self.root = list(range(1, 10))
        self.children = dict(_COUNTRIES)
        self.facets = {(): _FACETS}
        self.queries: list[Search] = []
        self.details: list[str] = []
        self.responses: dict[Search, list[httpx.Response]] = {}
        self.responding_terms = {_TERM}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(_URL + "/")
        if request.method == "GET":
            ident = request.url.path.rsplit("_", 1)[-1]
            self.details.append(ident)
            return httpx.Response(200, json={"jobPostingInfo": {
                "jobDescription": "<p>Build new products and help a team make them reliable.</p>",
                "location": "Santa Clara, CA, USA", "startDate": "2026-07-01",
            }})
        assert request.method == "POST" and str(request.url) == _URL + "/jobs"
        body = json.loads(request.content)
        assert body["limit"] == self.page_size
        filters = tuple((name, values[0]) for name, values in body["appliedFacets"].items())
        call = Search(body["searchText"], filters, body["offset"])
        self.queries.append(call)
        assert 0 <= call.offset < self.window
        if responses := self.responses.get(call):
            return responses.pop(0)
        rows = (self.children[filters] if filters else self.root) if call.term in self.responding_terms else []
        return httpx.Response(200, json={
            # CXS can leave the count as zero on later pages.
            "total": min(len(rows), self.window) if call.offset == 0 else 0,
            "jobPostings": [posting(ident) for ident in rows[call.offset:call.offset + self.page_size]],
            "facets": self.facets.get(filters, []) if call.offset == 0 else [],
        })


@pytest.fixture
def cxs(monkeypatch) -> CXS:
    monkeypatch.setattr(workday, "_PAGE", _PAGE)
    monkeypatch.setattr(workday, "_WINDOW", _WINDOW)
    return CXS()


def adapter_for(handler) -> workday.WorkdayAdapter:
    adapter = workday.WorkdayAdapter("nvidia", board_token="nvidia.wd5.myworkdayjobs.com|NVIDIAExternalCareerSite", location_groups=["silicon_valley"])
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter._limiter = RateLimiter(0)
    return adapter


async def fetch(adapter: workday.WorkdayAdapter):
    async with adapter.client:
        return [job async for job in adapter.fetch()]


def complete(adapter: workday.WorkdayAdapter, count: int) -> bool:
    stats = empty_stats()
    stats["scanned"] = count
    return judge_listing(stats, adapter, cut=False)


@pytest.mark.asyncio
async def test_nested_facets_find_roles_beyond_the_window_without_losing_parent_sightings(cxs, caplog):
    adapter = adapter_for(cxs)
    with caplog.at_level(logging.INFO, logger=workday.__name__):
        jobs = await fetch(adapter)

    assert {job.req_id for job in jobs} == {f"JR{ident}" for ident in _REQUIRED}
    assert len(jobs) == len(_REQUIRED) and not cxs.details
    assert [query.offset for query in cxs.queries if query.term == _TERM and not query.facets] == [0, 2, 4]
    assert Counter((query.facets, query.offset) for query in cxs.queries if query.facets) == {
        (facets, offset): 1 for facets in _COUNTRIES for offset in (0, 2)
    }
    assert all(query.term == _TERM for query in cxs.queries if query.facets)
    assert "found 2 additional postings and missed 1 parent sightings" in caplog.text
    assert adapter.truncated and not complete(adapter, len(jobs))
    assert adapter.drift.alerts == []


@pytest.mark.asyncio
@pytest.mark.parametrize("total", [_WINDOW, _WINDOW + 900])
async def test_a_count_at_or_above_the_cap_uses_facets_even_if_the_parent_pages_look_complete(cxs, total):
    first = httpx.Response(200, json={"total": total, "jobPostings": [posting(1), posting(2)], "facets": _FACETS})
    cxs.responses[Search(_TERM, (), 0)] = [first]
    jobs = await fetch(adapter_for(cxs))
    assert {"JR7", "JR8"} <= {job.req_id for job in jobs}


@pytest.mark.asyncio
async def test_the_real_window_recovers_postings_at_offsets_outside_the_parent_search():
    replay = CXS(page_size=20, window=2000)
    replay.root = list(range(1, 2003))
    ca, us = _COUNTRIES
    replay.children = {ca: replay.root[::2], us: replay.root[1::2]}
    replay.facets[()] = [{"facetParameter": "locationCountry", "values": [
        {"id": "ca", "count": 1001}, {"id": "us", "count": 1001},
    ]}]
    adapter = adapter_for(replay)
    adapter._page_budgets = {_TERM: 8}

    jobs = await fetch(adapter)

    assert len(jobs) == 2002
    assert {"JR2001", "JR2002"} <= {job.req_id for job in jobs}
    requests = [query for query in replay.queries if query.term == _TERM]
    assert sum(not query.facets for query in requests) == 100
    assert sum(bool(query.facets) for query in requests) == 102
    assert _TERM not in {observation.query_key for observation in adapter.query_observations}
    assert not complete(adapter, len(jobs))


@pytest.mark.asyncio
async def test_agreement_on_every_reachable_parent_row_cannot_prove_the_hidden_rows(cxs):
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2, 3, 7], us: [4, 5, 6, 8]}
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert {job.req_id for job in jobs} == {f"JR{ident}" for ident in _REQUIRED}
    assert not complete(adapter, len(jobs))
    assert adapter.truncated and not adapter.drift.listing_invalidated


@pytest.mark.asyncio
async def test_an_uncapped_query_keeps_its_request_count_and_first_page_total(cxs):
    cxs.root = [1, 2, 3]
    adapter = adapter_for(cxs)
    jobs = await fetch(adapter)

    assert [job.req_id for job in jobs] == ["JR1", "JR2", "JR3"]
    assert [query for query in cxs.queries if query.term == _TERM] == [Search(_TERM, (), 0), Search(_TERM, (), 2)]
    assert all(not query.facets for query in cxs.queries)
    assert complete(adapter, len(jobs))


@pytest.mark.asyncio
@pytest.mark.parametrize("later_rows", [[], [posting(1), posting(2)]])
async def test_an_uncapped_search_with_lost_pages_recovers_through_the_same_endpoint(cxs, later_rows):
    cxs.root = [1, 2, 3, 4, 5]
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2, 5], us: [2, 3, 4]}
    cxs.responses[Search(_TERM, (), 2)] = [httpx.Response(200, json={
        "jobPostings": later_rows,
    })]
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert sorted(job.req_id for job in jobs) == ["JR1", "JR2", "JR3", "JR4", "JR5"]
    assert {query.facets for query in cxs.queries if query.term == _TERM} == {(), ca, us}
    assert not complete(adapter, len(jobs)) and not adapter.truncated
    assert adapter.drift.listing_invalidated


@pytest.mark.asyncio
@pytest.mark.parametrize("declared", [5, _WINDOW])
async def test_a_refused_page_does_not_trigger_facet_recovery(cxs, declared):
    cxs.root = list(range(1, declared + 1))
    cxs.responses[Search(_TERM, (), 2)] = [httpx.Response(403)]
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert [job.req_id for job in jobs] == ["JR1", "JR2"]
    assert all(not query.facets for query in cxs.queries)
    assert not complete(adapter, len(jobs))


@pytest.mark.asyncio
async def test_a_refined_query_can_divide_further_using_its_own_fresh_facets(cxs):
    us = (("locationCountry", "3c75e438-7852-4507-92dd-3390fc1a6e52"),)
    sale = (*us, ("jobFamilyGroup", "eb192c04-e2c4-4d0d-8be8-2ff193adfc50"))
    product = (*us, ("jobFamilyGroup", "16544508-987f-42c9-8ef2-06601b4b1fce"))
    cxs.facets[()] = [{"facetParameter": "locationCountry", "values": [
        {"id": us[0][1], "count": 8}, {"id": "ca", "count": 4},
    ]}]
    cxs.facets[us] = [
        {"facetParameter": "locationCountry", "values": [{"id": us[0][1], "count": 8}, {"id": "other", "count": 4}]},
        {"facetParameter": "jobFamilyGroup", "values": [{"id": sale[-1][1], "count": 4}, {"id": product[-1][1], "count": 4}]},
    ]
    cxs.children[us] = [1, 2, 3, 4, 11, 5, 6, 7, 10]
    cxs.children[sale] = [1, 2, 3, 4]
    cxs.children[product] = [5, 6, 7, 10]
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert {"JR10", "JR11"} <= {job.req_id for job in jobs}
    assert [call.offset for call in cxs.queries if call.facets == us] == [0, 2, 4]
    assert {call.facets for call in cxs.queries if len(call.facets) == 2} == {sale, product}
    assert {observation.query_key for observation in adapter.query_observations} == {
        term for term in adapter.planned_location_terms() if term != _TERM
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["ignored facet", "failed page", "short leaf", "repeated page", "bad envelope"])
async def test_an_unproven_partition_keeps_sightings_without_closure(cxs, failure):
    ca, us = _COUNTRIES
    next_page = Search(_TERM, ca, 2)
    if failure == "ignored facet":
        cxs.children[ca] = cxs.root
    elif failure == "failed page":
        cxs.responses[next_page] = [httpx.Response(404)]
    elif failure == "short leaf":
        cxs.responses[next_page] = [httpx.Response(200, json={"jobPostings": []})]
    elif failure == "repeated page":
        cxs.responses[next_page] = [httpx.Response(200, json={"jobPostings": [posting(2), posting(4)]})]
    else:
        cxs.responses[next_page] = [httpx.Response(200, json=[{"total": 4}])]
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert {f"JR{ident}" for ident in range(1, 8)} <= {job.req_id for job in jobs}
    assert any(query.facets == us for query in cxs.queries)
    assert not complete(adapter, len(jobs))
    if failure == "short leaf":
        assert adapter.drift.records_dropped == 2
    elif failure != "ignored facet":
        assert adapter.drift.listing_invalidated


@pytest.mark.asyncio
async def test_facet_budget_is_shared_by_terms_and_keeps_each_terms_parent_window(cxs, monkeypatch):
    monkeypatch.setattr(workday, "_MAX_FACET_REQUESTS", 3)
    cxs.responding_terms.add("Sunnyvale")
    adapter = adapter_for(cxs)

    jobs = await fetch(adapter)

    assert len([query for query in cxs.queries if query.facets]) == 3
    for term in cxs.responding_terms:
        assert [query.offset for query in cxs.queries if query.term == term and not query.facets] == [0, 2, 4]
    assert {f"JR{ident}" for ident in range(1, 7)} <= {job.req_id for job in jobs}
    assert adapter.truncated


@pytest.mark.asyncio
@pytest.mark.parametrize(("missing", "outcome"), [(1, SourceOutcome.LOSSY), (6, SourceOutcome.DEGRADED)])
async def test_a_posting_taken_down_during_a_long_walk_is_not_a_lost_page(missing, outcome):
    """500 postings over 25 pages: one row short is a moving board, which costs
    no facet requests and no absence count. Past the noise ratio it is a loss."""
    board = CXS(page_size=20, window=2000)
    board.root = list(range(1, 501))
    ca, us = _COUNTRIES
    board.children = {ca: board.root[:250], us: board.root[250:]}
    board.facets[()] = _by_country(250, 250)
    board.responses[Search(_TERM, (), 480)] = [httpx.Response(200, json={
        "jobPostings": [posting(ident) for ident in range(481, 501 - missing)],
    })]
    adapter = adapter_for(board)

    jobs = await fetch(adapter)

    stats = empty_stats()
    stats["scanned"] = len(jobs)
    stats["list_complete"] = judge_listing(stats, adapter, cut=False)
    assert classify_source_outcome(stats) is outcome and not stats["list_complete"]
    assert any(query.facets for query in board.queries) is (missing > 1)
    assert len(jobs) == (499 if missing == 1 else 500)


def _by_country(ca: int, us: int) -> list[dict]:
    return [{"facetParameter": "locationCountry", "values": [{"id": "ca", "count": ca}, {"id": "us", "count": us}]}]


def _parent_offsets(cxs: CXS) -> list[int]:
    return [query.offset for query in cxs.queries if query.term == _TERM and not query.facets]


async def _remembered(cxs: CXS) -> tuple[workday.WorkdayAdapter, set[str]]:
    adapter = adapter_for(cxs)
    adapter.prefer_recovery_facets = True
    return adapter, {job.req_id for job in await fetch(adapter)}


@pytest.mark.asyncio
async def test_a_remembered_facet_read_replaces_the_later_pages_it_covers(cxs):
    cxs.root = [1, 2, 3, 4, 5]
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2, 5], us: [3, 4]}
    cxs.facets[()] = _by_country(3, 2)

    adapter, found = await _remembered(cxs)

    assert found == {"JR1", "JR2", "JR3", "JR4", "JR5"}
    assert _parent_offsets(cxs) == [0]
    assert adapter.recovered_by_facets and not complete(adapter, len(found))


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", ["requests", "values", "counts"])
async def test_a_remembered_facet_read_that_cannot_cover_the_search_is_not_used(cxs, monkeypatch, limit):
    """Every posting the plain listing serves is still read when the facets
    are too many, cost too much, or count fewer postings than the search."""
    cxs.root = [1, 2, 3, 4, 5]
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2, 5], us: [3, 4]}
    cxs.facets[()] = _by_country(3, 1 if limit == "counts" else 2)
    if limit == "requests":
        monkeypatch.setattr(workday, "_MAX_FACET_REQUESTS", 2)
    elif limit == "values":
        monkeypatch.setattr(workday, "_MAX_FACET_VALUES", 1)

    adapter, found = await _remembered(cxs)

    assert found == {"JR1", "JR2", "JR3", "JR4", "JR5"}
    assert _parent_offsets(cxs) == [0, 2, 4]
    assert not any(query.facets for query in cxs.queries)
    assert complete(adapter, len(found)), "a plain, whole read keeps its closure authority"


@pytest.mark.asyncio
async def test_a_remembered_facet_read_that_falls_short_reads_the_rest_of_the_listing(cxs):
    """The counts promise the whole search and the facets serve less of it."""
    cxs.root = [1, 2, 3, 4, 5]
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2], us: [3]}
    cxs.facets[()] = _by_country(3, 2)

    adapter, found = await _remembered(cxs)

    assert found == {"JR1", "JR2", "JR3", "JR4", "JR5"}
    assert _parent_offsets(cxs) == [0, 2, 4]
    assert not adapter.recovered_by_facets, "the listing served everything, so the next scan starts with it"
    assert not complete(adapter, len(found))


@pytest.mark.asyncio
async def test_a_refused_facet_ends_the_remembered_read(cxs):
    cxs.root = [1, 2, 3, 4, 5]
    ca, us = _COUNTRIES
    cxs.children = {ca: [1, 2, 5], us: [3, 4]}
    cxs.facets[()] = _by_country(3, 2)
    cxs.responses[Search(_TERM, us, 0)] = [httpx.Response(403)]

    _, found = await _remembered(cxs)

    assert found == {"JR1", "JR2", "JR5"}
    assert _parent_offsets(cxs) == [0], "a refusal is not answered with more requests"


@pytest.mark.asyncio
async def test_a_remembered_facet_read_keeps_the_window_of_a_capped_search(cxs):
    """JR6 has no country, so only the parent's own window serves it."""
    _, found = await _remembered(cxs)

    assert found == {f"JR{ident}" for ident in _REQUIRED}
    assert _parent_offsets(cxs) == [0, 2, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_total", [True, -1, "6", None])
async def test_invalid_first_count_never_authorizes_closure(cxs, bad_total):
    cxs.responses[Search(_TERM, (), 0)] = [httpx.Response(200, json={
        "total": bad_total, "jobPostings": [posting(1), None],
    })]
    adapter = adapter_for(cxs)
    jobs = await fetch(adapter)

    assert [job.req_id for job in jobs] == ["JR1"]
    assert not complete(adapter, len(jobs))
    assert adapter.drift.records_dropped == 1
    assert [query.offset for query in cxs.queries if query.term == _TERM] == [0]


@pytest.mark.asyncio
async def test_discovery_uses_the_bounded_parent_walk(cxs):
    adapter = adapter_for(cxs)
    adapter._discovery = True
    adapter.discovery_max_pages = 2
    jobs = await fetch(adapter)

    assert [job.req_id for job in jobs] == ["JR1", "JR2", "JR3", "JR4"]
    assert [query.offset for query in cxs.queries if query.term == _TERM] == [0, 2]
    assert not any(query.facets for query in cxs.queries)
    assert adapter.truncated


@pytest.mark.asyncio
async def test_retry_after_applies_to_a_facet_post_and_a_refusal_is_not_retried(cxs, monkeypatch):
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    ca, us = _COUNTRIES
    rate_limited = Search(_TERM, ca, 0)
    refused = Search(_TERM, us, 0)
    cxs.responses[rate_limited] = [httpx.Response(429, headers={"Retry-After": "3"})]
    cxs.responses[refused] = [httpx.Response(403)]
    with tally_transport() as tally:
        jobs = await fetch(adapter_for(cxs))

    assert cxs.queries.count(rate_limited) == 2
    assert cxs.queries.count(refused) == 1
    assert 3.0 in sleeps
    assert tally.stats()["retries"] == 1
    assert {"JR8", "JR6"} <= {job.req_id for job in jobs}


@pytest.mark.asyncio
async def test_cancellation_during_a_facet_read_sends_no_further_requests(cxs):
    started = asyncio.Event()
    canceled = asyncio.Event()

    async def handler(request):
        response = cxs(request)
        if cxs.queries[-1].facets:
            started.set()
            try:
                await asyncio.Future()
            finally:
                canceled.set()
        return response

    task = asyncio.create_task(fetch(adapter_for(handler)))
    await asyncio.wait_for(started.wait(), timeout=10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert canceled.is_set()
    assert len([query for query in cxs.queries if query.facets]) == 1


def test_workday_boards_on_the_same_host_share_a_pacer_and_breaker():
    limiters, breakers = RateLimiterPool(), BreakerPool()
    tokens = ["wd1.myworkdaysite.com|careers|one", "wd1.myworkdaysite.com|jobs|two", "wd5.myworkdaysite.com|jobs|three"]
    one, two, three = [
        build_adapter(str(index), "workday", token, limiter_pool=limiters, breaker_pool=breakers)
        for index, token in enumerate(tokens)
    ]
    assert one._limiter is two._limiter and one._limiter is not three._limiter
    assert one._breaker is two._breaker and one._breaker is not three._breaker


@pytest.mark.asyncio
async def test_pipeline_persists_facet_discoveries_without_advancing_absence(cxs, db_session, scratch_scope, monkeypatch):
    async def respond(_transport, request):
        return cxs(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0.0)
    monkeypatch.setattr(post_passes, "POST_PASSES", ())
    await set_enabled_locations(db_session, ["silicon_valley"])
    company = await add_company(db_session, {
        "slug": "chipmaker", "display": "Chipmaker", "adapter": "workday",
        "board_token": "nvidia.wd5.myworkdayjobs.com|NVIDIAExternalCareerSite",
    })
    record_consent(company, "Follow this company on Workday.")
    company.enabled = True
    await db_session.commit()

    cxs.root = [1, 99]
    await pipeline.run_pipeline(companies=["chipmaker"])
    cxs.root = [1]
    await pipeline.run_pipeline(companies=["chipmaker"])
    held = (await db_session.scalars(select(Job).where(Job.req_id == "JR99"))).one()
    assert held.absent_scans == 1
    held.absent_since -= timedelta(hours=24)
    await db_session.commit()

    cxs.root = list(range(1, 10))
    cxs.details.clear()
    cxs.queries.clear()
    result = await pipeline.run_pipeline(companies=["chipmaker"])

    assert result["per_source"]["chipmaker"]["outcome"] == "truncated"
    assert result["closed"] == 0
    await db_session.refresh(held)
    assert (held.status, held.absent_scans) == ("open", 1)
    recovered = (await db_session.scalars(select(Job).where(Job.req_id == "JR8"))).one()
    assert recovered.description_text and "Build new products" in recovered.description_text
    assert list(await db_session.scalars(select(JobObservation).where(JobObservation.job_id == recovered.id)))
    assert cxs.details.count("JR8") == 1 and "JR1" not in cxs.details

    requests = len(cxs.queries), len(cxs.details)
    answer = await search(db_session, SearchInput(company=["chipmaker"]), workspace_id="workday-recovery")
    assert {held.id, recovered.id} <= {row[0] for row in answer.page.rows}
    assert (len(cxs.queries), len(cxs.details)) == requests

    cxs.queries.clear()
    capped = await pipeline.run_pipeline(companies=["chipmaker"], hydrate=False)
    assert capped["per_source"]["chipmaker"]["recovery"]["used"]
    assert _parent_offsets(cxs) == [0, 2, 4], "a capped search always reads its own window"

    cxs.queries.clear()
    result = await pipeline.run_pipeline(companies=["chipmaker"], max_list=1, hydrate=False)

    assert result["per_source"]["chipmaker"]["outcome"] == "capped"
    assert result["per_source"]["chipmaker"]["truncated"] is True
    assert not any(query.facets for query in cxs.queries)

    cxs.root = [1]
    result = await pipeline.run_pipeline(companies=["chipmaker"], hydrate=False)
    await db_session.refresh(held)

    assert result["per_source"]["chipmaker"]["outcome"] == "ok"
    assert result["closed"] == 1 and held.status == "closed"

    ca, us = _COUNTRIES
    cxs.root, cxs.children, cxs.facets = [1, 2, 3, 4, 5], {ca: [1, 2, 5], us: [3, 4]}, {(): _by_country(3, 2)}
    cxs.responses[Search(_TERM, (), 2)] = [httpx.Response(200, json={"jobPostings": []})]
    for offsets in ([0, 2], [0]):
        cxs.queries.clear()
        result = await pipeline.run_pipeline(companies=["chipmaker"], hydrate=False)
        assert result["per_source"]["chipmaker"]["recovery"]["used"] and result["closed"] == 0
        assert _parent_offsets(cxs) == offsets, "the scan after a recovery goes straight to the facets"
        assert any(query.facets for query in cxs.queries)
