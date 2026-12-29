"""An assistant finds, follows and unfollows companies, as the Companies screen does.

Driven over the real agent router on a scratch database. Held here:

* `companies.find` finds companies the person does not follow yet, by a name
  or an alias, says which need an agreement, and never finds a hidden one;
* a follow starts the company's collection the way the screen's does (a row
  with its profile, the first scan, role discovery for a new row), and a
  second follow changes nothing;
* a walled or user-directed company is never followed on the assistant's word:
  without an agreement the answer is `approval_required` carrying the dialog's
  text, a different text is refused, and each refusal leaves the roster and
  the stored agreements exactly as they were. Only the exact text is recorded,
  as the dialog's English, and the Activity screen lists it;
* an unfollow pauses the row and keeps its agreement, so a later follow needs
  no second one;
* the person's switches refuse both writes, changing nothing.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update

from tests.factories import make_company, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.following import (
    COMPANIES_FIND,
    COMPANIES_FOLLOW,
    COMPANIES_UNFOLLOW,
    agreement_text,
)
from tracker.agents.operations.outcomes import EXIT_INPUT_REQUIRED, EXIT_REFUSED, outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api import job_requests, scan_requests
from tracker.api.agent_operations import PREFIX
from tracker.company_directory import directory_company
from tracker.company_store import ensure_builtins
from tracker.config import get_settings
from tracker.db.models import (
    AgentActivity,
    CompanyProfile,
    ProviderPressureState,
    ScrapeRun,
    ScrapeSourceRun,
    SyncScheduleState,
    TrackedCompany,
)
from tracker.source_policy import is_wall_consent
from tracker.workflows import schedule_plan, scheduler

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
WALLED = "google-deepmind"
DIRECTED = "nvidia"
#: A directory company: on no list RoleBand starts with, and on an open board.
PLAIN = "verkada"


@pytest_asyncio.fixture
async def engine(db_session, monkeypatch) -> dict[str, list]:
    """Agent reads and writes on, the built-ins seeded, and every scan a follow
    asks for recorded as well as stored."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await ensure_builtins(db_session)
    await db_session.commit()
    asked: dict[str, list] = {"first_scan": [], "role_discovery": []}
    real_ring = scan_requests.ring

    async def ring(session, *, requested_by):
        asked["first_scan"].append(requested_by)
        await real_ring(session, requested_by=requested_by)

    async def role_discovery(_session, slugs, *, max_list, requested_by):
        asked["role_discovery"].append(list(slugs))
        return True

    monkeypatch.setattr(scan_requests, "ring", ring)
    monkeypatch.setattr(job_requests, "ring_role_discovery", role_discovery)
    return asked


async def _find(api_client, query: str, **params: Any):
    response = await api_client.get(f"{PREFIX}/companies/find", params={"query": query, **params})
    return response, response.json()


async def _follow(api_client, slug: str, **body: Any):
    response = await api_client.post(f"{PREFIX}/companies/{slug}/follow", json=body)
    return response, response.json()


async def _unfollow(api_client, slug: str, **body: Any):
    response = await api_client.post(f"{PREFIX}/companies/{slug}/unfollow", json=body)
    return response, response.json()


def _data(response, body: dict) -> dict:
    assert response.status_code == 200 and body["ok"] is True, body
    return body["data"]


def _refused(response, body: dict, code: str) -> dict:
    assert body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    return body["error"]


async def _row(db_session, slug: str) -> TrackedCompany | None:
    db_session.expire_all()
    return await db_session.get(TrackedCompany, slug)


async def _roster(db_session) -> dict[str, tuple]:
    """Every row's follow and agreement, to show a refusal changed nothing."""
    db_session.expire_all()
    rows = (await db_session.scalars(select(TrackedCompany))).all()
    return {
        row.slug: (row.enabled, row.consent_fingerprint, row.consent_text, row.scan_on_schedule) for row in rows
    }


async def _changes(db_session, operation: str) -> list[AgentActivity]:
    db_session.expire_all()
    return list((await db_session.scalars(
        select(AgentActivity).where(AgentActivity.operation == operation, AgentActivity.kind == "change")
        .order_by(AgentActivity.id)
    )).all())


# --------------------------------------------------------------------------- #
# The agreement is the dialog's
# --------------------------------------------------------------------------- #


def _ftl(message: str) -> str:
    text = (DASHBOARD / "src" / "copy" / "en" / "companies.ftl").read_text(encoding="utf-8")
    found = re.search(rf"^{re.escape(message)} = (.+)$", text, re.MULTILINE)
    assert found, message
    return found.group(1).replace("{ $display }", "{display}")


def test_the_agreement_is_the_follow_dialogs_english_word_for_word():
    """`followCopy.agreementText` joins the title and the dialog's sentences
    with a blank line; the engine's text must be that string, or an agreement
    given to an assistant would say something other than one given in the app."""
    pinned = json.loads((DASHBOARD / "src" / "copy" / "pinned.en.json").read_text(encoding="utf-8"))
    title = _ftl("companies-follow-copy-follow").format(display="Acme")
    wall = pinned["spike-consent-wall"]
    directed = pinned["companies-follow-copy-scanned-at-your-direction"]
    choice = pinned["companies-follow-copy-by-following-you-choose-to"].replace("{$display}", "Acme")
    follow_copy = (DASHBOARD / "src" / "features" / "companies" / "followCopy.ts").read_text(encoding="utf-8")
    assert f'SITE_WALL_SENTENCE = "{wall}"' in follow_copy
    assert '.join("\\n\\n")' in follow_copy

    assert agreement_text("Acme", walled=True, directed=False) == "\n\n".join([title, wall, choice])
    assert agreement_text("Acme", walled=False, directed=True) == "\n\n".join([title, directed, choice])
    assert agreement_text("Acme", walled=True, directed=True) == "\n\n".join([title, wall, directed, choice])


# --------------------------------------------------------------------------- #
# companies.find
# --------------------------------------------------------------------------- #


async def test_find_answers_companies_not_followed_yet_by_name_or_alias(engine, api_client):
    response, body = await _find(api_client, "DeepMind")
    found = {company["slug"]: company for company in _data(response, body)["companies"]}
    assert found[WALLED] == {
        "slug": WALLED, "name": "Google DeepMind", "followed": False, "followable": True, "needs_agreement": True,
        "match": "alias", "open_roles": 0,
    }
    response, body = await _find(api_client, "ver kada")
    first = _data(response, body)["companies"][0]
    assert (first["slug"], first["needs_agreement"], first["followable"]) == (PLAIN, False, True)


async def test_find_never_answers_a_hidden_company(engine, api_client, db_session):
    row = await _row(db_session, "google")
    assert row is not None
    row.visible = False
    await db_session.commit()
    response, body = await _find(api_client, "google")
    slugs = {company["slug"] for company in _data(response, body)["companies"]}
    assert "google" not in slugs and WALLED in slugs


async def test_find_says_a_company_it_cannot_read_is_not_followable(engine, api_client):
    response, body = await _find(api_client, "tesla")
    tesla = next(company for company in _data(response, body)["companies"] if company["slug"] == "tesla")
    assert tesla["followable"] is False


async def test_find_says_a_company_found_by_its_board_is_followed(engine, api_client):
    """Fin is on Intercom's board: "intercom" finds it by the board alone,
    and the answer still says the person follows it."""
    response, body = await _find(api_client, "intercom")
    fin = next(company for company in _data(response, body)["companies"] if company["slug"] == "fin")
    assert (fin["followed"], fin["match"]) == (False, "board"), "a board address is never a name Fin goes by"
    _data(*await _follow(api_client, "fin"))
    response, body = await _find(api_client, "intercom")
    fin = next(company for company in _data(response, body)["companies"] if company["slug"] == "fin")
    assert (fin["followed"], fin["needs_agreement"], fin["match"]) == (True, False, "board")


async def test_find_refuses_a_one_letter_query(engine, api_client):
    response, body = await _find(api_client, "g")
    _refused(response, body, "invalid_input")


# --------------------------------------------------------------------------- #
# companies.follow
# --------------------------------------------------------------------------- #


async def test_a_follow_starts_collecting_as_the_screens_does(engine, api_client, db_session):
    assert await _row(db_session, PLAIN) is None
    response, body = await _follow(api_client, PLAIN)
    data = _data(response, body)
    assert data == {
        "slug": PLAIN, "name": "Verkada", "followed": True, "status": "followed", "first_scan": "now",
        "changed": True, "agreement": None, "readable": True, "next_actions": [],
        "undo": {"operation": "companies.unfollow", "arguments": {"company": PLAIN}},
    }
    row = await _row(db_session, PLAIN)
    assert row is not None and row.enabled
    assert await db_session.get(CompanyProfile, PLAIN) is not None
    assert engine["role_discovery"] == [[PLAIN]]
    assert engine["first_scan"] == [scan_requests.FIRST_SCAN]

    response, body = await _follow(api_client, PLAIN)
    again = _data(response, body)
    assert (again["status"], again["first_scan"], again["changed"], again["undo"]) == (
        "already_followed", "on_schedule", False, None,
    )
    assert engine["role_discovery"] == [[PLAIN]]
    assert engine["first_scan"] == [scan_requests.FIRST_SCAN], "a second follow asks for no scan"

    [first, again] = await _changes(db_session, COMPANIES_FOLLOW.id)
    # The name rides along: a screen that loaded its company names before
    # this follow does not know it yet.
    assert first.subject == {"topic": "company.followed", "company": PLAIN, "name": "Verkada"}
    assert first.action_group == "controlling_collection"
    assert again.subject == first.subject


async def test_a_walled_company_is_never_followed_on_the_assistants_word(engine, api_client, db_session):
    before = await _roster(db_session)
    response, body = await _follow(api_client, WALLED)
    error = _refused(response, body, "approval_required")
    assert outcome("approval_required").exit_status == EXIT_INPUT_REQUIRED
    expected = agreement_text("Google DeepMind", walled=True, directed=False)
    assert error["details"] == {"company": WALLED, "agreement": expected, "walled": True, "directed": False}
    assert error["next_actions"] == [
        {"operation": COMPANIES_FOLLOW.id, "arguments": {"company": WALLED, "agreement": expected}},
    ]
    assert await _roster(db_session) == before
    assert engine == {"first_scan": [], "role_discovery": []}
    assert await _changes(db_session, COMPANIES_FOLLOW.id) == []


@pytest.mark.parametrize("given", [
    "I agree.",
    agreement_text("Google DeepMind", walled=False, directed=True),
    agreement_text("Google", walled=True, directed=False),
], ids=["a-yes", "another-dialog", "another-company"])
async def test_an_agreement_to_other_words_is_refused_and_records_nothing(engine, api_client, db_session, given):
    before = await _roster(db_session)
    response, body = await _follow(api_client, WALLED, agreement=given)
    error = _refused(response, body, "invalid_input")
    assert error["details"]["agreement"] == agreement_text("Google DeepMind", walled=True, directed=False)
    assert await _roster(db_session) == before
    assert engine == {"first_scan": [], "role_discovery": []}


async def test_the_shown_agreement_is_recorded_and_kept_across_an_unfollow(engine, api_client, db_session):
    text = agreement_text("Google DeepMind", walled=True, directed=False)
    response, body = await _follow(api_client, WALLED, agreement=text)
    data = _data(response, body)
    assert (data["followed"], data["changed"], data["agreement"]) == (True, True, text)
    row = await _row(db_session, WALLED)
    assert row is not None and row.enabled
    assert (row.consent_text, row.consent_locale) == (text, "en")
    assert is_wall_consent(row.consent_fingerprint)
    [listed] = await _changes(db_session, COMPANIES_FOLLOW.id)
    assert listed.changes == [{"field": "agreement", "before": None, "after": text}]

    response, body = await _unfollow(api_client, WALLED)
    assert _data(response, body) == {
        "slug": WALLED, "name": "Google DeepMind", "followed": False, "changed": True,
        "undo": {"operation": "companies.follow", "arguments": {"company": WALLED}},
    }
    row = await _row(db_session, WALLED)
    assert row is not None and not row.enabled and row.consent_text == text

    # Agreed once: following again asks nothing and records nothing new.
    response, body = await _follow(api_client, WALLED)
    data = _data(response, body)
    assert (data["changed"], data["agreement"]) == (True, None)


async def test_a_directed_company_keeps_the_persons_scan_choice(engine, api_client, db_session):
    response, body = await _follow(api_client, DIRECTED)
    error = _refused(response, body, "approval_required")
    assert (error["details"]["walled"], error["details"]["directed"]) == (False, True)
    text = error["details"]["agreement"]
    stored = await _row(db_session, DIRECTED)
    assert stored is not None
    assert text == agreement_text(stored.display, walled=False, directed=True)

    response, body = await _follow(api_client, DIRECTED, agreement=text, scan_on_schedule=False)
    _data(response, body)
    row = await _row(db_session, DIRECTED)
    assert row is not None and row.enabled
    assert (row.consent_text, row.scan_on_schedule) == (text, False)

    # Agreed already: a later follow changes the choice only when it names one.
    response, body = await _follow(api_client, DIRECTED)
    assert _data(response, body)["changed"] is False
    row = await _row(db_session, DIRECTED)
    assert row is not None and row.scan_on_schedule is False

    response, body = await _follow(api_client, DIRECTED, scan_on_schedule=True)
    data = _data(response, body)
    assert (data["changed"], data["agreement"]) == (True, None)
    row = await _row(db_session, DIRECTED)
    assert row is not None and (row.scan_on_schedule, row.consent_text) == (True, text)

    response, body = await _follow(api_client, DIRECTED, scan_on_schedule=True)
    assert _data(response, body)["changed"] is False


async def test_only_a_directed_company_can_skip_the_schedule(engine, api_client, db_session):
    before = await _roster(db_session)
    text = agreement_text("Google DeepMind", walled=True, directed=False)
    response, body = await _follow(api_client, WALLED, agreement=text, scan_on_schedule=False)
    error = _refused(response, body, "invalid_input")
    assert error["details"] == {"field": "scan_on_schedule", "reason": "scanned_on_schedule"}
    assert await _roster(db_session) == before


async def test_a_company_no_one_can_follow_is_not_found(engine, api_client, db_session):
    before = await _roster(db_session)
    response, body = await _follow(api_client, "no-such-company")
    error = _refused(response, body, "not_found")
    assert error["next_actions"][0]["operation"] == COMPANIES_FIND.id
    hidden = await _row(db_session, "google")
    assert hidden is not None
    hidden.visible = False
    await db_session.commit()
    response, body = await _follow(api_client, "google")
    _refused(response, body, "not_found")
    before["google"] = (await _roster(db_session))["google"]
    assert await _roster(db_session) == before


async def test_a_company_whose_site_cannot_be_read_is_refused(engine, api_client, db_session):
    response, body = await _follow(api_client, "tesla")
    error = _refused(response, body, "invalid_input")
    assert error["details"]["reason"] == "not_followable"
    assert await _row(db_session, "tesla") is None


# --------------------------------------------------------------------------- #
# companies.unfollow
# --------------------------------------------------------------------------- #


async def test_an_unfollow_pauses_the_row_and_a_second_changes_nothing(engine, api_client, db_session):
    _data(*await _follow(api_client, PLAIN))
    response, body = await _unfollow(api_client, PLAIN)
    assert _data(response, body)["changed"] is True
    row = await _row(db_session, PLAIN)
    assert row is not None and not row.enabled
    response, body = await _unfollow(api_client, PLAIN)
    assert _data(response, body)["changed"] is False
    listed = await _changes(db_session, COMPANIES_UNFOLLOW.id)
    assert [entry.subject["topic"] for entry in listed] == ["company.unfollowed", "company.unfollowed"]


# --------------------------------------------------------------------------- #
# The person's switches
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("access", [
    AgentAccessConfig(enabled=True, allow_writes=False),
    AgentAccessConfig(enabled=True, allow_writes=True, groups={"controlling_collection": "off"}),
], ids=["writes-off", "collection-off"])
async def test_the_persons_switches_refuse_both_writes(engine, api_client, db_session, access):
    _data(*await _follow(api_client, PLAIN))
    await set_agent_access(db_session, access)
    await db_session.commit()
    before = await _roster(db_session)
    for response, body in (await _follow(api_client, WALLED), await _unfollow(api_client, PLAIN)):
        error = _refused(response, body, "writes_disabled")
        assert outcome("writes_disabled").exit_status == EXIT_REFUSED
        if access.groups:
            assert error["details"]["setting"] == "agent_access.groups.controlling_collection"
    assert await _roster(db_session) == before
    # Finding stays a read.
    _data(*await _find(api_client, "ver kada"))


# --------------------------------------------------------------------------- #
# Naming the right company, and what only the person changes
# --------------------------------------------------------------------------- #


async def test_meta_finds_meta_and_a_name_that_only_contains_it_is_never_a_match(engine, api_client, db_session):
    """A name that holds "Meta" is a candidate to ask about, never Meta."""
    db_session.add_all([
        make_company("blank-metal", "Blank Metal", enabled=False),
        make_company("kobold-metals", "KoBold Metals", enabled=False),
    ])
    db_session.add_all([make_job(f"meta{index}", company="meta") for index in range(2)])
    await db_session.commit()

    found = _data(*await _find(api_client, "Meta", limit=25))["companies"]

    assert (found[0]["slug"], found[0]["match"], found[0]["open_roles"]) == ("meta", "name", 2)
    by_slug = {company["slug"]: company for company in found}
    assert by_slug["blank-metal"]["match"] == by_slug["kobold-metals"]["match"] == "contains"
    exact = [company["slug"] for company in found if company["match"] in {"name", "alias"}]
    assert exact == ["meta"]


async def test_a_misheard_name_matches_no_company_exactly(engine, api_client):
    found = _data(*await _find(api_client, "and tropic"))["companies"]
    assert not [company for company in found if company["match"] in {"name", "alias"}]


async def test_a_routine_run_never_follows_or_unfollows(engine, api_client, db_session):
    _data(*await _follow(api_client, "stripe"))
    before, scans = await _roster(db_session), list(engine["first_scan"])

    for response, body in (
        await _follow(api_client, PLAIN, run="run_8f3k2a91c0de"),
        await _follow(api_client, WALLED, run="run_8f3k2a91c0de"),
        await _unfollow(api_client, "stripe", run="run_8f3k2a91c0de"),
    ):
        error = _refused(response, body, "needs_the_person")
        assert outcome("needs_the_person").exit_status == EXIT_INPUT_REQUIRED
        assert error["details"] == {"field": "run"}

    assert await _roster(db_session) == before
    assert engine["first_scan"] == scans, "a refused follow asks for no scan"


async def test_a_company_with_no_reader_is_followed_and_never_scanned(engine, api_client, db_session):
    db_session.add(make_company(
        "quiet-labs", "Quiet Labs", adapter=None, board_token=None, status="pending", enabled=False,
        careers_url="https://quietlabs.example.test/careers",
    ))
    await db_session.commit()

    data = _data(*await _follow(api_client, "quiet-labs"))

    assert (data["status"], data["first_scan"], data["readable"], data["followed"]) == (
        "needs_source", "when_readable", False, True,
    )
    assert [action["operation"] for action in data["next_actions"]] == [
        "sources.inspect", "recipes.validate", "recipes.draft.save",
    ]
    assert data["next_actions"][0]["arguments"] == {"url": "https://quietlabs.example.test/careers"}
    assert engine["first_scan"] == [] and engine["role_discovery"] == []


async def test_with_no_careers_address_reading_its_site_is_not_offered(engine, api_client, db_session):
    """`sources.inspect` reads a page it is given; with no address known there
    is nothing to hand it."""
    db_session.add(make_company(
        "unlisted-labs", "Unlisted Labs", adapter=None, board_token=None, status="pending", enabled=False,
        careers_url=None,
    ))
    await db_session.commit()

    data = _data(*await _follow(api_client, "unlisted-labs"))

    assert data["status"] == "needs_source"
    assert [action["operation"] for action in data["next_actions"]] == ["recipes.validate", "recipes.draft.save"]


async def test_a_company_read_only_when_asked_says_so_when_followed_again(engine, api_client, db_session):
    text = _refused(*await _follow(api_client, DIRECTED), "approval_required")["details"]["agreement"]

    first = _data(*await _follow(api_client, DIRECTED, agreement=text, scan_on_schedule=False))
    again = _data(*await _follow(api_client, DIRECTED))
    scheduled = _data(*await _follow(api_client, DIRECTED, scan_on_schedule=True))

    assert first["first_scan"] == "now"
    assert again["first_scan"] == "on_request", "never read on the schedule, only when the person asks"
    assert scheduled["first_scan"] == "on_schedule"


async def _read_everyone(scratch_scope, at: datetime) -> None:
    """A tick, then a whole-roster read of what it planned, finished at `at`:
    after it nothing is due until the plan's next run."""
    tick = await scheduler.plan_tick(at)
    async with scratch_scope() as session:
        run_id = await schedule_plan.start_run(
            session, kind=tick.plan_kind or schedule_plan.FULL, now=at, companies=len(tick.work), roster=tick.roster,
        )
        scan = ScrapeRun(started_at=at, status="ok")
        session.add(scan)
        await session.flush()
        for item in tick.work:
            session.add(ScrapeSourceRun(
                run_id=scan.id, binding_id=item.binding_id, company_slug=item.company_slug,
                provider_key=item.provider_key, scan_mode="reconcile", outcome="ok", started_at=at, finished_at=at,
            ))
        await session.execute(update(SyncScheduleState).values(
            last_outcome="ok", last_reconcile_at=at, last_discovery_at=at, manual_requested_at=None,
            next_reconcile_at=at + timedelta(hours=24), next_discovery_at=at + timedelta(hours=6),
        ))
        await schedule_plan.finish_run(session, run_id, now=at, outcome="ok")


async def _read_next(at: datetime) -> set[str]:
    return {item.company_slug for item in (await scheduler.plan_tick(at)).work}


async def _drained_next(at: datetime) -> set[str]:
    """The companies the tick at `at` reads in its first-scan drain, ahead of any planned run."""
    tick = await scheduler.plan_tick(at)
    return {item.company_slug for item in tick.work} if tick.plan_kind == schedule_plan.MANUAL else set()


async def test_now_means_a_read_starts_for_a_company_followed_again_after_its_reads(
    engine, api_client, db_session, scratch_scope,
):
    """A company read before and followed again is read with the rest, so the
    follow says so; only a company never read joins the first-scan drain."""
    first = _data(*await _follow(api_client, PLAIN))
    at = datetime.now(UTC)
    assert first["first_scan"] == "now"
    assert PLAIN in await _read_next(at), "a company never read is read at once"
    await _read_everyone(scratch_scope, at)
    assert await _read_next(at + timedelta(minutes=5)) == set(), "nothing is due until the plan's next run"
    _data(*await _unfollow(api_client, PLAIN))

    again = _data(*await _follow(api_client, PLAIN))

    assert PLAIN not in await _read_next(at + timedelta(minutes=6))
    assert again["first_scan"] == "on_schedule"


async def test_now_means_a_read_starts_for_a_directed_company_whose_source_is_paused(
    engine, api_client, db_session, scratch_scope,
):
    """The follow dialog's read is refused while the person's source is paused:
    the follow says it is read when they ask, as the screen says the read waits."""
    db_session.add(ProviderPressureState(pressure_key="workday", state="paused"))
    await db_session.commit()
    text = _refused(*await _follow(api_client, DIRECTED), "approval_required")["details"]["agreement"]

    data = _data(*await _follow(api_client, DIRECTED, agreement=text, scan_on_schedule=False))

    assert DIRECTED not in await _read_next(datetime.now(UTC))
    assert data["first_scan"] == "on_request"


async def test_now_means_a_read_starts_for_a_company_whose_source_is_cooling_down(
    engine, api_client, db_session, scratch_scope,
):
    """A provider that asked RoleBand to wait is read when its cooldown ends,
    with the rest, even for a company never read."""
    listed = directory_company(PLAIN)
    assert listed is not None
    db_session.add(ProviderPressureState(
        pressure_key=listed.adapter, state="blocked", cooldown_until=datetime.now(UTC) + timedelta(hours=12),
    ))
    await db_session.commit()

    data = _data(*await _follow(api_client, PLAIN))

    assert PLAIN not in await _read_next(datetime.now(UTC))
    assert data["first_scan"] == "on_schedule"


@pytest.mark.parametrize(("read_ago", "read_now"), [
    (timedelta(0), False),
    (timedelta(hours=23), False),
    (timedelta(hours=25), True),
])
async def test_now_means_a_read_starts_for_a_company_whose_schedule_follows_its_last_read(
    engine, api_client, db_session, scratch_scope, read_ago, read_now,
):
    """A binding read before that has no schedule row yet is given one whose
    deadline is that read plus a day's cadence: within the day it is read with
    the rest, past it the first-scan drain takes it at once."""
    _data(*await _follow(api_client, PLAIN))
    at = datetime.now(UTC) - read_ago
    await _read_everyone(scratch_scope, at)
    _data(*await _unfollow(api_client, PLAIN))
    async with scratch_scope() as session:
        binding = await scheduler.get_active_binding(session, PLAIN)
        assert binding is not None
        await session.execute(delete(SyncScheduleState).where(SyncScheduleState.binding_id == binding.id))

    again = _data(*await _follow(api_client, PLAIN))

    assert (PLAIN in await _drained_next(datetime.now(UTC))) is read_now
    assert again["first_scan"] == ("now" if read_now else "on_schedule")


async def test_now_is_never_said_while_the_scheduler_is_off(engine, api_client, db_session, monkeypatch):
    """With the scheduler off no tick reads anything, so no follow says a read starts now."""
    monkeypatch.setattr(get_settings(), "sync_scheduler_enabled", False)
    text = _refused(*await _follow(api_client, DIRECTED), "approval_required")["details"]["agreement"]

    plain = _data(*await _follow(api_client, PLAIN))
    directed = _data(*await _follow(api_client, DIRECTED, agreement=text, scan_on_schedule=False))

    assert await _read_next(datetime.now(UTC)) == set()
    assert plain["first_scan"] == "on_schedule"
    assert directed["first_scan"] == "on_request"


async def test_now_means_a_read_starts_for_a_followed_walled_company_once_the_person_agrees(
    engine, api_client, db_session, scratch_scope,
):
    """A walled company followed with no agreement is never read; the agreement
    lets the first-scan drain take it, though it was followed already."""
    text = _refused(*await _follow(api_client, WALLED), "approval_required")["details"]["agreement"]
    _data(*await _follow(api_client, WALLED, agreement=text))
    await db_session.execute(
        update(TrackedCompany).where(TrackedCompany.slug == WALLED).values(consent_fingerprint=None, consent_text=None)
    )
    await db_session.commit()
    assert WALLED not in await _read_next(datetime.now(UTC)), "never read without the agreement"
    _refused(*await _follow(api_client, WALLED), "approval_required")

    data = _data(*await _follow(api_client, WALLED, agreement=text))

    assert data["status"] == "already_followed"
    assert WALLED in await _drained_next(datetime.now(UTC))
    assert data["first_scan"] == "now"


async def test_a_read_is_refused_when_the_provider_a_company_is_declared_on_is_denied(db_session, monkeypatch):
    """A recipe for a named company keeps its declared provider's deny, so its
    read is refused; a company declared on no provider is not."""
    monkeypatch.setattr(get_settings(), "sync_policy_denied_providers", frozenset({"smartrecruiters_api"}))
    now = datetime.now(UTC)

    assert await scheduler.reads_wait(db_session, "recipe", now, company="wise") == "refused"
    assert await scheduler.reads_wait(db_session, "recipe", now, company="acme-added-by-url") is None


async def test_an_undo_puts_a_changed_scan_choice_back(engine, api_client, db_session):
    """A follow of a company already followed that changes only its scan
    choice is undone by the follow with the choice it had, never an unfollow."""
    text = _refused(*await _follow(api_client, DIRECTED), "approval_required")["details"]["agreement"]
    _data(*await _follow(api_client, DIRECTED, agreement=text, scan_on_schedule=False))

    changed = _data(*await _follow(api_client, DIRECTED, scan_on_schedule=True))
    unchanged = _data(*await _follow(api_client, DIRECTED, scan_on_schedule=True))

    assert changed["undo"] == {
        "operation": COMPANIES_FOLLOW.id, "arguments": {"company": DIRECTED, "scan_on_schedule": False},
    }
    assert unchanged["undo"] is None, "a follow that changed nothing has nothing to undo"
    arguments = dict(changed["undo"]["arguments"])
    back = _data(*await _follow(api_client, arguments.pop("company"), **arguments))
    assert back["changed"] is True
    row = await _row(db_session, DIRECTED)
    assert row is not None and (row.enabled, row.scan_on_schedule) == (True, False)


async def test_an_undo_takes_a_follow_back_and_keeps_the_agreement(engine, api_client, db_session):
    text = agreement_text("Google DeepMind", walled=True, directed=False)
    followed = _data(*await _follow(api_client, WALLED, agreement=text))

    undo = followed["undo"]
    response, body = await _unfollow(api_client, undo["arguments"]["company"])

    assert undo["operation"] == COMPANIES_UNFOLLOW.id
    assert _data(response, body)["changed"] is True
    row = await _row(db_session, WALLED)
    assert row is not None and not row.enabled and row.consent_text == text
