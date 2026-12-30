"""Where a company's careers page went.

A company can leave one ATS for another or rename its board, and the old
address then answers 404. The finder guesses
the new board from the company's name, and a guess counts only when its roles
overlap what RoleBand last read there: a wrong-but-live board is the quiet
failure. Every network answer is a `MockTransport`; nothing leaves the test.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from urllib.parse import urlsplit

import httpx
import pytest

from tracker import board_relocate
from tracker.board_relocate import (
    check_address,
    find_moved_board,
    moves_on_its_own,
    shared_titles,
    token_guesses,
)
from tracker.config import get_settings
from tracker.connectors.listing import base as listing_base
from tracker.connectors.listing import lever
from tracker.connectors.listing.lever import LeverAdapter
from tracker.connectors.listing.smartrecruiters import SmartRecruitersAdapter
from tracker.platform.safe_fetch import DEFAULT_MAX_BYTES

ASHBY = "https://api.ashbyhq.com/posting-api/job-board/"
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/"
#: A Workday tenant's own careers page, and the CXS route the adapter and the
#: board probe both ask. Workday is read at its user's direction.
WORKDAY_PAGE = "https://reviewco.wd5.myworkdayjobs.com/External"
WORKDAY_BOARD = "https://reviewco.wd5.myworkdayjobs.com/wday/cxs/reviewco/External/jobs"

#: Stored titles distinguish the matching board from a namesake.
HIGHTOUCH_SEEN = [
    "Solutions Engineering Manager", "Product Marketing Manager, Competitive Intelligence",
    "Senior Technical Recruiter", "Software Engineer, Distributed Systems",
    "Full Stack Product Engineer", "Backend Engineer, Platform",
]


def _jobs(*titles: str) -> httpx.Response:
    return httpx.Response(200, json={"apiVersion": "1", "jobs": [{"id": t, "title": t} for t in titles]})


def _client(routes: dict[str, httpx.Response], seen: list[str]) -> httpx.AsyncClient:
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        seen.append(url)
        return routes.get(url, httpx.Response(404, json={"error": "not found"}))

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


@pytest.fixture(autouse=True)
def unpaced(monkeypatch):
    """The finder paces each family as its scans are; these cases are about
    what it finds, so they skip the wait. The pacing has its own case below."""
    monkeypatch.setattr(board_relocate, "_probe_delay", lambda family: 0.0, raising=False)


# --- pure ------------------------------------------------------------------- #


def test_guesses_reach_the_addresses_companies_moved_to():
    assert "hex" in token_guesses("hex-technologies", "Hex Technologies", "hextechnologies")
    hightouch = token_guesses("hightouch", "Hightouch", "hightouch")
    assert hightouch[0] == "hightouch" and "hightouch-inc" in hightouch


def test_guesses_are_only_ever_board_shaped_names():
    for guess in token_guesses("acme", "Acme & Sons (EU) Ltd.", None):
        assert guess == guess.casefold() and " " not in guess and "&" not in guess


@pytest.mark.parametrize(("known", "found", "shared"), [
    # Hex on Ashby: every role RoleBand read on Greenhouse.
    (["A", "B", "C"], ["a", "b", "c", "D"], 3),
    # A namesake board shares only one stored title, below the overlap threshold.
    (HIGHTOUCH_SEEN, ["Backend Engineer, Platform"], 0),
    # Under half of the smaller side is someone else's board.
    (["A", "B", "C", "D", "E", "F"], ["A", "B", "X", "Y", "Z", "W"], 0),
    # A one-role company that moved its one role.
    (["Founding Engineer"], ["founding  engineer"], 1),
    ([], ["A"], 0),
])
def test_a_board_is_the_company_s_only_when_its_roles_overlap(known, found, shared):
    assert shared_titles(known, found) == shared


# --- find_moved_board ------------------------------------------------------- #


@pytest.mark.asyncio
async def test_the_moved_board_is_the_one_listing_the_roles_roleband_saw():
    seen: list[str] = []
    routes = {
        # The decoy: live, Hightouch-named, one role in common.
        f"{ASHBY}hightouch": _jobs("Backend Engineer, Platform"),
        f"{ASHBY}hightouch-inc": _jobs(*HIGHTOUCH_SEEN, "Account Executive"),
    }
    async with _client(routes, seen) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=HIGHTOUCH_SEEN, client=client,
        )

    assert found is not None
    assert (found.adapter, found.board_token, found.found_by) == ("ashby", "hightouch-inc", "name")
    assert (found.roles, found.shared) == (7, 6)
    assert f"{GREENHOUSE}hightouch/jobs" not in seen, "the board that is gone is not asked again"


@pytest.mark.asyncio
async def test_a_live_board_of_the_same_name_with_other_roles_is_not_suggested():
    seen: list[str] = []
    routes = {f"{ASHBY}hightouch": _jobs("Barista", "Shift Lead", "Store Manager")}
    async with _client(routes, seen) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=HIGHTOUCH_SEEN, client=client,
        )
    assert found is None
    assert f"{ASHBY}hightouch" in seen, "it was asked, and refused on the evidence"


@pytest.mark.asyncio
async def test_with_nothing_read_before_no_guess_is_asked_at_all():
    """No titles means no way to tell the company's board from a namesake's."""
    seen: list[str] = []
    async with _client({f"{ASHBY}hightouch-inc": _jobs("Anything")}, seen) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=[], client=client,
        )
    assert found is None and seen == []


@pytest.mark.asyncio
async def test_a_provider_the_operator_denied_is_never_asked(monkeypatch):
    monkeypatch.setattr(get_settings(), "sync_policy_denied_providers", frozenset({"ashby"}))
    seen: list[str] = []
    async with _client({f"{ASHBY}hightouch-inc": _jobs(*HIGHTOUCH_SEEN)}, seen) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=HIGHTOUCH_SEEN, client=client,
        )
    assert found is None
    assert not any(url.startswith(ASHBY) for url in seen)


@pytest.mark.asyncio
async def test_a_source_read_at_its_users_direction_is_asked_only_when_the_person_asks():
    """Workday is collected at its user's direction: no Workday company is on
    the curated list, and following one needs the person's agreement in the
    follow dialog. Asking one of its boards whether it is there is itself a
    listing request to that employer's site, so a search nobody started must
    not send it, however small the request. The company's own careers page is
    still read: that address is the company's, and reading it is how a move
    off a source is found at all.
    """
    answer = httpx.Response(200, json={"total": 7, "jobPostings": []})

    unasked: list[str] = []
    async with _client({WORKDAY_BOARD: answer}, unasked) as client:
        found = await find_moved_board(
            slug="reviewco", display="Reviewco", adapter="greenhouse", board_token="reviewco",
            careers_url=WORKDAY_PAGE, known=HIGHTOUCH_SEEN, client=client,
        )
    assert found is None
    assert WORKDAY_BOARD not in unasked, "a board its user has not chosen was asked for its listing"
    assert WORKDAY_PAGE in unasked, "the company's own careers page is read either way"

    asked: list[str] = []
    async with _client({WORKDAY_BOARD: answer}, asked) as client:
        found = await find_moved_board(
            slug="reviewco", display="Reviewco", adapter="greenhouse", board_token="reviewco",
            careers_url=WORKDAY_PAGE, known=HIGHTOUCH_SEEN, client=client, person_asked=True,
        )
    assert found is not None and (found.adapter, found.found_by) == ("workday", "page")
    assert WORKDAY_BOARD in asked, "the person asked, and is waiting on the answer"


@pytest.mark.asyncio
async def test_two_boards_equally_like_the_company_move_it_neither_way():
    """Two live Ashby boards repeat the same six titles the company listed and
    add one of their own. Which of them wins is the order the guesses happen
    to be tried in, so neither has shown it is the company's: the search
    answers one, marked as rivalled, and no guess moves the company.
    """
    mine = [*HIGHTOUCH_SEEN, "Account Executive"]
    theirs = [*HIGHTOUCH_SEEN, "Office Manager"]
    for first, second in ((mine, theirs), (theirs, mine)):
        async with _client(
            {f"{ASHBY}hightouch": _jobs(*first), f"{ASHBY}hightouch-inc": _jobs(*second)}, [],
        ) as client:
            found = await find_moved_board(
                slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
                careers_url=None, known=HIGHTOUCH_SEEN, client=client,
            )

        assert found is not None and found.shared == 6
        assert found.rivalled is True
        assert not moves_on_its_own(
            found, board=found.titles, last_listed=HIGHTOUCH_SEEN, ever_read=HIGHTOUCH_SEEN,
        ), "six of six titles on either board is one claim each, not an answer"


@pytest.mark.asyncio
async def test_one_board_clearly_the_likest_is_not_rivalled():
    """The guard is a tie, not a second board: a decoy that shares less leaves
    the likest board moving the company as it did."""
    async with _client(
        {f"{ASHBY}hightouch": _jobs(*HIGHTOUCH_SEEN[:3], "Barista"),
         f"{ASHBY}hightouch-inc": _jobs(*HIGHTOUCH_SEEN, "Account Executive")}, [],
    ) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=HIGHTOUCH_SEEN, client=client,
        )

    assert found is not None and found.board_token == "hightouch-inc"
    assert found.rivalled is False
    assert moves_on_its_own(
        found, board=found.titles, last_listed=HIGHTOUCH_SEEN, ever_read=HIGHTOUCH_SEEN,
    )


@pytest.mark.asyncio
async def test_the_company_s_own_page_needs_no_overlap():
    """A stored careers page is the company's word: its board is suggested even
    with no titles to compare."""
    seen: list[str] = []
    async with _client({f"{ASHBY}hex": _jobs("Staff Engineer")}, seen) as client:
        found = await find_moved_board(
            slug="hex-technologies", display="Hex Technologies", adapter="greenhouse",
            board_token="hextechnologies", careers_url="https://jobs.ashbyhq.com/hex",
            known=[], client=client,
        )
    assert found is not None
    assert (found.adapter, found.board_token, found.found_by, found.roles) == ("ashby", "hex", "page", 1)


@pytest.mark.asyncio
async def test_guesses_reach_each_provider_one_at_a_time_on_its_pace(monkeypatch):
    """A search for a gone board sends each provider its guesses one by one, at
    the pace its scans keep, and the providers side by side: four at once to
    one provider is the burst that draws a 429, which reads as "no board"."""
    pace = 0.05
    monkeypatch.setattr(board_relocate, "_probe_delay", lambda family: pace)
    starts: dict[str, list[float]] = {}
    in_flight: dict[str, int] = {}
    most: dict[str, int] = {}

    async def handle(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        starts.setdefault(host, []).append(time.monotonic())
        in_flight[host] = in_flight.get(host, 0) + 1
        most[host] = max(most.get(host, 0), in_flight[host])
        await asyncio.sleep(0.01)
        in_flight[host] -= 1
        return httpx.Response(404, json={"error": "not found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=None, known=HIGHTOUCH_SEEN, client=client,
        )

    assert found is None
    assert len(starts) >= 2 and all(len(times) >= 2 for times in starts.values())
    assert set(most.values()) == {1}, f"a provider was asked twice at once: {most}"
    for host, times in starts.items():
        gaps = [later - earlier for earlier, later in zip(times, times[1:], strict=False)]
        # These are send times, not the pacer's slots: one send dispatched late on a
        # loaded runner shortens the gap after it. Unpaced sends land 0.01 s apart.
        assert min(gaps) >= pace * 0.5, (host, gaps)
    first = sorted(times[0] for times in starts.values())
    assert first[-1] - first[0] < pace, "the providers are read side by side, not one after another"


@pytest.mark.asyncio
@pytest.mark.parametrize("given", ["address", "page"])
@pytest.mark.parametrize("reads", ["global", "eu"])
async def test_a_board_of_another_region_is_asked_there_and_is_a_move(monkeypatch, given, reads):
    """Lever's regions are separate: the global host answers 404 for an EU board."""
    page = "https://jobs.eu.lever.co/acme" if given == "address" else "https://acme.example/careers"
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        if request.url.host == "acme.example":
            return httpx.Response(200, text='<a href="https://jobs.eu.lever.co/acme/1">Role</a>')
        if request.url.host == "api.eu.lever.co":
            return httpx.Response(200, json=[_lever_posting("Nurse", 1)])
        return httpx.Response(404, json={"ok": False, "error": "Document not found"})

    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(listing_base, "make_tier_client", lambda *a, **kw: httpx.AsyncClient(transport=transport))
    async with httpx.AsyncClient(transport=transport) as client:
        found = await check_address(
            page, slug="acme", adapter="lever", board_token="acme", board_region=reads, known=[], client=client,
        )
    if reads == "eu":
        assert found is None, "the board it already reads"
        return
    assert found is not None and (found.board_token, found.board_region) == ("acme", "eu")
    assert "api.lever.co" not in asked


@pytest.mark.asyncio
async def test_a_page_cut_short_names_no_board_by_its_links():
    """The second board is past the cut, so the page does not say which is the company's."""
    page = "https://amigo.example/careers"
    other = '<a href="https://jobs.ashbyhq.com/partnerco/1">Partner</a>'
    async with _client({
        page: httpx.Response(200, text=LINKING_PAGE + " " * DEFAULT_MAX_BYTES + other),
        f"{ASHBY}concurrence": _jobs("Head of Engineering"),
    }, []) as client:
        assert await check_address(
            page, slug="amigo", adapter="ashby", board_token="amigo", known=[], client=client,
        ) is None


# --- families whose probe proves only that a board is there ------------------ #
#
# Lever's probe asks for one posting and SmartRecruiters' counts its first
# groups, so neither says what the board lists. A board either probe finds is
# read the way a scan reads it, and judged on its whole listing like any other.

LEVER = "https://api.lever.co/v0/postings/"
NORTHWIND_SEEN = [
    "Staff Data Engineer, Ingestion", "Head of Growth Marketing", "Senior Product Designer, Mobile",
    "Customer Success Lead, EMEA", "Platform Security Engineer", "Technical Writer, APIs",
]
#: Titles on Roland Berger's SmartRecruiters fixture board (32 roles over its
#: index, group and more pages). Only the last two are on the index page, too
#: few to say whose board it is: the rest are read on the pages after it.
ROLAND_BERGER_SEEN = [
    "Campus Recruiter", "Junior Consultant (all genders)", "Senior Consultant - Automotive",
    "Senior Consultant / Project Manager - Energy", "Experienced Consultant AI & Data", "Project Manager",
]


def _host(url: str) -> str | None:
    return urlsplit(url).hostname


def _lever_posting(title: str, n: int) -> dict:
    return {
        "id": f"posting-{n}", "text": title, "createdAt": 1784569799619,
        "hostedUrl": f"https://jobs.lever.co/northwind/posting-{n}",
        "categories": {"location": "London", "team": "Engineering"},
        "description": f"<p>{title}</p>",
    }


def _network(
    monkeypatch, lever: dict[str, list[str]] | None = None, smartrecruiters: set[str] | None = None,
    fail_after: int | None = None,
) -> tuple[list[str], httpx.AsyncClient]:
    """One internet for the probe and for the adapters' own reads: Lever serves
    the named boards, SmartRecruiters serves its fixture board under the named
    tokens (in any case, as the live host does), everything else is absent.
    With `fail_after`, Lever answers 500 for a page starting past that many.
    Returns every address asked, and the probe's client on that internet."""
    from tests.test_adapter_smartrecruiters import _board_handler

    lever, smartrecruiters = lever or {}, smartrecruiters or {}
    sr_board = _board_handler()
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        url = request.url
        asked.append(str(url).split("?")[0])
        if url.host == "api.lever.co" and url.path.startswith("/v0/postings/"):
            titles = lever.get(url.path.rsplit("/", 1)[-1])
            if titles is None:
                return httpx.Response(404, json={"ok": False, "error": "Document not found"})
            postings = [_lever_posting(title, n) for n, title in enumerate(titles)]
            if url.params.get("limit") == "1":
                return httpx.Response(200, json=postings[:1])
            skip = int(url.params.get("skip") or 0)
            if fail_after is not None and skip >= fail_after:
                return httpx.Response(500, json={"ok": False})
            return httpx.Response(200, json=postings[skip:skip + int(url.params.get("limit") or 50)])
        if url.host == "careers.smartrecruiters.com":
            if url.path.strip("/").split("/")[0].casefold() in smartrecruiters:
                return sr_board(request)
            return httpx.Response(302, headers={"Location": "https://jobs.smartrecruiters.com/"})
        if url.host == "jobs.smartrecruiters.com" and url.path.strip("/"):
            return sr_board(request)
        return httpx.Response(404, json={"error": "not found"})

    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(listing_base, "make_tier_client", lambda *a, **kw: httpx.AsyncClient(
        transport=transport, follow_redirects=True, headers=kw.get("headers")))
    for cls in (LeverAdapter, SmartRecruitersAdapter):
        monkeypatch.setattr(cls, "min_delay", 0.0)
    return asked, httpx.AsyncClient(transport=transport)


@pytest.mark.asyncio
async def test_a_company_that_moved_to_lever_is_found_by_its_whole_board(monkeypatch):
    asked, probe = _network(monkeypatch, lever={"northwind": [*NORTHWIND_SEEN, "Office Manager", "Account Executive"]})
    async with probe as client:
        found = await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=NORTHWIND_SEEN, client=client,
        )

    assert found is not None
    assert (found.adapter, found.board_token, found.found_by) == ("lever", "northwind", "name")
    assert (found.roles, found.shared) == (8, 6), "judged on the whole board, not the probe's one posting"
    assert f"{LEVER}northwind" in asked


@pytest.mark.asyncio
async def test_a_company_that_moved_to_smartrecruiters_is_found_by_its_whole_board(monkeypatch):
    _, probe = _network(monkeypatch, smartrecruiters={"rolandberger"})
    async with probe as client:
        found = await find_moved_board(
            slug="roland-berger", display="Roland Berger", adapter="greenhouse", board_token="rolandberger",
            careers_url=None, known=ROLAND_BERGER_SEEN, client=client,
        )

    assert found is not None
    assert (found.adapter, found.board_token, found.found_by) == ("smartrecruiters", "rolandberger", "name")
    assert (found.roles, found.shared) == (32, 6), "every group read, not the index's first few"


@pytest.mark.asyncio
async def test_a_board_read_only_up_to_the_cap_says_so(monkeypatch):
    monkeypatch.setattr(board_relocate, "MAX_ROLES_READ", 7)
    _, probe = _network(monkeypatch, lever={"northwind": [*NORTHWIND_SEEN, "Office Manager", "Account Executive"]})
    async with probe as client:
        found = await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=NORTHWIND_SEEN, client=client,
        )

    assert found is not None
    assert (found.roles, found.complete) == (None, False), "seven read is not a count of the board"
    assert found.titles is not None and len(found.titles) == 7


@pytest.mark.asyncio
async def test_a_board_whose_later_page_failed_says_it_was_read_in_part(monkeypatch):
    """Lever ends a listing whose next page fails without raising; the roles
    from the pages before it are some of the board, not all of it."""
    titles = [*NORTHWIND_SEEN, *(f"Role {n}" for n in range(60))]
    _, probe = _network(monkeypatch, lever={"northwind": titles}, fail_after=50)
    async with probe as client:
        found = await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=NORTHWIND_SEEN, client=client,
        )

    assert found is not None
    assert (found.roles, found.complete) == (None, False), "its first page is not a count of the board"
    assert found.titles is not None and len(found.titles) == 50


@pytest.mark.asyncio
async def test_a_board_cut_by_the_adapters_own_page_ceiling_never_authorizes_the_move(monkeypatch):
    """An adapter that stops at its own page ceiling leaves the listing VALID
    on purpose: the shortfall is ours, so the source is not blamed for pages
    nobody asked it for. The roles read are still only part of the board, and
    the move rule asks what share of the board the company's titles make up.
    A cut listing flatters that share: twelve titles are not half of this
    board's 32, but they are half of its first 24. So a part of a board must
    never pass for the whole, however valid the part.
    """
    known = [f"{title} {n}" for n, title in enumerate(NORTHWIND_SEEN * 2)]
    board = [*known, *(f"Other Role {n}" for n in range(20))]
    assert (len(known), len(board)) == (12, 32)

    monkeypatch.setattr(lever, "_PAGE", 24)
    monkeypatch.setattr(lever, "_MAX_PAGES", 1)
    _, probe = _network(monkeypatch, lever={"northwind": board})
    async with probe as client:
        cut = await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=known, client=client,
        )

    assert cut is not None and cut.titles is not None
    assert (len(cut.titles), cut.shared) == (24, 12), "the ceiling cut the board at 24 of its 32"
    assert (cut.roles, cut.complete) == (None, False), "a board cut at a page ceiling is no count of the board"
    assert not moves_on_its_own(cut, board=cut.titles, last_listed=known, ever_read=known), (
        "half of a cut listing is not half of the board"
    )
    # The negative control: taken for the whole board, those same 24 titles
    # authorize the move that the board's own 32 refuse.
    assert moves_on_its_own(replace(cut, complete=True), board=cut.titles, last_listed=known, ever_read=known)
    assert not moves_on_its_own(cut, board=board, last_listed=known, ever_read=known)


@pytest.mark.parametrize("where", ["lever", "smartrecruiters"])
@pytest.mark.asyncio
async def test_a_namesake_board_on_these_providers_is_not_suggested(monkeypatch, where):
    """A live board of the same name, read in full, with another company's roles."""
    asked, probe = _network(
        monkeypatch,
        lever={"northwind": ["Barista", "Shift Lead", "Store Manager", "Staff Data Engineer, Ingestion"]}
        if where == "lever" else None,
        smartrecruiters={"northwind"} if where == "smartrecruiters" else None,
    )
    async with probe as client:
        found = await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=NORTHWIND_SEEN, client=client,
        )

    assert found is None
    host = "api.lever.co" if where == "lever" else "careers.smartrecruiters.com"
    assert sum(_host(url) == host for url in asked) > 1, "the board was read past its probe, and refused on the evidence"


@pytest.mark.asyncio
async def test_the_walled_smartrecruiters_api_is_never_guessed(monkeypatch):
    """Its robots file turns away every agent but one; RoleBand reads it only
    for a company whose user agreed, never on a guess."""
    asked, probe = _network(monkeypatch)
    async with probe as client:
        await find_moved_board(
            slug="northwind", display="Northwind", adapter="greenhouse", board_token="northwind",
            careers_url=None, known=NORTHWIND_SEEN, client=client,
        )

    hosts = {_host(url) for url in asked}
    assert {"careers.smartrecruiters.com"} <= hosts, "the board route was tried"
    assert hosts.isdisjoint({"api.smartrecruiters.com"})


# --- check_address ---------------------------------------------------------- #


@pytest.mark.asyncio
async def test_an_address_the_person_gives_is_verified_and_counted():
    """Amigo renamed its board to `concurrence`; no name guess reaches that."""
    seen: list[str] = []
    routes = {f"{ASHBY}concurrence": _jobs("Head of Engineering [NYC or SF]", "Sales Engineer [NYC]")}
    async with _client(routes, seen) as client:
        found = await check_address(
            "https://jobs.ashbyhq.com/concurrence", slug="amigo", adapter="ashby", board_token="amigo",
            known=["Head of Engineering [NYC or SF]"], client=client,
        )
        same = await check_address(
            "https://jobs.ashbyhq.com/amigo", slug="amigo", adapter="ashby", board_token="amigo",
            known=[], client=client,
        )
        dead = await check_address(
            "https://jobs.ashbyhq.com/nobody-here", slug="amigo", adapter="ashby", board_token="amigo",
            known=[], client=client,
        )
    assert found is not None
    assert (found.board_token, found.found_by, found.roles, found.shared) == ("concurrence", "address", 2, 1)
    assert same is None, "the address it already reads is no move"
    assert dead is None, "an address that does not answer is never suggested"


#: A careers page the company built itself, whose roles open on its job board.
LINKING_PAGE = """<h1>Open roles</h1>
<a href="https://jobs.ashbyhq.com/concurrence/1">Head of Engineering</a>
<a href="https://jobs.ashbyhq.com/concurrence/2">Sales Engineer</a>"""


@pytest.mark.asyncio
@pytest.mark.parametrize("given", ["address", "page"])
async def test_a_careers_page_that_links_to_its_job_board_finds_that_board(given):
    """No name guess reaches `concurrence`; the page's own links do."""
    page = "https://amigo.example/careers"
    routes = {
        page: httpx.Response(200, text=LINKING_PAGE, headers={"content-type": "text/html"}),
        f"{ASHBY}concurrence": _jobs("Head of Engineering", "Sales Engineer"),
    }
    company = {"slug": "amigo", "adapter": "ashby", "board_token": "amigo", "known": ["Head of Engineering"]}
    async with _client(routes, []) as client:
        found = (
            await check_address(page, client=client, **company) if given == "address"
            else await find_moved_board(display="Amigo", careers_url=page, client=client, **company)
        )
    assert found is not None
    assert (found.board_token, found.found_by, found.roles) == ("concurrence", given, 2)


@pytest.mark.asyncio
async def test_a_linked_board_that_does_not_answer_is_not_suggested():
    page = "https://amigo.example/careers"
    seen: list[str] = []
    async with _client({page: httpx.Response(200, text=LINKING_PAGE)}, seen) as client:
        assert await check_address(
            page, slug="amigo", adapter="ashby", board_token="amigo", known=[], client=client,
        ) is None
    assert f"{ASHBY}concurrence" in seen, "it was asked"


@pytest.mark.asyncio
@pytest.mark.parametrize(("linked", "answer"), [
    (["Nurse", "Clinic Manager"], "hightouch-inc"),
    ([*HIGHTOUCH_SEEN[:3], "Barista"], "hightouch-inc"),
    (HIGHTOUCH_SEEN, "partnerco"),
], ids=["shares-nothing", "shares-less", "shares-as-much"])
async def test_a_linked_board_is_the_answer_unless_a_guess_shows_more_of_the_company(linked, answer):
    """A careers page links to partners as well, so one link must not hide the
    board that lists the company's roles."""
    page = "https://hightouch.example/careers"
    async with _client({
        page: httpx.Response(200, text='<a href="https://jobs.ashbyhq.com/partnerco/1">Hiring too</a>'),
        f"{ASHBY}partnerco": _jobs(*linked),
        f"{ASHBY}hightouch-inc": _jobs(*HIGHTOUCH_SEEN),
    }, []) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=page, known=HIGHTOUCH_SEEN, client=client,
        )
    assert found is not None and found.board_token == answer


@pytest.mark.asyncio
async def test_a_linked_board_is_still_offered_when_no_name_leads_anywhere():
    page = "https://hightouch.example/careers"
    async with _client({
        page: httpx.Response(200, text='<a href="https://jobs.ashbyhq.com/partnerco/1">Hiring too</a>'),
        f"{ASHBY}partnerco": _jobs("Nurse"),
    }, []) as client:
        found = await find_moved_board(
            slug="hightouch", display="Hightouch", adapter="greenhouse", board_token="hightouch",
            careers_url=page, known=HIGHTOUCH_SEEN, client=client,
        )
    assert found is not None and (found.board_token, found.shared, found.linked) == ("partnerco", 0, True)
