"""Google's per-posting answer, read from the record its page was built from.

A Google posting page answers 200 for any id at all, and a page for a posting
that came down still shows a list of other jobs. What tells the two apart is the
page's own state: the answer of the site's data service about the one id the
page was asked for. The contracts, each on what a person would get wrong if it
broke:

* **A posting is gone only when the service answered with nothing about it**
  while it did answer about the other jobs on the page.
* **Words are never read.** "Job not found" beside a record is a live posting.
* **Anything unreadable is no answer**, so a redesigned page, an outage or a
  consent wall never moves a role towards closed.
* **The posting is reachable at all**: the listing records the id the check asks
  by, for Google and for the DeepMind board on the same site, and a row stored
  without one is repaired from its own address.

The two pages are the site's own, cut to the parts that are read.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from tests.factories import make_job
from tracker.config import get_settings
from tracker.connectors import build_adapter
from tracker.db.models import Favorite, TrackedCompany
from tracker.schema import CheckEvidence, CheckRequest, PostingLiveness
from tracker.workflows.posting_checks import due_postings
from tracker.workflows.posting_facts_backfill import repaired_facts

pytestmark = pytest.mark.usefixtures("no_escape")

FIXTURES = Path(__file__).parent / "fixtures" / "listings" / "google"
HELD = (FIXTURES / "posting_held.html").read_text()
NOT_HELD = (FIXTURES / "posting_not_held.html").read_text()
LIVE, GONE = "79361738150945478", "80673213930971846"
NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
PAGE = "https://www.google.com/about/careers/applications/jobs/results"


def _adapter(handler, monkeypatch, slug="google", token=None):
    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, **k: httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=True
        ),
    )
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)
    return build_adapter(slug, "google", token, consent="robots:agreed")


async def _ask(monkeypatch, page: str, posting_id: str, *, status: int = 200):
    async def handler(request):
        assert request.url.query == b"", "the paged results are what the site asks robots to leave alone"
        return httpx.Response(status, text=page)

    async with _adapter(handler, monkeypatch) as adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id=posting_id)])
    return answers[7].liveness, answers[7].evidence


LISTED = (PostingLiveness.LISTED, CheckEvidence.API_SERVED)
TAKEN_DOWN = (PostingLiveness.GONE, CheckEvidence.API_GONE)
NO_ANSWER = (PostingLiveness.UNKNOWN, CheckEvidence.NO_ANSWER)


@pytest.mark.asyncio
async def test_a_page_with_the_postings_record_is_listed(monkeypatch):
    assert await _ask(monkeypatch, HELD, LIVE) == LISTED


@pytest.mark.asyncio
async def test_a_page_whose_record_is_empty_is_gone(monkeypatch):
    assert await _ask(monkeypatch, NOT_HELD, GONE) == TAKEN_DOWN


def _swap(page: str, old: str, new: str) -> str:
    assert old in page, f"the page no longer carries {old!r}"
    return page.replace(old, new)


def _record(page: str, key: str) -> str:
    """One data callback, as the page writes it."""
    start = page.index(f"AF_initDataCallback({{key: '{key}'")
    return page[start:page.index("</script>", start)]


@pytest.mark.asyncio
async def test_the_records_are_read_in_whatever_order_and_number_the_page_gives_them(monkeypatch):
    held, listing = _record(NOT_HELD, "ds:0"), _record(NOT_HELD, "ds:1")
    turned = NOT_HELD.replace(held, "@").replace(listing, held).replace("@", listing)
    assert await _ask(monkeypatch, turned, GONE) == TAKEN_DOWN
    renumbered = NOT_HELD.replace("ds:0", "ds:7")
    assert await _ask(monkeypatch, renumbered, GONE) == TAKEN_DOWN


@pytest.mark.asyncio
async def test_words_about_closure_say_nothing(monkeypatch):
    talking = _swap(HELD, "<main>", "<main><h2>Job not found.</h2><p>This job may have been taken down.</p>")
    assert await _ask(monkeypatch, talking, LIVE) == LISTED
    without_record = _swap(NOT_HELD, _record(NOT_HELD, "ds:0"), "")
    assert await _ask(monkeypatch, without_record, GONE) == NO_ANSWER


def _beside(data: str) -> str:
    """The page of a posting that came down, with `data` as its other record."""
    return _swap(
        NOT_HELD, _record(NOT_HELD, "ds:1"),
        f"AF_initDataCallback({{key: 'ds:1', hash: '2', data:{data}, sideChannel: {{}}}});",
    )


@pytest.mark.parametrize(
    ("case", "page", "posting_id"),
    [
        ("the service answered nothing at all", NOT_HELD.replace(_record(NOT_HELD, "ds:1"), ""), GONE),
        ("every record is empty", _beside("[]"), GONE),
        ("the search found no jobs", _beside("[[],null,0,20]"), GONE),
        ("the search answered null", _beside("[null,null,0,20]"), GONE),
        ("the other record is not a list of jobs", _beside('[["en","United States"],true]'), GONE),
        ("the other record is not a list", _beside('{"signedIn":false}'), GONE),
        ("the jobs listed have no title", _beside('[[["120236996667810502",null]],null,2531,20]'), GONE),
        ("the page was asked about another posting", NOT_HELD, LIVE),
        ("the record is another posting's", HELD.replace(f'data:[["{LIVE}"', 'data:[["123"'), LIVE),
        ("the record is null", NOT_HELD.replace("data:[], ", "data:null, "), GONE),
        ("the record does not parse", NOT_HELD.replace("data:[], ", "data:[oops, "), GONE),
        ("a consent or sign-in page", "<html><body>Before you continue to Google</body></html>", GONE),
    ],
)
@pytest.mark.asyncio
async def test_a_page_that_cannot_be_read_is_no_answer(case, page, posting_id, monkeypatch):
    assert page not in (HELD, NOT_HELD) or posting_id == LIVE, "the case changed nothing"
    assert await _ask(monkeypatch, page, posting_id) == NO_ANSWER, case


@pytest.mark.parametrize("status", [404, 410, 429, 503])
@pytest.mark.asyncio
async def test_a_status_alone_says_nothing(status, monkeypatch):
    # The site answers 200 for a posting it does not hold, so a 404 is about
    # the address and would be answered for every posting at once.
    assert await _ask(monkeypatch, NOT_HELD, GONE, status=status) == NO_ANSWER


@pytest.mark.asyncio
async def test_a_redirect_away_from_the_posting_says_nothing(monkeypatch):
    async def handler(request):
        if request.url.path.endswith(GONE):
            return httpx.Response(302, headers={"location": PAGE})
        return httpx.Response(200, text=NOT_HELD)

    async with _adapter(handler, monkeypatch) as adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=7, posting_id=GONE)])
    assert answers[7].liveness is PostingLiveness.UNKNOWN


# --------------------------------------------------------------------------- #
# Whether a posting is asked about at all
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("slug", "token"), [("google", None), ("google-deepmind", "DeepMind")])
@pytest.mark.parametrize("stored_by", ["listing", "repair"])
@pytest.mark.asyncio
async def test_a_tracked_google_posting_is_asked_about(slug, token, stored_by, db_session, monkeypatch):
    card = (
        '<li><a aria-label="Learn more about Technical Program Manager, Gemma" '
        f'href="jobs/results/{LIVE}-technical-program-manager-gemma?page=2">x</a>'
        "<i>place</i></li>"
    )
    adapter = _adapter(lambda request: httpx.Response(500), monkeypatch, slug, token)
    (raw,) = adapter._parse_cards(f"<ul>{card}</ul>", "United States")
    job = make_job(LIVE, company=slug, url=raw.url)
    assert job.req_id == LIVE
    job.source_facts = raw.source_facts.as_dict() if stored_by == "listing" else repaired_facts(job)
    company = TrackedCompany(
        slug=slug, display=slug, adapter="google", board_token=token, status="active",
        enabled=True, consent_fingerprint="robots:agreed",
    )
    db_session.add_all([company, job])
    await db_session.flush()
    db_session.add(Favorite(job_id=job.id))
    await db_session.commit()

    due = await due_postings(db_session, limit=10, now=NOW)
    assert [(item.job_id, item.posting_id) for item in due] == [(job.id, LIVE)]

    company.consent_fingerprint = None
    await db_session.commit()
    assert await due_postings(db_session, limit=10, now=NOW) == [], "a walled site is read only with agreement"


@pytest.mark.parametrize(
    "url",
    [
        f"{PAGE}/{GONE}-another-posting",
        f"{PAGE}/",
        f"https://careers.google.com/jobs/results/{LIVE}",
        f"https://www.google.com.example.test/about/careers/applications/jobs/results/{LIVE}",
    ],
)
def test_a_row_whose_address_does_not_name_it_gets_no_guessed_id(url):
    assert repaired_facts(make_job(LIVE, company="google", url=url)) is None
