"""Atlassian's own careers page.

The contracts, each on what a seeker would get wrong if it broke:

* **The gallery is the listing.** Every posting the page ships is read, linked
  at Atlassian's own page for it. A page without the gallery, or with an empty
  one, invalidates: neither may close a role.
* **Locations are places.** Every supported form of `"City - Country - address"`
  becomes a city or a country, never the typed street address; remote entries
  mark the role remote without inventing a place.
* **Repeats are not losses.** A row listed twice is one posting; a repeat that
  DIFFERS is noted, not dropped.
* **Each block of a posting is what it says.** The blocks carry no names, so
  the reader names them, and the pay paragraph that opens some qualifications
  never takes their place.
* **Pay comes only from Atlassian's pay statement**, wherever the posting
  writes it: a figure in any other prose is never a band.
* **The token checker can read it.** The probe targets the one fixed route,
  counts its postings and reports identity `unstated` (the listing names no
  tenant).

"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from scripts.check_catalog_tokens import (
    CATALOG_ONLY,
    LIVE,
    UNSTATED,
    Probe,
    board_probe_for,
    check_probe,
)
from tests.contracts.conftest import fixture_dir, load_fixture
from tracker.connectors import build_adapter, structure_job_detail
from tracker.connectors.detail.base import PAY_SECTION_KEY, sections_to_text
from tracker.connectors.extract.composition import rich_text_html
from tracker.connectors.listing.atlassian import (
    CAREERS_URL,
    gallery_rows,
    parse_location,
    posting_fields,
)
from tracker.intelligence_runtime.disclosed_comp import pay_input_text
from tracker.platform.ratelimit import RateLimiter
from tracker.schema import AccessSurface, EmploymentType, RawJob, WorkplaceType

PAGE = load_fixture("atlassian", "page1.json")["html"]
ROWS = gallery_rows(PAGE)


def _posting(req_id: str) -> str:
    return (fixture_dir("atlassian") / f"posting_{req_id}.html").read_text()


def _page(kind: str, name: str, *values: object) -> str:
    found = [{"type": kind, "parameters": {name: {"value": value}}} for value in values]
    composition = json.dumps({"type": "page", "slots": {"content": found}})
    return f"<script>window._uniformPreloadedComposition={composition};</script>"


def _gallery(*rows: object) -> str:
    return _page("careersGallery", "data", list(rows))


def _nested(kind: str, *components: dict) -> dict:
    return {"type": kind, "parameters": {}, "slots": {"component": list(components)}}


def _doc(*paragraphs: str) -> dict:
    return {"nodeType": "document", "content": [
        {"nodeType": "paragraph", "content": [{"nodeType": "text", "value": text, "marks": []}]}
        for text in paragraphs
    ]}


def _adapter(page: str = PAGE, posting: str | None = None, status: int = 200):
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if str(request.url) == CAREERS_URL:
            return httpx.Response(status, text=page)
        return httpx.Response(200, text=posting) if posting is not None else httpx.Response(404, text="Not found")

    adapter = build_adapter("atlassian", "atlassian")
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    adapter._limiter = RateLimiter(0)
    adapter.asked = asked
    return adapter


async def _jobs(adapter):
    return [job async for job in adapter.fetch()]


async def _read(req_id: str, page: str | None = None) -> RawJob:
    """A posting listed, read at its own page and structured, as a scan does."""
    adapter = _adapter(posting=page or _posting(req_id))
    job = next(j for j in await _jobs(adapter) if j.req_id == req_id)
    await adapter.hydrate(job)
    structure_job_detail(job, adapter.drift, payload=job.detail_payload, source="atlassian")
    return job


@pytest.mark.parametrize(("raw", "label", "remote"), [
    ("San Francisco - United States -   San Francisco, California 94104 United States",
     "San Francisco, United States", False),
    ("Remote - UK - Remote", "UK", True),
    ("Remote - Remote", None, True),
    ("Mountain View - United States or Remote -   Mountain View, California 94041 United States",
     "Mountain View, United States", True),
    ("Canada -     Canada", "Canada", False),
    ("Remote - Netherlands -     Netherlands", "Netherlands", True),
    ("Gdańsk - Poland -   Gdańsk,  80-280 Poland", "Gdańsk, Poland", False),
])
def test_every_measured_location_form_becomes_a_place(raw, label, remote):
    place, is_remote = parse_location(raw)
    assert (place.label if place else None) == label
    assert is_remote is remote
    assert not any(ch.isdigit() for ch in (label or "")), "never the typed street address"


@pytest.mark.asyncio
async def test_the_gallery_is_the_whole_listing():
    adapter = _adapter()
    jobs = {j.req_id: j for j in await _jobs(adapter)}

    assert len(jobs) == len(ROWS) == 201
    assert adapter.drift.listing_complete and adapter.drift.alerts == []
    assert adapter.asked == [CAREERS_URL], "one request is the whole board"
    london = jobs["32421"]
    assert london.title == "Principal Backend Software Engineer" and london.department == "Engineering"
    assert london.locations == ["London, United Kingdom", "UK"]
    assert london.workplace_type is WorkplaceType.REMOTE
    offices = jobs["26268"]
    assert offices.locations == ["San Francisco, United States", "Seattle, United States"]
    assert offices.workplace_type is WorkplaceType.UNKNOWN, "no remote entry: not asserted either way"
    assert london.source_facts.access_surface is AccessSurface.HTML
    assert jobs["27306"].source_facts.employment_type_normalized is EmploymentType.FULL_TIME
    # Atlassian states no place for these: listed, and never placed by a guess.
    placeless = {j.req_id: j.workplace_type for j in jobs.values() if not j.locations}
    assert placeless == dict.fromkeys(["29848", "29749", "29748", "26757"], WorkplaceType.UNKNOWN)


@pytest.mark.asyncio
async def test_a_posting_links_to_atlassians_own_page_not_the_apply_host():
    jobs = await _jobs(_adapter())
    assert all(j.url == f"https://www.atlassian.com/company/careers/details/{j.req_id}" for j in jobs)


@pytest.mark.asyncio
async def test_a_repeated_row_is_one_posting_and_a_changed_repeat_is_noted():
    first = ROWS[0]
    adapter = _adapter(_gallery(first, first))
    assert len(await _jobs(adapter)) == 1
    assert adapter.drift.listing_complete and adapter.drift.alerts == []

    changed = {**first, "fields": {**first["fields"], "title": "Something else"}}
    adapter = _adapter(_gallery(first, changed))
    assert [j.title for j in await _jobs(adapter)] == [first["fields"]["title"]]
    assert any("different content" in str(a) for a in adapter.drift.alerts)
    assert adapter.drift.listing_complete, "a changed repeat is not a lost posting"


@pytest.mark.asyncio
async def test_a_row_that_is_not_a_posting_is_counted_as_lost():
    adapter = _adapter(_gallery(ROWS[0], "text", {"sys": {}}, {"fields": {"id": "1", "title": None}}))
    assert len(await _jobs(adapter)) == 1
    assert adapter.drift.records_dropped == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(("page", "status"), [
    ("<html>Service unavailable</html>", 200),
    ("<script>window._uniformPreloadedComposition={not json;</script>", 200),
    (_page("heading", "text", "Browse jobs"), 200),
    (_gallery(), 200),
    (PAGE, 503),
], ids=["no-composition", "unreadable", "no-gallery", "empty-gallery", "503"])
async def test_a_page_that_is_not_the_board_invalidates_the_listing(page, status, monkeypatch):
    from tracker.config import get_settings

    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    adapter = _adapter(page, status=status)
    assert await _jobs(adapter) == []
    assert adapter.drift.alerts, "said by the read itself"
    adapter.drift.settle_listing(scanned=0)
    assert not adapter.drift.listing_complete and not adapter.drift.empty_proven


@pytest.mark.asyncio
async def test_a_posting_page_gives_the_text_and_the_band():
    job = await _read("31398")

    assert job.description_complete
    sections = {s.key: s.content for s in job.description_sections}
    assert "product team behind Guard" in sections["responsibilities"]
    # Its qualifications open with the pay paragraph and go on to the
    # requirements: they are the qualifications, and the paragraph that stands
    # before the ranges is the compensation.
    assert "Benefits & Perks" in sections["qualifications"]
    assert "Benefits & Perks" not in sections["compensation"]
    comp = job.source_disclosed_comp
    assert (comp.base_min, comp.base_max, comp.currency) == (197100, 257325, "USD")
    pay = job.description_sections[-1]
    assert pay.key == PAY_SECTION_KEY and "Zone C: $163,593 - $213,580" in pay.content
    # The model pay pass reads that block, not the whole description.
    stored = SimpleNamespace(
        description_sections=[s.as_dict() for s in job.description_sections],
        description_text=sections_to_text(job.description_sections),
    )
    assert pay_input_text(stored) == (pay.content, "pay_section")


@pytest.mark.asyncio
@pytest.mark.parametrize(("req_id", "band", "home"), [
    # Its ranges block prints "$0 - $0"; the pay paragraph states the ranges.
    ("26268", (54, 61), "compensation"),
    # It has no ranges block; the qualifications state them, as a list.
    ("26843", (43, 51), "qualifications"),
])
async def test_pay_written_inside_another_block_is_still_the_postings_pay(req_id, band, home):
    job = await _read(req_id)
    comp = job.source_disclosed_comp
    assert (comp.base_min, comp.base_max, comp.currency, comp.pay_period) == (*band, "USD", "hour")
    assert comp.pay_basis == "base", "the posting calls them base pay ranges"
    sections = {s.key: s.content for s in job.description_sections}
    assert "Zone C" in sections[PAY_SECTION_KEY] and "$0" not in sections[PAY_SECTION_KEY]
    assert "/hr" not in sections[home], "moved, not said twice"
    assert "bonuses, commissions, and equity" in sections[home], "only the statement moves"


@pytest.mark.asyncio
async def test_pay_is_called_base_only_where_the_posting_calls_it_base():
    # A ranges block and no pay paragraph.
    assert (await _read("25999")).source_disclosed_comp.pay_basis == "base"

    bare = _page("bodyContent", "body", _doc("Who we are"), _doc("The role"), _doc("You", "Zone A: $53/hr - $59/hr"))
    comp = (await _read("31398", bare)).source_disclosed_comp
    assert (comp.base_min, comp.base_max) == (53, 59) and comp.pay_basis != "base"


@pytest.mark.asyncio
async def test_a_countrys_line_is_pay_only_under_atlassians_sentence():
    sentence = "In Canada, for this role, our current base pay range for new hires is:"
    you = _doc("You", sentence, "\n", "Canada: CA$94,500 - CA$123,375", "Benefits")
    job = await _read("31398", _page("bodyContent", "body", _doc("Who we are"), _doc("The role"), you))
    comp = job.source_disclosed_comp
    assert (comp.base_min, comp.base_max, comp.currency, comp.pay_basis) == (94500, 123375, "CAD", "base")
    assert "Benefits" in next(s.content for s in job.description_sections if s.key == "qualifications")

    deals = _doc("You", "Deal size: $94,500 - $123,375")
    job = await _read("31398", _page("bodyContent", "body", _doc("Who we are"), _doc("The role"), deals))
    assert job.source_disclosed_comp is None


@pytest.mark.parametrize("inside", [False, True], ids=["own-blocks", "inside-other-blocks"])
def test_every_countrys_statement_is_kept_and_a_blank_form_is_not(inside):
    us = ["In The United States, our current base pay ranges for new hires in each zone are:", "Zone A: $100,000 - $120,000"]
    canada = ["In Canada, for this role, our current base pay range for new hires is:", "Canada: CA$94,500 - CA$123,375"]
    blank = _doc(us[0], "Zone A: $0 - $0")
    blocks = [_doc("Who we are"), _doc("The role", *us), blank, _doc("You", *canada)] if inside else [
        _doc("Who we are"), _doc("The role"), _doc(*us), blank, _doc(*canada), _doc("You")]
    fields = posting_fields(_page("bodyContent", "body", *blocks))
    assert "$100,000" in fields["payRanges"] and "CA$94,500" in fields["payRanges"]
    assert "$0" not in "".join(fields.values())
    assert fields["responsibilities"] == "<p>The role</p>" and fields["qualifications"] == "<p>You</p>"


@pytest.mark.asyncio
@pytest.mark.parametrize("prose", [
    "At Atlassian, we strive to design equitable pay. Base pay between $100,000 - $150,000 is typical.",
    "Typical deals: $150,000 - $400,000 a year.",
    "Zone A: $0 - $0",
])
async def test_no_band_is_read_from_other_prose_or_a_blank_form(prose):
    page = _page("bodyContent", "body", _doc("Who we are"), _doc("The role"), _doc(prose), _doc("You"))
    job = await _read("31398", page)
    assert job.source_disclosed_comp is None
    assert any(prose in s.content for s in job.description_sections)
    assert all(s.key != PAY_SECTION_KEY for s in job.description_sections), "the words stay where they were"


def test_components_are_found_at_any_depth_and_in_page_order():
    def block(text):
        return {"type": "bodyContent", "parameters": {"body": {"value": _doc(text)}}}

    gallery = {"type": "careersGallery", "parameters": {"data": {"value": [ROWS[0]]}}}
    page = _nested(
        "page",
        _nested("blockContainer", {"type": "heading", "parameters": {}}, _nested("columnLayout", block("Who we are"))),
        _nested("columnLayout", _nested("blockContainer", gallery), block("The role")),
        block("You"),
    )
    html = f"<script>window._uniformPreloadedComposition={json.dumps(page)};</script>"
    assert gallery_rows(html) == [ROWS[0]]
    assert posting_fields(html) == {
        "overview": "<p>Who we are</p>", "responsibilities": "<p>The role</p>", "qualifications": "<p>You</p>",
    }


def test_requirements_that_stand_before_the_pay_ranges_are_not_the_compensation():
    fields = posting_fields(_posting("25999"))
    assert "Minimum Qualifications" in fields["qualifications"] and "Benefits" in fields["qualifications"]
    assert "compensation" not in fields and "$146,700" in fields["payRanges"]


def test_requirements_that_open_with_the_pay_paragraph_are_not_the_compensation():
    prose = "At Atlassian, we strive to design equitable, explainable, and competitive compensation programs."
    fields = posting_fields(_page("bodyContent", "body", _doc("Who we are"), _doc("The role"), _doc(prose, "Your background")))
    assert "Your background" in fields["qualifications"] and "compensation" not in fields


@pytest.mark.asyncio
async def test_a_stored_posting_is_read_by_its_id_whatever_address_it_holds():
    adapter = _adapter(posting=_posting("31398"))
    stored = RawJob(company="atlassian", req_id="31398", title="Principal Product Manager",
                    url="https://globalcareers-atlassian.icims.com/jobs/31398/x/job", description_complete=False)
    await adapter.hydrate(stored)
    assert adapter.asked == ["https://www.atlassian.com/company/careers/details/31398"]
    assert stored.description_complete


@pytest.mark.asyncio
@pytest.mark.parametrize("posting", [None, "<html></html>", _page("bodyContent", "body", _doc(" "))],
                         ids=["404", "no-composition", "blank"])
async def test_a_posting_page_with_no_text_never_claims_a_complete_read(posting):
    adapter = _adapter(posting=posting)
    job = (await _jobs(adapter))[0]
    await adapter.hydrate(job)
    assert not job.description_complete and job.description_html is None
    assert adapter.drift.alerts, "said, not silent"


def test_rich_text_keeps_every_word_and_adds_no_markup_of_the_sources():
    def text(value, *marks):
        return {"nodeType": "text", "value": value, "marks": [{"type": m} for m in marks]}

    def paragraph(*content):
        return {"nodeType": "paragraph", "content": list(content)}

    def link(uri):
        return {"nodeType": "hyperlink", "data": {"uri": uri}, "content": [text("here")]}

    assert rich_text_html(paragraph(text("<img onerror=x> R&D"))) == "<p>&lt;img onerror=x&gt; R&amp;D</p>"
    assert rich_text_html(link('https://a.test/"x')) == '<a href="https://a.test/&quot;x">here</a>'
    assert rich_text_html(link("javascript:alert(1)")) == "here"
    # A bold label set against its paragraph is broken off it; bold inside a
    # sentence is not.
    assert rich_text_html(paragraph(text("About us", "bold"), text("We make"))) == "<p><strong>About us</strong><br>We make</p>"
    assert "<br>" not in rich_text_html(paragraph(text("Jira", "bold"), text(" and more")))
    assert rich_text_html({"nodeType": "new-kind", "content": [paragraph(text("kept"))]}) == "<p>kept</p>"
    assert rich_text_html(paragraph(text("\n"))) == ""


@pytest.mark.asyncio
async def test_the_token_checker_reads_the_fixed_route():
    probe = board_probe_for("atlassian")
    assert probe.url_for("atlassian") == CAREERS_URL and probe.read_count(PAGE) == 201
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=PAGE))) as client:
        result = await check_probe(client, Probe("atlassian", "atlassian", "atlassian", CATALOG_ONLY))
    assert result["state"] == LIVE and result["identity"] == UNSTATED
