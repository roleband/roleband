"""A company whose roles are listed on another company's board.

Its own board is gone, so following it collects nothing. The follow passes to
the company that lists the roles, once, and never over a choice the person
made: their unfollow, their hide, the board they pointed it at. Nothing the
merged company holds is touched.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tracker.agents.operations.following import search
from tracker.api import app as app_module
from tracker.company_catalog import CATALOG, MERGED_COMPANIES
from tracker.company_directory import SET_FOLLOW_KEY, directory
from tracker.company_discovery import (
    COMPANY_DISCOVERY,
    build_company_discovery,
    company_names,
    named_companies,
)
from tracker.company_store import (
    company_on_board,
    follow_merged_companies,
    resolve_company,
    set_enabled,
    set_followed_with_set,
)
from tracker.config import COMPANIES, get_settings
from tracker.db.models import CompanyProfile, Job, Notification, SourceBinding, TrackedCompany
from tracker.notifications.render import company_namer
from tracker.picks.scope import PicksScope
from tracker.search.best_match import board_company_names
from tracker.search.parse import parse_query
from tracker.settings_store import set_setting_dict
from tracker.workflows import discover_roles, pipeline, post_passes, scheduler, scope_filter
from tracker.workflows.directory_sweep import set_follow

NOW = datetime(2026, 9, 24, 12, tzinfo=UTC)


def _row(slug: str, display: str, token: str, **over) -> TrackedCompany:
    return TrackedCompany(**{
        "slug": slug, "display": display, "adapter": "greenhouse", "board_token": token,
        "status": "active", "enabled": True, "visible": True, "source": "catalog",
        "role_catalog_status": "done", **over,
    })


def _xai(**over) -> TrackedCompany:
    return _row("xai", "SpaceXAI", "xai", **over)


async def _follows(session) -> dict[str, bool]:
    session.expire_all()
    rows = await session.execute(select(TrackedCompany.slug, TrackedCompany.enabled))
    return {slug: enabled for slug, enabled in rows}


# --- the list ---------------------------------------------------------------- #


def test_a_merged_company_is_offered_nowhere_and_its_data_stays_known():
    offered = set(CATALOG) | set(COMPANY_DISCOVERY) | set(COMPANIES) | set(directory())
    for slug, merged in MERGED_COMPANIES.items():
        assert slug not in offered, "a merged slug is never offered or given to another company"
        assert merged["into"] in CATALOG and merged["into"] in COMPANY_DISCOVERY
        assert slug in named_companies(), "its kept postings still read its ladder and pay"


@pytest.mark.parametrize("typed", ["xAI", "SpaceXAI", "SpaceXSI", "SpaceX"])
def test_every_name_it_went_by_searches_the_company_that_lists_its_roles(typed):
    parsed = parse_query(f"software engineer at {typed}", companies=company_names())
    assert parsed.company == ["spacex"]


@pytest.mark.parametrize(("name", "url"), [
    ("xAI", "https://boards.greenhouse.io/xaiholdings"),
    ("xAI", "https://x.ai/careers"),
    (None, "https://www.xai.com/jobs"),
])
def test_adding_a_company_by_the_merged_name_adds_the_one_that_lists_its_roles(name, url):
    """Its slug holds SpaceXAI's postings, ladder and pay: another company
    given it would show them as its own."""
    fields = resolve_company(name=name, careers_url=url)
    assert (fields["slug"], fields["board_token"], fields["status"]) == ("spacex", "spacex", "active")


@pytest.mark.parametrize("asked", [{"name": "xAI"}, {"catalog_slug": "xai"}])
def test_the_merged_name_alone_is_enough_to_add_the_one_that_lists_its_roles(asked):
    assert resolve_company(**asked) == resolve_company(catalog_slug="spacex")


@pytest.mark.asyncio
async def test_a_merged_company_is_still_called_by_its_name(api_client):
    """The level table shows it as a reference on an install that never
    tracked it."""
    names = (await api_client.get("/api/companies/names")).json()["names"]
    levels = (await api_client.get("/api/statistics/levels")).json()["companies"]
    assert "xai" in {company["slug"] for company in levels}
    assert not [company["slug"] for company in levels if company["slug"] not in names]
    assert names["xai"] == company_namer(None)("xai") == "SpaceXAI"


# --- passing the follow ------------------------------------------------------ #


@pytest.mark.asyncio
async def test_a_follow_passes_on_and_the_history_stays(db_session):
    db_session.add(_xai())
    db_session.add(Job(company="xai", req_id="1", dedupe_key="xai:1", title="Program Manager",
                       url="https://example.test/xai/1", level_band="senior", status="open"))
    await db_session.commit()

    assert await follow_merged_companies(db_session) == ["xai"]
    await db_session.commit()

    assert await _follows(db_session) == {"xai": False, "spacex": True}
    spacex = await db_session.get(TrackedCompany, "spacex")
    assert (spacex.adapter, spacex.board_token, spacex.status) == ("greenhouse", "spacex", "active")
    kept = (await db_session.execute(select(Job.company, Job.status))).all()
    assert [tuple(row) for row in kept] == [("xai", "open")], "no posting moves, closes or goes"
    assert await follow_merged_companies(db_session) == [], "it passes once"


@pytest.mark.asyncio
@pytest.mark.parametrize("spacex", [{"enabled": False}, {"visible": False}])
async def test_a_person_who_turned_the_other_company_off_keeps_both_as_they_are(db_session, spacex):
    db_session.add_all([_xai(), _row("spacex", "SpaceX", "spacex", **spacex)])
    await db_session.commit()
    before = await _follows(db_session)

    assert await follow_merged_companies(db_session) == []

    assert await _follows(db_session) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("xai", [
    {"enabled": False},
    {"visible": False},
    # The person's own answer to "where did its careers page go?".
    {"adapter": "ashby", "board_token": "their-own-choice"},
])
async def test_nothing_is_followed_for_someone_who_did_not_follow_the_merged_board(db_session, xai):
    db_session.add(_xai(**xai))
    await db_session.commit()
    before = await _follows(db_session)

    assert await follow_merged_companies(db_session) == []

    assert await _follows(db_session) == before
    assert await db_session.scalar(select(func.count()).where(TrackedCompany.slug == "spacex")) == 0


@pytest.mark.asyncio
async def test_two_rows_reading_one_board_become_one(db_session):
    """The person gave the merged company the other's board: every role twice."""
    db_session.add_all([_xai(board_token="spacex"), _row("spacex", "SpaceX", "spacex")])
    await db_session.commit()

    assert await follow_merged_companies(db_session) == ["xai"]
    assert await _follows(db_session) == {"xai": False, "spacex": True}


@pytest.mark.asyncio
async def test_a_follow_passed_on_outlives_the_whole_set(db_session):
    """SpaceX came with "every other company"; xAI was chosen by name. Turning
    the set off must not lose the choice."""
    db_session.add_all([
        _xai(), _row("spacex", "SpaceX", "spacex", source="directory-set"),
        _row("crusoe", "Crusoe", "Crusoe", adapter="ashby", source="directory-set"),
    ])
    await db_session.commit()
    await follow_merged_companies(db_session)

    assert await set_followed_with_set(db_session, False) == ["crusoe"]
    assert (await _follows(db_session))["spacex"] is True


@pytest.mark.asyncio
async def test_turning_the_whole_set_off_is_no_choice_about_one_company(db_session):
    db_session.add_all([
        _xai(), _row("spacex", "SpaceX", "spacex", source="directory-set"),
        _row("crusoe", "Crusoe", "Crusoe", adapter="ashby", source="directory-set"),
    ])
    await set_follow(db_session, True, NOW)
    await set_follow(db_session, False, NOW)
    assert (await _follows(db_session))["spacex"] is False

    assert await follow_merged_companies(db_session) == ["xai"]

    assert await _follows(db_session) == {"xai": False, "spacex": True, "crusoe": False}


@pytest.mark.asyncio
async def test_one_company_of_the_set_turned_off_alone_stays_off(db_session):
    db_session.add_all([_xai(), _row("spacex", "SpaceX", "spacex", source="directory-set", enabled=False)])
    await set_follow(db_session, True, NOW)
    await set_follow(db_session, False, NOW)

    assert await follow_merged_companies(db_session) == []
    assert await _follows(db_session) == {"xai": True, "spacex": False}


@pytest.mark.asyncio
async def test_a_choice_about_one_company_takes_the_place_of_the_whole_sets(db_session):
    """Followed and unfollowed by hand after the set was turned off: neither the
    merged company's follow nor the set turned on again brings it back."""
    db_session.add_all([
        _xai(), _row("spacex", "SpaceX", "spacex", source="directory-set"),
        _row("crusoe", "Crusoe", "Crusoe", adapter="ashby", source="directory-set"),
    ])
    await db_session.commit()
    await set_follow(db_session, True, NOW)
    await set_follow(db_session, False, NOW)
    await set_enabled(db_session, "spacex", True)
    await set_enabled(db_session, "spacex", False)
    await db_session.commit()

    assert await follow_merged_companies(db_session) == []
    await set_follow(db_session, True, NOW)
    await db_session.commit()
    follows = await _follows(db_session)
    assert (follows["spacex"], follows["crusoe"]) == (False, True), "the others come back"


@pytest.mark.asyncio
async def test_the_whole_set_turned_off_meanwhile_leaves_the_passed_on_follow(db_session):
    """The switch waits for the follow to pass on, then finds a company
    followed by name."""
    db_session.add_all([_xai(), _row("spacex", "SpaceX", "spacex", source="directory-set")])
    await set_setting_dict(db_session, SET_FOLLOW_KEY, {"following": True})
    await db_session.commit()

    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as other:
        assert await follow_merged_companies(db_session) == ["xai"]

        async def switch_off():
            await set_follow(other, False, NOW)
            await other.commit()

        switching = asyncio.create_task(switch_off())
        done, _ = await asyncio.wait([switching], timeout=0.5)
        assert not done, "it waits for the follow to commit"
        await db_session.commit()
        await asyncio.wait_for(switching, 10)
    assert await _follows(db_session) == {"xai": False, "spacex": True}


@pytest.mark.asyncio
async def test_the_set_turned_on_again_brings_back_a_company_the_catalog_now_names(db_session):
    db_session.add(_row("spacex", "SpaceX", "spacex", source="directory-set"))
    await set_follow(db_session, True, NOW)
    await set_follow(db_session, False, NOW)

    await set_follow(db_session, True, NOW)

    assert await _follows(db_session) == {"spacex": True}


@pytest.mark.asyncio
async def test_a_row_that_never_got_a_board_passes_on_too(db_session):
    db_session.add(_xai(adapter=None, board_token=None, status="pending"))
    await db_session.commit()
    assert await follow_merged_companies(db_session) == ["xai"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["scan", "scheduler", "discovery"])
async def test_every_way_a_scan_starts_passes_the_follow_on_first(db_session, scratch_scope, monkeypatch, path):
    """The engine can run for weeks between startups."""
    db_session.add(_xai())
    await db_session.commit()

    if path == "scheduler":
        targets, _ = await scheduler._ensure_state(db_session, NOW, get_settings())
        assert "spacex" in targets and "xai" not in targets
    elif path == "discovery":
        await discover_roles.discover(companies=["no-such-company"])
    else:
        monkeypatch.setattr(post_passes, "POST_PASSES", ())
        await pipeline.run_pipeline(companies=["no-such-company"], hydrate=False)

    follows = await _follows(db_session)
    assert follows["spacex"] is True and follows["xai"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["scan", "scheduler", "discovery"])
@pytest.mark.parametrize("passed_before", [False, True])
async def test_asking_to_scan_the_merged_company_scans_the_one_that_lists_its_roles(
    db_session, scratch_scope, monkeypatch, path, passed_before,
):
    db_session.add_all([_xai(), _row("crusoe", "Crusoe", "Crusoe", adapter="ashby")])
    await db_session.commit()
    if passed_before:
        await follow_merged_companies(db_session)
        await db_session.commit()

    read: list[str] = []
    if path == "scheduler":
        read = await scheduler.queue_manual_reconciliation(db_session, ["xai"], now=NOW)
    elif path == "discovery":
        def refuse(slug, *_a, **_kw):
            read.append(slug)
            raise RuntimeError("not read in this test")

        monkeypatch.setattr(discover_roles, "build_adapter", refuse)
        with pytest.raises(RuntimeError, match="not read in this test"):
            await discover_roles.discover(companies=["xai"])
    else:
        read = (await _scan_until_reading(monkeypatch, ["xai"]))["targets"]
    assert read == ["spacex"]


async def _scan_until_reading(monkeypatch, companies: list[str]) -> dict:
    """What a scan sets out to read, stopped before it reads any of it."""
    seen: dict = {}

    class Stopped(Exception):
        pass

    def stop(targets, _scope, _resolver, **kwargs):
        seen.update(targets=sorted(targets), picks=kwargs["picks"])
        raise Stopped

    monkeypatch.setattr(pipeline, "collect_sources", stop)
    with pytest.raises(Stopped):
        await pipeline.run_pipeline(companies=companies, hydrate=False)
    return seen


@pytest.mark.asyncio
async def test_the_scan_that_passes_the_follow_on_reads_the_company_for_top_picks_too(
    db_session, scratch_scope, monkeypatch,
):
    db_session.add_all([_xai(), _row("spacex", "SpaceX", "spacex", source="directory-set", enabled=False)])
    await set_setting_dict(db_session, SET_FOLLOW_KEY, {"following": False, "stopped": ["spacex"]})
    await db_session.commit()
    board = await scope_filter.load_scope_filter(db_session)
    wider = PicksScope(
        answers=board.answers, levels=frozenset({"senior"}), include_unstated_level=True,
        places=frozenset({"uk"}), excepted_places=frozenset(), domains=frozenset(),
        excluded_domains=frozenset(), work_modes=None, source="board",
    )

    async def saved(_session):
        return wider

    monkeypatch.setattr(scope_filter, "for_collection", saved)
    picks = (await _scan_until_reading(monkeypatch, ["spacex"]))["picks"]
    assert picks is not None and "xai" in picks.hidden and "spacex" not in picks.hidden


# --- finding it -------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_the_merged_companys_names_search_it_where_the_board_shows_it(db_session):
    """On a board the person pointed it at, it is a company of its own; the one
    it would be merged into keeps only its own name."""
    db_session.add_all([
        _xai(adapter="ashby", board_token="their-own-choice"), _row("spacex", "SpaceX", "spacex"),
    ])
    await db_session.commit()
    for query, company in (("software engineer at SpaceXAI", "xai"), ("software engineer at SpaceX", "spacex")):
        named = await board_company_names(db_session, named_in=query)
        assert parse_query(query, companies=named).company == [company]

    (await db_session.get(TrackedCompany, "xai")).enabled = False
    await db_session.commit()
    named = await board_company_names(db_session, named_in="software engineer at SpaceXAI")
    assert parse_query("software engineer at SpaceXAI", companies=named).company == ["spacex"]


@pytest.mark.asyncio
async def test_the_old_name_finds_one_company_once_the_follow_passed(db_session):
    db_session.add(_xai())
    await db_session.commit()
    await follow_merged_companies(db_session)
    await db_session.commit()

    found = await search(db_session, "xAI", limit=10)
    best = found.companies[0]
    assert (best.slug, best.match, best.followed) == ("spacex", "alias", True)
    assert "xai" not in {company.slug for company in found.companies}

    rows = {row.slug: row for row in (await db_session.scalars(select(TrackedCompany))).all()}
    listed = {company["slug"] for company in build_company_discovery(tracked=rows)["companies"]}
    assert "spacex" in listed and "xai" not in listed


@pytest.mark.asyncio
async def test_while_still_followed_the_merged_company_stays_in_the_list(db_session):
    """Its notice names it, so the person must be able to find and unfollow it."""
    row = _xai()
    listed = {company["slug"] for company in build_company_discovery(tracked={"xai": row})["companies"]}
    assert "xai" in listed


@pytest.mark.asyncio
async def test_one_pointed_at_a_board_of_its_own_can_be_found_again_after_an_unfollow(db_session):
    row = _xai(adapter="ashby", board_token="their-own-choice", enabled=False)
    listed = {company["slug"] for company in build_company_discovery(tracked={"xai": row})["companies"]}
    assert "xai" in listed

    db_session.add(row)
    await db_session.commit()
    assert "xai" in {company.slug for company in (await search(db_session, "SpaceXAI", limit=10)).companies}


# --- whose board is it ------------------------------------------------------- #


@pytest.mark.asyncio
async def test_a_board_is_another_companys_wherever_we_know_that_company_from(db_session):
    db_session.add_all([
        _row("parentco", "Parent Co", "parentco"),
        _row("regional", "Regional", "regional", adapter="lever", board_region="global"),
    ])
    await db_session.commit()

    async def owner(
        token: str, *, slug: str = "childco", display: str = "Child Co", adapter: str = "greenhouse",
        region: str | None = None,
    ):
        return await company_on_board(
            db_session, slug, display, adapter=adapter, board_token=token, board_region=region,
        )

    assert await owner("ParentCo") == "Parent Co", "tracked, whatever the token's case"
    assert await owner("spacex") == "SpaceX", "in the catalog, not tracked"
    assert await owner("remotecom") == "Remote", "in the directory only"
    assert await owner("nobody-reads-this") is None
    assert await owner("parentco", adapter="lever") is None, "the same word on another job board"
    assert await owner("parentco", slug="parentco", display="Parent Co") is None, "its own board"
    assert await owner("regional", adapter="lever", region="global") == "Regional"
    assert await owner("regional", adapter="lever") == "Regional", "no region stated is the global host"
    assert await owner("regional", adapter="lever", region="eu") is None, "another tenant in another region"
    listed = next(company for company in directory().values() if company.board_region == "eu")
    assert await owner(listed.board_token, adapter=listed.adapter, region="eu") == listed.display
    assert await owner(listed.board_token, adapter=listed.adapter, region="global") != listed.display
    # The directory lists this very company under the board it moved to.
    assert await owner("remotecom", slug="remote-inc", display="Remote") is None
    # Listed there as "Mercari, inc.".
    mercari = directory()["mercari-inc"]
    assert await owner(mercari.board_token, slug="mercari", display="Mercari", adapter=mercari.adapter) is None
    assert await owner(mercari.board_token, adapter=mercari.adapter) == mercari.display


# --- at startup -------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_starting_the_app_passes_the_follow_on_and_drops_the_gone_notice(db_session, monkeypatch):
    now = datetime.now(UTC)
    db_session.add(_xai())
    await db_session.flush()
    binding = SourceBinding(company_slug="xai", connector_kind="adapter", connector_id="greenhouse",
                            status="stable", closure_capability="authoritative", created_at=now)
    db_session.add(binding)
    await db_session.flush()
    db_session.add(Notification(created_at=now, priority="normal", category="coverage",
                                title="Careers page gone: SpaceXAI", body="...", source_type="binding",
                                source_id=binding.id, meta={"cause": "board_missing", "company": "xai"}))
    await db_session.commit()
    monkeypatch.setattr(app_module, "get_session_factory",
                        lambda: async_sessionmaker(db_session.bind, expire_on_commit=False))

    async with app_module._engine_lifespan(app_module.app):
        pass

    follows = await _follows(db_session)
    assert follows["spacex"] is True and follows["xai"] is False
    assert await db_session.scalar(select(func.count()).select_from(Notification)) == 0
    assert await db_session.get(CompanyProfile, "spacex") is not None, "its page opens straight away"
