"""An assistant changes the radar's filters for the person, as Settings saves them.

Driven over the real agent and settings routes on a scratch database, from the
Board of a real setup run (`picks_scope_contract_seed`): director+ and
principal, product and program management, Silicon Valley. Held here:

* the filters read as the Settings screen saved them, with a revision and the
  Board's open roles;
* a change saves the Board as a save by hand does (the saved filters, each
  role's `in_scope`, the count), with no question asked, and lists each
  filter before and after on the Activity screen;
* a dry run answers what the change answers and saves nothing;
* the undo a change answers puts every filter back;
* a level change moves the person's two level markers, so the next save by
  hand keeps the span instead of putting the old one back;
* a save by hand moves the revision, and a change read before it is refused;
* refusals: changes off, Tuning the radar off, an unknown place, a filter left
  empty, an excepted place outside every place, a radar not yet set up; each
  changes nothing;
* a replay answers the first change and changes nothing twice.
"""

from __future__ import annotations

import re

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from tests.picks_scope_contract_seed import (
    BOARD,
    agent_read,
    agent_write,
    new_key,
    ok_data,
    seed_roles,
)
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.outcomes import EXIT_CONFLICT, EXIT_INVALID, EXIT_REFUSED, outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.db.models import AgentActivity, Job
from tracker.db.queries.jobs import board_count_stmt
from tracker.settings_store import get_persona_profile

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

OPERATION = "radar.filters.patch"


@pytest_asyncio.fixture
async def roles(api_client, db_session, scratch_scope) -> dict[str, int]:
    return await seed_roles(api_client, db_session)


async def _filters(api_client) -> dict:
    return ok_data(*await agent_read(api_client, "/radar/filters"))


async def _patch(api_client, *, key: str | None = None, **body):
    return await agent_write(api_client, "PATCH", "/radar/filters", body, key=key)


def _refused(response, body: dict, code: str, exit_status: int) -> dict:
    assert body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    assert outcome(code).exit_status == exit_status
    return body["error"]


async def _board(api_client, db_session) -> tuple[dict, dict[int, bool], int]:
    """Everything the Board is: its saved filters, each role's flag and its count."""
    db_session.expire_all()
    settings = (await api_client.get("/api/settings")).json()
    flags = dict((await db_session.execute(select(Job.id, Job.in_scope))).all())
    count = int(await db_session.scalar(board_count_stmt({"status": "open", "hidden": []})) or 0)
    return settings, flags, count


async def _changes(db_session) -> list[AgentActivity]:
    db_session.expire_all()
    return list((await db_session.scalars(
        select(AgentActivity).where(AgentActivity.operation == OPERATION, AgentActivity.kind == "change")
    )).all())


async def test_the_filters_read_as_the_settings_screen_saved_them(api_client, roles):
    radar = await _filters(api_client)

    assert re.fullmatch(r"[0-9a-f]{16}", radar["revision"])
    filters = radar["filters"]
    assert filters["places"] == ["silicon_valley"]
    assert {"principal", "director_plus"} <= set(filters["levels"])
    assert filters["roles"] == [{"track": "product_program", "families": ["product_management", "program_management"]}]
    assert filters["pay_floor"] is None
    assert radar["open_roles"] == 4


async def test_a_change_saves_the_board_as_a_save_by_hand_does(api_client, db_session, roles):
    radar = await _filters(api_client)

    change = ok_data(*await _patch(api_client, if_revision=radar["revision"], add_places=["New York"]))

    assert change["saved"] is True and change["changed"] == ["places"]
    assert change["before_open_roles"] == 4 and change["radar"]["open_roles"] == 5
    assert change["more_open_roles"] == 1
    settings, flags, count = await _board(api_client, db_session)
    assert set(settings["enabled_location_groups"]) == {"silicon_valley", "new_york"}
    assert flags[roles["new_york"]] is True and count == 5
    assert change["radar"] == await _filters(api_client)
    [entry] = await _changes(db_session)
    assert entry.action_group == "tuning_radar"
    assert entry.changes == [{
        "field": "radar.places", "before": ["silicon_valley"], "after": ["new_york", "silicon_valley"],
    }]


async def test_a_dry_run_answers_what_the_change_answers_and_saves_nothing(api_client, db_session, roles):
    radar = await _filters(api_client)
    board_before = await _board(api_client, db_session)
    asked = {"if_revision": radar["revision"], "add_places": ["New York"]}

    dry = ok_data(*await _patch(api_client, **asked, dry_run=True))

    assert await _board(api_client, db_session) == board_before
    assert await _filters(api_client) == radar
    assert await _changes(db_session) == []
    saved = ok_data(*await _patch(api_client, **asked))
    assert dry["saved"] is False and dry["undo"] is None
    assert (dry["changed"], dry["radar"], dry["more_open_roles"]) == (
        saved["changed"], saved["radar"], saved["more_open_roles"],
    )


async def test_the_undo_a_change_answers_puts_every_filter_back(api_client, db_session, roles):
    before = await _filters(api_client)
    change = ok_data(*await _patch(
        api_client, if_revision=before["revision"], add_roles=[{"track": "management"}],
        remove_roles=[{"track": "product_program", "families": ["program_management"]}],
        add_places=["New York"], add_excluded_domains=["advertising"], include_unstated_level=False,
        pay_floor={"amount": 200_000, "currency": "usd"},
    ))
    assert change["changed"] == ["roles", "level", "places", "excluded_domains", "pay_floor"]
    assert change["radar"]["filters"]["pay_floor"] == {"amount": 200_000, "currency": "USD"}
    undo = change["undo"]
    assert undo["operation"] == OPERATION
    assert undo["arguments"]["if_revision"] == change["radar"]["revision"] != before["revision"]
    assert undo["arguments"]["clear_pay_floor"] is True

    back = ok_data(*await _patch(api_client, **undo["arguments"]))

    assert back["radar"]["filters"] == before["filters"]
    assert back["radar"]["open_roles"] == before["open_roles"]
    assert back["radar"]["revision"] == before["revision"]
    _settings, flags, _count = await _board(api_client, db_session)
    assert flags[roles["new_york"]] is False and flags[roles["manager"]] is False


async def test_a_level_change_moves_the_markers_so_a_save_by_hand_keeps_the_span(api_client, db_session, roles):
    radar = await _filters(api_client)

    change = ok_data(*await _patch(api_client, if_revision=radar["revision"], level={"now": "Senior", "aim": "staff"}))

    assert change["radar"]["filters"]["level"] == {"now": "senior", "aim": "staff"}
    assert [band for band in change["radar"]["filters"]["levels"] if band != "unstated"] == ["senior", "staff"]
    db_session.expire_all()
    profile = await get_persona_profile(db_session)
    assert profile is not None and (profile["experience_stage"], profile["target_stage"]) == ("senior", "staff")
    # The Settings screen sends the markers it reads back with every save.
    settings = (await api_client.get("/api/settings")).json()
    saved = await api_client.put("/api/settings", json={
        **settings, "experience_stage": profile["experience_stage"], "target_stage": profile["target_stage"],
    })
    assert saved.status_code == 200, saved.text
    assert (await _filters(api_client))["filters"]["levels"] == change["radar"]["filters"]["levels"]
    _settings, flags, _count = await _board(api_client, db_session)
    assert flags[roles["senior"]] is True and flags[roles["director"]] is False


async def test_a_save_by_hand_moves_the_revision_and_a_change_read_before_it_is_refused(api_client, roles):
    read_before = await _filters(api_client)
    saved = await api_client.put("/api/settings", json={**BOARD, "enabled_location_groups": ["silicon_valley", "new_york"]})
    assert saved.status_code == 200, saved.text
    now = await _filters(api_client)
    assert now["revision"] != read_before["revision"]

    for dry_run in (False, True):
        error = _refused(*await _patch(
            api_client, if_revision=read_before["revision"], remove_places=["New York"], dry_run=dry_run,
        ), "revision_conflict", EXIT_CONFLICT)
        assert error["details"] == {
            "expected_revision": read_before["revision"], "current_revision": now["revision"],
        }
        assert error["next_actions"][0]["operation"] == "radar.filters.get"

    assert await _filters(api_client) == now


@pytest.mark.parametrize(("access", "details"), [
    (AgentAccessConfig(enabled=True, allow_writes=False), {"setting": "agent_access.allow_writes"}),
    (AgentAccessConfig(enabled=True, allow_writes=True, groups={"tuning_radar": "off"}),
     {"group": "tuning_radar", "setting": "agent_access.groups.tuning_radar"}),
])
async def test_with_changes_or_tuning_the_radar_off_a_change_is_refused(api_client, db_session, roles, access, details):
    radar = await _filters(api_client)
    await set_agent_access(db_session, access)
    await db_session.commit()

    error = _refused(*await _patch(api_client, if_revision=radar["revision"], add_places=["New York"]),
                     "writes_disabled", EXIT_REFUSED)

    assert error["details"] == details
    assert await _filters(api_client) == radar


@pytest.mark.parametrize(("change", "reason"), [
    ({"remove_places": ["silicon_valley"]}, "empty_filter"),
    ({"remove_roles": [{"track": "product_program"}]}, "empty_filter"),
    ({"add_excepted_places": ["London"]}, "outside_every_place"),
    ({"remove_places": ["all"]}, "all_not_here"),
])
async def test_a_change_the_board_cannot_hold_is_refused(api_client, db_session, roles, change, reason):
    radar = await _filters(api_client)

    error = _refused(*await _patch(api_client, if_revision=radar["revision"], **change), "invalid_input", EXIT_INVALID)

    assert error["details"]["reason"] == reason
    assert await _filters(api_client) == radar
    assert await _changes(db_session) == []


async def test_a_place_no_name_matches_is_refused_with_the_lookup(api_client, roles):
    radar = await _filters(api_client)

    error = _refused(*await _patch(api_client, if_revision=radar["revision"], add_places=["Atlantis Prime"]),
                     "invalid_input", EXIT_INVALID)

    assert "Atlantis Prime" in str(error["details"])
    assert await _filters(api_client) == radar


async def test_before_first_setup_the_radar_has_no_filters_to_change(api_client, db_session, scratch_scope):
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    radar = await _filters(api_client)

    error = _refused(*await _patch(api_client, if_revision=radar["revision"], add_places=["New York"]),
                     "invalid_input", EXIT_INVALID)

    assert error["details"] == {"reason": "setup_not_finished"}
    assert error["next_actions"][0]["operation"] == "radar.status"
    assert set((await api_client.get("/api/settings")).json()["enabled_location_groups"]) == set(
        radar["filters"]["places"]
    )


async def test_a_replay_answers_the_first_change_and_changes_nothing_twice(api_client, db_session, roles):
    radar = await _filters(api_client)
    key = new_key()

    first = await _patch(api_client, key=key, if_revision=radar["revision"], add_places=["New York"])
    again = await _patch(api_client, key=key, if_revision=radar["revision"], add_places=["New York"])

    assert (first[1]["meta"]["replayed"], again[1]["meta"]["replayed"]) == (False, True)
    assert ok_data(*again) == ok_data(*first)
    assert len(await _changes(db_session)) == 1
    db_session.expire_all()
    receipts = int(await db_session.scalar(
        select(func.count()).select_from(AgentActivity).where(AgentActivity.operation == OPERATION)
    ) or 0)
    assert receipts == 1


async def test_a_change_of_only_the_unstated_level_lists_what_it_changed(api_client, db_session, roles):
    radar = await _filters(api_client)
    assert "unstated" in radar["filters"]["levels"]

    change = ok_data(*await _patch(api_client, if_revision=radar["revision"], include_unstated_level=False))

    assert change["changed"] == ["level"]
    assert "unstated" not in change["radar"]["filters"]["levels"]
    [entry] = await _changes(db_session)
    [field] = entry.changes
    assert field["field"] == "radar.level"
    assert field["before"]["level"] == field["after"]["level"]
    assert "unstated" in field["before"]["levels"] and "unstated" not in field["after"]["levels"]


async def test_the_undo_of_a_change_to_a_board_without_markers_puts_back_its_exact_levels(
    api_client, db_session, roles,
):
    first = await _filters(api_client)
    assert first["filters"]["level"] is None
    exact = ok_data(*await _patch(api_client, if_revision=first["revision"], levels=["Senior", "principal"]))
    unmarked = exact["radar"]
    assert unmarked["filters"]["level"] is None
    assert [band for band in unmarked["filters"]["levels"] if band != "unstated"] == ["senior", "principal"]

    marked = ok_data(*await _patch(
        api_client, if_revision=unmarked["revision"], level={"now": "senior", "aim": "staff"},
    ))
    assert marked["radar"]["filters"]["level"] == {"now": "senior", "aim": "staff"}
    assert marked["undo"]["arguments"]["levels"] == ["principal", "senior"]
    assert "level" not in marked["undo"]["arguments"]

    back = ok_data(*await _patch(api_client, **marked["undo"]["arguments"]))

    assert back["radar"] == unmarked
    db_session.expire_all()
    profile = await get_persona_profile(db_session)
    assert profile is None or (profile.get("experience_stage"), profile.get("target_stage")) == (None, None)
    _settings, flags, _count = await _board(api_client, db_session)
    assert flags[roles["senior"]] is True


async def test_exact_levels_take_the_markers_off_and_the_undo_puts_them_back(api_client, db_session, roles):
    radar = await _filters(api_client)
    marked = ok_data(*await _patch(api_client, if_revision=radar["revision"], level={"now": "senior", "aim": "staff"}))

    exact = ok_data(*await _patch(api_client, if_revision=marked["radar"]["revision"], levels=["principal"]))

    assert exact["radar"]["filters"]["level"] is None
    db_session.expire_all()
    profile = await get_persona_profile(db_session)
    assert profile is not None and "experience_stage" not in profile and "target_stage" not in profile
    assert exact["undo"]["arguments"]["level"] == {"now": "senior", "aim": "staff"}
    back = ok_data(*await _patch(api_client, **exact["undo"]["arguments"]))
    assert back["radar"] == marked["radar"]


@pytest.mark.parametrize(("change", "field"), [
    ({"pay_floor": {"amount": 100_000, "currency": "123"}}, "currency"),
    ({"pay_floor": {"amount": 10**12, "currency": "USD"}}, "amount"),
    ({"level": {"now": "senior", "aim": "staff"}, "levels": ["senior"]}, "levels"),
    ({"levels": ["unstated"]}, "levels"),
])
async def test_a_value_the_store_cannot_hold_is_refused_before_any_save(api_client, db_session, roles, change, field):
    radar = await _filters(api_client)

    for dry_run in (True, False):
        error = _refused(*await _patch(api_client, if_revision=radar["revision"], dry_run=dry_run, **change),
                         "invalid_input", EXIT_INVALID)
        assert field in str(error["details"]), error

    assert await _filters(api_client) == radar
    assert await _changes(db_session) == []

