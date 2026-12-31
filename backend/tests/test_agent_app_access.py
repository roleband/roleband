"""Each app's own choices, as the engine applies them to that app's calls.

An app's choices only narrow what all apps get
(`docs/decisions/0033-each-assistant-app-gets-its-own-access.md`). Every case
reads the same call from another app too, so a test cannot pass because the
call is refused for everyone.

The workspace is `scripts.seed_synthetic`'s, with its agent-task pursuits.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from scripts.seed_synthetic import seed
from tests.snapshots import built_once
from tracker.agents.config import (
    AGENT_ACCESS_KEY,
    AgentAccessConfig,
    get_agent_access,
    set_agent_access,
)
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import AppSetting
from tracker.platform.agent_hosts import HOST_HEADER

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

CLAUDE = {HOST_HEADER: "claude-code"}
CODEX = {HOST_HEADER: "codex"}
KEY = "idk_" + "d" * 32
SETTINGS = "/api/intelligence/agents"


@pytest_asyncio.fixture
async def workspace(db_session, scratch_scope):
    async def build() -> None:
        await seed(db_session, 8, seed_value=1, derived=False, agent_tasks=True)
        await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
        await ensure_workspace_id(db_session)

    await built_once(db_session, "apps", build)
    return db_session


async def _pursuits(api_client, headers: dict[str, str] | None = None):
    response = await api_client.get(f"{PREFIX}/pursuits", headers=headers or {})
    return response, response.json()


def _refused(response, body: dict, code: str) -> dict:
    assert response.status_code == 403 and body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code
    return body["error"]


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #


async def test_a_category_held_back_from_one_app_is_refused_to_that_app_only(api_client, workspace):
    response = await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "not_shared"}})
    assert response.status_code == 200, response.json()

    error = _refused(*await _pursuits(api_client, CODEX), "category_disabled")
    assert error["details"]["category"] == "private_pursuit"
    assert error["details"]["setting"] == "agent_access.apps.codex.categories.private_pursuit"

    for headers in (CLAUDE, None):
        response, body = await _pursuits(api_client, headers)
        assert response.status_code == 200 and body["ok"] is True, body
        assert body["data"]["items"], "the seeded workspace has pursuits"


async def test_other_app_holds_back_from_every_caller_that_names_no_app(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/other", json={"categories": {"private_pursuit": "not_shared"}})

    for headers in (None, {HOST_HEADER: "gemini"}):
        _refused(*await _pursuits(api_client, headers), "category_disabled")
    response, _body = await _pursuits(api_client, CODEX)
    assert response.status_code == 200


async def test_an_app_cannot_open_what_all_apps_hold_back(api_client, workspace):
    await api_client.patch(SETTINGS, json={"categories": {"private_pursuit": "local_only"}})
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "shared"}})

    error = _refused(*await _pursuits(api_client, CODEX), "category_disabled")
    # Opening the app's own choice would change nothing, so the refusal names the one for all apps.
    assert error["details"]["setting"] == "agent_access.categories.private_pursuit"
    # The control: shared with all apps again, the app's own choice lets it through.
    await api_client.patch(SETTINGS, json={"categories": {"private_pursuit": "any_model"}})
    response, _body = await _pursuits(api_client, CODEX)
    assert response.status_code == 200


async def test_a_category_held_from_an_app_leaves_its_part_out_of_that_apps_answer(api_client, workspace):
    """Pursuits lead with the person's pursuits and carry the posting's facts:
    with postings held back from one app, that app still gets its pursuits,
    without the postings' part."""
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"public_posting": "not_shared"}})

    response, codex = await _pursuits(api_client, CODEX)
    assert response.status_code == 200, codex
    _response, claude = await _pursuits(api_client, CLAUDE)
    left_out = set(claude["data"]["items"][0]) - set(codex["data"]["items"][0])
    assert left_out, "the postings' part is in Claude Code's answer and not in Codex app's"
    assert "public_posting" not in codex["meta"]["data_classes"]
    assert "public_posting" in claude["meta"]["data_classes"]


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #


async def test_a_group_off_for_one_app_refuses_its_write_and_lets_another_apps_land(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"groups": {"tracking_progress": "off"}})
    item = (await _pursuits(api_client, CLAUDE))[1]["data"]["items"][0]
    path = f"{PREFIX}/pursuits/{item['opportunity_id']}"
    change = {"if_revision": item["revision"], "stage": "applied"}

    response = await api_client.patch(path, json=change, headers={**CODEX, IDEMPOTENCY_KEY_HEADER: KEY})
    error = _refused(response, response.json(), "writes_disabled")
    assert error["details"]["group"] == "tracking_progress"
    assert error["details"]["setting"] == "agent_access.apps.codex.groups.tracking_progress"

    response = await api_client.patch(path, json=change, headers={**CLAUDE, IDEMPOTENCY_KEY_HEADER: KEY})
    assert response.status_code == 200, response.json()


async def test_an_app_cannot_turn_on_a_group_all_apps_have_off(api_client, workspace):
    await api_client.patch(SETTINGS, json={"groups": {"tracking_progress": "off"}})
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"groups": {"tracking_progress": "on"}})
    item = (await _pursuits(api_client, CODEX))[1]["data"]["items"][0]

    response = await api_client.patch(
        f"{PREFIX}/pursuits/{item['opportunity_id']}",
        json={"if_revision": item["revision"], "stage": "applied"},
        headers={**CODEX, IDEMPOTENCY_KEY_HEADER: KEY},
    )
    error = _refused(response, response.json(), "writes_disabled")
    assert error["details"]["setting"] == "agent_access.groups.tracking_progress"


async def test_capabilities_list_what_the_calling_app_gets(api_client, workspace):
    """An assistant plans from `capabilities`: it must not list as available
    what its own app's choices refuse."""
    await api_client.patch(f"{SETTINGS}/apps/codex", json={
        "categories": {"private_pursuit": "not_shared"}, "groups": {"tuning_radar": "off"},
    })

    async def listed(headers: dict[str, str]) -> dict:
        response = await api_client.get(f"{PREFIX}/capabilities", params={"view": "full"}, headers=headers)
        assert response.status_code == 200, response.json()
        return {entry["operation"]: entry["availability"] for entry in response.json()["data"]["operations"]}

    codex, claude = await listed(CODEX), await listed(CLAUDE)
    closed = {name for name, state in codex.items() if state["state"] == "unavailable"}
    assert {"pursuits.list", "pursuits.get"} <= closed
    assert any(claude[name]["state"] == "available" and codex[name]["reason"] == "writes_disabled" for name in closed)
    assert all(claude[name] == {"state": "available", "reason": None} for name in closed)


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #


async def test_settings_lists_each_apps_own_choices_filled_in_as_open(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/codex", json={
        "categories": {"offer": "not_shared"}, "groups": {"tuning_radar": "off"},
    })

    apps = {app["app"]: app for app in (await api_client.get(SETTINGS)).json()["apps"]}

    assert apps["codex"]["categories"]["offer"] == "not_shared"
    assert apps["codex"]["categories"]["candidate"] == "shared"
    assert apps["codex"]["groups"] == {
        "tracking_progress": "on", "keeping_findings": "on", "tuning_radar": "off", "controlling_collection": "on",
    }
    assert set(apps["claude-code"]["categories"].values()) == {"shared"}
    assert set(apps["other"]["groups"].values()) == {"on"}


async def test_an_app_save_keeps_its_other_choices_and_every_other_apps(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/claude-code", json={"categories": {"candidate": "not_shared"}})
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"offer": "not_shared"}})

    await api_client.patch(f"{SETTINGS}/apps/codex", json={"groups": {"tuning_radar": "off"}})
    await api_client.patch(SETTINGS, json={"categories": {"market_statistic": "not_shared"}})
    await api_client.put(SETTINGS, json={"enabled": True, "allow_writes": True})

    stored = await get_agent_access(workspace)
    assert stored.categories == {"market_statistic": "not_shared"}
    assert {app: own.model_dump() for app, own in stored.apps.items()} == {
        "claude-code": {"categories": {"candidate": "not_shared"}, "groups": {}},
        "codex": {"categories": {"offer": "not_shared"}, "groups": {"tuning_radar": "off"}},
    }


async def test_matching_all_apps_opens_an_app_back_to_the_ceiling(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "not_shared"}})
    _refused(*await _pursuits(api_client, CODEX), "category_disabled")

    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "shared"}})

    response, _body = await _pursuits(api_client, CODEX)
    assert response.status_code == 200


@pytest.mark.parametrize("payload", [
    {"categories": {"offer": "local_only"}},
    {"categories": {"diary": "not_shared"}},
    {"groups": {"tuning_radar": "maybe"}},
    {"enabled": False},
])
async def test_an_app_save_takes_only_an_apps_choices(api_client, workspace, payload):
    response = await api_client.patch(f"{SETTINGS}/apps/codex", json=payload)

    assert response.status_code == 422
    assert (await get_agent_access(workspace)).apps == {}


async def test_an_app_that_is_not_one_cannot_be_given_choices(api_client, workspace):
    response = await api_client.patch(f"{SETTINGS}/apps/gemini", json={"categories": {"offer": "not_shared"}})

    assert response.status_code == 422
    assert (await get_agent_access(workspace)).apps == {}


@pytest.mark.parametrize("apps", [
    {"gemini": {"categories": {"offer": "not_shared"}}},
    {"codex": {"categories": {"offer": "local_only"}}},
    {"codex": ["offer"]},
])
async def test_an_app_choice_the_engine_cannot_read_turns_everything_off(api_client, workspace, apps):
    await workspace.execute(
        update(AppSetting).where(AppSetting.key == AGENT_ACCESS_KEY).values(
            value={"enabled": True, "allow_writes": True, "apps": apps}
        )
    )
    await workspace.commit()

    for headers in (CLAUDE, CODEX, None):
        _refused(*await _pursuits(api_client, headers), "access_disabled")


async def test_an_app_save_on_an_unreadable_row_keeps_it_off(api_client, workspace):
    """Repairing one app's choice must not switch on a row that reads as off."""
    await workspace.execute(
        update(AppSetting).where(AppSetting.key == AGENT_ACCESS_KEY).values(
            value={"enabled": True, "allow_writes": True, "categories": {"offer": "everyone"}}
        )
    )
    await workspace.commit()

    response = await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"offer": "not_shared"}})

    assert response.status_code == 200 and response.json()["enabled"] is False
    stored = await workspace.scalar(select(AppSetting.value).where(AppSetting.key == AGENT_ACCESS_KEY))
    assert stored["apps"] == {"codex": {"categories": {"offer": "not_shared"}}}
    _refused(*await _pursuits(api_client, CODEX), "access_disabled")
