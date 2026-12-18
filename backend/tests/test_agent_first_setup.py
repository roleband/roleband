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

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from tests.barriers import until_waiting
from tests.test_setup_skill import place_examples
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations import first_setup as first_setup_ops
from tracker.agents.operations.following import agreement_text, set_agreement_text
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api import job_requests, scan_requests
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.api.routers import settings as settings_routes
from tracker.company_store import ensure_builtins
from tracker.db.models import AgentActivity, JobRequest, TrackedCompany
from tracker.scope import first_setup as store
from tracker.settings_store import PAY_FLOOR_MAX, get_pay_floor, get_persona_profile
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


async def _start(api_client, *, key: str | None = None, approved: bool = True, **body: Any):
    """A start. `approved` names the draft's current revision, as a start
    after the person's yes to the dry run does."""
    if approved and not body.get("dry_run") and "if_revision" not in body:
        response = await api_client.get(f"{PREFIX}/radar/setup", headers=HOST)
        if response.json()["ok"]:
            body["if_revision"] = response.json()["data"]["revision"]
    response = await api_client.post(
        f"{PREFIX}/radar/setup/start", json=body,
        headers={**HOST, IDEMPOTENCY_KEY_HEADER: key or f"idk_setup_{next(_keys):06d}"},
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


async def test_roles_wait_for_a_kind_of_work_and_go_with_it(engine, api_client, db_session):
    # Roles narrow a kind of work: saved alone, the walk and the start would
    # have no kind to narrow and would drop them.
    refused = _refused(*await _patch(api_client, discipline=["software_engineering"]), "invalid_input")
    assert refused["details"] == {"field": "discipline", "reason": "no_track"}
    assert (await _status(api_client))["saved"] == []
    # Every role of a kind says nothing to narrow, so it stays allowed.
    _data(*await _patch(api_client, discipline=["all"]))

    _data(*await _patch(api_client, track=["management"]))
    narrowed = _data(*await _patch(api_client, discipline=["software_engineering"]))
    assert narrowed["draft"]["discipline"] == ["software_engineering"]
    # Taking the kind of work back takes its roles with it.
    cleared = _data(*await _patch(api_client, clear=["track"]))
    assert cleared["draft"]["discipline"] is None and "discipline" not in cleared["saved"]


async def test_a_role_no_saved_kind_of_work_reads_is_refused_naming_the_one_that_does(engine, api_client, db_session):
    """Product managers of every level, directors included, file under
    Product & Program. Saved under Management alone, the start would drop the
    role and the radar shown would promise product roles it never reads."""
    _data(*await _patch(api_client, track=["management"]))
    error = _refused(*await _patch(api_client, discipline=["product_management"]), "invalid_input")
    assert error["details"] == {
        "field": "discipline", "reason": "unfiled",
        "unfiled": [{"value": "product_management", "tracks": ["product_program"]}],
    }
    assert (await _draft(db_session)).discipline is None
    both = _data(*await _patch(
        api_client, track=["management", "product_program"], discipline=["product_management", "engineering_management"],
    ))
    assert both["draft"]["discipline"] == ["product_management", "engineering_management"]
    # Narrowing the kind of work again may not strand a role either.
    error = _refused(*await _patch(api_client, track=["management"]), "invalid_input")
    assert error["details"]["unfiled"] == [{"value": "product_management", "tracks": ["product_program"]}]
    # Every discipline is an answer for any kind of work.
    every = _data(*await _patch(api_client, track=["technical"], discipline=["all"]))
    assert every["draft"]["track"] == ["technical"] and every["draft"]["discipline"] == []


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


async def test_a_union_the_walk_offers_stands_for_its_member_countries(engine, api_client, db_session):
    saved = _data(*await _patch(api_client, places=["European Union"]))
    include = saved["draft"]["places"]["include"]
    assert {"france", "germany", "ireland"} <= set(include) and "united_kingdom" not in include
    assert len(include) == len(set(include))


async def test_the_eu_is_the_union_by_its_short_name_never_all_of_europe(engine, api_client, db_session):
    # "Remote anywhere in the EU" is said far more often than its full name.
    # Without the short name an assistant falls back to the Europe region,
    # which also lets in the UK and Switzerland.
    by_short_name = _data(*await _patch(api_client, places=["EU"]))["draft"]["places"]["include"]
    by_full_name = _data(*await _patch(api_client, places=["European Union"]))["draft"]["places"]["include"]
    assert set(by_short_name) == set(by_full_name) and len(by_short_name) == 27
    assert not {"europe", "united_kingdom", "switzerland"} & set(by_short_name)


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
    assert board["enabled_domain_groups"] == ["payments_fintech"]
    # The request the walk's Start sends for these answers, written out here
    # rather than built by the assistant's own mapper: saving it changes nothing.
    walk = {
        "enabled_role_groups": ["software_engineering"],
        "enabled_seniority_bands": [],
        "enabled_role_tracks": ["management"],
        "enabled_location_groups": ["london"],
        "excluded_location_groups": [],
        "enabled_domain_groups": ["payments_fintech"],
        "excluded_domain_groups": [],
        "role_answers": [{"track": "management", "roles": ["software_engineering"]}],
        "experience_stage": "director_plus",
        "target_stage": "director_plus",
    }
    again = await api_client.put("/api/settings", json=walk)
    assert again.status_code == 200
    assert (await api_client.get("/api/settings")).json() == board
    draft = await _draft(db_session)

    status = await _status(api_client)
    assert (status["state"], status["finished_by"], status["can_start"]) == ("finished", "assistant", False)
    assert draft.started_at is not None


async def test_setup_takes_any_pay_floor_profile_takes(engine, api_client, db_session):
    """A yearly base in won or yen runs to tens of millions. Setup's ceiling is
    Profile's, so a floor the person can save later in Profile is one they can
    give the assistant now; above it, the refusal names the limit."""
    won, yen = 80_000_000, 15_000_000
    profile = await api_client.put("/api/profile/pay-floor", json={"amount": won, "currency": "KRW"})
    assert profile.status_code == 200 and profile.json()["pay_floor"] == {"amount": won, "currency": "KRW"}
    assert (await api_client.delete("/api/profile/pay-floor")).status_code == 200

    saved = _data(*await _patch(api_client, pay_floor_amount=yen, pay_floor_currency="JPY"))
    assert saved["draft"]["pay_floor"] == {"amount": yen, "currency": "JPY"}
    saved = _data(*await _patch(api_client, pay_floor_amount=won, pay_floor_currency="krw"))
    assert saved["draft"]["pay_floor"] == {"amount": won, "currency": "KRW"}

    for amount, kind, limit in ((PAY_FLOOR_MAX + 1, "less_than_equal", PAY_FLOOR_MAX), (0, "greater_than", 0)):
        error = _refused(
            *await _patch(api_client, pay_floor_amount=amount, pay_floor_currency="KRW"), "invalid_input",
        )
        assert error["details"]["errors"] == [{"location": ["pay_floor_amount"], "type": kind, "limit": limit}]
    kept = (await _draft(db_session)).pay_floor
    assert kept is not None and (kept.amount, kept.currency) == (won, "KRW")

    await _deciding(api_client)
    _data(*await _start(api_client))
    db_session.expire_all()
    assert await get_pay_floor(db_session) == {"amount": won, "currency": "KRW"}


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


async def test_a_start_that_follows_companies_needs_the_switch_for_following(engine, api_client, db_session):
    """The radar may be set while following stays the person's: a start
    that would follow a company is refused, and one that follows none is not."""
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=["stripe"], company_set="listed"))
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, groups={"controlling_collection": "off"},
    ))
    await db_session.commit()
    error = _refused(*await _start(api_client, dry_run=True), "writes_disabled")
    assert error["details"]["group"] == "controlling_collection"
    _refused(*await _start(api_client), "writes_disabled")
    assert (await api_client.get("/api/profile")).json()["scope_configured"] is False
    assert not await _followed(db_session, WALLED)

    # Stripe is already followed on a new install, so the curated list follows nothing new.
    _data(*await _patch(api_client, company_set="well_known"))
    _data(*await _start(api_client))
    assert (await api_client.get("/api/profile")).json()["scope_configured"] is True


async def test_a_start_names_the_radar_the_person_said_yes_to(engine, api_client, db_session):
    await _deciding(api_client)
    shown = _data(*await _start(api_client, dry_run=True))
    _refused(*await _start(api_client, approved=False), "approval_required")
    # Another chat moves the radar to Paris before the yes.
    _data(*await _patch(api_client, places=["Paris"]))
    error = _refused(*await _start(api_client, if_revision=shown["revision"]), "revision_conflict")
    assert error["details"]["expected_revision"] == shown["revision"]
    assert (await api_client.get("/api/profile")).json()["scope_configured"] is False

    again = _data(*await _start(api_client, dry_run=True))
    assert again["revision"] != shown["revision"]
    _data(*await _start(api_client, if_revision=again["revision"]))
    board = (await api_client.get("/api/settings")).json()
    assert board["enabled_location_groups"] != ["london"]


async def test_the_same_answers_keep_the_same_revision(engine, api_client, db_session):
    await _deciding(api_client)
    first = (await _status(api_client))["revision"]
    _data(*await _patch(api_client, places=["London"], work_modes=["remote", "hybrid"]))
    _data(*await _patch(api_client, said_about="rules", said="No gambling companies, ever."))
    assert (await _status(api_client))["revision"] == first


class _Meet:
    """Holds each caller until `parties` have arrived, or until a session
    waits on a lock: two requests that can both get here meet, and one held
    back by a lock lets the other go on alone. Postgres's lock queue says
    which, never a timer (tests/barriers.py)."""

    def __init__(self, engine: AsyncEngine, parties: int = 2) -> None:
        self.engine, self.parties, self.arrived = engine, parties, 0
        self.all_here = asyncio.Event()

    async def __call__(self) -> None:
        self.arrived += 1
        if self.arrived >= self.parties:
            self.all_here.set()
            return
        meeting = asyncio.ensure_future(self.all_here.wait())
        try:
            await until_waiting(self.engine, meeting)
        finally:
            meeting.cancel()


async def test_two_chats_patching_at_once_both_keep_their_answer(engine, api_client, db_session, monkeypatch):
    meet = _Meet(db_session.bind)
    real = first_setup_ops.patched

    async def patched(session, draft, params, **kwargs):
        await meet()
        return await real(session, draft, params, **kwargs)

    monkeypatch.setattr(first_setup_ops, "patched", patched)
    one, two = await asyncio.gather(
        _patch(api_client, track=["management"]), _patch(api_client, places=["London"]),
    )
    _data(*one), _data(*two)
    draft = await _draft(db_session)
    assert draft.track == ["management"] and draft.places is not None and draft.places.include == ["london"]
    # Each Activity row lists the answer its own patch saved, and nothing the other chat saved.
    rows = (await db_session.scalars(
        select(AgentActivity).where(AgentActivity.operation == "radar.draft.patch")
    )).all()
    assert sorted(tuple(change["field"] for change in row.changes) for row in rows) == [("places",), ("track",)]


async def test_two_starts_at_once_set_the_radar_once(engine, api_client, db_session, monkeypatch):
    await _deciding(api_client)
    meet = _Meet(db_session.bind)
    real = first_setup_ops._named_needs

    async def named_needs(session, slugs, **kwargs):
        await meet()
        return await real(session, slugs, **kwargs)

    monkeypatch.setattr(first_setup_ops, "_named_needs", named_needs)
    answers = await asyncio.gather(_start(api_client), _start(api_client))
    codes = sorted("ok" if body["ok"] else body["error"]["code"] for _, body in answers)
    assert codes == ["ok", "setup_finished"]
    assert engine["first_scan"].count("first_scan") == 1


async def test_a_board_save_by_hand_waits_for_first_setups_lock(engine, api_client, db_session):
    """A save by hand takes the lock a start holds, so it never lands between
    a start's check and its write."""
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, class_=AsyncSession)
    async with factory() as holder:
        await holder.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": store.FIRST_SETUP_LOCK_KEY})
        save = asyncio.create_task(api_client.put("/api/settings", json={
            "enabled_role_groups": [], "enabled_seniority_bands": ["senior"], "enabled_location_groups": ["uk"],
        }))
        await until_waiting(db_session.bind, save)
        assert not save.done(), "the save ran while first setup held its lock"
        await holder.commit()
    assert (await save).status_code == 200


async def test_the_first_scan_is_asked_for_with_the_start_itself(engine, api_client, db_session, monkeypatch):
    """The request for the first scan commits with the start: work after the
    commit that fails leaves it asked for. A retry with the key replays the
    stored answer and asks for no second scan."""
    await _deciding(api_client)

    async def broken(_session, _promotion):
        raise RuntimeError("after the commit")

    monkeypatch.setattr(settings_routes, "after_board_scope", broken)
    _refused(*await _start(api_client, key="idk_setup_first_scan"), "internal_error")
    db_session.expire_all()
    asked = (await db_session.scalars(
        select(JobRequest).where(JobRequest.requested_by == scan_requests.FIRST_SCAN)
    )).all()
    assert len(asked) == 1
    replay = _data(*await _start(api_client, key="idk_setup_first_scan"))
    assert replay["first_scan"] is True
    db_session.expire_all()
    assert len((await db_session.scalars(
        select(JobRequest).where(JobRequest.requested_by == scan_requests.FIRST_SCAN)
    )).all()) == 1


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


async def test_the_save_that_completes_the_radar_answers_what_starting_would_do(engine, api_client, db_session):
    """The radar is shown for approval from the save's own answer: its
    preview is the dry run's, and a start bound to the save's revision is the
    radar the person saw. Before the radar can start there is no preview."""
    _data(*await _patch(api_client, track=["management"]))
    early = _data(*await _patch(api_client, level_now="senior", level_aim="director_plus"))
    assert early["can_start"] is False and early["preview"] is None

    saved = _data(*await _patch(
        api_client, places=["London"], work_modes=["all"], companies=[WALLED], company_set="listed",
    ))
    assert saved["can_start"] is True
    plan = _data(*await _start(api_client, dry_run=True))
    assert saved["preview"] == {
        "following": plan["following"], "named": plan["named"], "directory": plan["directory"],
        "agreements": plan["agreements"],
    }
    assert len(saved["preview"]["agreements"]) == 2 and saved["revision"] == plan["revision"]
    assert (await _status(api_client))["preview"] == saved["preview"]

    started = _data(*await _start(
        api_client, if_revision=saved["revision"], agreements=saved["preview"]["agreements"],
    ))
    assert started["started"] is True and started["following"] == saved["preview"]["following"]
    assert await _followed(db_session, WALLED)


async def test_a_saved_family_no_saved_track_reads_is_asked_again_not_started(engine, api_client, db_session):
    """A draft saved before families were checked (version 2 of the skill
    filed product leaders under Management) is caught on reading it, not
    only when the track or family is sent again."""
    await _deciding(api_client)
    draft = await _draft(db_session)
    await store.write(db_session, draft.model_copy(update={
        "track": ["management"], "discipline": ["product_management"],
    }))
    await db_session.commit()
    status = await _status(api_client)
    assert status["can_start"] is False and status["next"] == "discipline" and status["preview"] is None
    error = _refused(*await _start(api_client), "invalid_input")
    assert error["details"]["reason"] == "unfiled"
    assert error["details"]["unfiled"] == [{"value": "product_management", "tracks": ["product_program"]}]
    # Another answer still saves; the family is what is asked next.
    saved = _data(*await _patch(api_client, company_set="well_known"))
    assert saved["can_start"] is False and saved["next"] == "discipline"
    # Saving the track that reads it makes the radar ready again.
    ready = _data(*await _patch(api_client, track=["product_program"]))
    assert ready["can_start"] is True and ready["preview"] is not None


async def test_the_status_preview_writes_nothing_to_the_roster(engine, api_client, db_session):
    """`radar.status` is a read: the preview plans on the roster as stored,
    and leaves seeding the built-in companies to startup and the writes."""
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=[WALLED], company_set="listed"))
    statements: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        status = await _status(api_client)
    finally:
        event.remove(Engine, "before_cursor_execute", record)
    assert status["preview"] is not None and status["preview"]["agreements"]
    written = [statement for statement in statements
               if re.match(r"\s*(INSERT|UPDATE|DELETE) ", statement, re.IGNORECASE)
               and "tracked_compan" in statement]
    assert written == []
    # A patch that names a company, a write, still seeds them.
    statements.clear()
    event.listen(Engine, "before_cursor_execute", record)
    try:
        _data(*await _patch(api_client, companies=["stripe"]))
    finally:
        event.remove(Engine, "before_cursor_execute", record)
    assert any(re.match(r"\s*INSERT ", statement, re.IGNORECASE) and "tracked_compan" in statement
               for statement in statements)


async def test_the_preview_names_no_company_while_postings_are_not_shared(engine, api_client, db_session):
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    await _deciding(api_client)
    saved = _data(*await _patch(api_client, companies=[WALLED]))
    assert saved["preview"]["named"] == []
    # The agreement is the consent wording itself, so it stays.
    assert saved["preview"]["agreements"] == [agreement_text("Google DeepMind", walled=True, directed=False)]
    assert saved["draft"]["companies"]["named"] == []
    status = await _status(api_client)
    assert status["preview"]["named"] == [] and status["draft"]["companies"]["named"] == []


async def test_a_draft_names_no_company_before_the_radar_can_start_while_postings_are_not_shared(
    engine, api_client, db_session,
):
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    saved = _data(*await _patch(api_client, companies=[WALLED]))
    assert saved["preview"] is None and saved["draft"]["companies"]["named"] == []
    status = await _status(api_client)
    assert status["preview"] is None and status["draft"]["companies"]["named"] == []
    # The company is saved all the same.
    draft = await _draft(db_session)
    assert draft.companies is not None and draft.companies.named == [WALLED]


async def test_named_companies_are_left_out_of_the_answer_while_postings_are_not_shared(
    engine, api_client, db_session,
):
    """Public postings kept from assistants: the answer names no company,
    in `named` or in the draft, and the start still follows the one the
    person named, with its agreement. The agreement text names the company:
    it is the consent wording the person agrees to, word for word."""
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=[WALLED]))
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    expected = agreement_text("Google DeepMind", walled=True, directed=False)

    plan = _data(*await _start(api_client, dry_run=True))
    assert plan["named"] == [] and plan["agreements"] == [expected]
    assert plan["draft"]["companies"]["named"] == []
    started = _data(*await _start(api_client, agreements=[expected]))
    assert started["named"] == [] and started["started"] is True
    assert started["draft"]["companies"]["named"] == []
    assert await _followed(db_session, WALLED)


async def test_a_replayed_start_answers_under_the_sharing_the_person_has_now(engine, api_client, db_session):
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=["stripe"]))
    first = _data(*await _start(api_client, key="idk_setup_replay"))
    assert [item["slug"] for item in first["named"]] == ["stripe"]
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    replay = _data(*await _start(api_client, key="idk_setup_replay"))
    assert replay["started"] is True
    assert replay["named"] == [] and replay["draft"]["companies"]["named"] == []


async def test_a_set_records_the_agreement_text_the_person_was_shown(engine, api_client, db_session):
    """Naming every walled company of the list leaves the set needing only
    the directed sites' agreement once those are followed; the set's
    companies still record the text the person agreed to, not a text worked
    out after."""
    walled = ["google", "google-deepmind", "wise", "tsmc"]
    await _deciding(api_client)
    _data(*await _patch(api_client, companies=walled, company_set="listed"))
    plan = _data(*await _start(api_client, dry_run=True))
    set_text = plan["agreements"][0]
    assert set_text == set_agreement_text("listed", walled=True, directed=True)
    _data(*await _start(api_client, agreements=plan["agreements"]))
    db_session.expire_all()
    row = await db_session.scalar(select(TrackedCompany).where(TrackedCompany.slug == "salesforce"))
    assert row is not None and row.enabled and row.consent_text == set_text


async def test_a_named_slug_no_company_has_is_refused(engine, api_client, db_session):
    error = _refused(*await _patch(api_client, companies=["no-such-company-at-all"]), "invalid_input")
    assert error["details"]["unknown"] == ["no-such-company-at-all"]
    assert (await _draft(db_session)).companies is None


async def test_a_company_whose_site_cannot_be_read_is_refused_when_named(engine, api_client, db_session):
    """Meta is on the lists but its careers site cannot be read, so it can
    never be followed: naming it is refused at once, not at the start."""
    error = _refused(*await _patch(api_client, companies=["stripe", "meta"]), "invalid_input")
    assert error["details"]["unknown"] == ["meta"]
    assert (await _draft(db_session)).companies is None


async def test_companies_are_named_as_the_person_said_them(engine, api_client, db_session):
    """The assistant sends the names it heard and the patch finds each
    company, so naming one costs the person no lookup."""
    saved = _data(*await _patch(api_client, companies=["Google DeepMind", "stripe", "STRIPE"]))
    assert saved["draft"]["companies"]["named"] == [WALLED, "stripe"]


async def test_a_name_is_matched_against_every_company_not_the_first_few(engine, api_client, db_session):
    """The directory lists matches in its own order: "Ki" is a company there,
    after many whose names start with it, and two directory companies are
    named "Air". A name is matched against every company before any list is
    cut, so the first is saved and the second asked about."""
    saved = _data(*await _patch(api_client, companies=["Ki"]))
    assert saved["draft"]["companies"]["named"] == ["ki"]
    error = _refused(*await _patch(api_client, companies=["Air"]), "invalid_input")
    (asked,) = error["details"]["candidates"]
    assert {"air", "air-workable"} <= {company["slug"] for company in asked["companies"]}
    assert (await _draft(db_session)).companies.named == ["ki"]


async def test_a_name_that_only_starts_a_companys_name_is_asked_about_not_taken(engine, api_client, db_session):
    """"Strip" is not Stripe until the person says so: the patch refuses with
    Stripe as the candidate to ask about, and saves nothing."""
    error = _refused(*await _patch(api_client, company_set="listed", companies=["Strip"]), "invalid_input")
    assert error["details"]["unknown"] == ["Strip"]
    (asked,) = error["details"]["candidates"]
    assert asked["value"] == "Strip"
    assert {"slug": "stripe", "name": "Stripe"} in asked["companies"]
    assert (await _draft(db_session)).companies is None


async def test_a_name_refused_while_postings_are_not_shared_offers_no_company(engine, api_client, db_session):
    """Kept from assistants, a candidate the person did not name stays
    unnamed, as `companies.find` would refuse to name it; a name that is a
    company is still saved."""
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    error = _refused(*await _patch(api_client, company_set="listed", companies=["Strip"]), "invalid_input")
    assert error["details"] == {"field": "companies", "unknown": ["Strip"]}
    assert "stripe" not in json.dumps(error).casefold()
    assert (await _draft(db_session)).companies is None
    _data(*await _patch(api_client, companies=["Stripe"]))
    assert (await _draft(db_session)).companies.named == ["stripe"]


async def test_a_company_named_by_name_whose_site_cannot_be_read_has_no_candidate(engine, api_client, db_session):
    """Meta is the company the person named, and RoleBand cannot read it: the
    answer is that, not a company whose name merely contains "meta"."""
    error = _refused(*await _patch(api_client, companies=["Meta"]), "invalid_input")
    assert error["details"]["unknown"] == ["Meta"]
    assert error["details"]["candidates"] == [{"value": "Meta", "companies": []}]
    assert (await _draft(db_session)).companies is None


async def test_one_patch_carries_every_answer_a_message_gave(engine, api_client, db_session):
    """An assistant saves a whole answer in one call: everything the person
    said in one message lands together, and the answer is the status."""
    ready = _data(*await _patch(
        api_client, track=["management"], level_now="senior", level_aim="director_plus",
        places=["London"], work_modes=["all"], discipline=["all"], world=["ai_ml"],
        pay_floor_amount=250000, pay_floor_currency="usd", companies=["Google DeepMind"],
        company_set="well_known", said_about="targets", said="Only companies with a good name.",
    ))
    assert (ready["state"], ready["next"], ready["can_start"]) == ("ready", None, True)
    assert ready["draft"]["level"] == {"now": "senior", "aim": "director_plus"}
    assert ready["draft"]["pay_floor"] == {"amount": 250000, "currency": "USD"}
    assert ready["draft"]["companies"] == {"set": "well_known", "named": [WALLED]}
    assert ready["said"] == [{"about": "targets", "text": "Only companies with a good name."}]
    assert ready["revision"] == (await _status(api_client))["revision"]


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
        "started": False,
        "places_answered": True,
        "work_modes": ["remote", "hybrid"],
        "pay_answered": True,
        "companies_answered": True,
        "companies_named": ["stripe"],
        "said": [{"about": "situation", "text": "Left my last job in March."}],
    }
    _data(*await _start(api_client))
    response = await api_client.get(f"{PREFIX}/picks/status", headers=HOST)
    assert _data(response, response.json())["known"]["first_setup"]["started"] is True


async def test_top_picks_tells_a_question_left_open_from_one_answered(engine, api_client, db_session):
    """A place with nothing said about remote, hybrid or on-site leaves the
    place question open, and so does a companies question never asked; "any"
    work mode and a set with nobody named are answers."""
    _data(*await _patch(api_client, places=["London"]))
    response = await api_client.get(f"{PREFIX}/picks/status", headers=HOST)
    heard = _data(response, response.json())["known"]["first_setup"]
    assert (heard["started"], heard["places_answered"], heard["work_modes"]) == (False, False, None)
    assert (heard["companies_answered"], heard["companies_named"]) == (False, [])

    _data(*await _patch(api_client, work_modes=["all"], company_set="listed"))
    response = await api_client.get(f"{PREFIX}/picks/status", headers=HOST)
    heard = _data(response, response.json())["known"]["first_setup"]
    assert heard["places_answered"] is True and sorted(heard["work_modes"]) == ["hybrid", "onsite", "remote"]
    assert (heard["companies_answered"], heard["companies_named"]) == (True, [])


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


@pytest.mark.parametrize("name", place_examples())
async def test_every_place_the_skill_shows_is_saved_by_that_name(name, engine, api_client, db_session):
    assert place_examples(), "the skill names no example place"
    saved = _data(*await _patch(api_client, places=[name]))
    assert saved["draft"]["places"]["include"], name
