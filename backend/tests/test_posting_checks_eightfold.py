"""The Eightfold template's per-posting answer: Microsoft and the shared adapter.

Microsoft's careers site and the Eightfold tenants run one template, with two detail
routes: PCSX `position_details` and v2 `jobs/{id}`. Each answers 404 for a position id
it does not serve, while the posting's own page answers 200 for any address, because it
is a single-page app that renders before it knows whether the posting exists. These
tests hold the route, the status reading and the identity check, and the facts without
which the sweep never reaches the posting at all.
"""

from __future__ import annotations

import httpx
import pytest

from tracker.config import get_settings
from tracker.connectors import BreakerPool, build_adapter
from tracker.connectors.listing.eightfold import is_position
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    CheckRequest,
    PostingLiveness,
    RetrievalState,
)

MS_ID = "1970393557053102"
V2_ID = "790318993870"
PCSX_ID = "446716962794"

pytestmark = pytest.mark.usefixtures("no_escape")


def _adapter(slug: str, adapter: str, token: str, handler, monkeypatch, breaker_pool=None):
    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    return build_adapter(
        slug, adapter, token, consent="robots:agreed", breaker_pool=breaker_pool
    )


# --------------------------------------------------------------------------- #
# What each status means
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("status", "liveness", "evidence"),
    [
        (404, PostingLiveness.GONE, CheckEvidence.API_GONE),
        (410, PostingLiveness.GONE, CheckEvidence.API_GONE),
        (200, PostingLiveness.LISTED, CheckEvidence.API_SERVED),
        (401, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
        (429, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
        (503, PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER),
    ],
)
@pytest.mark.asyncio
async def test_microsoft_reads_its_position_details_route(status, liveness, evidence, monkeypatch):
    async def handler(request):
        # The route's own answer for an id it does not serve, body included, so
        # a reading that leans on the text rather than the status is visible.
        body = ({"status": 200, "data": {"id": int(MS_ID), "jobDescription": "<p>Role</p>"}}
                if status == 200
                else {"status": status, "error": {"message": "Position not found"}, "data": {}})
        return httpx.Response(status, json=body)

    adapter = _adapter("microsoft", "microsoft", None, handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id=MS_ID)])
    assert (answers[7].liveness, answers[7].evidence) == (liveness, evidence)


@pytest.mark.parametrize(
    ("slug", "token", "posting_id", "body"),
    [
        ("netflix", "explore.jobs.netflix.net|netflix.com", V2_ID,
         {"id": int(V2_ID), "job_description": "<p>Role</p>"}),
        ("qualcomm", "careers.qualcomm.com|qualcomm.com|pcsx", PCSX_ID,
         {"status": 200, "data": {"id": int(PCSX_ID), "jobDescription": "<p>Role</p>"}}),
    ],
)
@pytest.mark.asyncio
async def test_eightfold_reads_both_of_its_detail_shapes(slug, token, posting_id, body, monkeypatch):
    """v2 serves the position bare, PCSX wraps it in `data`; one reading covers both."""
    async def handler(request):
        return httpx.Response(200, json=body)

    adapter = _adapter(slug, "eightfold", token, handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=3, posting_id=posting_id)])
    assert (answers[3].liveness, answers[3].evidence) == (
        PostingLiveness.LISTED, CheckEvidence.API_SERVED
    )


@pytest.mark.parametrize(
    ("slug", "adapter_name", "token", "posting_id"),
    [
        ("microsoft", "microsoft", None, MS_ID),
        ("netflix", "eightfold", "explore.jobs.netflix.net|netflix.com", V2_ID),
        ("qualcomm", "eightfold", "careers.qualcomm.com|qualcomm.com|pcsx", PCSX_ID),
    ],
)
@pytest.mark.asyncio
async def test_a_200_that_is_not_the_position_asked_about_answers_nothing(
    slug, adapter_name, token, posting_id, monkeypatch
):
    """A proxy's 200, or a tenant answering some other position: neither says this
    posting is still there, and reading it as LISTED would clear a genuine streak."""
    async def handler(request):
        return httpx.Response(200, json={"status": 200, "data": {"id": 999}, "id": 999})

    adapter = _adapter(slug, adapter_name, token, handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=posting_id)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.asyncio
async def test_a_body_that_is_not_json_answers_nothing_and_keeps_the_batch(monkeypatch):
    """One posting's bad answer must not end the asks after it."""
    async def handler(request):
        return httpx.Response(200, content=b"<html>not json</html>")

    adapter = _adapter("microsoft", "microsoft", None, handler, monkeypatch)
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(job_id=1, posting_id=MS_ID),
            CheckRequest(job_id=2, posting_id="1970393557053546"),
        ])
    assert [answers[1].liveness, answers[2].liveness] == [PostingLiveness.UNKNOWN] * 2


# --------------------------------------------------------------------------- #
# Which route is asked
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_microsoft_asks_the_api_and_never_the_postings_page(monkeypatch):
    asked = []

    async def handler(request):
        asked.append(str(request.url))
        return httpx.Response(404, json={"status": 404})

    adapter = _adapter("microsoft", "microsoft", None, handler, monkeypatch)
    async with adapter:
        await adapter.check_postings([CheckRequest(job_id=1, posting_id=MS_ID)])
    (url,) = asked
    assert url.startswith("https://apply.careers.microsoft.com/api/pcsx/position_details")
    assert f"position_id={MS_ID}" in url and "domain=microsoft.com" in url
    assert "/careers/job/" not in url, "the posting's page answers 200 for any address"


@pytest.mark.parametrize(
    ("slug", "token", "posting_id", "expected"),
    [
        ("netflix", "explore.jobs.netflix.net|netflix.com", V2_ID,
         f"https://explore.jobs.netflix.net/api/apply/v2/jobs/{V2_ID}?domain=netflix.com"),
        ("qualcomm", "careers.qualcomm.com|qualcomm.com|pcsx", PCSX_ID,
         f"https://careers.qualcomm.com/api/pcsx/position_details?position_id={PCSX_ID}"
         "&domain=qualcomm.com&hl=en"),
    ],
)
@pytest.mark.asyncio
async def test_each_eightfold_tenant_is_asked_on_its_own_route(
    slug, token, posting_id, expected, monkeypatch
):
    asked = []

    async def handler(request):
        asked.append(str(request.url))
        return httpx.Response(404, json={})

    adapter = _adapter(slug, "eightfold", token, handler, monkeypatch)
    async with adapter:
        await adapter.check_postings([CheckRequest(job_id=1, posting_id=posting_id)])
    assert asked == [expected]


def test_is_position_reads_both_shapes_and_refuses_what_it_cannot_read():
    class Resp:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            if self._payload is None:
                raise ValueError("not json")
            return self._payload

    assert is_position(Resp({"data": {"id": 1001}}), "1001")
    assert is_position(Resp({"id": 1001}), "1001")
    assert not is_position(Resp({"data": {"id": 1002}}), "1001")
    assert not is_position(Resp({"data": {}}), "1001")
    assert not is_position(Resp([{"id": 1001}]), "1001")
    assert not is_position(Resp(None), "1001")


# --------------------------------------------------------------------------- #
# The facts without which the sweep never reaches the posting
# --------------------------------------------------------------------------- #


def _row(slug, adapter_name, token, monkeypatch, item, **kw):
    async def handler(request):  # pragma: no cover - no request is made here
        raise AssertionError("the row builder makes no request")

    adapter = _adapter(slug, adapter_name, token, handler, monkeypatch)
    if adapter_name == "microsoft":
        return adapter._to_rawjob(item)
    return adapter._to_rawjob(item, adapter.tenant, **kw)


MS_ROW = {
    "id": int(MS_ID),
    "name": "Principal Engineer",
    "atsJobId": "200035405",
    "displayJobId": "200035405",
    "standardizedLocations": ["Redmond, WA, US"],
    "postedTs": "2026-11-20T00:00:00Z",
    "department": "Cloud",
    "workLocationOption": "hybrid",
}
V2_ROW = {
    "id": int(V2_ID),
    "name": "Senior Engineer",
    "ats_job_id": "JR42491",
    "display_job_id": "JR42491",
    "locations": ["Los Gatos, California"],
    "t_create": 1764547200,
    "department": "Streaming",
}


@pytest.mark.parametrize(
    ("slug", "adapter_name", "token", "item", "posting_id", "tenant_identity"),
    [
        ("microsoft", "microsoft", None, MS_ROW, MS_ID, "microsoft.com"),
        ("netflix", "eightfold", "explore.jobs.netflix.net|netflix.com", V2_ROW, V2_ID,
         "explore.jobs.netflix.net|netflix.com"),
    ],
)
def test_a_sighting_records_the_facts_the_sweeps_queue_requires(
    slug, adapter_name, token, item, posting_id, tenant_identity, monkeypatch
):
    """`due_postings` reaches a posting only through these four fields: its provider
    must be the company's own adapter, its `posting_id` must be non-empty and must not
    be the underlying job's id, and its `tenant_identity` must be null or the company's
    current board token. A row failing any of them is never asked about, silently."""
    facts = _row(slug, adapter_name, token, monkeypatch, item).source_facts
    assert facts is not None
    assert facts.provider == adapter_name
    assert facts.posting_id == posting_id
    assert facts.source_job_id is None
    assert facts.tenant_identity == tenant_identity
    assert facts.access_surface is AccessSurface.UNDOCUMENTED_ENDPOINT
    assert facts.requisition_label in {"200035405", "JR42491"}
    assert facts.compensation.state is RetrievalState.NOT_REQUESTED, (
        "pay is in the detail route's HTML, and not asking must not read as nothing stated"
    )


def test_an_eightfold_row_without_a_position_id_records_no_facts(monkeypatch):
    """`req_id` falls back to the employer's requisition label, which the detail route
    does not take: it answers 404 for that, which would read as a posting taken down.
    No facts at all is what keeps such a row out of the sweep."""
    row = _row("netflix", "eightfold", "explore.jobs.netflix.net|netflix.com", monkeypatch,
               {"name": "Senior Engineer", "ats_job_id": "JR42491", "locations": []})
    assert row is not None and row.req_id == "JR42491"
    assert row.source_facts is None


def test_the_facts_posting_id_is_the_id_the_detail_route_takes(monkeypatch):
    """The two halves agree: the id a sighting records is the id the check asks about.
    They are written in different methods, so nothing but a test holds them together."""
    facts = _row("qualcomm", "eightfold", "careers.qualcomm.com|qualcomm.com|pcsx", monkeypatch,
                 {"id": int(PCSX_ID), "name": "Engineer", "locations": []}).source_facts
    assert facts is not None

    async def handler(request):  # pragma: no cover - asserted through `asked`
        return httpx.Response(404, json={})

    adapter = _adapter("qualcomm", "eightfold", "careers.qualcomm.com|qualcomm.com|pcsx",
                       handler, monkeypatch)
    assert facts.posting_id in adapter._detail_url(adapter.tenant, facts.posting_id)


# --------------------------------------------------------------------------- #
# What a pacer refusing to send costs the batch
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("slug", "adapter", "token", "served"),
    [
        ("microsoft", "microsoft", "microsoft", {"data": {"id": MS_ID}}),
        ("netflix", "eightfold", "explore.jobs.netflix.net|netflix.com", {"id": V2_ID}),
    ],
)
@pytest.mark.asyncio
async def test_an_open_circuit_keeps_the_answers_already_given_and_asks_no_further(
    slug, adapter, token, served, monkeypatch
):
    # One breaker per host serves the whole sweep and refuses to send by
    # raising. Were that raise to leave the batch, the answers this company had
    # already given would be discarded and asked for again next pass, and a
    # posting the pacer never sent for would be recorded as an ask that failed,
    # which is a different fact about a different thing.
    asked: list[str] = []

    async def handler(request):
        asked.append(str(request.url))
        if len(asked) == 1:
            return httpx.Response(200, json=served)
        return httpx.Response(503, json={})

    monkeypatch.setattr(get_settings(), "scraper_breaker_threshold", 1)
    built = _adapter(slug, adapter, token, handler, monkeypatch, breaker_pool=BreakerPool())
    first = MS_ID if adapter == "microsoft" else V2_ID

    async with built:
        answers = await built.check_postings([
            CheckRequest(job_id=1, posting_id=first),
            CheckRequest(job_id=2, posting_id="2002"),
            CheckRequest(job_id=3, posting_id="3003"),
        ])

    assert answers[1].liveness is PostingLiveness.LISTED, "a real answer survives the refusal"
    assert answers[2].liveness is PostingLiveness.UNKNOWN, "asked, and gave no answer"
    assert 3 not in answers, "never asked, so nothing is reported for it"
    assert len(asked) == 2, "the refusal cost no request of its own"
