"""First setup in the person's assistant: the draft, the one commit, and its lock.

Driven over the real agent router on a scratch database. Held here:

* `radar.draft.patch` saves answers one at a time and `radar.status` reads
  them back with the next one to ask; an unknown value, or a place name two
  places share, refuses the whole patch and saves nothing;
* `radar.start` writes the Board exactly as the walk's Start does (saving the
  walk's request again changes nothing), writes the pay floor, follows the
  companies and asks for the first scan; a dry run writes nothing;
* the lock: once the Board has saved filters, by chat or by hand, every
  first setup write answers `setup_finished` and changes nothing, and a call
  that names a routine run answers `needs_the_person`;
* a company or a set that needs the person's agreement is followed only with
  the dialog's text, word for word, and the set's text is the dialog's English;
* `picks.status` hands what first setup heard to Top picks, and the app's
  state names the assistant that called last.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select

from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.first_setup import board_request
from tracker.agents.operations.following import agreement_text, set_agreement_text
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api import job_requests, scan_requests
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.company_store import ensure_builtins
from tracker.db.models import TrackedCompany
from tracker.scope import first_setup as store
from tracker.settings_store import get_pay_floor, get_persona_profile
from tracker.workflows.directory_sweep import read_follow

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
HOST = {"X-RoleBand-Host": "claude-code"}
WALLED = "google-deepmind"
_keys = iter(range(10_000))


@pytest_asyncio.fixture
async def engine(db_session, monkeypatch) -> dict[str, list]:
    """Agent reads and writes on, the built-ins seeded as a new install has
    them, and every scan asked for recorded."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await ensure_builtins(db_session)
    await db_session.commit()
    asked: dict[str, list] = {"first_scan": [], "directory": []}
    real_ring = scan_requests.ring

    async def ring(session, *, requested_by):
        asked["first_scan"].append(requested_by)
        await real_ring(session, requested_by=requested_by)

    async def role_discovery(_session, slugs, *, max_list, requested_by):
        return True

    async def directory(_session, *, requested_by):
        asked["directory"].append(requested_by)
        return True

    monkeypatch.setattr(scan_requests, "ring", ring)
    monkeypatch.setattr(job_requests, "ring_role_discovery", role_discovery)
    monkeypatch.setattr(job_requests, "ring_directory", directory)
    return asked


async def _status(api_client) -> dict:
    response = await api_client.get(f"{PREFIX}/radar/setup", headers=HOST)
    return _data(response, response.json())


async def _patch(api_client, **body: Any):
    response = await api_client.patch(f"{PREFIX}/radar/setup/draft", json=body, headers=HOST)
    return response, response.json()


async def _start(api_client, **body: Any):
    response = await api_client.post(
        f"{PREFIX}/radar/setup/start", json=body,
        headers={**HOST, IDEMPOTENCY_KEY_HEADER: f"idk_setup_{next(_keys):06d}"},
    )
    return response, response.json()


async def _follow_set(api_client, **body: Any):
    response = await api_client.post(f"{PREFIX}/companies/follow-set", json=body, headers=HOST)
    return response, response.json()


def _data(response, body: dict) -> dict:
    assert response.status_code == 200 and body["ok"] is True, body
    return body["data"]


def _refused(response, body: dict, code: str) -> dict:
    assert body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    return body["error"]


async def _draft(db_session) -> store.Draft:
    db_session.expire_all()
    return await store.read(db_session)


async def _deciding(api_client) -> None:
    _data(*await _patch(api_client, track=["Management / Leadership"]))
    _data(*await _patch(api_client, level_now="director_plus", level_aim="director_plus"))
    _data(*await _patch(api_client, places=["London"], work_modes=["remote", "hybrid"]))


async def _followed(db_session, slug: str) -> bool:
    db_session.expire_all()
    row = await db_session.scalar(select(TrackedCompany).where(TrackedCompany.slug == slug))
    return bool(row is not None and row.enabled)


# --------------------------------------------------------------------------- #
# The draft
# --------------------------------------------------------------------------- #


async def test_answers_are_saved_one_at_a_time_and_read_back_with_the_next(engine, api_client, db_session):
    first = await _status(api_client)
    assert (first["state"], first["saved"], first["next"], first["can_start"]) == ("open", [], "track", False)

    _data(*await _patch(api_client, track=["Management / Leadership"]))
    after_one = await _status(api_client)
    assert (after_one["state"], after_one["saved"], after_one["next"]) == ("under_way", ["track"], "level")
    assert after_one["draft"]["track"] == ["management"]

    await _deciding(api_client)
    deciding = await _status(api_client)
    assert deciding["can_start"] is True and deciding["next"] == "discipline"
    assert deciding["draft"]["places"] == {"include": ["london"], "exclude": [], "work_modes": ["remote", "hybrid"]}

    _data(*await _patch(api_client, discipline=["all"]))
    _data(*await _patch(api_client, world=["payments_fintech"]))
    _data(*await _patch(api_client, pay_floor_declined=True))
    ready = _data(*await _patch(api_client, company_set="well_known"))
    assert ready["state"] == "ready" and ready["next"] is None
    assert ready["saved"] == list(store.ANSWERS)
    # Declining the pay number is an answer, and writes no floor.
    assert ready["draft"]["pay_floor"] == {"amount": None, "currency": None}
    assert ready["draft"]["discipline"] == []

    taken_back = _data(*await _patch(api_client, clear=["world"]))
    assert taken_back["state"] == "under_way" and taken_back["next"] == "world"


async def test_an_unknown_value_refuses_the_whole_patch_and_saves_nothing(engine, api_client, db_session):
    _data(*await _patch(api_client, track=["technical"]))
    error = _refused(*await _patch(api_client, track=["management"], places=["Qqzzxv"]), "invalid_input")
    assert error["details"]["unknown"] == [{"filter": "location", "value": "Qqzzxv"}]
    draft = await _draft(db_session)
    assert draft.track == ["technical"] and draft.places is None


async def test_a_place_name_two_places_share_is_asked_about_never_guessed(engine, api_client, db_session):
    error = _refused(*await _patch(api_client, places=["Manchester"]), "invalid_input")
    assert error["details"]["reason"] == "shared_name"
    candidates = error["details"]["names"][0]["places"]
    assert len(candidates) > 1 and {place["value"] for place in candidates} >= {"city_2643123"}
    assert (await _draft(db_session)).places is None
    # Named by its value, the place is the one the person meant.
    saved = _data(*await _patch(api_client, places=["city_2643123"]))
    assert saved["draft"]["places"]["include"] == ["city_2643123"]


async def test_a_remark_for_top_picks_is_kept_once_in_the_persons_words(engine, api_client, db_session):
    for _ in range(2):
        _data(*await _patch(api_client, said_about="rules", said="No gambling companies, ever."))
    said = (await _status(api_client))["said"]
    assert said == [{"about": "rules", "text": "No gambling companies, ever."}]


# --------------------------------------------------------------------------- #
# The start
# --------------------------------------------------------------------------- #


async def test_start_waits_for_the_three_answers_that_decide(engine, api_client, db_session):
    _data(*await _patch(api_client, track=["management"]))
    error = _refused(*await _start(api_client), "invalid_input")
    assert error["details"]["missing"] == ["level", "places"]
    assert (await _status(api_client))["state"] == "under_way"


async def test_a_dry_run_says_what_starting_would_do_and_writes_nothing(engine, api_client, db_session):
    await _deciding(api_client)
    plan = _data(*await _start(api_client, dry_run=True))
    assert plan["started"] is False and plan["first_scan"] is False and plan["agreements"] == []
    assert plan["following"] > 0
    assert (await _status(api_client))["can_start"] is True
    assert (await _draft(db_session)).started_at is None
    assert engine["first_scan"] == []
    settings = (await api_client.get("/api/profile")).json()
    assert settings["scope_configured"] is False


async def test_start_writes_the_board_as_the_walks_start_does(engine, api_client, db_session):
    await _deciding(api_client)
    _data(*await _patch(api_client, discipline=["software_engineering"]))
    _data(*await _patch(api_client, world=["payments_fintech"]))
    _data(*await _patch(api_client, pay_floor_amount=140000, pay_floor_currency="gbp"))

    started = _data(*await _start(api_client))
    assert started["started"] is True and started["first_scan"] is True
    assert "first_scan" in engine["first_scan"]

    board = (await api_client.get("/api/settings")).json()
    assert board["enabled_role_tracks"] == ["management"]
    assert board["enabled_location_groups"] == ["london"]
    assert board["enabled_seniority_bands"] == ["director_plus"]
    db_session.expire_all()
    persona = await get_persona_profile(db_session)
    assert persona is not None and (persona["experience_stage"], persona["target_stage"]) == (
        "director_plus", "director_plus",
    )
    assert await get_pay_floor(db_session) == {"amount": 140000, "currency": "GBP"}
    # The walk's Start sends this same request; saving it again changes nothing.
    draft = await _draft(db_session)
    again = await api_client.put("/api/settings", json=board_request(draft))
    assert again.status_code == 200
    assert (await api_client.get("/api/settings")).json() == board

    status = await _status(api_client)
    assert (status["state"], status["finished_by"], status["can_start"]) == ("finished", "assistant", False)
    assert draft.started_at is not None


async def test_once_started_every_first_setup_write_is_refused(engine, api_client, db_session):
    await _deciding(api_client)
    _data(*await _start(api_client))
    before = (await api_client.get("/api/settings")).json()
    _refused(*await _start(api_client), "setup_finished")
    _refused(*await _start(api_client, dry_run=True), "setup_finished")
    _refused(*await _patch(api_client, places=["United Kingdom"]), "setup_finished")
    assert (await api_client.get("/api/settings")).json() == before
    assert (await _draft(db_session)).places.include == ["london"]


async def test_a_radar_set_by_hand_closes_the_assistants_way_in(engine, api_client, db_session):
    _data(*await _patch(api_client, pay_floor_amount=90000, pay_floor_currency="USD"))
    await _deciding(api_client)
    by_hand = await api_client.put("/api/settings", json={
        "enabled_role_groups": [], "enabled_seniority_bands": ["senior"], "enabled_location_groups": ["uk"],
    })
    assert by_hand.status_code == 200
    _refused(*await _start(api_client), "setup_finished")
    db_session.expire_all()
    assert await get_pay_floor(db_session) is None
    status = await _status(api_client)
    assert (status["state"], status["finished_by"]) == ("finished", "hand")


async def test_a_routine_run_never_sets_up_the_radar(engine, api_client, db_session):
    await _deciding(api_client)
    _refused(*await _patch(api_client, places=["United Kingdom"], run="run_8f3k2a91c0de"), "needs_the_person")
    _refused(*await _start(api_client, run="run_8f3k2a91c0de"), "needs_the_person")
    assert (await _draft(db_session)).places.include == ["london"]
    assert (await api_client.get("/api/profile")).json()["scope_configured"] is False


async def test_the_persons_switch_refuses_the_writes(engine, api_client, db_session):
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await db_session.commit()
    _refused(*await _patch(api_client, track=["management"]), "writes_disabled")
    assert (await _draft(db_session)).track is None


# --------------------------------------------------------------------------- #
# Agreements
# --------------------------------------------------------------------------- #


async def test_a_named_company_that_needs_agreeing_to_is_followed_only_with_its_text(
    engine, api_client, db_session,
):
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=[WALLED]))
    plan = _data(*await _start(api_client, dry_run=True))
    expected = agreement_text("Google DeepMind", walled=True, directed=False)
    assert plan["agreements"] == [expected]
    assert plan["named"] == [{"slug": WALLED, "name": "Google DeepMind", "needs_agreement": True}]

    missing = _refused(*await _start(api_client), "approval_required")
    assert missing["details"]["agreements"] == [expected]
    _refused(*await _start(api_client, agreements=["Follow Google DeepMind?"]), "approval_required")
    _refused(*await _start(api_client, agreements=[expected, "Something else."]), "invalid_input")
    assert not await _followed(db_session, WALLED)
    assert (await api_client.get("/api/profile")).json()["scope_configured"] is False

    _data(*await _start(api_client, agreements=[expected]))
    assert await _followed(db_session, WALLED)


async def test_named_companies_are_left_out_of_the_answer_while_postings_are_not_shared(
    engine, api_client, db_session,
):
    """Public postings kept from assistants: the answer names no company, and
    the start still follows the one the person named, with its agreement."""
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=[WALLED]))
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    expected = agreement_text("Google DeepMind", walled=True, directed=False)

    plan = _data(*await _start(api_client, dry_run=True))
    assert plan["named"] == [] and plan["agreements"] == [expected]
    started = _data(*await _start(api_client, agreements=[expected]))
    assert started["named"] == [] and started["started"] is True
    assert await _followed(db_session, WALLED)


async def test_a_named_slug_no_company_has_is_refused(engine, api_client, db_session):
    error = _refused(*await _patch(api_client, companies=["no-such-company-at-all"]), "invalid_input")
    assert error["details"]["unknown"] == ["no-such-company-at-all"]
    assert (await _draft(db_session)).companies is None


def _ftl(message: str) -> str:
    text = (DASHBOARD / "src" / "copy" / "en" / "companies.ftl").read_text(encoding="utf-8")
    found = re.search(rf"^{re.escape(message)} = (.+)$", text, re.MULTILINE)
    assert found, message
    return found.group(1)


def test_a_sets_agreement_is_its_dialogs_english_word_for_word():
    pinned = json.loads((DASHBOARD / "src" / "copy" / "pinned.en.json").read_text(encoding="utf-8"))
    shared = (DASHBOARD / "src" / "copy" / "en" / "shared.ftl").read_text(encoding="utf-8")
    found = re.search(r"^shared-curated-list = (.+)$", shared, re.MULTILINE)
    assert found
    curated = found.group(1)
    starts = _ftl("companies-follow-copy-roleband-starts-you-with-a").replace("{ $curatedList }", curated)
    listed = "\n\n".join([
        _ftl("companies-follow-copy-follow-more"), starts,
        pinned["companies-follow-copy-some-of-these-companies-limit"],
        pinned["companies-follow-copy-by-following-them"],
        _ftl("companies-follow-copy-unfollow-any-time"),
    ])
    assert set_agreement_text("listed", walled=True, directed=False) == listed
    everything = "\n\n".join([
        _ftl("companies-follow-copy-follow-every-company-question"),
        _ftl("companies-follow-copy-your-radar-covers-the-whole"),
        _ftl("companies-follow-copy-with-more-companies-scans-take"),
        pinned["companies-follow-copy-some-are-scanned-at-your-direction"],
        pinned["companies-follow-copy-by-picking-this"],
        _ftl("companies-follow-copy-change-it-any-time-in"),
    ])
    assert set_agreement_text("everything", walled=False, directed=True) == everything
    # No consent sentences when no company of the set needs them.
    assert pinned["companies-follow-copy-by-following-them"] not in set_agreement_text(
        "listed", walled=False, directed=False,
    )


async def test_following_every_listed_company_needs_the_sets_one_agreement(engine, api_client, db_session):
    asked = _refused(*await _follow_set(api_client, set="listed"), "approval_required")
    text = asked["details"]["agreement"]
    assert text.startswith("Follow the whole list?") and asked["details"]["companies"] > 0
    assert not await _followed(db_session, WALLED)
    _refused(*await _follow_set(api_client, set="listed", agreement="Follow the whole list?"), "invalid_input")
    assert not await _followed(db_session, WALLED)

    done = _data(*await _follow_set(api_client, set="listed", agreement=text))
    assert done["followed"] == asked["details"]["companies"] and done["agreement"] == text
    assert await _followed(db_session, WALLED)
    db_session.expire_all()
    row = await db_session.scalar(select(TrackedCompany).where(TrackedCompany.slug == WALLED))
    assert row is not None and row.consent_text == text


async def test_the_curated_list_changes_nothing_and_everything_follows_the_rest(engine, api_client, db_session):
    kept = _data(*await _follow_set(api_client, set="well_known"))
    assert (kept["followed"], kept["directory"], kept["agreement"]) == (0, False, None)
    asked = _refused(*await _follow_set(api_client, set="everything"), "approval_required")
    done = _data(*await _follow_set(api_client, set="everything", agreement=asked["details"]["agreement"]))
    assert done["directory"] is True
    db_session.expire_all()
    assert (await read_follow(db_session))["following"] is True
    assert engine["directory"] == ["follow"]


async def test_a_routine_run_never_follows_a_set(engine, api_client, db_session):
    _refused(*await _follow_set(api_client, set="listed", run="run_8f3k2a91c0de"), "needs_the_person")
    assert not await _followed(db_session, WALLED)


# --------------------------------------------------------------------------- #
# Hand-over to Top picks, and the app's read
# --------------------------------------------------------------------------- #


async def test_top_picks_hears_what_first_setup_learned(engine, api_client, db_session):
    response = await api_client.get(f"{PREFIX}/picks/status", headers=HOST)
    assert _data(response, response.json())["known"]["first_setup"] is None

    await _deciding(api_client)
    _data(*await _patch(api_client, pay_floor_declined=True))
    _data(*await _patch(api_client, companies=["stripe"]))
    _data(*await _patch(api_client, said_about="situation", said="Left my last job in March."))
    response = await api_client.get(f"{PREFIX}/picks/status", headers=HOST)
    heard = _data(response, response.json())["known"]["first_setup"]
    assert heard == {
        "places_answered": True,
        "work_modes": ["remote", "hybrid"],
        "pay_answered": True,
        "companies_named": ["stripe"],
        "said": [{"about": "situation", "text": "Left my last job in March."}],
    }


async def test_the_app_reads_the_draft_and_the_assistant_that_called_last(engine, api_client, db_session):
    quiet = (await api_client.get("/api/setup/state")).json()
    assert (quiet["state"], quiet["saved"], quiet["last_call"]) == ("open", [], None)

    response = await api_client.get(f"{PREFIX}/radar/setup", headers={"X-RoleBand-Host": "codex"})
    assert response.status_code == 200
    started = (await api_client.get("/api/setup/state")).json()
    assert started["last_call"]["host"] == "codex" and started["saved"] == []

    await _deciding(api_client)
    state = (await api_client.get("/api/setup/state")).json()
    assert state["last_call"]["host"] == "claude-code"
    assert state["saved"] == ["track", "level", "places"]
    assert state["draft"]["level"] == {"now": "director_plus", "aim": "director_plus"}
    assert state["draft"]["world"] is None
    # A Top picks call is not a setup call.
    await api_client.get(f"{PREFIX}/picks/status", headers={"X-RoleBand-Host": "codex"})
    assert (await api_client.get("/api/setup/state")).json()["last_call"]["host"] == "claude-code"


async def test_the_app_reads_the_answers_the_walk_carries_on_from(engine, api_client, db_session):
    """The walk by hand takes over the pay floor and the set as well as the
    five answers the screen draws; a declined number is answered with no
    amount."""
    _data(*await _patch(api_client, pay_floor_amount=140_000, pay_floor_currency="GBP", company_set="listed"))
    draft = (await api_client.get("/api/setup/state")).json()["draft"]
    assert draft["pay_floor"] == {"amount": 140_000, "currency": "GBP"}
    assert draft["company_set"] == "listed"
    _data(*await _patch(api_client, pay_floor_declined=True))
    assert (await api_client.get("/api/setup/state")).json()["draft"]["pay_floor"] == {
        "amount": None, "currency": None,
    }


async def test_the_app_reads_the_companies_named_so_the_walk_asks_for_none_again(engine, api_client, db_session):
    """Each named company comes with its name and what following it needs, so
    the walk's companies step can follow it without asking for the name
    again; with the companies not answered there is no list at all."""
    assert (await api_client.get("/api/setup/state")).json()["draft"]["named"] is None
    _data(*await _patch(api_client, companies=["stripe", WALLED]))
    draft = (await api_client.get("/api/setup/state")).json()["draft"]
    assert draft["company_set"] == "well_known"
    # Stripe is on the curated list a fresh install follows; the walled one is not followed.
    assert [(item["slug"], item["walled"], item["followed"]) for item in draft["named"]] == [
        ("stripe", False, True), (WALLED, True, False),
    ]
    assert draft["named"][1]["name"] == "Google DeepMind"
    assert draft["named"][0]["name"] and draft["named"][0]["name"] != "stripe"
    # A set alone answers the companies with nobody named.
    _data(*await _patch(api_client, companies=[], company_set="listed"))
    assert (await api_client.get("/api/setup/state")).json()["draft"]["named"] == []


async def test_an_assistant_is_found_by_its_folder_on_this_computer(engine, api_client, monkeypatch, tmp_path):
    claude = tmp_path / "claude"
    claude.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no-codex"))
    assert (await api_client.get("/api/setup/state")).json()["assistants_found"] == ["claude-code"]
    claude.rmdir()
    assert (await api_client.get("/api/setup/state")).json()["assistants_found"] == []
