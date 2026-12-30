"""Following a company to its new careers page without asking.

What must hold, each a plausible way to get it wrong:

1. **Only beyond doubt.** The company's own page naming a board whose roles
   overlap what RoleBand read there moves it. A board guessed from the name
   moves it only when it repeats most of the company's last listing (five
   titles at least, half of each side). A namesake listing a few common
   titles, a big namesake board that happens to hold them, a sister company's
   board the careers page names, a board that is empty too or cannot be read,
   and a careers URL the person typed never move on their own.
2. **Only who may have moved.** A page gone from its address, or empty for
   three days after listing roles, at a company this run read. A company
   between openings, one that never listed roles, one unfollowed or scanned
   only when its user asks, a built-in, and gone pages while one provider
   answers "no such board" for most of its boards are never searched.
3. **Not every run.** A company searched within a week is not searched again;
   the run searches at most `MAX_PER_RUN`, the longest unsearched first. One
   company's failure does not stop the others.
4. **The move is the person's own move, or none.** The old binding retires,
   the new one closes nothing yet, and a gone page's Coverage notice goes. A
   source that needs the person's agreement, or a company whose board changed
   while it was searched, is left as it is.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from tests.test_board_relocate import WORKDAY_PAGE, _network
from tracker import board_relocate
from tracker.board_relocate import AUTO_MOVE_MIN_SHARED, MovedBoard, moves_on_its_own
from tracker.company_store import ConsentRequired
from tracker.db.models import (
    AppSetting,
    Notification,
    PostingInventory,
    ScrapeRun,
    ScrapeSourceRun,
    SourceBinding,
    TrackedCompany,
)
from tracker.db.queries.companies import last_listed_titles
from tracker.workflows import board_moves
from tracker.workflows.board_moves import (
    MAX_PER_RUN,
    SEARCHED_KEY,
    due,
    follow_moved_boards,
    wants_search,
)

pytestmark = pytest.mark.usefixtures("no_escape")

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/"
#: What Hex listed before its page went quiet: specific enough that a board
#: repeating most of it is Hex's.
SEEN = [
    "Staff Software Engineer, Notebooks", "Head of Data", "Product Designer, Canvas",
    "Data Platform Engineer", "Developer Advocate", "Solutions Engineer, EMEA",
]
GENERIC = ["Software Engineer", "Product Manager", "Account Executive", "Head of Data", "Designer", "Recruiter"]


@pytest.fixture(autouse=True)
def unpaced(monkeypatch):
    monkeypatch.setattr(board_relocate, "_probe_delay", lambda family: 0.0)


# --------------------------------------------------------------------------- #
# 1. What moves on its own
# --------------------------------------------------------------------------- #


def _found(found_by) -> MovedBoard:
    return MovedBoard("ashby", "hex", None, 5, 0, found_by)


@pytest.mark.parametrize(("found_by", "board", "last_listed", "ever_read", "moves"), [
    # The company's own careers page names the board, which lists its roles.
    ("page", ["Founding Engineer", "Account Executive", "Designer"], [], ["Founding Engineer", "Account Executive"], True),
    # It names a sister company's board: none of its roles were ever read here.
    ("page", ["Nurse Practitioner", "Clinic Manager"], [], ["Founding Engineer", "Account Executive"], False),
    ("page", [], [], ["Founding Engineer"], False),
    ("page", None, [], ["Founding Engineer"], False),
    # Under the company's name, repeating five of the six roles it listed.
    ("name", [*SEEN[:5], "Recruiter"], SEEN, SEEN, True),
    # A namesake with three of a large company's common titles.
    ("name", GENERIC[:3], GENERIC, GENERIC + [f"Role {i}" for i in range(200)], False),
    # A big namesake board holding five of the company's six common titles.
    ("name", GENERIC[:5] + [f"Other {i}" for i in range(95)], GENERIC, GENERIC, False),
    # Five shared, but the company listed twenty: most of it is not there.
    ("name", SEEN[:5], SEEN[:5] + [f"Role {i}" for i in range(15)], SEEN, False),
    ("name", None, SEEN, SEEN, False),
    ("address", SEEN, SEEN, SEEN, False),
], ids=["own-page", "own-page-sister-company", "own-page-empty-too", "own-page-unreadable",
        "name-repeats-the-listing", "name-three-common-titles", "name-big-namesake-board",
        "name-most-of-the-listing-missing", "name-unreadable", "typed-address"])
def test_only_a_board_beyond_doubt_moves_on_its_own(found_by, board, last_listed, ever_read, moves):
    assert moves_on_its_own(_found(found_by), board=board, last_listed=last_listed, ever_read=ever_read) is moves


@pytest.mark.parametrize(("board", "moves"), [
    (["Founding Engineer", "Account Executive", "Designer"], False),
    ([*SEEN[:5], "Recruiter"], True),
], ids=["two-common-titles", "repeats-the-listing"])
def test_a_board_the_page_only_links_to_must_show_what_a_guess_must(board, moves):
    linked = replace(_found("page"), linked=True)
    assert moves_on_its_own(linked, board=board, last_listed=SEEN, ever_read=[*SEEN, *board]) is moves


def test_the_name_bar_is_five_titles():
    four = SEEN[:4]
    assert AUTO_MOVE_MIN_SHARED == 5
    assert not moves_on_its_own(_found("name"), board=four, last_listed=four, ever_read=four), (
        "four titles, all of both sides, are still too few to know the company"
    )


def test_a_guessed_board_read_only_in_part_never_moves_on_its_own():
    """Its first roles cannot show that the company's are half of it."""
    cut = replace(_found("name"), complete=False)
    assert moves_on_its_own(_found("name"), board=SEEN, last_listed=SEEN, ever_read=SEEN)
    assert not moves_on_its_own(cut, board=SEEN, last_listed=SEEN, ever_read=SEEN)


# --------------------------------------------------------------------------- #
# 2. Who is searched, and when
# --------------------------------------------------------------------------- #


def _item(**over) -> dict:
    item = {"company": "hex-technologies", "automatic": True, "cause": "empty_listing",
            "empty_since": NOW - timedelta(days=4), "days_empty": 4.0, "listed_before": 3}
    return {**item, **over}


def test_only_a_company_whose_roles_may_have_moved_is_searched():
    gone = _item(cause="board_missing", empty_since=None, days_empty=None, listed_before=None)
    assert wants_search(_item())
    assert wants_search(gone)
    assert not wants_search(gone, burst=True), "most of one provider's boards gone: the provider"
    assert wants_search(_item(), burst=True), "an empty page is the company's own answer"
    assert not wants_search(_item(days_empty=1.0)), "between openings"
    assert not wants_search(_item(listed_before=0)), "never listed roles: nothing to follow"
    assert not wants_search(_item(automatic=False)), "scanned when its user asks"
    assert not wants_search(_item(company="anthropic")), "a built-in's board is set in code"
    assert not wants_search(_item(cause="unreachable", empty_since=None, days_empty=None))


def test_a_company_is_searched_once_a_week_the_longest_waiting_first():
    searched = {"a": NOW - timedelta(days=2), "b": NOW - timedelta(days=8), "c": NOW - timedelta(days=30)}
    assert due(["a", "b", "c", "d"], searched, NOW) == ["d", "c", "b"]
    many = [f"co{i:02}" for i in range(MAX_PER_RUN + 5)]
    assert due(many, {}, NOW) == many[:MAX_PER_RUN]


# --------------------------------------------------------------------------- #
# 3. The pass, on seeded Postgres rows
# --------------------------------------------------------------------------- #

_RUN_IDS = iter(range(1, 10_000))


@pytest.fixture(autouse=True)
def _fresh_run_ids():
    global _RUN_IDS
    _RUN_IDS = iter(range(1, 10_000))


async def _company(db_session, slug: str, *, display: str, token: str, titles: list[str],
                   careers_url: str | None = None, adapter: str = "greenhouse", enabled: bool = True) -> int:
    db_session.add(TrackedCompany(
        slug=slug, display=display, adapter=adapter, board_token=token, careers_url=careers_url,
        status="active", enabled=enabled, visible=True, source="directory-set", role_catalog_status="done",
    ))
    await db_session.flush()
    binding = SourceBinding(company_slug=slug, connector_kind="adapter", connector_id=adapter,
                            status="stable", closure_capability="authoritative",
                            created_at=NOW - timedelta(days=60))
    db_session.add(binding)
    await db_session.flush()
    for i, title in enumerate(titles):
        db_session.add(PostingInventory(
            dedupe_key=f"{slug}:{i}", company=slug, req_id=str(i), title=title,
            url=f"https://example.test/{slug}/{i}", level_band="senior", level_confidence="high",
            track="ic", content_hash=f"{slug}-{i}", first_seen_at=NOW - timedelta(days=30),
            last_seen_at=NOW - timedelta(days=5),
        ))
    await db_session.flush()
    return binding.id


async def _scan(db_session, binding_id: int, slug: str, outcome: str, ago: timedelta, *,
                scanned: int = 0, drift: list | None = None) -> None:
    run_id = next(_RUN_IDS)
    db_session.add(ScrapeRun(id=run_id, started_at=NOW - ago, status="ok"))
    await db_session.flush()
    db_session.add(ScrapeSourceRun(
        run_id=run_id, binding_id=binding_id, company_slug=slug, provider_key=slug,
        scan_mode="reconcile", outcome=outcome, started_at=NOW - ago, finished_at=NOW - ago,
        scanned=scanned, errors=[], drift=drift or [],
    ))
    await db_session.flush()


async def _empty_for(db_session, slug: str, binding_id: int, days: float) -> None:
    """Listed roles a week before, then nothing for `days`."""
    await _scan(db_session, binding_id, slug, "ok", timedelta(days=days + 7), scanned=6)
    await _scan(db_session, binding_id, slug, "empty", timedelta(days=days))
    await _scan(db_session, binding_id, slug, "empty", timedelta(hours=2))


async def _gone(db_session, slug: str, binding_id: int) -> None:
    await _scan(db_session, binding_id, slug, "ok", timedelta(days=3), scanned=6)
    await _scan(db_session, binding_id, slug, "failed", timedelta(hours=2),
                drift=[{"board_missing": True, "status": 404}])


async def _hex(db_session, *, days: float = 4, **over) -> int:
    binding_id = await _company(db_session, "hex-technologies", display="Hex Technologies",
                                token="hextechnologies", titles=SEEN, **over)
    await _empty_for(db_session, "hex-technologies", binding_id, days=days)
    return binding_id


def _internet(boards: dict[str, list[str]], asked: list[str] | None = None) -> httpx.AsyncClient:
    """Ashby serves the named boards; every other address answers 404."""
    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if asked is not None:
            asked.append(url)
        for token, titles in boards.items():
            if url == f"{ASHBY}{token}":
                return httpx.Response(200, json={"jobs": [{"id": t, "title": t} for t in titles]})
        return httpx.Response(404, json={"error": "not found"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


async def _board(db_session, slug: str) -> tuple[str | None, str | None]:
    db_session.expire_all()
    row = await db_session.get(TrackedCompany, slug)
    assert row is not None
    return row.adapter, row.board_token


async def _bindings(db_session, slug: str) -> list[tuple[str, str, str]]:
    db_session.expire_all()
    rows = (await db_session.scalars(
        select(SourceBinding).where(SourceBinding.company_slug == slug).order_by(SourceBinding.id)
    )).all()
    return [(b.connector_id, b.status, b.closure_capability) for b in rows]


async def _searched(db_session) -> dict:
    db_session.expire_all()
    row = await db_session.get(AppSetting, SEARCHED_KEY)
    return dict(row.value) if row is not None else {}


@pytest.mark.asyncio
async def test_an_empty_page_whose_roles_moved_is_followed_quietly(db_session):
    await _hex(db_session)
    await db_session.commit()

    async with _internet({"hex": [*SEEN[:5], "Recruiter"]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["hex-technologies -> ashby:hex"]
    assert await _board(db_session, "hex-technologies") == ("ashby", "hex")
    assert await _bindings(db_session, "hex-technologies") == [
        ("greenhouse", "retired", "authoritative"), ("ashby", "stable", "none"),
    ], "the new board closes nothing until it is read in full"
    assert await _searched(db_session) == {}, "a company that moved is no longer waiting"
    assert (await db_session.scalars(select(Notification))).all() == [], "the person is told nothing"


@pytest.mark.asyncio
async def test_a_page_that_moved_to_lever_is_followed_on_its_whole_board(db_session, monkeypatch):
    """Lever's probe names one posting; the move rests on the board read in full."""
    await _hex(db_session)
    await db_session.commit()
    asked, client = _network(monkeypatch, lever={"hex": [*SEEN[:5], "Recruiter"]})

    async with client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["hex-technologies -> lever:hex"]
    assert await _board(db_session, "hex-technologies") == ("lever", "hex")
    assert asked.count("https://api.lever.co/v0/postings/hex") == 2, "probed once and read once, not again"


@pytest.mark.asyncio
async def test_a_namesake_with_common_titles_stays_where_it_is(db_session):
    binding_id = await _company(db_session, "hex-technologies", display="Hex Technologies",
                                token="hextechnologies", titles=GENERIC)
    await _empty_for(db_session, "hex-technologies", binding_id, days=4)
    await db_session.commit()

    # Another company named Hex, listing three of the same common titles.
    async with _internet({"hex": GENERIC[:3]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["hex-technologies"]
    assert await _board(db_session, "hex-technologies") == ("greenhouse", "hextechnologies")
    assert (await _searched(db_session)).keys() == {"hex-technologies"}


@pytest.mark.asyncio
async def test_the_companys_own_page_naming_its_new_board_moves_it(db_session):
    binding_id = await _company(db_session, "quietco", display="Quietco", token="quietco",
                                titles=["Founding Engineer", "Account Executive"],
                                careers_url="https://jobs.ashbyhq.com/quietco-careers")
    await _empty_for(db_session, "quietco", binding_id, days=5)
    await db_session.commit()

    async with _internet({"quietco-careers": ["Founding Engineer", "Account Executive", "Designer"]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["quietco -> ashby:quietco-careers"]
    assert await _board(db_session, "quietco") == ("ashby", "quietco-careers")


@pytest.mark.asyncio
async def test_a_careers_page_naming_another_companys_board_moves_nothing(db_session):
    binding_id = await _company(db_session, "quietco", display="Quietco", token="quietco",
                                titles=["Founding Engineer", "Account Executive"],
                                careers_url="https://jobs.ashbyhq.com/parentco")
    await _empty_for(db_session, "quietco", binding_id, days=5)
    await db_session.commit()

    async with _internet({"parentco": ["Nurse Practitioner", "Clinic Manager", "Billing Specialist"]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["quietco"]
    assert await _board(db_session, "quietco") == ("greenhouse", "quietco")


@pytest.mark.asyncio
async def test_who_is_not_searched_sends_no_request(db_session):
    # Between openings: empty for a day.
    await _hex(db_session, days=1)
    # Empty for a week, but unfollowed.
    gone_by = await _company(db_session, "unfollowed", display="Unfollowed", token="unfollowed",
                             titles=SEEN, enabled=False)
    await _empty_for(db_session, "unfollowed", gone_by, days=7)
    # Empty for a week, but read only when its user asks.
    asked_for = await _company(db_session, "wdco", display="Wdco", token="wdco", titles=SEEN, adapter="workday")
    await _empty_for(db_session, "wdco", asked_for, days=7)
    await db_session.commit()
    asked: list[str] = []

    async with _internet({"hex": SEEN, "unfollowed": SEEN, "wdco": SEEN}, asked) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary == {"searched": [], "moved": [], "suggested": [], "failed": []}
    assert asked == []
    assert await _board(db_session, "hex-technologies") == ("greenhouse", "hextechnologies")


@pytest.mark.asyncio
async def test_only_the_companies_the_run_read_are_searched(db_session):
    await _hex(db_session)
    await db_session.commit()
    asked: list[str] = []

    async with _internet({"hex": SEEN}, asked) as client:
        summary = await follow_moved_boards(db_session, companies={"someone-else"}, now=NOW, client=client)

    assert summary["searched"] == [] and asked == []


@pytest.mark.asyncio
async def test_a_company_searched_this_week_waits_for_next_week(db_session):
    await _hex(db_session, days=10)
    await db_session.commit()

    async with _internet({}) as client:
        first = await follow_moved_boards(db_session, now=NOW, client=client)
    asked: list[str] = []
    async with _internet({"hex": SEEN}, asked) as client:
        again = await follow_moved_boards(db_session, now=NOW + timedelta(days=3), client=client)
    assert first["searched"] == ["hex-technologies"] and again["searched"] == []
    assert asked == []

    async with _internet({"hex": SEEN}) as client:
        week = await follow_moved_boards(db_session, now=NOW + timedelta(days=7), client=client)
    assert week["moved"] == ["hex-technologies -> ashby:hex"]


@pytest.mark.asyncio
async def test_a_run_searches_at_most_its_share(db_session, monkeypatch):
    monkeypatch.setattr(board_moves, "MAX_PER_RUN", 2)
    for slug in ("aco", "bco", "cco"):
        binding_id = await _company(db_session, slug, display=slug.title(), token=slug, titles=SEEN)
        await _empty_for(db_session, slug, binding_id, days=4)
    await db_session.commit()

    async with _internet({}) as client:
        first = await follow_moved_boards(db_session, now=NOW, client=client)
        second = await follow_moved_boards(db_session, now=NOW + timedelta(hours=6), client=client)

    assert first["searched"] == ["aco", "bco"]
    assert second["searched"] == ["cco"], "the one left waiting goes next; the searched two wait a week"


@pytest.mark.asyncio
async def test_one_companys_failure_does_not_stop_the_others(db_session, monkeypatch):
    for slug in ("aco", "hex-technologies"):
        binding_id = await _company(db_session, slug, display=slug.title(), token=slug, titles=SEEN)
        await _empty_for(db_session, slug, binding_id, days=4)
    await db_session.commit()
    real = board_moves.find_moved_board

    async def find(**kwargs):
        if kwargs["slug"] == "aco":
            raise RuntimeError("the page answered something no reader expects")
        return await real(**kwargs)

    monkeypatch.setattr(board_moves, "find_moved_board", find)
    async with _internet({"hex": SEEN}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["failed"] == ["aco"]
    assert summary["moved"] == ["hex-technologies -> ashby:hex"]
    assert (await _searched(db_session)).keys() == {"aco"}, "a failed search waits its week like any other"


@pytest.mark.asyncio
async def test_a_source_that_needs_the_persons_agreement_is_not_moved_to(db_session, monkeypatch):
    await _hex(db_session)
    await db_session.commit()

    def refuse(row):
        raise ConsentRequired("read at the user's direction", company=row.slug, kind="directed")

    monkeypatch.setattr(board_moves, "require_consent_to_follow", refuse)
    async with _internet({"hex": SEEN}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["hex-technologies"]
    assert await _board(db_session, "hex-technologies") == ("greenhouse", "hextechnologies")
    assert await _bindings(db_session, "hex-technologies") == [("greenhouse", "stable", "authoritative")]


@pytest.mark.asyncio
async def test_a_source_read_at_its_users_direction_is_never_asked_for_a_listing(db_session):
    """Withholding the move is not enough: the pass runs on a timer, and
    asking a Workday tenant whether a board is there already sends that
    employer's site a listing request its user never agreed to. Reviewco's
    stored careers page is on such a tenant. The page itself is the company's
    own address and is still read; the board route behind it is not.
    """
    binding_id = await _company(db_session, "reviewco", display="Reviewco", token="reviewco",
                                titles=SEEN, careers_url=WORKDAY_PAGE)
    await _empty_for(db_session, "reviewco", binding_id, days=4)
    await db_session.commit()

    asked: list[str] = []
    async with _internet({}, asked) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == []
    assert await _board(db_session, "reviewco") == ("greenhouse", "reviewco")
    assert not any("/wday/cxs/" in url for url in asked), (
        f"a board its user has not chosen was asked for its listing: {asked}"
    )
    assert WORKDAY_PAGE in asked, "the company's own careers page is still read"


@pytest.mark.asyncio
async def test_two_boards_equally_like_the_company_move_nothing(db_session):
    """Two live Ashby boards repeat everything Hex listed and add one role of
    their own. Whichever guess is tried first would move the company, and the
    other has exactly as good a claim: the pass suggests one and writes
    nothing, and it does not read either board for the roles Hex left open.
    """
    binding_id = await _company(db_session, "hex-technologies", display="Hex Technologies",
                                token="hextechnologies", titles=SEEN)
    await _empty_for(db_session, "hex-technologies", binding_id, days=4)
    await db_session.commit()

    async with _internet({"hex": [*SEEN, "Account Executive"],
                          "hextechnologies-inc": [*SEEN, "Office Manager"]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["hex-technologies"]
    assert await _board(db_session, "hex-technologies") == ("greenhouse", "hextechnologies")
    assert await _bindings(db_session, "hex-technologies") == [("greenhouse", "stable", "authoritative")]


@pytest.mark.asyncio
async def test_a_board_the_person_changed_during_the_search_is_left_as_they_set_it(db_session, monkeypatch):
    await _hex(db_session)
    await db_session.commit()
    real = board_moves.find_moved_board

    async def find(**kwargs):
        # The person points Hex at another board while the search runs; the
        # run's session still holds the row as it loaded it.
        await db_session.execute(
            update(TrackedCompany).where(TrackedCompany.slug == "hex-technologies")
            .values(adapter="lever", board_token="hex-new")
        )
        await db_session.commit()
        return await real(**kwargs)

    monkeypatch.setattr(board_moves, "find_moved_board", find)
    async with _internet({"hex": SEEN}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == []
    assert await _board(db_session, "hex-technologies") == ("lever", "hex-new")


@pytest.mark.asyncio
async def test_a_gone_page_moves_and_its_notice_goes(db_session):
    binding_id = await _company(db_session, "hex-technologies", display="Hex Technologies",
                                token="hextechnologies", titles=SEEN)
    await _gone(db_session, "hex-technologies", binding_id)
    db_session.add(Notification(
        created_at=NOW, priority="normal", category="coverage", title="Careers page gone: Hex Technologies",
        body="...", source_type="binding", source_id=binding_id, meta={"cause": "board_missing"},
    ))
    await db_session.commit()

    async with _internet({"hex": SEEN}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["hex-technologies -> ashby:hex"]
    db_session.expire_all()
    remaining = (await db_session.scalars(select(Notification).where(Notification.category == "coverage"))).all()
    assert remaining == []


@pytest.mark.asyncio
async def test_gone_pages_wait_while_one_provider_answers_no_such_board_for_most(db_session):
    for i in range(5):
        slug = f"co{i}"
        binding_id = await _company(db_session, slug, display=slug.title(), token=slug, titles=SEEN)
        await _gone(db_session, slug, binding_id)
    await db_session.commit()
    asked: list[str] = []

    async with _internet({}, asked) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["searched"] == [] and asked == []


@pytest.mark.asyncio
async def test_the_last_listing_is_what_no_read_marked_gone_not_what_was_touched_lately(db_session):
    """An unchanged inventory row is touched once a window, so its
    `last_seen_at` lags the read that saw it; a row the company took down
    carries `gone_at`. Five fresh titles of a twenty-title listing are a
    quarter of it, and a namesake listing those five stays where it is."""
    listed = [f"Role {i}" for i in range(15)] + SEEN[:5]
    binding_id = await _company(db_session, "hex-technologies", display="Hex Technologies",
                                token="hextechnologies", titles=listed)
    await _empty_for(db_session, "hex-technologies", binding_id, days=4)
    await db_session.execute(
        update(PostingInventory).where(PostingInventory.company == "hex-technologies",
                                       PostingInventory.title.in_(SEEN[:5]))
        .values(last_seen_at=NOW - timedelta(days=4, hours=1))
    )
    await db_session.execute(
        update(PostingInventory).where(PostingInventory.company == "hex-technologies",
                                       PostingInventory.title.in_(listed[:15]))
        .values(last_seen_at=NOW - timedelta(days=9))
    )
    # Taken down before the page went quiet: not part of the last listing.
    db_session.add(PostingInventory(
        dedupe_key="hex-technologies:gone", company="hex-technologies", req_id="gone",
        title="Office Manager", url="https://example.test/gone", level_band="senior",
        level_confidence="high", track="ic", content_hash="gone", first_seen_at=NOW - timedelta(days=40),
        last_seen_at=NOW - timedelta(days=20), gone_at=NOW - timedelta(days=20),
    ))
    await db_session.commit()

    assert sorted(await last_listed_titles(db_session, "hex-technologies")) == sorted(listed)
    async with _internet({"hex": SEEN[:5]}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)
    assert summary["moved"] == [] and summary["suggested"] == ["hex-technologies"]
    assert await _board(db_session, "hex-technologies") == ("greenhouse", "hextechnologies")


@pytest.mark.asyncio
async def test_a_region_the_person_changed_during_the_search_is_kept(db_session, monkeypatch):
    await _hex(db_session)
    await db_session.commit()
    real = board_moves.find_moved_board

    async def find(**kwargs):
        await db_session.execute(
            update(TrackedCompany).where(TrackedCompany.slug == "hex-technologies").values(board_region="eu")
        )
        await db_session.commit()
        return await real(**kwargs)

    monkeypatch.setattr(board_moves, "find_moved_board", find)
    async with _internet({"hex": SEEN}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == []
    db_session.expire_all()
    row = await db_session.get(TrackedCompany, "hex-technologies")
    assert (row.adapter, row.board_token, row.board_region) == ("greenhouse", "hextechnologies", "eu")


@pytest.mark.asyncio
async def test_a_company_that_listed_roles_for_a_day_keeps_its_week(db_session):
    binding_id = await _hex(db_session)
    await db_session.commit()
    async with _internet({}) as client:
        assert (await follow_moved_boards(db_session, now=NOW, client=client))["searched"] == ["hex-technologies"]

    # It lists roles for a run, so it needs no search and leaves the wanted set...
    await _scan(db_session, binding_id, "hex-technologies", "ok", timedelta(days=-1), scanned=6)
    await db_session.commit()
    async with _internet({}) as client:
        await follow_moved_boards(db_session, now=NOW + timedelta(days=1, hours=1), client=client)
    assert (await _searched(db_session)).keys() == {"hex-technologies"}, "its search time is not forgotten"

    # ...then is empty again for three days, still inside its week.
    for ago in (-2, -5):
        await _scan(db_session, binding_id, "hex-technologies", "empty", timedelta(days=ago))
    await db_session.commit()
    asked: list[str] = []
    async with _internet({"hex": SEEN}, asked) as client:
        again = await follow_moved_boards(db_session, now=NOW + timedelta(days=5, hours=1), client=client)
    assert again["searched"] == [] and asked == []

    async with _internet({"hex": SEEN}) as client:
        week = await follow_moved_boards(db_session, now=NOW + timedelta(days=7, hours=1), client=client)
    assert week["moved"] == ["hex-technologies -> ashby:hex"]


def test_the_pass_runs_on_full_scans_only_and_has_an_off_switch():
    from types import SimpleNamespace

    from tracker.workflows import post_passes

    (entry,) = [p for p in post_passes.POST_PASSES if p.name == "board_moves"]
    assert entry.capped_ok is False and entry.discovery_ok is False
    assert entry.enabled(SimpleNamespace(board_moves_enabled=True)) is True
    assert entry.enabled(SimpleNamespace(board_moves_enabled=False)) is False


def test_the_search_memory_drops_what_it_cannot_read():
    assert board_moves._read_searched({"a": NOW.isoformat(), "b": "yesterday"}) == {"a": NOW}
    assert board_moves._read_searched(None) == {}


def _linking(page: str, token: str, titles: list[str]) -> httpx.AsyncClient:
    """`page` is the company's own and links each role to the Ashby board `token`."""
    links = "".join(f'<a href="https://jobs.ashbyhq.com/{token}/{i}">{t}</a>' for i, t in enumerate(titles))

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == page:
            return httpx.Response(200, text=links)
        if url == f"{ASHBY}{token}":
            return httpx.Response(200, json={"jobs": [{"id": t, "title": t} for t in titles]})
        return httpx.Response(404, json={"error": "not found"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


@pytest.mark.asyncio
@pytest.mark.parametrize("parent_known", [False, True])
async def test_a_board_the_page_links_to_moves_it_unless_it_is_another_companys(db_session, parent_known):
    """The same page, board and roles. Once another company reads that board,
    moving there would show all of that company's roles under this one."""
    page, titles = "https://quietco.example/careers", SEEN
    binding_id = await _company(db_session, "quietco", display="Quietco", token="quietco", titles=titles,
                                careers_url=page)
    await _empty_for(db_session, "quietco", binding_id, days=5)
    if parent_known:
        await _company(db_session, "parentco", display="Parent Co", token="parentco", titles=[], adapter="ashby",
                       enabled=False)
    await db_session.commit()

    async with _linking(page, "parentco", [*titles, "Rocket Welder"]) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    if parent_known:
        assert summary["moved"] == [] and summary["suggested"] == ["quietco"]
        assert await _board(db_session, "quietco") == ("greenhouse", "quietco")
    else:
        assert summary["moved"] == ["quietco -> ashby:parentco"]


@pytest.mark.asyncio
async def test_a_link_to_a_strangers_board_moves_no_one(db_session):
    """A large company has listed every common title, so a small board its page
    links to (a portfolio, a partner) shares a few by chance."""
    page, few = "https://bigco.example/careers", ["Software Engineer", "Account Executive"]
    binding_id = await _company(db_session, "bigco", display="BigCo", token="bigco", careers_url=page,
                                titles=[*few, *(f"Role {i}" for i in range(200))])
    await _empty_for(db_session, "bigco", binding_id, days=5)
    await db_session.commit()

    async with _linking(page, "tinystartup", [*few, "Rocket Welder"]) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert (summary["moved"], summary["suggested"]) == ([], ["bigco"])
    assert await _board(db_session, "bigco") == ("greenhouse", "bigco")
