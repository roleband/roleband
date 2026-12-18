"""Lever, Amazon and Jibe answer about one posting by status alone.

Each provider's own address for a posting returns it, or a page that stands for
it, while it is up and a plain 404 once it is not. The contracts, each on what a
person would get wrong if it broke:

* **A posting is gone only on a 404 of its own address.** A throttle, a server
  fault, a bot wall, a redirect that lands elsewhere, or a body that is not the
  posting says nothing, and a page that talks about closure while it answers 200
  is still a live page.
* **An answer we did not get never moves a streak**, a timeout included.
* **A posting is asked only where its own id and board apply**, which for these
  three depends on what each adapter records: Amazon records nothing for a
  posting keyed by anything but the id its page takes, and Jibe records the
  careers host, which is the board the ask is built on.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from sqlalchemy import select

from tests.factories import make_job
from tracker.config import get_settings
from tracker.connectors import build_adapter
from tracker.connectors.listing.amazon import AmazonAdapter
from tracker.connectors.listing.jibe import JibeAdapter
from tracker.connectors.listing.lever import LeverAdapter
from tracker.db.models import Favorite, Job, JobLifecycleEvent, PostingCheck, TrackedCompany
from tracker.schema import CheckEvidence, CheckRequest, PostingLiveness
from tracker.workflows.posting_checks import due_postings, sweep_postings

pytestmark = pytest.mark.usefixtures("no_escape")

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "listings"
LEVER_ROW = json.loads((FIXTURES / "lever" / "page1.json").read_text())[0]
AMAZON_HIT = json.loads((FIXTURES / "amazon" / "page1.json").read_text())["jobs"][0]
#: The state an atoz.amazon job page is rendered from, as the site served it for
#: a posting it holds and for one it took down (long texts cut).
ATOZ_HELD = json.loads((FIXTURES / "amazon" / "atoz_job_held.json").read_text())
ATOZ_NOT_HELD = json.loads((FIXTURES / "amazon" / "atoz_job_not_held.json").read_text())
JIBE_ROW = json.loads((FIXTURES / "jibe" / "page1.json").read_text())["jobs"][0]["data"]
JIBE_BOOKING_ROW = json.loads((FIXTURES / "jibe" / "booking_page1.json").read_text())["jobs"][0]["data"]

LIVE, GONE = "1001", "2002"
#: What a page that has come down still says, in the words the provider's own
#: pages use. Reading any of these as closure was wrong on every sample that
#: carried one: a live page's script and stylesheet carry the same words.
PAGE_TALKING_ABOUT_CLOSURE = (
    "<html><body><h1>Senior Engineer</h1><script>var e = 'Object Not Found Matching Id';"
    "</script><p>Position closed. 404. This job is no longer available.</p></body></html>"
)
#: The same words in Lever's own shape: a well-formed posting object, served
#: under the id that was asked for, whose own description says what a page that
#: came down says. A JSON route has no page to read, but it has text, and the
#: rule the others are held to applies to it unchanged.
POSTING_TALKING_ABOUT_CLOSURE = json.dumps(
    {
        **LEVER_ROW,
        "id": LIVE,
        "text": "Senior Engineer (position closed)",
        "description": "<p>Position closed. 404. This job is no longer available.</p>",
    }
)
NOT_FOUND_PAGE = "<html><body><h1>Page not found</h1></body></html>" + "<!-- -->" * 400


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch):
    """The providers' own spacing (five seconds for Jibe) is not under test."""
    for cls in (LeverAdapter, AmazonAdapter, JibeAdapter):
        monkeypatch.setattr(cls, "min_delay", 0.0)
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)


def _serve(monkeypatch, handler) -> list[httpx.Request]:
    """Route every adapter client to `handler`, shaped as production shapes it:
    a client that sends the adapter's own headers and follows redirects, except
    for a source that pins its destinations (`public_only`), which follows them
    itself, hop by hop."""
    asked: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return handler(request)

    monkeypatch.setattr(
        "tracker.connectors.listing.base.make_tier_client",
        lambda *a, public_only=False, headers=None, **k: httpx.AsyncClient(
            transport=httpx.MockTransport(respond), follow_redirects=not public_only,
            headers=headers,
        ),
    )
    return asked


# --------------------------------------------------------------------------- #
# Each provider as it answers
# --------------------------------------------------------------------------- #


class Provider:
    """One provider's address scheme, as a handler that serves it."""

    #: A 200 answer whose own words say the posting came down, in whatever shape
    #: this provider answers in. Each provider must still read it as live.
    talks_about_closure = PAGE_TALKING_ABOUT_CLOSURE

    def __init__(self, name, company, token, host):
        self.name, self.company, self.token, self.host = name, company, token, host

    def handler(self, *, final_status: int | None = None, final_body: str | None = None,
                first_status: int | None = None):
        raise NotImplementedError

    def landing(self, posting_id: str) -> str:
        """The path the ask lands on for a posting the provider holds."""
        raise NotImplementedError


class Lever(Provider):
    talks_about_closure = POSTING_TALKING_ABOUT_CLOSURE

    def __init__(self):
        super().__init__("lever", "spotify", "spotify", "api.lever.co")

    def handler(self, *, final_status=None, final_body=None, first_status=None):
        def handle(request: httpx.Request) -> httpx.Response:
            posting_id = request.url.path.rsplit("/", 1)[-1]
            if first_status is not None:
                return httpx.Response(first_status, json={})
            if posting_id == LIVE:
                if final_status not in (None, 200):
                    return httpx.Response(final_status, json={})
                if final_body is not None:
                    return httpx.Response(200, text=final_body)
                return httpx.Response(200, json={**LEVER_ROW, "id": LIVE})
            # Lever's own 404: the body a site that does not exist returns too.
            return httpx.Response(404, json={"ok": False, "error": "Document not found"})

        return handle


def atoz_state(state: dict, posting_id: str, **record) -> dict:
    """`state` as the site keeps it for `posting_id`, with `record` overriding
    fields of its job record."""
    state = json.loads(json.dumps(state))
    loaded = state["loaderData"]["1-2"]
    loaded["jobId"] = posting_id
    job = loaded["jobDetails"]["job"]
    if job["id"] is not None:
        job["id"] = posting_id
    job.update(record)
    return state


def _without(state: dict, *fields: str) -> dict:
    """`state` with these fields gone from its job record."""
    job = state["loaderData"]["1-2"]["jobDetails"]["job"]
    for key in fields:
        del job[key]
    return state


def _only(state: dict, *fields: str) -> dict:
    """`state` with its job record cut down to these fields."""
    loaded = state["loaderData"]["1-2"]
    loaded["jobDetails"]["job"] = {k: loaded["jobDetails"]["job"][k] for k in fields}
    return state


def atoz_page(state: dict | None, posting_id: str | None = None, *, extra: str = "") -> str:
    """An atoz.amazon job page rendered from `state`, kept for `posting_id`."""
    if state is not None and posting_id is not None:
        state = atoz_state(state, posting_id)
    script = "" if state is None else f"<script>window.__SSR_DATA__={json.dumps(state)};</script>"
    return (
        "<!DOCTYPE html><html><head><title>Job Details - Candidate Hub - A to Z</title></head>"
        f"<body><div id='root'>{extra}</div>{script}<script src='/assets/app.js'></script>"
        "</body></html>"
    )


def _asks_for_html(request: httpx.Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def _to_atoz(posting_id: str) -> httpx.Response:
    origin = quote(f"https://www.amazon.jobs/en/jobs/{posting_id}", safe="")
    return httpx.Response(
        301, headers={"location": f"https://atoz.amazon/en-us/jobs/job/{posting_id}#origurl={origin}"}
    )


class AmazonOnAtoz(Provider):
    """Amazon sending every ask on to its candidate site, where any job address
    answers 200 and the page's own state says whether the posting is held."""

    talks_about_closure = atoz_page(
        ATOZ_HELD, LIVE, extra="<p>Position closed. 404. This job is no longer available.</p>"
    )

    def __init__(self):
        super().__init__("amazon", "amazon", None, "www.amazon.jobs")

    def handler(self, *, final_status=None, final_body=None, first_status=None):
        def handle(request: httpx.Request) -> httpx.Response:
            if first_status is not None:
                return httpx.Response(first_status, text="")
            if request.url.host == "www.amazon.jobs":
                return _to_atoz(request.url.path.rsplit("/", 1)[-1])
            posting_id = request.url.path.rsplit("/", 1)[-1]
            if final_status not in (None, 200):
                return httpx.Response(final_status, text="")
            if final_body is not None:
                return httpx.Response(200, text=final_body)
            held = ATOZ_HELD if posting_id == LIVE else ATOZ_NOT_HELD
            return httpx.Response(200, text=atoz_page(held, posting_id))

        return handle


class Amazon(Provider):
    """amazon.jobs as measured: a client whose `Accept` names `text/html` is
    sent on to atoz.amazon, and any other is answered here, by status."""

    def __init__(self):
        super().__init__("amazon", "amazon", None, "www.amazon.jobs")

    def handler(self, *, final_status=None, final_body=None, first_status=None):
        on_atoz = AmazonOnAtoz().handler()

        def handle(request: httpx.Request) -> httpx.Response:
            parts = request.url.path.split("/")
            if first_status is not None:
                return httpx.Response(first_status, text="")
            if request.url.host != "www.amazon.jobs" or _asks_for_html(request):
                return on_atoz(request)
            if request.url.path == f"/en/jobs/{LIVE}":
                return httpx.Response(
                    302, headers={"location": f"https://www.amazon.jobs/en/jobs/{LIVE}/senior-engineer"}
                )
            if request.url.path == f"/en/jobs/{LIVE}/senior-engineer":
                if final_status not in (None, 200):
                    return httpx.Response(final_status, text="")
                return httpx.Response(200, text=final_body or "<html>Senior Engineer</html>")
            assert parts[1:3] == ["en", "jobs"], request.url
            return httpx.Response(404, text=NOT_FOUND_PAGE)

        return handle


class Jibe(Provider):
    def __init__(self, host="www.github.careers", prefix="/careers-home"):
        super().__init__("jibe", "github", host, host)
        self.prefix = prefix

    def handler(self, *, final_status=None, final_body=None, first_status=None):
        def handle(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if first_status is not None:
                return httpx.Response(first_status, text="")
            if path.startswith("/jobs/"):
                # The tenant's site redirects for any id, held or not.
                return httpx.Response(302, headers={"location": f"{self.prefix}{path}"})
            if path == f"{self.prefix}/jobs/{LIVE}":
                if final_status not in (None, 200):
                    return httpx.Response(final_status, text="")
                return httpx.Response(200, text=final_body or "<html><div id='app'></div></html>")
            return httpx.Response(404, text=NOT_FOUND_PAGE)

        return handle


class JibeServedInPlace(Jibe):
    """A tenant (SIG's) that serves `/jobs/{id}` itself, with no redirect."""

    def handler(self, *, final_status=None, final_body=None, first_status=None):
        def handle(request: httpx.Request) -> httpx.Response:
            if first_status is not None:
                return httpx.Response(first_status, text="")
            if request.url.path == f"/jobs/{LIVE}":
                if final_status not in (None, 200):
                    return httpx.Response(final_status, text="")
                return httpx.Response(200, text=final_body or "<html>Senior Engineer</html>")
            return httpx.Response(404, text=NOT_FOUND_PAGE)

        return handle


PROVIDERS = [
    pytest.param(Lever(), id="lever"),
    pytest.param(Amazon(), id="amazon"),
    pytest.param(Jibe(), id="jibe"),
    pytest.param(JibeServedInPlace("careers.sig.com"), id="jibe-served-in-place"),
    pytest.param(AmazonOnAtoz(), id="amazon-on-atoz"),
]


def _adapter(provider: Provider, **over):
    return build_adapter(
        provider.company, provider.name, provider.token, consent="robots:agreed", **over
    )


async def _ask(provider: Provider, *postings: str, monkeypatch, **handler_options):
    asked = _serve(monkeypatch, provider.handler(**handler_options))
    adapter = _adapter(provider)
    async with adapter:
        answers = await adapter.check_postings(
            [CheckRequest(job_id=i, posting_id=p) for i, p in enumerate(postings, start=1)]
        )
    return answers, asked


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.asyncio
async def test_a_posting_the_provider_holds_is_listed_and_one_it_removed_is_gone(provider, monkeypatch):
    answers, _ = await _ask(provider, LIVE, GONE, monkeypatch=monkeypatch)

    assert (answers[1].liveness, answers[1].evidence) == (
        PostingLiveness.LISTED, CheckEvidence.API_SERVED
    )
    assert (answers[2].liveness, answers[2].evidence) == (
        PostingLiveness.GONE, CheckEvidence.API_GONE
    )
    assert answers[2].observed_at.tzinfo is not None


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.asyncio
async def test_a_page_that_talks_about_closure_is_still_a_live_page(provider, monkeypatch):
    # Every textual "gone" marker measured on a live page was a false positive:
    # script strings, a dictionary of outcome labels, a job id with 404 in it.
    # Only the status and the address decide, so a body saying the opposite of
    # its own status changes nothing. Lever answers JSON, so its case is the
    # same words inside a well-formed posting object.
    answers, _ = await _ask(
        provider, LIVE, monkeypatch=monkeypatch, final_body=provider.talks_about_closure
    )
    assert answers[1].liveness is PostingLiveness.LISTED


@pytest.mark.parametrize(
    "status", [400, 401, 403, 408, 410, 429, 500, 502, 503],
    ids=lambda s: f"first-{s}",
)
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.asyncio
async def test_a_status_that_is_not_the_providers_answer_says_nothing(provider, status, monkeypatch):
    # 410 is a status none of the three was measured to send for a removed
    # posting, so it is no more an answer than a bot wall's 403.
    answers, _ = await _ask(provider, LIVE, GONE, monkeypatch=monkeypatch, first_status=status)
    assert {a.liveness for a in answers.values()} == {PostingLiveness.UNKNOWN}
    assert {a.evidence for a in answers.values()} == {CheckEvidence.NO_ANSWER}


@pytest.mark.parametrize("status", [403, 429, 500, 503], ids=lambda s: f"landing-{s}")
@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.asyncio
async def test_a_landing_page_that_fails_says_nothing(provider, status, monkeypatch):
    # The redirect worked and the page it led to broke: still no answer about
    # the posting, and above all not a gone one.
    answers, _ = await _ask(provider, LIVE, monkeypatch=monkeypatch, final_status=status)
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize(
    "body",
    [
        "<html><body>Maintenance</body></html>",
        "",
        "[]",
        "{}",
        json.dumps({"ok": False, "error": "Document not found"}),
        # Another posting's object: a proxy, or a board answering the wrong id.
        json.dumps({"id": "00000000-0000-0000-0000-000000000000", "text": "Other"}),
    ],
    ids=["html", "empty", "list", "empty-object", "error-envelope", "another-posting"],
)
@pytest.mark.asyncio
async def test_a_lever_body_that_is_not_the_posting_never_reads_as_listed_or_gone(body, monkeypatch):
    answers, _ = await _ask(Lever(), LIVE, monkeypatch=monkeypatch, final_body=body)
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize("status", [200, 404])
@pytest.mark.parametrize(
    "where",
    [
        "https://api.lever.co/v0/postings/spotify",
        "https://api.lever.co/sign-in",
        "https://lever.example.net/v0/postings/spotify/1001?mode=json",
    ],
    ids=["board-root", "sign-in", "another-host"],
)
@pytest.mark.asyncio
async def test_lever_answer_must_come_from_the_postings_own_address(where, status, monkeypatch):
    # The client follows redirects, so without this a sign-in or error page's
    # own 404 would read as the employer having taken the posting down.
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.lever.co" and request.url.path.endswith(f"/spotify/{LIVE}"):
            return httpx.Response(302, headers={"location": where})
        return httpx.Response(status, json={} if status == 404 else {**LEVER_ROW, "id": LIVE})

    _serve(monkeypatch, handle)
    adapter = _adapter(Lever())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.asyncio
async def test_lever_answer_survives_a_rewritten_query_string(monkeypatch):
    # The query is ours, not the provider's: a hop that drops or reorders it
    # still lands on the posting's own address.
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.query:
            return httpx.Response(
                302, headers={"location": f"https://api.lever.co{request.url.path}"}
            )
        return httpx.Response(200, json={**LEVER_ROW, "id": LIVE})

    _serve(monkeypatch, handle)
    adapter = _adapter(Lever())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.LISTED


@pytest.mark.parametrize(
    "where",
    ["/en/search", "/en/jobs/9999/other-posting", "/sign-in"],
    ids=["search", "another-posting", "sign-in"],
)
@pytest.mark.parametrize("status", [200, 404])
@pytest.mark.asyncio
async def test_amazon_page_it_landed_on_must_be_the_posting_asked_about(where, status, monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/en/jobs/{LIVE}":
            return httpx.Response(302, headers={"location": where})
        return httpx.Response(status, text=NOT_FOUND_PAGE if status == 404 else "<html>Search</html>")

    _serve(monkeypatch, handle)
    adapter = _adapter(Amazon())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN, (
        "a 404 on a search page is not a posting taken down"
    )


@pytest.mark.asyncio
async def test_amazon_page_on_another_host_is_not_the_posting(monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.amazon.jobs":
            return httpx.Response(302, headers={"location": f"https://careers.example.net/en/jobs/{LIVE}"})
        return httpx.Response(404, text=NOT_FOUND_PAGE)

    _serve(monkeypatch, handle)
    adapter = _adapter(Amazon())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.asyncio
async def test_amazon_asks_for_no_html_so_amazon_jobs_answers_by_status(monkeypatch):
    # The adapter's client asks for HTML on every other request; amazon.jobs
    # sends such a client to atoz.amazon, where every id answers 200.
    asked = _serve(monkeypatch, Amazon().handler())
    adapter = _adapter(Amazon())
    async with adapter:
        assert "text/html" in adapter.client.headers["accept"]
        answers = await adapter.check_postings([CheckRequest(1, LIVE), CheckRequest(2, GONE)])

    assert {r.url.host for r in asked} == {"www.amazon.jobs"}
    assert not any(_asks_for_html(r) for r in asked)
    assert [(answers[i].liveness, answers[i].evidence) for i in (1, 2)] == [
        (PostingLiveness.LISTED, CheckEvidence.API_SERVED),
        (PostingLiveness.GONE, CheckEvidence.API_GONE),
    ]


@pytest.mark.parametrize(
    "page",
    [
        atoz_page(None),
        atoz_page(None, extra="<h1>Sign in to A to Z</h1>"),
        atoz_page(ATOZ_HELD, "9999"),
        atoz_page(ATOZ_NOT_HELD, "9999"),
        atoz_page({**ATOZ_NOT_HELD, "errors": {"1-2": {"message": "Unexpected Server Error"}}}, LIVE),
        atoz_page({**ATOZ_NOT_HELD, "loaderData": {"1": None}}),
        atoz_page({**ATOZ_HELD, "loaderData": {"1-2": {"jobId": LIVE, "jobDetails": None}}}),
        "<html><script>window.__SSR_DATA__={\"loaderData\": {\"1-2\": {\"jobId\": </script></html>",
    ],
    ids=[
        "no-state", "sign-in", "another-posting", "another-posting-empty", "server-error",
        "no-job-loader", "no-record", "truncated-state",
    ],
)
@pytest.mark.parametrize("posting_id", [LIVE, GONE])
@pytest.mark.asyncio
async def test_an_atoz_page_without_a_record_of_the_posting_says_nothing(page, posting_id, monkeypatch):
    # atoz.amazon answers 200 for any id, so its status says nothing: only a
    # record kept under the id asked about does, and an empty record under
    # another id is not the posting asked about coming down.
    answers, _ = await _ask(AmazonOnAtoz(), posting_id, monkeypatch=monkeypatch, final_body=page)
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize(
    "state",
    [
        atoz_state(ATOZ_NOT_HELD, LIVE, title="Senior Engineer"),
        atoz_state(ATOZ_NOT_HELD, LIVE, company="Amazon.com Services LLC"),
        atoz_state(ATOZ_NOT_HELD, LIVE, postedDate="2026-12-16T18:33:46Z"),
        atoz_state(ATOZ_HELD, LIVE, id="9999"),
        atoz_state(ATOZ_HELD, LIVE, title=None),
        atoz_state(ATOZ_HELD, LIVE, title=""),
        _without(atoz_state(ATOZ_HELD, LIVE), "description"),
        _without(atoz_state(ATOZ_NOT_HELD, LIVE), "postedDate"),
        _only(atoz_state(ATOZ_NOT_HELD, LIVE), "id", "title"),
    ],
    ids=[
        "title-without-id", "empty-but-company", "empty-but-posted-date",
        "another-id-under-this-key", "id-without-title", "id-with-blank-title",
        "held-missing-a-field", "empty-missing-a-field", "empty-with-only-id-and-title",
    ],
)
@pytest.mark.asyncio
async def test_a_partly_filled_atoz_record_says_nothing(state, monkeypatch):
    # Neither the posting nor the empty record the site keeps for one it
    # does not hold: a page half rendered, or a record that is not this one.
    answers, _ = await _ask(AmazonOnAtoz(), LIVE, monkeypatch=monkeypatch, final_body=atoz_page(state))
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize("status", [200, 404])
@pytest.mark.parametrize(
    "where",
    [
        "https://atoz.amazon/en-us/jobs/search?query=1001",
        "https://atoz.amazon/en-us/jobs/job/9999",
        "https://atoz.amazon/en-us/sign-in",
        "https://atoz.amazon.example.net/en-us/jobs/job/1001",
    ],
    ids=["search", "another-posting", "sign-in", "lookalike-host"],
)
@pytest.mark.asyncio
async def test_amazon_answer_on_atoz_must_come_from_the_postings_own_page(where, status, monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.amazon.jobs":
            return httpx.Response(301, headers={"location": where})
        held = ATOZ_HELD if request.url.path.endswith(f"/{LIVE}") else ATOZ_NOT_HELD
        return httpx.Response(status, text=atoz_page(held, LIVE))

    _serve(monkeypatch, handle)
    adapter = _adapter(Amazon())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize("held", [ATOZ_HELD, ATOZ_NOT_HELD], ids=["held", "not-held"])
@pytest.mark.asyncio
async def test_an_atoz_page_that_does_not_answer_200_says_nothing(held, monkeypatch):
    # Only the 200 page was measured; a 404 there is not amazon.jobs' 404.
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.amazon.jobs":
            return _to_atoz(LIVE)
        return httpx.Response(404, text=atoz_page(held, LIVE))

    _serve(monkeypatch, handle)
    adapter = _adapter(Amazon())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.parametrize("status", [200, 404])
@pytest.mark.parametrize("where", ["/", "/careers-home", "/careers-home/jobs/9999"])
@pytest.mark.asyncio
async def test_jibe_page_it_landed_on_must_be_the_posting_asked_about(where, status, monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/jobs/{LIVE}":
            return httpx.Response(302, headers={"location": where})
        return httpx.Response(status, text=NOT_FOUND_PAGE if status == 404 else "<html></html>")

    _serve(monkeypatch, handle)
    adapter = _adapter(Jibe())
    async with adapter:
        answers = await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert answers[1].liveness is PostingLiveness.UNKNOWN


@pytest.mark.asyncio
async def test_jibe_never_follows_a_redirect_off_the_tenants_host(monkeypatch):
    asked = _serve(monkeypatch, lambda request: (
        httpx.Response(302, headers={"location": f"https://elsewhere.example/jobs/{LIVE}"})
        if request.url.host == "www.github.careers" else httpx.Response(404, text=NOT_FOUND_PAGE)
    ))
    adapter = _adapter(Jibe())
    async with adapter:
        with pytest.raises(Exception, match="host"):
            await adapter.check_postings([CheckRequest(job_id=1, posting_id=LIVE)])
    assert {r.url.host for r in asked} == {"www.github.careers"}


# --------------------------------------------------------------------------- #
# The shape of the request
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_lever_asks_the_regions_own_host_one_request_per_posting(monkeypatch):
    asked = _serve(monkeypatch, Lever().handler())
    adapter = build_adapter("spotify", "lever", "spotify", board_region="eu", consent="robots:agreed")
    async with adapter:
        answers = await adapter.check_postings([
            CheckRequest(1, LIVE), CheckRequest(2, GONE), CheckRequest(3, "3003"),
        ])

    assert [(r.url.host, r.url.path, r.url.query) for r in asked] == [
        ("api.eu.lever.co", f"/v0/postings/spotify/{pid}", b"mode=json") for pid in (LIVE, GONE, "3003")
    ]
    assert [answers[i].liveness for i in (1, 2, 3)] == [
        PostingLiveness.LISTED, PostingLiveness.GONE, PostingLiveness.GONE
    ]


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.asyncio
async def test_an_id_with_path_characters_stays_one_path_segment(provider, monkeypatch):
    hostile = "../../search?q=1#x"
    asked = _serve(monkeypatch, lambda request: httpx.Response(404, text=NOT_FOUND_PAGE))
    adapter = _adapter(provider)
    async with adapter:
        await adapter.check_postings([CheckRequest(job_id=1, posting_id=hostile)])

    # One request, with the id as a single escaped segment of the posting's own
    # route: it cannot reach another route of the provider's.
    assert len(asked) == 1
    path = asked[0].url.raw_path.decode().split("?")[0]
    assert path.rsplit("/", 1)[-1] == quote(hostile, safe="")


# --------------------------------------------------------------------------- #
# What each adapter records, and whether the sweep can then ask
# --------------------------------------------------------------------------- #


def _company(slug: str, adapter: str, token: str | None, **over) -> TrackedCompany:
    row = {
        "slug": slug, "display": slug.title(), "adapter": adapter, "board_token": token,
        "status": "active", "enabled": True,
    }
    row.update(over)
    return TrackedCompany(**row)


def _recorded(provider: Provider, posting_id: str) -> dict:
    """What the provider's own adapter stores for a posting it listed."""
    if provider.name == "lever":
        adapter = LeverAdapter(provider.company, board_token=provider.token)
        job = adapter._to_rawjob({**LEVER_ROW, "id": posting_id})
    elif provider.name == "amazon":
        job = AmazonAdapter("amazon")._to_rawjob({**AMAZON_HIT, "id_icims": posting_id})
    else:
        adapter = JibeAdapter(provider.company, board_token=provider.token)
        job = adapter._job({**JIBE_ROW, "req_id": posting_id, "slug": posting_id}, provider.host)
    assert job is not None and job.source_facts is not None
    return job.source_facts.as_dict()


async def _track(session, provider: Provider, *posting_ids: str, **company_over) -> list[Job]:
    session.add(_company(provider.company, provider.name, provider.token, **company_over))
    jobs = [
        make_job(
            f"{provider.name}-{pid}", company=provider.company,
            dedupe_key=f"{provider.company}:{pid}", source_facts=_recorded(provider, pid),
        )
        for pid in posting_ids
    ]
    session.add_all(jobs)
    await session.flush()
    session.add_all([Favorite(job_id=job.id) for job in jobs])
    await session.commit()
    return jobs


@pytest.mark.parametrize("provider", PROVIDERS[:3])
@pytest.mark.asyncio
async def test_what_the_adapter_recorded_is_what_the_queue_selects(provider, db_session):
    await _track(db_session, provider, LIVE)
    due = await due_postings(db_session, limit=10, now=NOW)
    assert [(d.posting_id, d.provider) for d in due] == [(LIVE, provider.name)]


@pytest.mark.parametrize("provider", [Lever(), Jibe()])
@pytest.mark.asyncio
async def test_a_posting_recorded_against_another_board_is_left_for_a_listing_read(provider, db_session):
    # The company moved to another board of the same provider. The new board
    # answers 404 for an id it never issued, and that would read as gone.
    await _track(db_session, provider, LIVE, board_token="moved-" + (provider.token or ""))
    assert await due_postings(db_session, limit=10, now=NOW) == []


def test_amazon_records_a_posting_only_by_the_id_its_page_takes():
    adapter = AmazonAdapter("amazon")
    keyed_by_page_id = adapter._to_rawjob(AMAZON_HIT)
    assert keyed_by_page_id.source_facts is not None
    assert keyed_by_page_id.source_facts.posting_id == AMAZON_HIT["id_icims"]
    assert keyed_by_page_id.source_facts.provider == "amazon"

    # Without `id_icims` the row is keyed by the listing's UUID, which the site
    # has no page for: it would answer 404 for a posting that is up.
    uuid_only = {k: v for k, v in AMAZON_HIT.items() if k != "id_icims"}
    uuid_only["id"] = "46366275-a0e9-49db-87c6-f54a73a86738"
    fallback = adapter._to_rawjob(uuid_only)
    assert fallback is not None and fallback.req_id == uuid_only["id"]
    assert fallback.source_facts is None


@pytest.mark.asyncio
async def test_a_posting_recorded_without_facts_is_never_asked(db_session):
    db_session.add(_company("amazon", "amazon", None))
    job = make_job("no-facts", company="amazon", dedupe_key="amazon:no-facts", source_facts=None)
    db_session.add(job)
    await db_session.flush()
    db_session.add(Favorite(job_id=job.id))
    await db_session.commit()
    assert await due_postings(db_session, limit=10, now=NOW) == []


@pytest.mark.parametrize(
    ("row", "host"),
    [(JIBE_ROW, "www.github.careers"), (JIBE_BOOKING_ROW, "jobs.booking.com")],
    ids=["github", "booking"],
)
def test_jibe_records_the_careers_host_not_the_ats_client_code(row, host):
    # Each tenant's rows carry a `client_code` of the ATS behind the site
    # ("workingatbooking"), which is not the board the ask is built on.
    assert row["client_code"] not in (host, "")
    job = JibeAdapter("x", board_token=host)._job(row, host)
    assert job.source_facts.tenant_identity == host


# --------------------------------------------------------------------------- #
# Through the sweep
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("provider", [*PROVIDERS[:3], PROVIDERS[-1]])
@pytest.mark.asyncio
async def test_the_sweep_records_what_each_provider_answers_and_closes_nothing(
    provider, db_session, monkeypatch
):
    _serve(monkeypatch, provider.handler())
    live, gone = await _track(db_session, provider, LIVE, GONE)

    counts = await sweep_postings(db_session, limit=10, now=NOW)

    assert (counts["asked"], counts["listed"], counts["gone"]) == (2, 1, 1)
    rows = {
        row.job_id: row for row in (await db_session.scalars(select(PostingCheck))).all()
    }
    assert (rows[live.id].liveness, rows[live.id].gone_streak) == ("listed", 0)
    assert (rows[gone.id].liveness, rows[gone.id].gone_streak, rows[gone.id].evidence) == (
        "gone", 1, "api_gone"
    )
    for job in (live, gone):
        row = await db_session.get(Job, job.id, populate_existing=True)
        assert (row.status, row.closed_at) == ("open", None), "one answer closes nothing"
    assert (await db_session.scalars(select(JobLifecycleEvent))).all() == []


@pytest.mark.parametrize("fault", ["timeout", "refused", "server-error"])
@pytest.mark.parametrize("provider", PROVIDERS[:3])
@pytest.mark.asyncio
async def test_a_failed_ask_never_moves_a_streak(provider, fault, db_session, monkeypatch):
    def handle(request: httpx.Request) -> httpx.Response:
        if fault == "timeout":
            raise httpx.ReadTimeout("no answer", request=request)
        if fault == "refused":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(500, text="oops")

    _serve(monkeypatch, handle)
    (job,) = await _track(db_session, provider, GONE)
    since = NOW - timedelta(hours=6)
    db_session.add(PostingCheck(
        job_id=job.id, provider=provider.name, checked_at=since,
        liveness=PostingLiveness.GONE.value, evidence=CheckEvidence.API_GONE.value,
        gone_streak=1, gone_since=since, failures=0, next_due_at=NOW,
    ))
    await db_session.commit()

    began = datetime.now(UTC)
    await sweep_postings(db_session, limit=10, now=began)

    row = await db_session.get(PostingCheck, job.id, populate_existing=True)
    assert (row.gone_streak, row.gone_since, row.liveness) == (1, since, "gone"), (
        "the streak is what a closing would rest on, and we learned nothing"
    )
    assert row.failures == 1
    assert row.next_due_at > began, "and the posting is not asked again at once"


@pytest.mark.parametrize("provider", PROVIDERS[:3])
@pytest.mark.asyncio
async def test_a_posting_the_provider_serves_again_ends_its_streak(provider, db_session, monkeypatch):
    _serve(monkeypatch, provider.handler())
    (job,) = await _track(db_session, provider, LIVE)
    since = NOW - timedelta(hours=6)
    db_session.add(PostingCheck(
        job_id=job.id, provider=provider.name, checked_at=since,
        liveness=PostingLiveness.GONE.value, evidence=CheckEvidence.API_GONE.value,
        gone_streak=1, gone_since=since, failures=0, next_due_at=NOW,
    ))
    await db_session.commit()

    await sweep_postings(db_session, limit=10, now=NOW)

    row = await db_session.get(PostingCheck, job.id, populate_existing=True)
    assert (row.gone_streak, row.gone_since, row.liveness) == (0, None, "listed")
