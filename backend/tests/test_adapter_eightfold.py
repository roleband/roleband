"""Eightfold as a multi-tenant family, on both of its APIs.

The contract suite covers the v2 API. These tests cover the PCSX route and
envelope, camelCase fields, relative posting URL, and detail call.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from tracker.connectors import build_adapter, structure_job_detail
from tracker.connectors.listing.eightfold import parse_tenant
from tracker.connectors.recipes.outcome import classify_source_outcome
from tracker.schema import CheckRequest, PostingLiveness, RawJob, WorkplaceType
from tracker.workflows.collection_types import empty_stats, judge_listing

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "listings" / "eightfold"
PAYPAL = "paypal.eightfold.ai|paypal.com|pcsx"


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch):
    """Recovery passes are several requests to one host; the live pacer would
    make each test wait out real politeness delays."""
    from tracker.config import get_settings

    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text())


async def _collect(adapter, handler):
    requested: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        requested.append(request)
        return handler(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(recording)) as client:
        adapter._client = client
        jobs = [job async for job in adapter.fetch()]
        return jobs, requested, client


@pytest.mark.asyncio
async def test_a_pcsx_tenant_is_listed_from_the_pcsx_route_and_envelope():
    page = _load("pcsx_page1.json")
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)

    jobs, requested, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=page))

    assert [r.url.path for r in requested] == ["/api/pcsx/search"]
    assert requested[0].url.host == "paypal.eightfold.ai"
    assert requested[0].url.params["domain"] == "paypal.com"
    assert "num" not in requested[0].url.params  # a v2-only parameter
    assert [j.req_id for j in jobs] == [str(p["id"]) for p in page["data"]["positions"]]

    first = jobs[0]
    assert first.title == "Software Engineer"
    # `positionUrl` is relative on PCSX; a relative URL would be unopenable.
    assert first.url == "https://paypal.eightfold.ai/careers/job/274922421610"
    assert first.locations == ["Central Singapore, Singapore"]  # a place
    assert first.workplace_type is WorkplaceType.ONSITE
    assert first.posted_at == datetime.fromtimestamp(1789948800, tz=UTC)
    assert first.department == "Software Engineering"
    assert adapter.drift.listing_complete


@pytest.mark.asyncio
async def test_a_pcsx_tenant_hydrates_from_position_details():
    detail = _load("pcsx_detail.json")
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    requested: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request)
        return httpx.Response(200, json=detail)

    jobs, _, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_load("pcsx_page1.json")))
    job = jobs[0]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        await adapter.hydrate(job)

    assert requested[0].url.path == "/api/pcsx/position_details"
    assert requested[0].url.params["position_id"] == job.req_id
    assert requested[0].url.params["domain"] == "paypal.com"
    assert job.description_complete is True
    assert job.description_html.startswith("<p")
    assert job.detail_payload["jobDescription"] == job.description_html


@pytest.mark.asyncio
async def test_a_tenant_answering_the_wrong_api_breaks_the_listing_loudly():
    """PayPal's real answer on the v2 route. A tenant that moves product must
    surface as a broken listing — which suppresses closure — never as an empty
    board that would close every one of its postings."""
    adapter = build_adapter("paypal", "eightfold", board_token="paypal.eightfold.ai|paypal.com")

    jobs, requested, _ = await _collect(
        adapter, lambda _r: httpx.Response(403, json={"message": "Not authorized for PCSX"})
    )

    assert jobs == []
    assert requested[0].url.path == "/api/apply/v2/jobs"
    assert not adapter.drift.listing_complete


@pytest.mark.asyncio
async def test_netflix_stays_on_v2_with_no_stored_token():
    adapter = build_adapter("netflix", "eightfold")
    _, requested, _ = await _collect(adapter, lambda _r: httpx.Response(404))
    assert requested[0].url.host == "explore.jobs.netflix.net"
    assert requested[0].url.path == "/api/apply/v2/jobs"
    assert requested[0].url.params["domain"] == "netflix.com"


@pytest.mark.parametrize(
    ("token", "pcsx"),
    [("explore.jobs.netflix.net|netflix.com", False), (PAYPAL, True)],
)
def test_a_tenant_token_names_host_domain_and_api(token, pcsx):
    tenant = parse_tenant(token)
    assert tenant.pcsx is pcsx
    assert tenant.domain.endswith(".com")


@pytest.mark.parametrize(
    "token",
    ["paypal.eightfold.ai", "paypal.eightfold.ai|", "|paypal.com",
     "paypal.eightfold.ai|paypal.com|v3", "a|b|pcsx|extra"],
)
def test_a_malformed_tenant_token_is_refused_by_name(token):
    with pytest.raises(ValueError, match="eightfold"):
        parse_tenant(token)


@pytest.mark.asyncio
async def test_a_company_with_no_tenant_configured_is_refused_not_guessed():
    adapter = build_adapter("unknown-co", "eightfold")
    with pytest.raises(ValueError, match="no Eightfold host/domain configured"):
        await _collect(adapter, lambda _r: httpx.Response(200, json={}))


# -- a drifting sort ------------------------------------------------ #
# The relevance order can list one posting twice and never list the newest
# one; a timestamp pass lists it. Each case is one page per
# pass (count 3, page size 10), so the requests ARE the passes.

def _pcsx_page(ids: list[str], count: int = 3) -> dict:
    return {"data": {"count": count, "positions": [
        {"id": i, "name": f"Role {i}", "locations": ["London, United Kingdom"]} for i in ids
    ]}}


def _by_order(pages: dict[str, list[str]], count: int = 3):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_pcsx_page(pages[request.url.params["sort_by"]], count))
    return handler


@pytest.mark.asyncio
async def test_a_posting_one_order_hides_is_recovered_by_another():
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    jobs, requested, _ = await _collect(
        adapter, _by_order({"relevance": ["a", "b", "b"], "timestamp": ["a", "c", "b"]})
    )

    assert [r.url.params["sort_by"] for r in requested] == ["relevance", "timestamp"]
    assert sorted(j.req_id for j in jobs) == ["a", "b", "c"]  # each once, none lost
    assert adapter.drift.listing_complete


@pytest.mark.asyncio
async def test_a_listing_still_short_after_every_pass_is_not_complete():
    """Claiming this listing complete would close the posting it never showed."""
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    jobs, requested, _ = await _collect(
        adapter, _by_order({"relevance": ["a", "b", "b"], "timestamp": ["a", "b", "a"]})
    )

    assert len(requested) == 3
    assert sorted(j.req_id for j in jobs) == ["a", "b"]
    assert not adapter.drift.listing_complete


@pytest.mark.asyncio
async def test_a_listing_that_reaches_its_count_costs_one_pass():
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    _, requested, _ = await _collect(
        adapter, _by_order({"relevance": ["a", "b", "c"], "timestamp": []})
    )
    assert len(requested) == 1
    assert adapter.drift.listing_complete


# -- a board that shrinks during the walk ------------------------------- #
# Micron's board counts 2,883 and serves 2,880: postings close while a long walk
# is under way. The board's own end is a known shortfall, never a broken listing.

def _shrunk_board(count: int, served: int):
    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["start"])
        ids = [f"p{n}" for n in range(start, min(start + 10, served))]
        return httpx.Response(200, json=_pcsx_page(ids, count))
    return handler


def _outcome(adapter, scanned: int) -> str:
    stats = {**empty_stats(), "scanned": scanned}
    judge_listing(stats, adapter, cut=False)
    return classify_source_outcome(stats).value


@pytest.mark.asyncio
async def test_a_board_that_shrank_mid_walk_is_a_counted_loss_read_once():
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    jobs, requested, _ = await _collect(adapter, _shrunk_board(count=403, served=400))

    assert len(jobs) == 400
    # One pass: the board ran out, so no order can reach its count.
    assert {r.url.params["sort_by"] for r in requested} == {"relevance"}
    assert len(requested) == 41
    assert adapter.drift.records_dropped == 3
    assert not adapter.drift.listing_invalidated
    # Closure stays off, and three of 403 is a moving board, not a broken one.
    assert not adapter.drift.listing_complete
    assert _outcome(adapter, len(jobs)) == "lossy"


@pytest.mark.asyncio
async def test_a_board_that_ends_after_one_page_of_many_is_still_a_broken_listing():
    adapter = build_adapter("paypal", "eightfold", board_token=PAYPAL)
    jobs, _, _ = await _collect(adapter, _shrunk_board(count=403, served=10))

    assert len(jobs) == 10
    assert adapter.drift.records_dropped == 393
    assert not adapter.drift.listing_complete
    assert _outcome(adapter, len(jobs)) == "degraded"


# --------------------------------------------------------------------------- #
# NVIDIA: a tenant keyed by the employer's requisition id
# --------------------------------------------------------------------------- #


def _nvidia_page(*positions: dict) -> dict:
    return {"status": 200, "data": {"count": len(positions), "positions": list(positions)}}


@pytest.mark.asyncio
async def test_nvidia_is_listed_from_its_own_site_under_its_requisition_ids():
    """Its stored postings carry the ids of the Workday board behind the site:
    under Eightfold's own ids every one would close and be listed again as new."""
    adapter = build_adapter("nvidia", "eightfold")
    jobs, requested, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_load("nvidia_page1.json")))

    assert (requested[0].url.host, requested[0].url.path) == ("jobs.nvidia.com", "/api/pcsx/search")
    assert [j.req_id for j in jobs] == ["JR2008001", "JR2008501", "JR2008771", "JR2009196"]
    assert jobs[0].url == "https://jobs.nvidia.com/careers/job/893392197772"
    assert jobs[0].source_facts.posting_id == "893392197772", "the only id the detail route takes"
    # An office and "US, CA, Remote": the site says `remote_local`.
    assert jobs[1].workplace_type is WorkplaceType.REMOTE
    assert jobs[0].workplace_type is WorkplaceType.ONSITE
    assert adapter.drift.listing_complete and adapter.drift.alerts == []


@pytest.mark.asyncio
async def test_a_requisition_keyed_posting_is_read_and_checked_by_its_position_id():
    adapter = build_adapter("nvidia", "eightfold")
    jobs, _, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_load("nvidia_page1.json")))
    listed = jobs[0]
    stored = RawJob(company="nvidia", req_id=listed.req_id, title=listed.title, url=listed.url,
                    locations=[], description_complete=False)
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["position_id"])
        return httpx.Response(200, json=_load("nvidia_detail_JR2008001.json"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        for job in (listed, stored):
            await adapter.hydrate(job)
            assert job.description_complete
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=listed.source_facts.posting_id)])

    assert asked == ["893392197772"] * 3
    assert answers[1].liveness is PostingLiveness.LISTED
    structure_job_detail(listed, adapter.drift, payload=listed.detail_payload, source="eightfold")
    comp = listed.source_disclosed_comp
    assert (comp.base_min, comp.base_max, comp.currency, comp.pay_basis) == (232500, 442000, "USD", "base")


def _on_the_old_board(req_id: str) -> RawJob:
    return RawJob(company="nvidia", req_id=req_id, title="t", locations=[], description_complete=False,
                  url=f"https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/US/t_{req_id}")


@pytest.mark.asyncio
async def test_a_posting_stored_under_the_old_boards_address_is_found_by_its_requisition():
    """A scan rewrites only the postings it keeps. One outside the scope, stored
    without text, would else be asked for on every run and never filled, holding
    its place in the queue of postings that wait for text."""
    adapter = build_adapter("nvidia", "eightfold")
    asked: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        asked.append((request.url.path, params.get("query") or params.get("position_id")))
        return httpx.Response(200, json=_load(
            "nvidia_page1.json" if request.url.path.endswith("/search") else "nvidia_detail_JR2008501.json"))

    stored = _on_the_old_board("JR2008501")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        await adapter.hydrate(stored)
    listed = next(p for p in _load("nvidia_page1.json")["data"]["positions"] if p["atsJobId"] == "JR2008501")
    assert asked == [("/api/pcsx/search", "JR2008501"), ("/api/pcsx/position_details", str(listed["id"]))]
    assert stored.description_complete and stored.description_html


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [
    httpx.Response(200, json=_load("nvidia_page1.json")),  # rows, none of them this one
    httpx.Response(200, json={"data": {"count": 0, "positions": []}}),
    httpx.Response(200, json={"data": None}),
    httpx.Response(200, text="<html>Please wait</html>"),
    httpx.Response(503),
], ids=["other-requisitions", "none", "no-data", "not-json", "503"])
async def test_a_requisition_the_board_does_not_name_is_never_read_as_another(answer):
    adapter = build_adapter("nvidia", "eightfold")
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return answer

    stored = _on_the_old_board("JR200850")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        await adapter.hydrate(stored)
    assert asked == ["/api/pcsx/search"], "no detail is asked for"
    assert not stored.description_complete and stored.description_html is None
    assert adapter.drift.alerts, "said, not silent"


def _board(positions: dict[str, str], *, search: int = 200, count: int | None = None):
    """NVIDIA's routes over `{position id: requisition}`: a detail for each, 404
    for any other, and the search, which counts `count` rows in all. `asked`
    records what was requested."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if request.url.path.endswith("/search"):
            asked.append(f"search {params['query']}")
            rows = [{"id": int(p), "atsJobId": r, "name": "t"} for p, r in positions.items()]
            page = _nvidia_page(*rows)
            page["data"]["count"] = len(rows) if count is None else count
            return httpx.Response(search, json=page)
        asked.append(params["position_id"])
        if params["position_id"] not in positions:
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"data": {"id": int(params["position_id"]), "jobDescription": "<p>Text.</p>"}})

    return asked, handler


@pytest.mark.asyncio
@pytest.mark.parametrize(("positions", "search", "asked", "complete"), [
    ({"22": "JR1"}, 200, ["11", "search JR1", "22"], True),
    ({"22": "JR10"}, 200, ["11", "search JR1"], False),
    ({"11": "JR1"}, 200, ["11"], True),
], ids=["replaced", "gone", "still-there"])
async def test_a_position_replaced_under_its_requisition_is_followed(positions, search, asked, complete):
    adapter = build_adapter("nvidia", "eightfold")
    requested, handler = _board(positions, search=search)
    stored = RawJob(company="nvidia", req_id="JR1", title="t", locations=[], description_complete=False,
                    url="https://jobs.nvidia.com/careers/job/11")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        await adapter.hydrate(stored)
    assert (requested, stored.description_complete) == (asked, complete)


@pytest.mark.asyncio
@pytest.mark.parametrize(("positions", "search", "count", "liveness"), [
    ({"22": "JR1"}, 200, None, PostingLiveness.LISTED),
    ({"22": "JR1"}, 200, 40, PostingLiveness.LISTED),
    ({"22": "JR10"}, 200, None, PostingLiveness.GONE),
    ({}, 200, None, PostingLiveness.GONE),
    # Not on the first page, and there are more: it may be on the next.
    ({"22": "JR10"}, 200, 40, PostingLiveness.UNKNOWN),
    ({"22": "JR1"}, 503, None, PostingLiveness.UNKNOWN),
], ids=["another-position", "found-among-more", "absent", "nothing-found", "more-pages", "search-failed"])
async def test_a_job_is_gone_only_when_no_position_carries_its_requisition(positions, search, count, liveness):
    adapter = build_adapter("nvidia", "eightfold")
    _, handler = _board(positions, search=search, count=count)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id="11", requisition="JR1")])
    assert answers[1].liveness is liveness


@pytest.mark.asyncio
async def test_a_search_that_cannot_be_read_costs_its_own_posting_not_the_batch():
    """Raised, it would end the ask: the answers already collected and the
    postings behind it would all be lost."""
    adapter = build_adapter("nvidia", "eightfold")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search"):
            return httpx.Response(200, text="<html>Please wait</html>")
        position = request.url.params["position_id"]
        if position == "22":
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"data": {"id": int(position)}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter._client = client
        answers = await adapter.check_postings([
            CheckRequest(job_id=n, posting_id=f"{n}{n}", requisition=f"JR{n}") for n in (1, 2, 3)
        ])
    assert {n: answer.liveness for n, answer in answers.items()} == {
        1: PostingLiveness.LISTED, 2: PostingLiveness.UNKNOWN, 3: PostingLiveness.LISTED,
    }


@pytest.mark.asyncio
async def test_a_position_listed_without_an_address_gets_its_own_page_not_its_requisitions():
    """The careers page is found by position id, and a stored posting's position
    is read back from its address."""
    first, *_ = _load("nvidia_page1.json")["data"]["positions"]
    bare = {k: v for k, v in first.items() if k not in ("canonicalPositionUrl", "positionUrl")}
    adapter = build_adapter("nvidia", "eightfold")
    jobs, _, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_nvidia_page(bare)))
    assert [(j.req_id, j.url) for j in jobs] == [
        (first["atsJobId"], f"https://jobs.nvidia.com/careers/job/{first['id']}")
    ]


@pytest.mark.asyncio
async def test_the_creation_date_is_kept_under_its_own_name():
    """NVIDIA moves the posted date of all its postings at once. The date a
    requisition was made stays, and is no claim about when it was published."""
    adapter = build_adapter("nvidia", "eightfold")
    jobs, _, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_load("nvidia_page1.json")))
    first, facts = jobs[0], jobs[0].source_facts
    assert facts.source_created_at.date().isoformat() == "2025-11-10"
    assert first.posted_at.date().isoformat() == "2026-11-25" == facts.first_published_at.date().isoformat()


@pytest.mark.asyncio
async def test_two_positions_of_one_requisition_are_one_posting_and_a_whole_board():
    first, *_ = _load("nvidia_page1.json")["data"]["positions"]
    page = _nvidia_page(first, {**first, "id": 893399999999, "locations": ["US, TX, Austin"]})
    adapter = build_adapter("nvidia", "eightfold")
    jobs, requested, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=page))
    assert [j.req_id for j in jobs] == [first["atsJobId"]]
    assert len(requested) == 1 and adapter.drift.listing_complete, "nothing is missing, so nothing is read again"
    assert [a["message"] for a in adapter.drift.alerts] == ["requisition listed under two positions"]


@pytest.mark.asyncio
async def test_a_position_without_a_requisition_is_a_lost_record_not_a_posting_under_another_id():
    first, second, *_ = _load("nvidia_page1.json")["data"]["positions"]
    bare = {k: v for k, v in second.items() if k not in ("atsJobId", "displayJobId")}
    adapter = build_adapter("nvidia", "eightfold")
    jobs, _, _ = await _collect(adapter, lambda _r: httpx.Response(200, json=_nvidia_page(first, bare)))
    assert [j.req_id for j in jobs] == [first["atsJobId"]]
    assert adapter.drift.records_dropped and not adapter.drift.listing_complete


def test_a_range_per_level_is_read_with_the_posting_not_left_as_no_pay():
    """Left to the text pass, a stored band is cleared first: a raise reads as
    pay withdrawn. A tenant that prints a range per place still leaves it."""
    detail = _load("nvidia_detail_JR2008501.json")["data"]
    assert "for Level 5; and" in detail["jobDescription"]

    def read(company: str) -> RawJob:
        job = RawJob(company=company, req_id="JR2008501", title="t", url="u", locations=[], description_complete=True)
        structure_job_detail(job, build_adapter("nvidia", "eightfold").drift, payload=detail, source="eightfold")
        return job

    assert read("nvidia").raw_level == "Level 5/Level 6", "the site writes the range with an en dash"
    comp = read("nvidia").source_disclosed_comp
    assert (comp.base_min, comp.base_max, comp.currency, comp.pay_basis) == (232500, 442000, "USD", "base")
    assert read("paypal").source_disclosed_comp is None
