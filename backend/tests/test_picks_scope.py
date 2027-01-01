"""Top picks reads its own scope, apart from the Board's filters.

Driven over the real agent and settings routes on a scratch database, from the
filters of a real setup run: the Board holds director+ and principal, product
and program management, Silicon Valley. Held here:

* before top picks writes anything, its scope is the Board's and follows it;
  setup's first saved answer stores a copy, and from then on the two are apart;
* a change while the scope follows the Board waits for a Board save in flight,
  so it copies the Board the save leaves;
* widening the scope reaches roles the Board hides, and the Board (its saved
  filters, each role's `in_scope`, its count) is exactly as before;
* a pick made out there is listed where the person reads their picks, with its
  filter options, while the Board's own list still hides the role; narrowing
  the scope again takes it off that list;
* narrowing the Board never narrows the feed once the copy is stored;
* a dry run answers what the change answers and saves nothing;
* refusals: an unknown value (exit 2), a stale revision (exit 6), changes off
  (exit 4), a routine run (exit 7), a filter left empty; each changes nothing;
* a replay answers the first change and changes nothing twice, and the undo
  it answers puts the scope back, opening every place and narrowing a whole
  track included;
* a role listed once per place is one role in the feed: the scope picks which
  member shows it, never the Board;
* a dry run counts fresh inventory and the save makes it available.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tests.factories import make_job
from tests.picks_scope_contract_seed import (
    BOARD,
    agent_read,
    agent_write,
    new_key,
    ok_data,
    patch_scope,
    seed_roles,
)
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.outcomes import (
    EXIT_CONFLICT,
    EXIT_INPUT_REQUIRED,
    EXIT_INVALID,
    EXIT_REFUSED,
    outcome,
)
from tracker.config import get_settings
from tracker.db.inventory_store import write_inventory
from tracker.db.models import (
    AgentActivity,
    AppSetting,
    CommandReceipt,
    Job,
    JobCompEstimate,
    JobPlaceSet,
    JobPlaceSetMember,
    ScrapeRun,
)
from tracker.db.queries.jobs import board_count_stmt
from tracker.enrich.enricher import annotate
from tracker.enrich.inventory import inventory_row
from tracker.picks import scope as picks_scope
from tracker.plugins.reestimate import reestimate
from tracker.schema import RawJob
from tracker.scope.projection import recompute_saved_scope
from tracker.scope.promotion import promote_locked
from tracker.settings_store import set_enabled_locations, update_top_picks_settings
from tracker.taxonomy.role_rows import named_pairs

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

BRIEF = {
    "urgency": "open",
    "baseline": {"title": "Senior Product Manager", "level": "senior", "employer": "Acme", "pay": 210_000},
    "rules": [{"text": "No on-call"}],
    "pulls": [{"text": "Owns a whole product", "weight": 3}],
    "targets": {"companies": [], "kinds": [], "avoid": []},
    "budget": 3,
}


def _refused(response, body: dict, code: str, exit_status: int) -> dict:
    assert body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    assert outcome(code).exit_status == exit_status
    return body["error"]


async def _scope(api_client) -> dict:
    return ok_data(*await agent_read(api_client, "/picks/scope"))


async def _trial(api_client) -> set[int]:
    """The roles a trial run is handed: every open role the feed holds."""
    started = ok_data(*await agent_write(api_client, "POST", "/picks/runs", {"trial": True, "limit": 50}))
    ok_data(*await agent_write(api_client, "POST", "/picks/runs/finish", {"run": started["run"], "outcome": "finished"}))
    return {posting["job"] for posting in started["batch"]}


async def _board(api_client, db_session) -> tuple[dict, dict[int, bool], int]:
    """Everything the Board is: its saved filters, each role's flag and its count."""
    db_session.expire_all()
    settings = (await api_client.get("/api/settings")).json()
    flags = dict((await db_session.execute(select(Job.id, Job.in_scope))).all())
    count = int(await db_session.scalar(board_count_stmt({"status": "open", "hidden": []})) or 0)
    return settings, flags, count


async def _changes(db_session) -> int:
    db_session.expire_all()
    return int(await db_session.scalar(
        select(func.count()).select_from(AgentActivity).where(
            AgentActivity.operation == "picks.scope.patch", AgentActivity.kind == "change",
        )
    ) or 0)


@pytest_asyncio.fixture
async def roles(api_client, db_session, scratch_scope) -> dict[str, int]:
    return await seed_roles(api_client, db_session)


async def _set_up(api_client) -> None:
    """Setup's answers, saved through `brief.patch`, the brief made active."""
    ok_data(*await agent_write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "reason": "Setup.", "summary": "Open to a move.", "activate": True, **BRIEF,
    }))


# --------------------------------------------------------------------------- #
# Where the scope starts
# --------------------------------------------------------------------------- #


async def test_before_top_picks_writes_anything_its_scope_is_the_boards_and_follows_it(api_client, roles):
    scope = await _scope(api_client)

    assert (scope["source"], scope["revision"], scope["copied_at"]) == ("board", 0, None)
    assert scope["filters"] == {
        "roles": [{"track": "product_program", "families": ["product_management", "program_management"]}],
        "levels": ["principal", "director_plus", "unstated"],
        "places": ["silicon_valley"],
        "work_modes": None,
    }
    assert scope["board_differs"] == []
    assert scope["counts"]["open_roles"] == 4 and scope["counts"]["not_collected"] == 0

    # Nothing stored yet: a Board save moves the scope with it.
    assert (await api_client.put("/api/settings", json={**BOARD, "enabled_seniority_bands": ["director_plus"]})).status_code == 200
    followed = await _scope(api_client)
    assert followed["source"] == "board"
    assert followed["filters"]["levels"] == ["director_plus", "unstated"]


async def test_setups_first_answer_stores_a_copy_equal_to_the_board(api_client, db_session, roles):
    board = await _scope(api_client)

    await _set_up(api_client)

    copied = await _scope(api_client)
    assert (copied["source"], copied["revision"]) == ("copied_from_board", 1)
    assert copied["copied_at"] is not None and copied["changed_at"] is None
    assert copied["filters"] == board["filters"] and copied["copied_along"] == board["copied_along"]
    assert copied["board_differs"] == []
    # The copy admits the rows the Board's own projection admits, row for row.
    assert await _trial(api_client) == {roles[name] for name in ("director", "principal", "unstated", "remote")}


# --------------------------------------------------------------------------- #
# Apart from the Board
# --------------------------------------------------------------------------- #


async def test_widening_the_scope_reaches_roles_the_board_hides_and_leaves_the_board_as_it_was(
    api_client, db_session, roles,
):
    await _set_up(api_client)
    board_before = await _board(api_client, db_session)

    change = ok_data(*await patch_scope(
        api_client, if_revision=1, add_levels=["senior"], add_places=["New York"],
        add_roles=[{"track": "management", "families": ["engineering_management"]}],
    ))

    assert change["saved"] is True and change["changed"] == ["roles", "levels", "places"]
    assert change["scope"]["revision"] == 2
    assert change["scope"]["filters"]["levels"] == ["senior", "principal", "director_plus", "unstated"]
    assert change["scope"]["filters"]["places"] == ["new_york", "silicon_valley"]
    assert {"track": "management", "families": ["engineering_management"]} in change["scope"]["filters"]["roles"]
    assert (change["before"]["open_roles"], change["scope"]["counts"]["open_roles"]) == (4, 7)
    assert change["more_open_roles"] == 3
    assert set(change["scope"]["board_differs"]) == {"roles", "levels", "places"}

    status = ok_data(*await agent_read(api_client, "/picks/status"))
    assert status["known"]["scope"]["levels"] == ["senior", "principal", "director_plus", "unstated"]
    assert status["known"]["scope"]["places"] == ["new_york", "silicon_valley"]
    assert "engineering_management" in status["known"]["scope"]["roles"]
    assert status["known"]["scope"]["source"] == "copied_from_board"

    assert await _trial(api_client) == set(roles.values()), "the next run reads the widened scope"
    assert await _board(api_client, db_session) == board_before, "the Board's filters, flags and count stay"


async def test_a_change_while_the_scope_follows_the_board_waits_for_a_board_save_in_flight(
    api_client, db_session, roles,
):
    """A Board save holds the scope projection from its re-projection to its
    commit. A change to a scope that still follows the Board waits for that
    commit, so the copy it stores and the "before" its Activity entry lists
    are the Board the save leaves, never the one it replaces."""
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as board_save:
        await set_enabled_locations(board_save, ["silicon_valley", "new_york"])
        await recompute_saved_scope(board_save)
        change = asyncio.create_task(patch_scope(api_client, if_revision=0, add_places=["austin"]))
        await until_waiting(db_session.bind, change)
        assert not change.done(), "the scope was read under a Board save's open transaction"
        await board_save.commit()
        changed = ok_data(*await asyncio.wait_for(change, timeout=10))

    assert set(changed["scope"]["filters"]["places"]) == {"silicon_valley", "new_york", "austin"}
    db_session.expire_all()
    listed = await db_session.scalar(select(AgentActivity.changes).where(
        AgentActivity.operation == "picks.scope.patch", AgentActivity.kind == "change",
    ))
    places = next(field for field in listed if field["field"] == "scope.places")
    assert set(places["before"]) == {"silicon_valley", "new_york"}


async def test_once_copied_narrowing_the_board_does_not_narrow_the_feed(api_client, db_session, roles):
    await _set_up(api_client)
    before = await _scope(api_client)

    narrowed = await api_client.put("/api/settings", json={**BOARD, "enabled_seniority_bands": ["director_plus"]})

    assert narrowed.status_code == 200
    db_session.expire_all()
    assert await db_session.scalar(select(Job.in_scope).where(Job.id == roles["principal"])) is False
    after = await _scope(api_client)
    assert after["filters"] == before["filters"] and after["revision"] == before["revision"]
    assert after["counts"]["open_roles"] == before["counts"]["open_roles"] == 4
    assert after["board_differs"] == ["levels"]
    assert roles["principal"] in await _trial(api_client)


async def _picked(api_client, db_session, job: int) -> None:
    """One pick on `job`, through the run the engine opens and the verdicts
    route, so the pick stands exactly as a routine's would."""
    await update_top_picks_settings(db_session, state="on", enabled_at=datetime.now(UTC) - timedelta(days=3))
    await db_session.commit()
    run = ok_data(*await agent_write(api_client, "POST", "/picks/runs", {"limit": 50}))
    assert job in {posting["job"] for posting in run["batch"]}, "the feed handed the role out"
    ok_data(*await agent_write(api_client, "POST", "/picks/verdicts", {
        "run": run["run"], "brief_version": run["brief"]["version"],
        "verdicts": [{
            "job": job, "verdict": "pick", "against_baseline": "better",
            "reasons": [
                {"opening": "Owns pricing", "rest": " end to end.", "brief_item": "p1"},
                {"opening": "Senior level", "rest": ", the level you hold today.", "brief_item": "baseline"},
            ],
        }],
    }))
    ok_data(*await agent_write(api_client, "POST", "/picks/runs/finish", {
        "run": run["run"], "outcome": "finished",
    }))


async def _list(api_client, **params) -> set[int]:
    response = await api_client.get("/api/jobs", params={"status": "open", **params})
    assert response.status_code == 200, response.text
    return {row["id"] for row in response.json()["items"]}


async def test_the_list_shows_a_pick_the_boards_filters_hide(api_client, db_session, roles):
    """The scope reaches a role the Board hides, so a pick lands on one. The
    person has to be able to see it: the Top picks list reads the scope that
    chose it, and the Board's own list is untouched."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_levels=["senior"]))
    db_session.expire_all()
    senior = roles["senior"]
    assert await db_session.scalar(select(Job.in_scope).where(Job.id == senior)) is False

    await _picked(api_client, db_session, senior)

    assert senior in await _list(api_client, top_picks=True), "the pick is listed where the person reads picks"
    assert senior not in await _list(api_client), "the Board still hides the role itself"
    facets = (await api_client.get("/api/facets", params={"top_picks": True})).json()
    assert "google" in facets["companies"], "and the list's own filters offer it"


async def test_a_pick_at_a_place_the_board_leaves_out_is_offered_as_a_filter(api_client, db_session, roles):
    """The list's filter column and its counts are one scope. A pick at a place
    only the scope admits counts under its place, so the column has to carry
    that place: a count with no option narrows nothing."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_places=["new_york"]))
    await _picked(api_client, db_session, roles["new_york"])

    facets = (await api_client.get("/api/facets", params={"top_picks": True})).json()

    assert facets["counts"]["location_group"].get("new_york") == 1
    assert "new_york" in facets["location_groups"], "counted under a place the column offers"
    board = (await api_client.get("/api/facets")).json()
    assert "new_york" not in board["location_groups"], "the Board's own column is untouched"


async def test_a_pick_the_scope_no_longer_admits_leaves_the_list(api_client, db_session, roles):
    """The list is the scope's, which is not the same as listing every pick
    ever made: a role the person's own narrowing puts outside the net goes,
    as a role the Board drops goes from the Board."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_levels=["senior"]))
    await _picked(api_client, db_session, roles["senior"])
    assert roles["senior"] in await _list(api_client, top_picks=True)

    ok_data(*await patch_scope(api_client, if_revision=2, remove_levels=["senior"]))

    assert roles["senior"] not in await _list(api_client, top_picks=True)


async def test_removing_top_picks_takes_the_scope_and_what_repeats_it(api_client, db_session, roles):
    """The scope is the places and levels the person named during setup. When
    they remove top picks it goes, and so do the receipt and the Activity row
    of the change that saved it: a setup after that starts from the Board as it
    stands then, not from what they said the last time."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_places=["new_york"]))
    db_session.expire_all()
    stored = await db_session.get(AppSetting, picks_scope.SCOPE_KEY)
    assert stored is not None and "new_york" in str(stored.value)
    held = (await db_session.scalars(select(CommandReceipt))).all()
    logged = (await db_session.scalars(select(AgentActivity).where(
        AgentActivity.operation == "picks.scope.patch", AgentActivity.kind == "change",
    ))).all()
    # Before the removal both repeat the place, so their absence after it means something.
    assert "new_york" in str([row.result for row in held if row.operation == "picks.scope.patch"])
    assert "new_york" in str([row.changes for row in logged])
    # The Board the setup copied is not the Board now.
    assert (await api_client.put("/api/settings", json={
        **BOARD, "enabled_location_groups": ["new_york"],
    })).status_code == 200

    assert (await api_client.delete("/api/picks/setup")).status_code == 200

    db_session.expire_all()
    assert await db_session.get(AppSetting, picks_scope.SCOPE_KEY) is None, "nothing of the scope is stored"
    left = (await db_session.scalars(select(CommandReceipt))).all()
    rows = (await db_session.scalars(select(AgentActivity).where(
        AgentActivity.operation == "picks.scope.patch",
    ))).all()
    assert "picks.scope.patch" not in {row.operation for row in left}
    assert rows == [], "nor on the screen that lists what was changed"

    gone = await _scope(api_client)
    assert (gone["source"], gone["revision"]) == ("board", 0)
    assert gone["filters"]["places"] == ["new_york"], "it follows the Board again, as it stands now"

    await _set_up(api_client)

    fresh = await _scope(api_client)
    assert fresh["source"] == "copied_from_board" and fresh["revision"] == 3, "past the dropped revision"
    assert fresh["filters"]["places"] == ["new_york"], "a setup after the removal copies the Board it finds"


async def test_a_change_read_before_a_removal_names_no_scope_a_later_setup_stores(api_client, roles):
    """A revision a caller read must never come to name another scope. The copy
    a setup after a removal stores takes a revision past the one the dropped
    scope held, so the change the person approved against the scope before the
    removal is refused, not applied to a scope they never saw."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_places=["new_york"]))
    assert (await _scope(api_client))["revision"] == 2

    assert (await api_client.delete("/api/picks/setup")).status_code == 200
    await _set_up(api_client)

    fresh = await _scope(api_client)
    assert fresh["revision"] == 3, "the copy starts past the revision the dropped scope held"
    refused = _refused(*await patch_scope(api_client, if_revision=2, add_levels=["senior"]),
                       "revision_conflict", EXIT_CONFLICT)
    dry = _refused(*await patch_scope(api_client, if_revision=2, add_levels=["senior"], dry_run=True),
                   "revision_conflict", EXIT_CONFLICT)
    assert refused["details"] == dry["details"] == {"expected_revision": 2, "current_revision": 3}
    assert "senior" not in (await _scope(api_client))["filters"]["levels"]


async def test_unstated_levels_pass_until_the_person_leaves_them_out(api_client, roles):
    await _set_up(api_client)
    assert roles["unstated"] in await _trial(api_client)

    change = ok_data(*await patch_scope(api_client, if_revision=1, remove_levels=["unstated"]))

    assert change["changed"] == ["levels"] and change["more_open_roles"] == -1
    assert roles["unstated"] not in await _trial(api_client)


async def test_all_opens_a_filter_and_a_work_mode_narrows_it(api_client, roles):
    await _set_up(api_client)

    narrowed = ok_data(*await patch_scope(api_client, if_revision=1, remove_work_modes=["remote"]))
    assert narrowed["scope"]["filters"]["work_modes"] == ["onsite", "hybrid", "unknown"]
    assert roles["remote"] not in await _trial(api_client)

    opened = ok_data(*await patch_scope(api_client, if_revision=2, add_work_modes=["all"], add_places=["all"]))
    assert opened["scope"]["filters"]["work_modes"] is None
    assert set(opened["scope"]["filters"]["places"]) == picks_scope.every_place()
    assert {roles["remote"], roles["new_york"]} <= await _trial(api_client)


async def test_a_posting_that_contradicts_itself_passes_with_those_that_state_no_work_mode(
    api_client, db_session, roles,
):
    await db_session.execute(update(Job).where(Job.id == roles["remote"]).values(workplace_type="unclear"))
    await db_session.commit()
    await _set_up(api_client)

    ok_data(*await patch_scope(api_client, if_revision=1, remove_work_modes=["remote"]))
    assert roles["remote"] in await _trial(api_client), "not stated is still looked at"

    # "Unclear" is a name for the same choice, so leaving it out leaves both out.
    narrowed = ok_data(*await patch_scope(api_client, if_revision=2, remove_work_modes=["Unclear"]))
    assert narrowed["scope"]["filters"]["work_modes"] == ["onsite", "hybrid"]
    assert roles["remote"] not in await _trial(api_client)


async def _place_set(db_session, slug: str, places: dict[str, tuple[str, str]]) -> dict[str, int]:
    """One director role Google lists once per place, the first place listed
    first, its members joined to one place set as the rebuild joins them."""
    now = datetime.now(UTC)
    jobs = {}
    for index, (name, (location, group)) in enumerate(places.items()):
        job = make_job(
            f"{slug}-{name}", title=f"Director of Product, {slug.title()}", level_band="director_plus",
            locations=[location], location_groups=[group],
        )
        job.first_seen, job.last_seen = now - timedelta(hours=10 - index), now
        jobs[name] = job
    db_session.add_all(jobs.values())
    await db_session.flush()
    place_set = JobPlaceSet(
        company="google", title=f"director of product, {slug}", text_hash=slug.ljust(32, "0")[:32],
        size=len(jobs), places=[location for location, _group in places.values()], rule_version="t1",
    )
    db_session.add(place_set)
    await db_session.flush()
    db_session.add_all([JobPlaceSetMember(job_id=job.id, set_id=place_set.id, status="auto") for job in jobs.values()])
    await db_session.commit()
    return {name: job.id for name, job in jobs.items()}


async def test_a_role_listed_once_per_place_is_one_role_and_the_scope_picks_its_member(
    api_client, db_session, roles,
):
    """The Board's flags never decide which member of a place set the feed
    shows: two members the scope admits are one role, and a member only the
    scope admits shows the role when the first member is out of it."""
    maps = await _place_set(db_session, "maps", {
        "valley": ("Mountain View, CA, USA", "silicon_valley"), "new_york": ("New York, NY, USA", "new_york"),
    })
    cloud = await _place_set(db_session, "cloud", {
        "austin": ("Austin, TX, USA", "austin"), "seattle": ("Seattle, WA, USA", "pacific_northwest"),
    })
    saved = await api_client.put("/api/settings", json=BOARD)
    assert saved.status_code == 200, saved.text
    db_session.expire_all()
    flags = dict((await db_session.execute(select(Job.id, Job.in_scope))).all())
    assert (flags[maps["valley"]], flags[maps["new_york"]]) == (True, False), "the Board holds the valley only"
    assert (flags[cloud["austin"]], flags[cloud["seattle"]]) == (False, False)
    await _set_up(api_client)
    before = await _trial(api_client)
    assert maps["valley"] in before and not {maps["new_york"], cloud["austin"], cloud["seattle"]} & before

    ok_data(*await patch_scope(api_client, if_revision=1, add_places=["new_york", "pacific_northwest"]))
    after = await _trial(api_client)

    assert maps["valley"] in after and maps["new_york"] not in after, "both members in scope: one role, its first"
    assert cloud["seattle"] in after and cloud["austin"] not in after, "the first member out of scope: the next shows"


# --------------------------------------------------------------------------- #
# Dry run, replay, undo
# --------------------------------------------------------------------------- #


async def test_a_dry_run_answers_what_the_change_answers_and_saves_nothing(api_client, db_session, roles):
    await _set_up(api_client)
    change = {"if_revision": 1, "add_levels": ["senior"], "add_places": ["new_york"]}

    dry = ok_data(*await patch_scope(api_client, **change, dry_run=True))

    assert dry["saved"] is False and dry["undo"] is None
    unchanged = await _scope(api_client)
    assert unchanged["revision"] == 1 and unchanged["filters"]["levels"] == ["principal", "director_plus", "unstated"]
    assert await _changes(db_session) == 0, "a dry run is not listed as a change"

    real = ok_data(*await patch_scope(api_client, **change))

    assert real["saved"] is True
    for part in ("changed", "before", "more_open_roles"):
        assert real[part] == dry[part], part
    assert real["scope"]["counts"] == dry["scope"]["counts"]
    assert real["scope"]["filters"] == dry["scope"]["filters"]
    assert dry["more_open_roles"] == 2


async def test_a_dry_run_before_anything_is_stored_answers_the_copy_the_save_stores(api_client, roles):
    """While the scope follows the Board, a dry run answers the scope as the
    save would store it: a copy, at the revision the save gives it."""
    assert (await _scope(api_client))["source"] == "board"
    change = {"if_revision": 0, "add_levels": ["senior"]}

    dry = ok_data(*await patch_scope(api_client, **change, dry_run=True))
    still = await _scope(api_client)
    real = ok_data(*await patch_scope(api_client, **change))

    assert (still["source"], still["revision"]) == ("board", 0), "a dry run stores nothing"
    for view in (dry["scope"], real["scope"]):
        assert (view["source"], view["revision"]) == ("copied_from_board", 1)
        assert view["copied_at"] is not None and view["changed_at"] is not None
    assert dry["scope"]["filters"] == real["scope"]["filters"]


async def test_a_replay_answers_the_first_change_and_changes_nothing_twice(api_client, db_session, roles):
    await _set_up(api_client)
    key = new_key()

    first_response = await patch_scope(api_client, key=key, if_revision=1, add_levels=["senior"])
    again_response = await patch_scope(api_client, key=key, if_revision=1, add_levels=["senior"])

    first, again = ok_data(*first_response), ok_data(*again_response)
    assert (first_response[1]["meta"]["replayed"], again_response[1]["meta"]["replayed"]) == (False, True)
    assert again == first
    assert (await _scope(api_client))["revision"] == 2
    assert await _changes(db_session) == 1


async def test_the_undo_a_change_answers_puts_the_scope_back(api_client, roles):
    await _set_up(api_client)
    before = await _scope(api_client)
    change = ok_data(*await patch_scope(
        api_client, if_revision=1, add_levels=["staff"], remove_levels=["unstated"], add_places=["New York"],
        remove_roles=[{"track": "product_program", "families": ["program_management"]}],
        add_roles=[{"track": "management"}], remove_work_modes=["remote"],
    ))
    undo = change["undo"]
    assert undo["operation"] == "picks.scope.patch" and undo["arguments"]["if_revision"] == 2

    back = ok_data(*await patch_scope(api_client, **undo["arguments"]))

    assert back["scope"]["filters"] == before["filters"]
    assert back["scope"]["counts"]["open_roles"] == before["counts"]["open_roles"]


async def test_the_undo_of_opening_every_place_applies(api_client, roles):
    """Opening places to `all` adds every place; its undo names each one and
    still fits in one change."""
    await _set_up(api_client)
    before = await _scope(api_client)

    opened = ok_data(*await patch_scope(api_client, if_revision=1, add_places=["all"]))
    undo = opened["undo"]["arguments"]
    assert set(undo["remove_places"]) == picks_scope.every_place() - {"silicon_valley"}

    back = ok_data(*await patch_scope(api_client, **undo))

    assert back["scope"]["filters"] == before["filters"]


async def test_narrowing_a_whole_track_keeps_its_own_kinds_and_a_later_undo_applies(api_client, roles):
    """Removing one kind from a whole track keeps the kinds that track holds,
    never one filed under another track, so undoing a later removal of the
    track adds back only pairs a change may add."""
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_roles=[{"track": "management"}]))
    narrowed = ok_data(*await patch_scope(
        api_client, if_revision=2, remove_roles=[{"track": "management", "families": ["engineering_management"]}],
    ))
    held = next(role for role in narrowed["scope"]["filters"]["roles"] if role["track"] == "management")
    assert set(held["families"]) == {
        family for track, family in named_pairs() if track == "management"
    } - {"engineering_management"}
    assert "product_management" not in held["families"]

    dropped = ok_data(*await patch_scope(api_client, if_revision=3, remove_roles=[{"track": "management"}]))
    back = ok_data(*await patch_scope(api_client, **dropped["undo"]["arguments"]))

    assert back["scope"]["filters"] == narrowed["scope"]["filters"]


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("role", "details"), [
    ({"track": "all", "families": ["engineering_management"]}, {"field": "add_roles", "reason": "all_takes_no_families"}),
    ({"track": "management", "families": []}, None),
    # Engineering management is only ever filed under the management track.
    ({"track": "product_program", "families": ["engineering_management"]}, {
        "field": "add_roles", "reason": "family_not_in_track",
        "pairs": [{"track": "product_program", "family": "engineering_management"}],
    }),
])
async def test_a_role_change_that_names_no_kind_one_way_is_refused(api_client, roles, role, details):
    """`all` with families, a track with an empty family list, or a family
    under a track that never holds it could be read as every role or as
    none: each is refused."""
    await _set_up(api_client)

    error = _refused(*await patch_scope(api_client, if_revision=1, add_roles=[role]), "invalid_input", EXIT_INVALID)

    if details is not None:
        assert error["details"] == details
    assert (await _scope(api_client))["revision"] == 1


async def test_a_level_no_vocabulary_names_is_refused_with_the_lookup(api_client, roles):
    await _set_up(api_client)

    error = _refused(*await patch_scope(api_client, if_revision=1, add_levels=["vice president"], add_places=["Mars"]),
                     "invalid_input", EXIT_INVALID)

    assert {item["filter"] for item in error["details"]["unknown"]} == {"level_band", "location"}
    assert {"operation": "vocabulary.list", "arguments": {"kind": "level_band"}} in error["next_actions"]
    assert (await _scope(api_client))["revision"] == 1


async def test_a_change_on_a_stale_revision_is_refused(api_client, roles):
    await _set_up(api_client)
    ok_data(*await patch_scope(api_client, if_revision=1, add_levels=["senior"]))

    error = _refused(*await patch_scope(api_client, if_revision=1, add_levels=["staff"]), "revision_conflict", EXIT_CONFLICT)
    dry = _refused(*await patch_scope(api_client, if_revision=1, add_levels=["staff"], dry_run=True),
                   "revision_conflict", EXIT_CONFLICT)

    assert error["details"] == dry["details"] == {"expected_revision": 1, "current_revision": 2}
    assert "staff" not in (await _scope(api_client))["filters"]["levels"]


async def test_with_changes_off_a_change_is_refused_and_nothing_moves(api_client, db_session, roles):
    await _set_up(api_client)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await db_session.commit()

    _refused(*await patch_scope(api_client, if_revision=1, add_levels=["senior"]), "writes_disabled", EXIT_REFUSED)

    scope = await _scope(api_client)
    assert scope["revision"] == 1 and "senior" not in scope["filters"]["levels"]


async def test_a_routine_run_never_changes_the_scope(api_client, db_session, roles):
    await _set_up(api_client)

    for dry_run in (False, True):
        error = _refused(*await patch_scope(
            api_client, if_revision=1, add_levels=["senior"], run="run_8f3k2a91c0de", dry_run=dry_run,
        ), "needs_the_person", EXIT_INPUT_REQUIRED)
        assert error["details"] == {"field": "run"}

    assert (await _scope(api_client))["revision"] == 1
    assert await _changes(db_session) == 0


async def test_a_change_that_leaves_a_filter_empty_is_refused(api_client, roles):
    await _set_up(api_client)

    error = _refused(*await patch_scope(
        api_client, if_revision=1, remove_levels=["principal", "director_plus", "unstated"],
        remove_places=["silicon_valley"],
    ), "invalid_input", EXIT_INVALID)

    assert error["details"] == {"reason": "empty_filter", "filters": ["levels", "places"]}
    assert (await _scope(api_client))["revision"] == 1


async def test_unstated_alone_is_no_level_and_is_refused(api_client, roles):
    """Roles with no stated level pass beside a stated level; alone they
    would leave the scope reading no role."""
    await _set_up(api_client)

    error = _refused(*await patch_scope(api_client, if_revision=1, remove_levels=["principal", "director_plus"]),
                     "invalid_input", EXIT_INVALID)

    assert error["details"] == {"reason": "empty_filter", "filters": ["levels"]}
    assert (await _scope(api_client))["revision"] == 1


# --------------------------------------------------------------------------- #
# What a scan did not keep
# --------------------------------------------------------------------------- #


async def test_widening_picks_replays_fresh_inventory_after_the_dry_run(api_client, db_session, roles):
    await _set_up(api_client)
    run = ScrapeRun(status="running")
    db_session.add(run)
    await db_session.flush()
    raws = [
        RawJob(company="google", req_id=f"inv{index}", title=title, url=f"https://jobs.example.test/inv{index}",
               locations=["Seattle, WA"])
        for index, title in enumerate(("Senior Product Manager, Search", "Director of Product, Photos"))
    ]
    rows = {raw.dedupe_key(): inventory_row(raw, annotate(raw)) for raw in raws}
    await write_inventory(
        db_session, run_id=run.id, company="google", binding_id=None, rows=rows, seen_keys=set(rows),
        authoritative=False, now=datetime.now(UTC) - timedelta(hours=1), touch_hours=12,
    )
    await db_session.commit()
    assert (await _scope(api_client))["counts"]["not_collected"] == 0

    args = {"if_revision": 1, "add_places": ["pacific_northwest"], "add_levels": ["senior"]}
    preview = ok_data(*await patch_scope(api_client, dry_run=True, **args))
    assert preview["scope"]["counts"]["not_collected"] == 2
    assert preview["more_open_roles"] == 1
    assert (await _scope(api_client))["counts"]["not_collected"] == 0
    assert not set(await db_session.scalars(select(Job.req_id).where(Job.req_id.in_(["inv0", "inv1"]))))

    saved = ok_data(*await patch_scope(api_client, **args))
    assert saved["scope"]["counts"]["not_collected"] == 0
    assert saved["more_open_roles"] == 3
    admitted = (await db_session.execute(select(Job.id, Job.in_scope).where(Job.req_id.in_(["inv0", "inv1"])))).all()
    assert len(admitted) == 2 and not any(in_scope for _, in_scope in admitted)
    assert {job_id for job_id, _ in admitted} <= await _trial(api_client)


async def _held_posting(db_session, req_id: str) -> None:
    """A fresh Seattle posting a scan read and the Board does not keep."""
    run = ScrapeRun(status="running")
    db_session.add(run)
    await db_session.flush()
    raw = RawJob(company="google", req_id=req_id, title="Director of Product, Photos",
                 url=f"https://jobs.example.test/{req_id}", locations=["Seattle, WA"])
    key = raw.dedupe_key()
    await write_inventory(
        db_session, run_id=run.id, company="google", binding_id=None, rows={key: inventory_row(raw, annotate(raw))},
        seen_keys={key}, authoritative=False, now=datetime.now(UTC) - timedelta(hours=1), touch_hours=12,
    )
    await db_session.commit()
    await reestimate(db_session)
    assert (await reestimate(db_session)).current, "the estimate state is settled before the save"


async def _estimated(db_session, req_id: str) -> tuple[int | None, int | None]:
    """The admitted row's estimated base, on the job and in its source's row."""
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        job = (await session.scalars(select(Job).where(Job.req_id == req_id))).one()
        estimate = await session.get(JobCompEstimate, (job.id, "roleband"))
        return job.comp_base_median, None if estimate is None else estimate.comp_base_median


async def test_a_posting_a_picks_save_admits_is_estimated_in_that_save(api_client, db_session, roles):
    await _set_up(api_client)
    await _held_posting(db_session, "saved-in")

    saved = ok_data(*await patch_scope(api_client, if_revision=1, add_places=["pacific_northwest"]))

    assert saved["saved"]
    base, stored = await _estimated(db_session, "saved-in")
    assert base is not None and stored == base


async def test_a_posting_a_run_admits_for_picks_is_estimated_in_that_run(api_client, db_session, roles):
    await _set_up(api_client)
    await _held_posting(db_session, "run-in")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as collecting:
        await collecting.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": get_settings().advisory_lock_key})
        assert ok_data(*await patch_scope(api_client, if_revision=1, add_places=["pacific_northwest"]))["saved"]
        assert (await promote_locked(collecting, include_picks=True)).promoted == 1
        await collecting.commit()

    base, stored = await _estimated(db_session, "run-in")
    assert base is not None and stored == base


async def test_a_picks_save_during_collection_leaves_fresh_inventory_for_the_batch(api_client, db_session, roles):
    await _set_up(api_client)
    run = ScrapeRun(status="running")
    db_session.add(run)
    await db_session.flush()
    now = datetime.now(UTC)
    for req_id, seen in (("fresh-seattle", now), ("stale-seattle", now - timedelta(days=90))):
        raw = RawJob(
            company="google", req_id=req_id, title="Director of Product",
            url=f"https://jobs.example.test/{req_id}", locations=["Seattle, WA"],
        )
        key = raw.dedupe_key()
        await write_inventory(
            db_session, run_id=run.id, company="google", binding_id=None,
            rows={key: inventory_row(raw, annotate(raw))}, seen_keys={key},
            authoritative=False, now=seen, touch_hours=12,
        )
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as collecting:
        await collecting.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": get_settings().advisory_lock_key})
        saved = ok_data(*await patch_scope(api_client, if_revision=1, add_places=["pacific_northwest"]))
        assert saved["saved"] and saved["scope"]["counts"]["not_collected"] == 1
        replayed = await promote_locked(collecting, include_picks=True)
        assert replayed.promoted == 1 and not replayed.pending
        await collecting.commit()
    assert (await _scope(api_client))["counts"]["not_collected"] == 0
    replayed_rows = (await db_session.execute(
        select(Job.req_id, Job.in_scope).where(Job.req_id.in_(["fresh-seattle", "stale-seattle"])),
    )).all()
    assert replayed_rows == [("fresh-seattle", False)]
