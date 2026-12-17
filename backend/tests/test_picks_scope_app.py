"""The person changes where top picks looks in the app.

`GET` and `PATCH /api/picks/scope` are the app's own routes over the same
scope the assistant changes with `picks.scope.patch` (decision 0037): values
added and removed, a dry run that answers the counts, and the change that
undoes a save. Driven over the real routes on a scratch database from the
Board of a real setup run (`picks_scope_contract_seed`). Held here:

* the read offers the kinds of role and the places a change can name, and
  no other: each offered place is accepted, and a city the Board does not
  track is not offered;
* the routes answer with every assistant switch off, and a save leaves no
  Activity row and no receipt: they are the app's, like the other Top picks
  routes;
* a dry run answers the counts of a scope wider than the Board and saves
  nothing; the save reaches the roles the Board hides and leaves the Board
  exactly as it was, and its undo puts the scope back;
* refusals answer the app's own codes and change nothing: a filter left
  empty (with the filters it would empty), a stale revision (with the
  revision held now), an unknown value, a family under a track that never
  holds it, and a routine's `run`, which the app's change does not take.
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from tests.picks_scope_contract_seed import seed_roles
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.db.models import AgentActivity, CommandReceipt, Job
from tracker.db.queries.jobs import board_count_stmt

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

ROUTE = "/api/picks/scope"

#: Three kinds of role the Board of the seed hides: a senior level, a place
#: and an engineering manager.
WIDER = {
    "add_levels": ["senior"],
    "add_places": ["new_york"],
    "add_roles": [{"track": "management", "families": ["engineering_management"]}],
}


@pytest_asyncio.fixture
async def roles(api_client, db_session, scratch_scope) -> dict[str, int]:
    jobs = await seed_roles(api_client, db_session)
    # The app's routes are not the assistant's: they answer with its access off.
    await set_agent_access(db_session, AgentAccessConfig(enabled=False, allow_writes=False))
    await db_session.commit()
    return jobs


async def _read(api_client) -> dict[str, Any]:
    response = await api_client.get(ROUTE)
    assert response.status_code == 200, response.text
    return response.json()


async def _view(api_client) -> dict[str, Any]:
    return (await _read(api_client))["scope"]


async def _change(api_client, **body: Any) -> dict[str, Any]:
    response = await api_client.patch(ROUTE, json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def _refused(api_client, status: int, code: str, **body: Any) -> dict[str, Any]:
    response = await api_client.patch(ROUTE, json=body)
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code, detail
    return detail.get("params", {})


async def _board(api_client, db_session) -> tuple[dict, dict[int, bool], int]:
    """Everything the Board is: its saved filters, each role's flag and its count."""
    db_session.expire_all()
    settings = (await api_client.get("/api/settings")).json()
    flags = dict((await db_session.execute(select(Job.id, Job.in_scope))).all())
    count = int(await db_session.scalar(board_count_stmt({"status": "open", "hidden": []})) or 0)
    return settings, flags, count


async def _written_by_agents(db_session) -> tuple[int, int]:
    db_session.expire_all()
    rows = await db_session.scalar(select(func.count()).select_from(AgentActivity))
    receipts = await db_session.scalar(select(func.count()).select_from(CommandReceipt))
    return int(rows or 0), int(receipts or 0)


async def test_the_app_reads_the_scope_with_the_assistant_off(api_client, roles):
    scope = await _view(api_client)

    assert scope["source"] == "board" and scope["revision"] == 0
    assert scope["filters"]["levels"] == ["principal", "director_plus", "unstated"]
    assert scope["filters"]["places"] == ["silicon_valley"]
    assert scope["board_differs"] == []
    assert scope["counts"]["open_roles"] == 4


async def test_the_read_offers_what_a_change_can_name(api_client, roles):
    read = await _read(api_client)

    kinds = {kind["track"]: kind["families"] for kind in read["kinds"]}
    assert "engineering_management" in kinds["management"]
    assert {"product_management", "program_management"} <= set(kinds["product_program"])
    assert "product_management" not in kinds["management"]
    places = {place["slug"]: place for place in read["places"]}
    assert places["silicon_valley"]["kind"] == "metro" and places["new_york"]["kind"] == "metro"
    assert places["united_states"]["kind"] == "country"
    assert all(place["kind"] != "city" for place in read["places"]), "the seed's Board tracks no city"

    every = await _change(api_client, if_revision=0, dry_run=True, add_places=sorted(places))
    assert set(every["scope"]["filters"]["places"]) == set(places)


async def test_a_dry_run_counts_a_scope_wider_than_the_board_and_saves_nothing(api_client, db_session, roles):
    board = await _board(api_client, db_session)

    dry = await _change(api_client, if_revision=0, dry_run=True, **WIDER)

    assert dry["saved"] is False and dry["undo"] is None
    assert dry["changed"] == ["roles", "levels", "places"]
    assert (dry["before"]["open_roles"], dry["scope"]["counts"]["open_roles"]) == (4, 7)
    assert dry["more_open_roles"] == 3
    after = await _view(api_client)
    assert after["source"] == "board" and after["revision"] == 0, "a dry run stores no copy"
    assert await _board(api_client, db_session) == board


async def test_a_save_wider_than_the_board_leaves_the_board_and_its_undo_puts_the_scope_back(
    api_client, db_session, roles,
):
    before = await _view(api_client)
    board = await _board(api_client, db_session)

    saved = await _change(api_client, if_revision=0, **WIDER)

    assert saved["saved"] is True and saved["scope"]["source"] == "copied_from_board"
    assert saved["scope"]["revision"] == 1
    assert saved["scope"]["filters"]["places"] == ["new_york", "silicon_valley"]
    assert saved["scope"]["counts"]["open_roles"] == 7
    assert set(saved["scope"]["board_differs"]) == {"roles", "levels", "places"}
    assert await _board(api_client, db_session) == board, "the Board's filters, flags and count stay"
    assert await _written_by_agents(db_session) == (0, 0), "the app's change is no agent's write"

    undo = saved["undo"]
    assert undo["operation"] == "picks.scope.patch" and undo["arguments"]["if_revision"] == 1
    back = await _change(api_client, **undo["arguments"])

    assert back["saved"] is True and back["scope"]["revision"] == 2
    assert back["scope"]["filters"] == before["filters"]
    assert back["scope"]["counts"]["open_roles"] == before["counts"]["open_roles"]
    assert back["scope"]["source"] == "copied_from_board", "undone, it stays a stored copy"


async def test_a_change_that_changes_nothing_saves_nothing(api_client, roles):
    same = await _change(api_client, if_revision=0, add_places=["silicon_valley"])

    assert same["saved"] is False and same["changed"] == [] and same["undo"] is None
    assert (await _view(api_client))["revision"] == 0


@pytest.mark.parametrize(
    ("body", "emptied"),
    [
        ({"remove_places": ["silicon_valley"]}, ["places"]),
        ({"remove_levels": ["principal", "director_plus"]}, ["levels"]),
        ({"remove_roles": [{"track": "product_program"}]}, ["roles"]),
        ({"remove_work_modes": ["onsite", "remote", "hybrid", "unknown"]}, ["work_modes"]),
        ({"remove_levels": ["principal", "director_plus", "unstated"], "remove_places": ["silicon_valley"]},
         ["levels", "places"]),
    ],
)
async def test_a_change_that_would_empty_a_filter_is_refused_with_the_filters_it_empties(
    api_client, db_session, roles, body, emptied,
):
    for dry_run in (True, False):
        params = await _refused(api_client, 422, "picks-scope-refused", if_revision=0, dry_run=dry_run, **body)
        assert params == {"reason": "empty_filter", "filters": emptied}

    scope = await _view(api_client)
    assert scope["source"] == "board" and scope["revision"] == 0
    assert await _written_by_agents(db_session) == (0, 0)


async def test_a_change_on_a_stale_revision_is_refused_with_the_revision_held_now(api_client, roles):
    await _change(api_client, if_revision=0, add_levels=["senior"])

    params = await _refused(api_client, 409, "picks-scope-moved", if_revision=0, add_places=["new_york"])

    assert params == {"current": 1}
    assert (await _view(api_client))["filters"]["places"] == ["silicon_valley"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"add_levels": ["grandmaster"]}, "unknown_value"),
        ({"add_roles": [{"track": "management", "families": ["product_management"]}]}, "family_not_in_track"),
    ],
)
async def test_a_value_the_engine_cannot_place_is_refused_and_nothing_moves(api_client, roles, body, reason):
    params = await _refused(api_client, 422, "picks-scope-refused", if_revision=0, **body)

    assert params["reason"] == reason
    assert (await _view(api_client))["revision"] == 0


async def test_the_apps_change_takes_no_routine_run(api_client, roles):
    response = await api_client.patch(ROUTE, json={"if_revision": 0, "add_levels": ["senior"], "run": "run_1"})

    assert response.status_code == 422
    assert (await _view(api_client))["revision"] == 0
