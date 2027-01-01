"""An assistant chooses the person's top picks: setup, a run of the judge, and what the person does next.

Every call goes through the agent routes, and every read-back opens a fresh
session. The workspace is two followed companies with four open roles that
differ in level and stated pay, a confirmed background and an active brief
whose pulls and rules the verdicts' reasons name.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.barriers import until_waiting
from tests.factories import make_company, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations import picks as picks_operations
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, MAX_BODY_BYTES, PREFIX
from tracker.api.routers.picks import PERSONAL_WRITES
from tracker.db.models import (
    AgentActivity,
    CandidateDocument,
    CommandReceipt,
    Favorite,
    Job,
    JobFeedback,
    JobLineage,
    JobPlaceSet,
    JobPlaceSetMember,
    PickBrief,
    PickDelivery,
    PickRun,
    PickVerdict,
    ScrapeRun,
    TrackedCompany,
)
from tracker.picks import background as background_store
from tracker.picks import brief as briefs
from tracker.picks import mode as picks_mode
from tracker.picks import runs as picks_runs
from tracker.picks import setup as setup_store
from tracker.picks.background import Reading
from tracker.picks.brief import Patch
from tracker.picks.health import ABANDONED_AFTER
from tracker.picks.lock import lock_picks
from tracker.picks.verdicts import REASON_MAX
from tracker.platform import agent_hosts
from tracker.settings_store import (
    get_top_picks_settings,
    set_enabled_locations,
    update_top_picks_settings,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

HOST = {"X-RoleBand-Host": "claude-code"}
_keys = iter(range(10_000))


def _key() -> str:
    return f"idk_picks_{next(_keys):06d}"


def _fresh(db_session) -> AsyncSession:
    return async_sessionmaker(db_session.bind, expire_on_commit=False)()


async def _read(api_client, path: str, **params):
    response = await api_client.get(f"{PREFIX}{path}", params=params, headers=HOST)
    return response, response.json()


async def _write(
    api_client, method: str, path: str, body: dict[str, Any], *, key: str | None = None, host: str = "claude-code",
):
    response = await api_client.request(
        method, f"{PREFIX}{path}", json=body, headers={IDEMPOTENCY_KEY_HEADER: key or _key(), "X-RoleBand-Host": host},
    )
    return response, response.json()


def _data(response, body: dict) -> dict:
    assert response.status_code == 200 and body["ok"] is True, body
    return body["data"]


def _refused(response, body: dict, code: str) -> dict:
    assert body["ok"] is False, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    return body["error"]


BRIEF = {
    "urgency": "not_looking",
    "baseline": {"title": "Senior Product Manager", "level": "senior", "employer": "Acme", "pay": 210_000},
    "rules": [{"text": "No on-call"}, {"text": "Base under 200,000", "check": {"form": "min_base", "amount": 200_000}}],
    "pulls": [{"text": "Owns a whole product", "weight": 3}, {"text": "A step up in level", "weight": 3}],
    "tradeoffs": [{"text": "Scope over pay when pay matches today"}],
    "targets": {"companies": ["Stripe"], "kinds": [], "avoid": []},
    "budget": 3,
}

STAFF_TEXT = "Own the pricing platform end to end. You will lead a team of six product managers."


@pytest_asyncio.fixture
async def workspace(db_session, scratch_scope) -> dict[str, Any]:
    """Four open roles on the Board, a confirmed background, an active brief
    (version 1) and the mode on since three days ago."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    now = datetime.now(UTC)
    seen = now - timedelta(hours=5)
    db_session.add_all([make_company("google", "Google"), make_company("stripe", "Stripe")])
    jobs = {
        "staff": make_job(
            "staff", title="Staff Product Manager, Pricing", first_seen=seen, last_seen=now, content_hash="h-staff",
            description_text=STAFF_TEXT, disclosed_base_min=240_000, disclosed_base_max=310_000,
            disclosed_currency="USD", disclosed_pay_basis="base", disclosed_pay_period="year",
            comp_base_median=987_654, comp_median=1_234_567,
        ),
        "principal": make_job(
            "principal", company="stripe", title="Principal Product Manager, Risk", level_band="principal",
            first_seen=seen, last_seen=now, content_hash="h-principal", description_text="Lead risk products.",
            comp_base_median=876_543,
        ),
        "lead": make_job(
            "lead", company="stripe", title="Group Product Manager, Billing", level_band="principal",
            first_seen=seen, last_seen=now, content_hash="h-lead", description_text="Lead billing.",
            comp_base_median=765_432,
        ),
        # States a base band that tops out under the brief's floor: the engine rules it out.
        "underpaid": make_job(
            "underpaid", title="Staff Product Manager, Ads", first_seen=seen, last_seen=now, content_hash="h-under",
            disclosed_base_min=150_000, disclosed_base_max=190_000, disclosed_currency="USD",
            disclosed_pay_basis="base", disclosed_pay_period="year",
        ),
    }
    db_session.add_all(jobs.values())
    await background_store.save_reading(
        db_session, Reading.model_validate({"current": {"title": "Senior Product Manager"}, "years": 9}),
        source="spoken", document_id=None, confirmed=True, host="claude-code", now=now,
    )
    await briefs.patch(db_session, Patch(
        parts=BRIEF, reason="Setup.", if_revision=0, summary="Not looking. Wants a whole product.", activate=True,
    ))
    await update_top_picks_settings(db_session, state="on", enabled_at=now - timedelta(days=3))
    await db_session.commit()
    return {"jobs": {key: job.id for key, job in jobs.items()}, "now": now}


def _reason(opening: str | None, rest: str, item: str = "p1") -> dict:
    return {"opening": opening, "rest": rest, "brief_item": item} if opening is not None else {
        "rest": rest, "brief_item": item,
    }


def _pick(job: int, reasons: list[dict] | None = None, **over) -> dict:
    return {
        "job": job, "verdict": "pick", "against_baseline": "better",
        "reasons": reasons if reasons is not None else [
            _reason("Staff level", ", one step above your Senior role today.", "p2"),
            _reason("240,000 to 310,000 base", ", above the 210,000 you hold.", "baseline"),
        ],
        **over,
    }


async def _begin(api_client, *, host: str = "claude-code", **body) -> dict:
    return _data(*await _write(api_client, "POST", "/picks/runs", body, host=host))


async def _next(api_client, *, host: str = "claude-code", **body):
    response = await api_client.post(f"{PREFIX}/picks/runs/next", json=body, headers={"X-RoleBand-Host": host})
    return response, response.json()


async def _deliveries(db_session) -> dict[tuple[str, int], Any]:
    async with _fresh(db_session) as session:
        records = (await session.scalars(select(PickDelivery))).all()
        return {(row.run_id, row.job_id): row.local_day for row in records}


@pytest.fixture
def picks_clock(monkeypatch):
    zone = ZoneInfo("Europe/Stockholm")
    monkeypatch.setenv("TZ", zone.key)
    clock = {"now": datetime.now(zone).replace(hour=14, minute=0, second=0, microsecond=0)}

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            at = clock["now"]
            return at.replace(tzinfo=None) if tz is None else at.astimezone(tz)

    # The app's mode switch and the run checks read the clock too, so a pause
    # stamps the same day and hour the run began in.
    for module in (picks_operations, picks_mode, picks_runs):
        monkeypatch.setattr(module, "datetime", _Clock)
    return clock


async def _decide(api_client, run: dict, verdicts: list[dict], *, key: str | None = None):
    return await _write(
        api_client, "POST", "/picks/verdicts",
        {"run": run["run"], "brief_version": run["brief"]["version"], "verdicts": verdicts}, key=key,
    )


async def _verdicts(db_session) -> list[PickVerdict]:
    async with _fresh(db_session) as session:
        return list((await session.scalars(select(PickVerdict).order_by(PickVerdict.id))).all())


async def _outcomes(api_client, run: dict, verdicts: list[dict]) -> dict[int, str | None]:
    """Each posting's refusal code, or None when its verdict was saved."""
    data = _data(*await _decide(api_client, run, verdicts))
    # One result for each posting sent, none twice and none left out.
    assert sorted(item["job"] for item in data["results"]) == sorted(verdict["job"] for verdict in verdicts)
    for item in data["results"]:
        assert (item["outcome"], item["refusal"] is None) in {("saved", True), ("refused", False)}, item
    return {item["job"]: item["refusal"] for item in data["results"]}


# --------------------------------------------------------------------------- #
# A whole run
# --------------------------------------------------------------------------- #


async def test_a_run_hands_out_the_roles_worth_judging_and_its_verdicts_are_read_back(api_client, db_session, workspace):
    jobs = workspace["jobs"]

    run = await _begin(api_client, model="claude-fable-5-2")

    assert {posting["job"] for posting in run["batch"]} == {jobs["staff"], jobs["principal"], jobs["lead"]}
    assert run["counts"] == {"waiting": 3, "ruled_out_by_rules": 1, "handed": 3, "held_back": 0}
    assert [posting["fit_rank"] for posting in run["batch"]] == [1, 2, 3]
    staff = next(posting for posting in run["batch"] if posting["job"] == jobs["staff"])
    assert (staff["company"], staff["level"], staff["text"]) == ("Google", "staff", STAFF_TEXT)
    assert staff["stated_pay"] == {
        "base_min": 240_000, "base_max": 310_000, "currency": "USD", "basis": "base", "period": "year",
    }
    assert staff["continue_with"] == [
        {"operation": "opportunities.get", "arguments": {"opportunity_id": jobs["staff"], "view": "detail"}},
    ]
    # The judge reads every rule. The engine applied the floor where a posting
    # states a base band; the two that state none name it, for the judge to read.
    assert run["brief"]["rules"] == [
        {"id": "r1", "text": "No on-call", "judged": True},
        {"id": "r2", "text": "Base under 200,000", "judged": False},
    ]
    assert run["brief"]["rules_applied_by_engine"] == ["r2"]
    assert {posting["job"]: posting["rules_to_read"] for posting in run["batch"]} == {
        jobs["staff"]: [], jobs["principal"]: ["r2"], jobs["lead"]: ["r2"],
    }
    assert run["budget"]["count"] == 3 and run["budget"]["per"] == "month"
    assert run["budget"]["per_month"] == 3 and run["budget"]["picks_this_period"] == 0

    decided = _data(*await _decide(api_client, run, [
        _pick(jobs["staff"]),
        {"job": jobs["principal"], "verdict": "near_miss", "against_baseline": "comparable",
         "reasons": [_reason("Leads risk products", ", but the posting names an on-call rotation.", "r1")]},
        {"job": jobs["lead"], "verdict": "pass", "pass_code": "not_better", "note": "Same scope as today."},
    ]))
    assert (decided["saved"], decided["refused"], decided["picks"]) == (3, 0, 1)

    finished = _data(*await _write(api_client, "POST", "/picks/runs/finish",
                                   {"run": run["run"], "outcome": "finished", "tokens": 41_200}))
    assert (finished["outcome"], finished["judged"], finished["picks"], finished["near_misses"]) == (
        "finished", 3, 1, 1,
    )

    picks = _data(*await _read(api_client, "/picks"))
    assert picks["count"] == 1
    assert picks["picks"][0]["job"] == jobs["staff"] and picks["picks"][0]["title"] == "Staff Product Manager, Pricing"
    assert picks["picks"][0]["reasons"][0] == {
        "opening": "Staff level", "rest": ", one step above your Senior role today.", "brief_item": "p2",
    }
    near = _data(*await _read(api_client, "/picks", view="near_misses"))
    assert [row["job"] for row in near["picks"]] == [jobs["principal"]]
    passed = _data(*await _read(api_client, "/picks", view="passed"))
    assert [(row["job"], row["pass_code"], row["note"]) for row in passed["picks"]] == [
        (jobs["lead"], "not_better", "Same scope as today."),
    ]
    async with _fresh(db_session) as session:
        stored = await session.get(PickRun, run["run"])
        assert (stored.host, stored.model, stored.outcome, stored.tokens) == (
            "claude-code", "claude-fable-5-2", "finished", 41_200,
        )

    # Every case is closed, so the next run is handed nothing.
    again = await _begin(api_client)
    assert again["batch"] == [] and again["counts"]["waiting"] == 0
    assert again["budget"]["picks_this_period"] == 1 and again["budget"]["picks"][0]["job"] == jobs["staff"]


async def test_a_run_larger_than_a_batch_is_read_on_with_next(api_client, workspace):
    run = await _begin(api_client, limit=2)

    assert run["count"] == 2 and run["next_cursor"] == 2
    assert run["continue_with"] == [{"operation": "picks.next", "arguments": {"run": run["run"], "cursor": 2}}]

    rest = _data(*await _next(api_client, run=run["run"], cursor=2))
    assert rest["count"] == 1 and rest["next_cursor"] is None and rest["batch"][0]["fit_rank"] == 3
    assert {posting["job"] for posting in (*run["batch"], *rest["batch"])} == {
        workspace["jobs"]["staff"], workspace["jobs"]["principal"], workspace["jobs"]["lead"],
    }
    _refused(*await _next(api_client, run="run_000000000000", cursor=0), "not_found")


async def test_paging_needs_write_access_and_get_cannot_hand_out_a_batch(api_client, db_session, workspace):
    run = await _begin(api_client, limit=1)
    body = {"run": run["run"], "cursor": run["next_cursor"]}
    response = await api_client.get(f"{PREFIX}/picks/runs/next", params=body, headers=HOST)
    assert response.status_code == 404
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await db_session.commit()
    _refused(*await _next(api_client, **body), "writes_disabled")
    assert set(await _deliveries(db_session)) == {(run["run"], run["batch"][0]["job"])}


# --------------------------------------------------------------------------- #
# What a verdict must be
# --------------------------------------------------------------------------- #


async def test_decide_answers_with_the_ceiling_as_it_stands_once_its_own_picks_are_in(api_client, workspace):
    """A run of several batches judges against the count `decide` hands back,
    not the one `begin` gave: the second batch would otherwise read a ceiling
    the first has already spent, and measure against a stale weakest pick."""
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    assert run["budget"]["picks_this_period"] == 0, "nothing picked yet this period"

    first = _data(*await _decide(api_client, run, [_pick(jobs["staff"])]))
    second = _data(*await _decide(api_client, run, [_pick(jobs["principal"])], key="a-second-batch"))

    assert first["budget"]["picks_this_period"] == 1, "its own pick counts"
    assert second["budget"]["picks_this_period"] == 2
    assert second["budget"]["count"] == run["budget"]["count"], "the ceiling itself is unchanged"
    # The count alone. This operation's receipt outlives Remove, so an answer
    # that carried the picks would leave the person's own words behind in it.
    assert "picks" not in second["budget"]
    assert "210,000" not in str(second), "nothing here quotes the person"


async def test_a_pick_with_one_reason_is_refused_and_the_rest_of_the_batch_is_saved(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)

    data = _data(*await _decide(api_client, run, [
        _pick(jobs["staff"], [_reason("Staff level", ", one step above your Senior role today.", "p2")]),
        _pick(jobs["principal"]),
    ]))

    assert [(item["job"], item["outcome"], item["refusal"]) for item in data["results"]] == [
        (jobs["staff"], "refused", "incomplete"), (jobs["principal"], "saved", None),
    ]
    assert [row.job_id for row in await _verdicts(db_session)] == [jobs["principal"]], "the refused item left no row"
    # The same posting, now with two reasons, is saved: the refusal closed nothing.
    assert await _outcomes(api_client, run, [_pick(jobs["staff"])]) == {jobs["staff"]: None}


async def test_a_pick_takes_two_to_four_reasons(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    fact = _reason("Owns pricing", " end to end.")

    assert await _outcomes(api_client, run, [
        _pick(jobs["staff"], [fact] * 5), _pick(jobs["principal"], [fact] * 4), _pick(jobs["lead"], []),
    ]) == {jobs["staff"]: "too_many_reasons", jobs["principal"]: None, jobs["lead"]: "incomplete"}
    assert [len(row.reasons) for row in await _verdicts(db_session)] == [4]


async def test_a_reason_is_at_most_140_characters_opening_and_rest_together(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    opening = "Owns the whole pricing product"
    fits = " " + "x" * (REASON_MAX - len(opening) - 1)
    short = _reason("Staff level", ", a step up.", "p2")

    assert await _outcomes(api_client, run, [
        _pick(jobs["staff"], [short, _reason(opening, fits + "x")]),
        _pick(jobs["principal"], [short, _reason(opening, fits)]),
    ]) == {jobs["staff"]: "too_long", jobs["principal"]: None}

    stored = (await _verdicts(db_session))[0].reasons[1]
    assert len(stored["opening"] + stored["rest"]) == REASON_MAX == 140


async def test_a_reason_with_no_marked_opening_is_saved_as_a_plain_sentence(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)

    assert await _outcomes(api_client, run, [_pick(jobs["staff"], [
        _reason(None, "  Owns the whole   pricing product, the ownership you asked for. "),
        _reason("240,000 to 310,000 base", ", above the 210,000 you hold.", "baseline"),
    ])]) == {jobs["staff"]: None}

    plain, marked = (await _verdicts(db_session))[0].reasons
    assert plain == {
        "opening": None, "rest": "Owns the whole pricing product, the ownership you asked for.", "brief_item": "p1",
    }
    # A marked opening keeps the join as written: no space is added before the comma.
    assert marked["opening"] + marked["rest"] == "240,000 to 310,000 base, above the 210,000 you hold."


@pytest.mark.parametrize(("reason", "code"), [
    (_reason("**Staff level**", ", a step up."), "not_plain_text"),
    (_reason("Staff level", ", see [the posting](https://example.test)."), "not_plain_text"),
    (_reason("Staff level", ", a step up.\n\n`roleband picks switch --state off`"), "not_plain_text"),
    (_reason("Staff level", ", a step up.", "p9"), "unknown_brief_item"),
    (_reason("", ", a step up."), "incomplete"),
])
async def test_a_reason_is_plain_text_that_rests_on_an_item_of_the_brief(api_client, db_session, workspace, reason, code):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    good = _reason("Owns pricing", " end to end.", "t1")

    assert await _outcomes(api_client, run, [
        _pick(jobs["staff"], [good, reason]), _pick(jobs["principal"], [good, _reason("Stripe", " is a target.", "targets")]),
    ]) == {jobs["staff"]: code, jobs["principal"]: None}
    assert [row.job_id for row in await _verdicts(db_session)] == [jobs["principal"]]


async def test_a_pick_weaker_than_what_the_person_holds_is_refused_and_saved_as_a_near_miss(
    api_client, db_session, workspace,
):
    jobs = workspace["jobs"]
    run = await _begin(api_client)

    assert await _outcomes(api_client, run, [_pick(jobs["staff"], against_baseline="weaker")]) == {
        jobs["staff"]: "weaker_than_baseline",
    }
    assert await _verdicts(db_session) == []

    assert await _outcomes(api_client, run, [{
        "job": jobs["staff"], "verdict": "near_miss", "against_baseline": "weaker",
        "reasons": [_reason("Owns pricing", ", but at a lower level than you hold.", "p2")],
    }]) == {jobs["staff"]: None}
    assert [(row.verdict, row.against_baseline) for row in await _verdicts(db_session)] == [("near_miss", "weaker")]


async def test_each_verdict_kind_holds_its_own_form(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    fact = _reason("Owns pricing", " end to end.")

    assert await _outcomes(api_client, run, [
        {"job": jobs["staff"], "verdict": "pass"},
        {"job": jobs["principal"], "verdict": "pass", "pass_code": "hard_rule", "reasons": [fact]},
        {"job": jobs["lead"], "verdict": "near_miss", "against_baseline": "better", "reasons": [fact, fact]},
    ]) == {jobs["staff"]: "incomplete", jobs["principal"]: "not_for_a_pass", jobs["lead"]: "too_many_reasons"}
    assert await _outcomes(api_client, run, [
        {"job": jobs["staff"], "verdict": "pick", "reasons": [fact, fact]},
        {"job": jobs["principal"], "verdict": "pass", "pass_code": "hard_rule", "note": "x" * 201},
    ]) == {jobs["staff"]: "incomplete", jobs["principal"]: "too_long"}
    assert await _verdicts(db_session) == []


async def test_a_posting_given_twice_in_one_call_or_a_shape_outside_the_schema_fails_the_call(api_client, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)

    _refused(*await _decide(api_client, run, [_pick(jobs["staff"]), _pick(jobs["staff"])]), "invalid_input")
    _refused(*await _decide(api_client, run, [{**_pick(jobs["staff"]), "catch": "Three days in the office."}]),
             "invalid_input")
    _refused(*await _decide(api_client, run, [{**_pick(jobs["staff"]), "verdict": "maybe"}]), "invalid_input")


# --------------------------------------------------------------------------- #
# Reruns, and a run that no longer matches the world
# --------------------------------------------------------------------------- #


async def test_a_replay_under_the_same_key_saves_nothing_twice_and_a_new_key_is_a_judged_case(
    api_client, db_session, workspace,
):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    key = _key()

    first_response, first = await _decide(api_client, run, [_pick(jobs["staff"])], key=key)
    replay_response, replay = await _decide(api_client, run, [_pick(jobs["staff"])], key=key)

    assert _data(first_response, first) == _data(replay_response, replay)
    assert (first["meta"]["replayed"], replay["meta"]["replayed"]) == (False, True)
    assert len(await _verdicts(db_session)) == 1
    async with _fresh(db_session) as session:
        listed = await session.scalar(
            select(func.count()).select_from(AgentActivity).where(AgentActivity.operation == "picks.decide")
        )
    assert listed == 1, "a replay changed nothing and lists nothing"

    page = _data(*await _next(api_client, run=run["run"], cursor=0))
    assert jobs["staff"] not in {posting["job"] for posting in page["batch"]}
    assert await _outcomes(api_client, run, [_pick(jobs["staff"])]) == {jobs["staff"]: "already_judged"}
    assert len(await _verdicts(db_session)) == 1
    # The same key with another request is a conflict, never a second write.
    _refused(*await _decide(api_client, run, [_pick(jobs["principal"])], key=key), "idempotency_conflict")


async def test_beginning_again_under_the_same_key_answers_the_same_run(api_client, db_session, workspace):
    key = _key()

    first = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key))
    again = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key))

    assert again["run"] == first["run"] and again["batch"] == first["batch"]
    assert first["counts"]["handed"] == first["count"] == 1
    assert set(await _deliveries(db_session)) == {(first["run"], posting["job"]) for posting in first["batch"]}
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickRun)) == 1


@pytest.mark.parametrize("change", ["closed", "dismissed", "sibling_dismissed", "scope", "hidden", "hard_rule"])
async def test_a_posting_that_leaves_the_live_queue_is_skipped_and_refused(api_client, db_session, workspace, change):
    staff, lead, principal = (workspace["jobs"][name] for name in ("staff", "lead", "principal"))
    now = workspace["now"]
    await db_session.execute(update(Job).where(Job.id == lead).values(first_seen=now - timedelta(hours=1)))
    await db_session.execute(update(Job).where(Job.id == staff).values(first_seen=now - timedelta(hours=2)))
    dismissed = staff
    if change == "sibling_dismissed":
        sibling = make_job(
            "staff-nyc", title="Staff Product Manager, Pricing", content_hash="h-staff-nyc",
            first_seen=now - timedelta(hours=1), locations=["New York, NY, USA"], location_groups=["nyc"],
        )
        place_set = JobPlaceSet(company="google", title="staff product manager pricing", text_hash="0" * 32,
                                size=2, places=["Mountain View, CA, USA", "New York, NY, USA"], rule_version="t1")
        db_session.add_all([sibling, place_set])
        await db_session.flush()
        db_session.add_all([JobPlaceSetMember(job_id=job, set_id=place_set.id, status="auto")
                            for job in (staff, sibling.id)])
        dismissed = sibling.id
    await db_session.commit()

    run = await _begin(api_client, limit=1)
    assert run["batch"][0]["job"] == lead and run["next_cursor"] == 1
    page = {"run": run["run"], "cursor": run["next_cursor"]}
    before = _data(*await _next(api_client, **page))
    assert [(row["job"], row["fit_rank"]) for row in before["batch"]] == [(staff, 2), (principal, 3)]

    if change in {"dismissed", "sibling_dismissed"}:
        response = await api_client.put(f"/api/jobs/{dismissed}/feedback", json={"verdict": "dismissed"})
        assert response.status_code == 200
    else:
        async with _fresh(db_session) as session:
            if change == "hidden":
                await session.execute(update(TrackedCompany).where(TrackedCompany.slug == "google").values(visible=False))
            else:
                metadata = {
                    # A level the top picks scope does not hold (the Board's
                    # `in_scope` is not the feed's: test_picks_scope.py).
                    "closed": {"status": "closed"}, "scope": {"level_band": "entry"},
                    "hard_rule": {"disclosed_base_min": 150_000, "disclosed_base_max": 190_000},
                }
                await session.execute(update(Job).where(Job.id == staff).values(**metadata[change]))
            await session.commit()
    async with _fresh(db_session) as session:
        assert await session.scalar(select(Job.content_hash).where(Job.id == staff)) == "h-staff"

    after = _data(*await _next(api_client, **page))
    assert (after["batch"], after["count"], after["next_cursor"]) == ([before["batch"][1]], 1, None)
    assert await _outcomes(api_client, run, [_pick(staff), _pick(principal)]) == {
        staff: "posting_ineligible", principal: None,
    }
    assert [row.job_id for row in await _verdicts(db_session)] == [principal]


async def test_an_empty_window_advances_and_a_begin_replay_keeps_its_original_cursor(api_client, db_session, workspace):
    request, key = {"limit": 1}, _key()
    first = _data(*await _write(api_client, "POST", "/picks/runs", request, key=key))
    run, initial_cursor = first["run"], first["next_cursor"]
    middle = _data(*await _next(api_client, run=run, cursor=initial_cursor, limit=1))
    for posting in (first["batch"][0], middle["batch"][0]):
        response = await api_client.put(f"/api/jobs/{posting['job']}/feedback", json={"verdict": "dismissed"})
        assert response.status_code == 200

    response, body = await _write(api_client, "POST", "/picks/runs", request, key=key)
    assert body["meta"]["replayed"] is True
    assert _data(response, body) == {**first, "batch": [], "count": 0}
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickRun)) == 1
        stored = await session.scalar(select(CommandReceipt.result).where(CommandReceipt.idempotency_key == key))
        assert stored == first

    skipped = _data(*await _next(api_client, run=run, cursor=initial_cursor, limit=1))
    assert (skipped["batch"], skipped["count"], skipped["next_cursor"]) == ([], 0, 2)
    assert skipped["continue_with"] == [{"operation": "picks.next", "arguments": {"run": run, "cursor": 2}}]
    final = _data(*await _next(api_client, run=run, cursor=skipped["next_cursor"], limit=1))
    assert (final["count"], final["batch"][0]["fit_rank"], final["next_cursor"]) == (1, 3, None)
    still_eligible = final["batch"][0]["job"]
    assert await _outcomes(api_client, first, [_pick(still_eligible)]) == {still_eligible: None}


async def test_a_trial_still_takes_judged_roles_but_skips_roles_that_leave_the_radar(api_client, db_session, workspace):
    staff, lead = (workspace["jobs"][name] for name in ("staff", "lead"))
    routine = await _begin(api_client)
    assert await _outcomes(api_client, routine, [_pick(staff)]) == {staff: None}
    trial = await _begin(api_client, trial=True)
    assert {staff, lead} <= {posting["job"] for posting in trial["batch"]}
    response = await api_client.put(f"/api/jobs/{lead}/feedback", json={"verdict": "dismissed"})
    assert response.status_code == 200

    page = _data(*await _next(api_client, run=trial["run"], cursor=0))
    assert page["batch"] == [posting for posting in trial["batch"] if posting["job"] != lead]
    assert await _outcomes(api_client, trial, [_pick(staff), _pick(lead)]) == {staff: None, lead: "posting_ineligible"}
    assert [(row.job_id, row.trial) for row in await _verdicts(db_session)] == [(staff, False), (staff, True)]


@pytest.mark.parametrize("group", ["duplicate_stack", "place_set"])
async def test_a_new_representative_outside_the_run_can_displace_a_queued_member(api_client, db_session, workspace, group):
    staff = workspace["jobs"]["staff"]
    run = await _begin(api_client)
    assert staff in {posting["job"] for posting in run["batch"]}
    async with _fresh(db_session) as session:
        peer = make_job(
            "staff-nyc", title="Staff Product Manager, Pricing", content_hash="h-staff-nyc",
            first_seen=workspace["now"] - timedelta(days=1), locations=["New York, NY, USA"],
            location_groups=["new_york"],
        )
        session.add(peer)
        await session.flush()
        if group == "duplicate_stack":
            lineage = JobLineage(company="google", root_job_id=staff, size=2, open_members=2,
                                 first_seen=peer.first_seen, last_seen=workspace["now"])
            session.add(lineage)
            await session.flush()
            peer.lineage_id, peer.lineage_seq, peer.lineage_role = lineage.id, 2, "duplicate"
            await session.execute(update(Job).where(Job.id == staff).values(
                lineage_id=lineage.id, lineage_seq=1, lineage_role="original",
            ))
        else:
            place_set = JobPlaceSet(company="google", title="staff product manager pricing", text_hash="0" * 32,
                                    size=2, places=["Mountain View, CA, USA", "New York, NY, USA"], rule_version="t1")
            session.add(place_set)
            await session.flush()
            session.add_all([JobPlaceSetMember(job_id=job, set_id=place_set.id, status="auto")
                             for job in (staff, peer.id)])
        await session.commit()

    page = _data(*await _next(api_client, run=run["run"], cursor=0))
    assert page["batch"] == [posting for posting in run["batch"] if posting["job"] != staff]
    assert await _outcomes(api_client, run, [_pick(staff), _pick(peer.id)]) == {
        staff: "posting_ineligible", peer.id: "not_in_run",
    }


async def test_a_posting_outside_the_run_or_changed_since_it_began_is_refused(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["staff"]).values(content_hash="h-staff-rewritten"))
        await session.commit()

    page = _data(*await _next(api_client, run=run["run"], cursor=0))
    assert page["batch"] == [posting for posting in run["batch"] if posting["job"] != jobs["staff"]]
    assert await _outcomes(api_client, run, [
        _pick(jobs["staff"]), _pick(jobs["underpaid"]), _pick(987_654), _pick(jobs["principal"]),
    ]) == {
        jobs["staff"]: "posting_changed", jobs["underpaid"]: "not_in_run", 987_654: "not_in_run",
        jobs["principal"]: None,
    }
    # The rewritten posting is a new case: the next run hands it out again.
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))
    assert jobs["staff"] in {posting["job"] for posting in (await _begin(api_client))["batch"]}


async def test_a_brief_changed_during_a_run_refuses_its_verdicts(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    _data(*await _write(api_client, "PATCH", "/brief", {"if_revision": 1, "reason": "They now want remote.",
                                                         "pulls": [{"text": "Remote first", "weight": 3}]}))

    assert await _outcomes(api_client, run, [_pick(jobs["staff"])]) == {jobs["staff"]: "brief_changed"}
    assert await _verdicts(db_session) == []
    # A verdict that names another version than the run's is a malformed call, not a refused item.
    _refused(*await _write(api_client, "POST", "/picks/verdicts", {
        "run": run["run"], "brief_version": 2, "verdicts": [_pick(jobs["staff"])],
    }), "invalid_input")


async def test_a_stale_run_cannot_hand_out_more_postings_or_use_the_remaining_daily_slot(
    api_client, db_session, workspace, picks_clock,
):
    picks_clock["now"] = datetime.now(UTC)
    await update_top_picks_settings(db_session, daily_cap=2)
    await db_session.commit()
    key = _key()
    run = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key))
    assert run["count"] == 1 and run["next_cursor"] == 1
    changed = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "target": "active", "run": run["run"],
        "reason": "They saved a role with broad ownership.",
        "pulls": [{"text": "Owns a whole product", "weight": 3}],
    }))
    assert changed["version"] != run["brief"]["version"]

    for answer in (
        await _next(api_client, run=run["run"], cursor=run["next_cursor"]),
        await _next(api_client, run=run["run"], cursor=0, limit=1),
        await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key),
    ):
        assert _refused(*answer, "invalid_input")["details"]["reason"] == "brief_changed"
    assert set(await _deliveries(db_session)) == {(run["run"], run["batch"][0]["job"])}

    stopped = _data(*await _write(api_client, "POST", "/picks/runs/finish", {
        "run": run["run"], "outcome": "stopped", "note": "The active brief changed.",
    }))
    assert (stopped["outcome"], stopped["judged"]) == ("stopped", 0)
    replacement = await _begin(api_client)
    assert replacement["brief"]["version"] == changed["version"]
    assert replacement["count"] == 1
    handed = replacement["batch"][0]["job"]
    assert await _outcomes(api_client, replacement, [
        {"job": handed, "verdict": "pass", "pass_code": "not_better"},
    ]) == {handed: None}


async def test_paging_rechecks_the_brief_after_waiting_for_the_picks_lock(api_client, db_session, workspace):
    run = await _begin(api_client, limit=1)
    assert run["next_cursor"] == 1
    async with _fresh(db_session) as holder:
        await lock_picks(holder)
        task = asyncio.create_task(_next(api_client, run=run["run"], cursor=run["next_cursor"]))
        await until_waiting(db_session.bind, task)
        await briefs.patch(holder, Patch(
            parts={"pulls": [{"text": "Owns payments"}]}, reason="They want to stay in payments.",
            if_revision=1, target="active",
        ))
        await holder.commit()
    assert _refused(*await task, "invalid_input")["details"]["reason"] == "brief_changed"
    assert len(await _deliveries(db_session)) == 1


async def test_a_closed_or_unknown_run_takes_no_verdict(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    _refused(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "stopped"}),
             "invalid_input")
    stopped = _data(*await _write(api_client, "POST", "/picks/runs/finish", {
        "run": run["run"], "outcome": "stopped", "note": "The plan's limit was reached.",
    }))
    assert (stopped["outcome"], stopped["note"]) == ("stopped", "The plan's limit was reached.")

    error = _refused(*await _decide(api_client, run, [_pick(jobs["staff"])]), "invalid_input")
    assert error["details"]["reason"] == "run_closed"
    _refused(*await _decide(api_client, {**run, "run": "run_000000000000"}, [_pick(jobs["staff"])]), "not_found")
    assert await _verdicts(db_session) == []

    status = _data(*await _read(api_client, "/picks/status"))
    assert status["routine"]["health"] == "stopped_early"
    assert status["routine"]["last_run"]["note"] == "The plan's limit was reached."


async def test_a_run_open_past_the_bound_reads_as_abandoned_and_takes_no_work(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client, limit=1)
    await db_session.execute(update(PickRun).where(PickRun.id == run["run"]).values(
        started_at=datetime.now(UTC) - ABANDONED_AFTER - timedelta(minutes=1),
    ))
    await db_session.commit()

    for answer in (
        await _next(api_client, run=run["run"], cursor=1),
        await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}),
        await _decide(api_client, run, [_pick(jobs["staff"])]),
        await _write(api_client, "PATCH", "/brief", {
            "if_revision": 1, "reason": "A pull.", "run": run["run"], "pulls": [{"text": "Payments"}],
        }),
    ):
        assert _refused(*answer, "invalid_input")["details"]["reason"] == "run_closed"
    assert await _verdicts(db_session) == []
    assert _data(*await _read(api_client, "/picks/status"))["routine"]["health"] == "stopped_early"
    # A run begun since and still open says nothing yet of how it will end.
    await _begin(api_client)
    assert _data(*await _read(api_client, "/picks/status"))["routine"]["health"] == "stopped_early"


async def test_a_further_batch_leaves_out_a_posting_whose_text_changed_since_the_run_began(
    api_client, db_session, workspace,
):
    run = await _begin(api_client, limit=1)
    async with _fresh(db_session) as session:
        queued = [int(job) for job, _ in (await session.get(PickRun, run["run"])).queue]
        await session.execute(update(Job).where(Job.id == queued[1]).values(content_hash="h-rewritten"))
        await session.commit()

    rest = _data(*await _next(api_client, run=run["run"], cursor=1))

    assert [(posting["job"], posting["fit_rank"]) for posting in rest["batch"]] == [(queued[2], 3)]
    assert rest["next_cursor"] is None
    assert await _outcomes(api_client, run, [_pick(queued[1])]) == {queued[1]: "not_in_run"}
    assert set(await _deliveries(db_session)) == {(run["run"], queued[0]), (run["run"], queued[2])}


async def test_a_replayed_run_start_answers_no_postings_once_postings_are_not_shared(api_client, db_session, workspace):
    key = _key()
    first = _data(*await _write(api_client, "POST", "/picks/runs", {}, key=key))
    assert first["batch"]

    await _choose(db_session, public_posting="not_shared")
    replay = await _write(api_client, "POST", "/picks/runs", {}, key=key)

    error = _refused(*replay, "category_disabled")
    assert error["details"]["category"] == "public_posting"
    assert "Staff Product Manager" not in str(replay[1])


async def test_a_change_to_the_active_brief_beside_a_draft_is_listed_as_a_change_not_an_activation(
    api_client, db_session, workspace,
):
    drafted = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "target": "draft", "reason": "Starting over.", "urgency": "active",
    }))
    changed = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "target": "active", "reason": "Budget.", "budget": 5,
    }))
    assert changed["status"] == "active"

    async with _fresh(db_session) as session:
        listed = await session.scalar(
            select(AgentActivity).where(AgentActivity.operation == "brief.patch").order_by(AgentActivity.id.desc())
        )
    assert listed.summary == f"Changed your top picks brief (version {changed['version']})"
    assert listed.changes == []
    # Control: making the draft active is an activation.
    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": drafted["revision"], "target": "draft", "reason": "Ready.", "activate": True,
    }))
    async with _fresh(db_session) as session:
        activated = await session.scalar(
            select(AgentActivity).where(AgentActivity.operation == "brief.patch").order_by(AgentActivity.id.desc())
        )
    assert activated.summary.startswith("Made your top picks brief active")


async def test_the_status_budget_is_the_one_runs_keep_to_with_a_drafts_beside_it(api_client, workspace):
    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "target": "draft", "reason": "A wider net.", "budget": {"count": 8, "per": "week"},
    }))

    status = _data(*await _read(api_client, "/picks/status"))
    run = await _begin(api_client)

    assert status["budget"]["count"] == run["budget"]["count"] == 3, "the active brief governs the run"
    assert status["budget"]["per"] == run["budget"]["per"] == "month"
    assert (status["budget"]["draft_count"], status["budget"]["draft_per"]) == (8, "week")


async def _listed(db_session, operation: str) -> AgentActivity:
    async with _fresh(db_session) as session:
        listed = await session.scalar(
            select(AgentActivity).where(AgentActivity.operation == operation).order_by(AgentActivity.id.desc())
        )
    assert listed is not None
    return listed


async def test_a_limit_change_beside_a_switch_lists_the_state_it_wrote_under(api_client, db_session, workspace):
    """A switch held open turns the mode off while a change of the daily limit
    waits on it: the limit's entry lists a settings change, not that switch."""
    async with _fresh(db_session) as holder:
        await picks_mode.change(holder, state="off", now=datetime.now(UTC))
        task = asyncio.create_task(_write(api_client, "PUT", "/picks/mode", {"daily_cap": 40}))
        await until_waiting(db_session.bind, task)
        assert not task.done(), "the limit's write waits for the switch"
        await holder.commit()
    assert _data(*await task)["state"] == "off"

    listed = await _listed(db_session, "picks.switch")
    assert listed.summary == "Changed the top picks settings"
    assert listed.changes == []


async def test_a_change_beside_a_draft_being_made_lists_the_row_it_wrote(api_client, db_session, workspace):
    """A draft is made, uncommitted, while a change that names no row waits:
    the change lands on that draft, and its entry says the draft stayed a draft."""
    async with _fresh(db_session) as holder:
        drafted = await briefs.patch(holder, Patch(parts={"budget": 6}, reason="A wider net.", if_revision=0, target="draft"))
        task = asyncio.create_task(_write(api_client, "PATCH", "/brief", {
            "if_revision": drafted.revision, "reason": "Budget.", "budget": 7,
        }))
        await until_waiting(db_session.bind, task)
        assert not task.done(), "the change waits for the draft"
        await holder.commit()
    assert _data(*await task)["status"] == "draft"

    listed = await _listed(db_session, "brief.patch")
    assert listed.changes == [], "the draft it wrote was a draft before"


async def test_a_routine_change_waits_for_the_picks_lock_before_it_holds_its_run(api_client, db_session, workspace):
    """`picks.decide` holds the picks lock, then its run's row. A routine change
    of the brief waiting on the same lock holds neither, so the two cannot
    deadlock: the run's row is free while the change waits."""
    run = await _begin(api_client)
    async with _fresh(db_session) as holder:
        await lock_picks(holder)
        task = asyncio.create_task(_write(api_client, "PATCH", "/brief", {
            "if_revision": 1, "reason": "A pull.", "run": run["run"], "pulls": [{"text": "Payments"}],
        }))
        await until_waiting(db_session.bind, task)
        assert not task.done(), "the change waits for the picks lock"
        async with asyncio.timeout(5):
            await holder.execute(select(PickRun.id).where(PickRun.id == run["run"]).with_for_update())
        await holder.commit()
    assert _data(*await task)["made_by"] == "routine"


@pytest.mark.parametrize("operation", ["decide", "finish"])
async def test_a_run_that_passes_the_bound_while_a_write_waits_for_the_lock_takes_no_write(
    api_client, db_session, workspace, monkeypatch, operation,
):
    """The run is open when the write is sent and past the bound when the
    picks lock comes free: the write reads the clock under the lock, so the
    run is closed and nothing lands on it."""
    run = await _begin(api_client)
    started = await db_session.scalar(select(PickRun.started_at).where(PickRun.id == run["run"]))
    clock = {"now": started + ABANDONED_AFTER - timedelta(minutes=1)}

    class _Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"] if tz is None else clock["now"].astimezone(tz)

    monkeypatch.setattr(picks_operations, "datetime", _Clock)
    async with _fresh(db_session) as holder:
        await lock_picks(holder)
        task = asyncio.create_task(
            _decide(api_client, run, [_pick(workspace["jobs"]["staff"])]) if operation == "decide"
            else _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"})
        )
        await until_waiting(db_session.bind, task)
        assert not task.done(), "the write waits for the picks lock"
        clock["now"] = started + ABANDONED_AFTER + timedelta(minutes=1)
        await holder.commit()
    assert _refused(*await task, "invalid_input")["details"]["reason"] == "run_closed"
    assert await _verdicts(db_session) == []
    async with _fresh(db_session) as session:
        assert await session.scalar(select(PickRun.outcome).where(PickRun.id == run["run"])) is None


async def test_the_suggested_check_times_are_the_half_hours_just_after_scans_most_often_end(db_session, monkeypatch):
    zone = ZoneInfo("America/New_York")
    monkeypatch.setattr(picks_operations, "local_zone", lambda: zone)
    day = datetime(2026, 11, 24, tzinfo=zone)
    for hour, minute, second in ((9, 0, 30), (9, 1, 0), (13, 10, 0), (13, 29, 59), (23, 45, 0)):
        at = day.replace(hour=hour, minute=minute, second=second)
        db_session.add(ScrapeRun(started_at=at - timedelta(minutes=20), finished_at=at, status="ok"))
    await db_session.commit()

    monthly = await picks_operations._suggested_check_times(
        db_session, datetime(2026, 11, 25, 12, tzinfo=UTC), budget=briefs.Budget(count=3, per="month"),
    )
    daily = await picks_operations._suggested_check_times(
        db_session, datetime(2026, 11, 25, 12, tzinfo=UTC), budget=briefs.Budget(count=10, per="day"),
    )

    # A scan that ends at 09:00:30 is not done by 09:00.
    assert monthly == ["09:30", "13:30"], "a few picks a month are collected twice a day"
    assert daily == ["00:00", "09:30", "13:30"], "ten a day are collected after every scan of the day"


async def test_before_any_scan_has_finished_the_suggested_times_are_spread_over_the_day(db_session):
    """A fresh install has no scan to read, and the first checks are the ones
    that matter most: the times still have to be as many as the period asks
    for, and in clock order, because a scheduled task is created from them."""
    monthly = await picks_operations._suggested_check_times(
        db_session, datetime.now(UTC), budget=briefs.Budget(count=3, per="month"),
    )
    daily = await picks_operations._suggested_check_times(
        db_session, datetime.now(UTC), budget=briefs.Budget(count=10, per="day"),
    )

    assert monthly == ["09:30", "17:30"]
    assert daily == ["09:30", "13:30", "17:30", "21:30"]
    assert len(daily) > len(monthly), "a day's ceiling is collected more often than a month's"


async def test_beginning_a_run_closes_the_same_assistants_open_run_as_abandoned(api_client, db_session, workspace):
    first = await _begin(api_client)
    second = await _begin(api_client)

    async with _fresh(db_session) as session:
        outcomes = dict((await session.execute(select(PickRun.id, PickRun.outcome))).all())
    assert outcomes == {first["run"]: "abandoned", second["run"]: None}
    # The abandoned run handed its postings out and judged none: they are handed out again.
    assert {posting["job"] for posting in second["batch"]} == {posting["job"] for posting in first["batch"]}


async def test_a_days_runs_together_hand_out_at_most_the_daily_cap(api_client, db_session, workspace, picks_clock):
    await update_top_picks_settings(db_session, daily_cap=2)
    await db_session.commit()

    first = await _begin(api_client)
    assert first["counts"] == {"waiting": 3, "ruled_out_by_rules": 1, "handed": 2, "held_back": 1}
    await _outcomes(api_client, first, [
        {"job": posting["job"], "verdict": "pass", "pass_code": "not_better"} for posting in first["batch"]
    ])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": first["run"], "outcome": "finished"}))

    second = await _begin(api_client)
    assert second["batch"] == [] and second["counts"]["handed"] == 0 and second["counts"]["held_back"] == 1

    # Yesterday's runs do not count against today.
    picks_clock["now"] += timedelta(days=1)
    third = await _begin(api_client)
    assert third["counts"]["handed"] == 1


@pytest.mark.parametrize("end", ["stopped", "finished", "replaced", "expired"])
@pytest.mark.parametrize("judge_first", [True, False], ids=["judged", "unjudged"])
async def test_an_interrupted_run_leaves_capacity_for_the_same_day(
    api_client, db_session, workspace, picks_clock, end, judge_first,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    first = await _begin(api_client, limit=1)
    handed = first["batch"][0]["job"]
    if judge_first:
        assert await _outcomes(api_client, first, [
            {"job": handed, "verdict": "pass", "pass_code": "not_better"},
        ]) == {handed: None}
    if end in {"stopped", "finished"}:
        _data(*await _write(api_client, "POST", "/picks/runs/finish", {
            "run": first["run"], "outcome": end, "note": "The check ended after one batch.",
        }))
    if end == "expired":
        picks_clock["now"] += ABANDONED_AFTER + timedelta(minutes=1)
        _refused(*await _next(api_client, run=first["run"], cursor=1), "invalid_input")

    second = await _begin(api_client, host="codex" if end == "expired" else "claude-code")
    served_again = [posting["job"] for posting in second["batch"]]
    assert second["count"] == 2
    assert (handed in served_again) is not judge_first
    assert set(await _deliveries(db_session)) == {
        (first["run"], handed), *((second["run"], job_id) for job_id in served_again),
    }
    assert (await _begin(api_client))["batch"] == []
    async with _fresh(db_session) as session:
        stored = await session.get(PickRun, first["run"])
        assert stored.outcome == ("abandoned" if end in {"replaced", "expired"} else end)


async def test_paging_reuses_handoffs_and_admits_only_delivered_verdicts(
    api_client, db_session, workspace, picks_clock,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    run = await _begin(api_client, limit=1)
    async with _fresh(db_session) as session:
        queued = [job_id for job_id, _ in (await session.get(PickRun, run["run"])).queue]
    assert await _outcomes(api_client, run, [_pick(queued[1])]) == {queued[1]: "not_in_run"}

    page = _data(*await _next(api_client, run=run["run"], cursor=1, limit=1))
    assert page == _data(*await _next(api_client, run=run["run"], cursor=1, limit=1))
    assert [(p["job"], p["fit_rank"]) for p in page["batch"]] == [(queued[1], 2)]
    overlap = _data(*await _next(api_client, run=run["run"], cursor=0))
    assert [(p["job"], p["fit_rank"]) for p in overlap["batch"]] == list(zip(queued, (1, 2, 3), strict=True))
    assert await _outcomes(api_client, run, [_pick(queued[1])]) == {queued[1]: None}
    assert set(await _deliveries(db_session)) == {(run["run"], job_id) for job_id in queued}
    assert (await _begin(api_client))["count"] == 0


async def test_a_queued_posting_that_becomes_ineligible_uses_no_slot(
    api_client, db_session, workspace, picks_clock,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    run = await _begin(api_client, limit=1)
    async with _fresh(db_session) as session:
        first, second, third = [job_id for job_id, _ in (await session.get(PickRun, run["run"])).queue]
        await session.execute(update(Job).where(Job.id == second).values(status="closed"))
        await session.commit()
    page = _data(*await _next(api_client, run=run["run"], cursor=1, limit=1))
    assert page["batch"] == [] and page["next_cursor"] == 2
    assert _data(*await _next(api_client, run=run["run"], cursor=1, limit=1)) == page
    tail = _data(*await _next(api_client, run=run["run"], cursor=page["next_cursor"]))
    assert [(posting["job"], posting["fit_rank"]) for posting in tail["batch"]] == [(third, 3)]
    assert await _outcomes(api_client, run, [_pick(second)]) == {second: "not_in_run"}
    assert set(await _deliveries(db_session)) == {(run["run"], first), (run["run"], third)}
    assert (await _begin(api_client))["count"] == 1


@pytest.mark.parametrize("competing_call", ["begin", "page"])
async def test_two_hosts_cannot_hand_out_the_final_slot_twice(
    api_client, db_session, workspace, picks_clock, competing_call,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    first = await _begin(api_client, limit=1)
    other = await _begin(api_client, host="codex", limit=1)
    assert first["count"] == other["count"] == 1
    async with _fresh(db_session) as holder:
        page = await picks_operations.next_batch(
            holder, picks_operations.NextInput(run=first["run"], cursor=1), withheld=(),
        )
        assert page.count == 1
        task = asyncio.create_task(
            _begin(api_client, host="codex") if competing_call == "begin"
            else _next(api_client, host="codex", run=other["run"], cursor=1),
        )
        await until_waiting(db_session.bind, task)
        assert not task.done()
        await holder.commit()
    competing = await task
    assert (competing if competing_call == "begin" else _data(*competing))["batch"] == []
    assert len(await _deliveries(db_session)) == 3


async def test_lowering_the_cap_stops_new_handoffs_and_keeps_the_delivered_slots(
    api_client, db_session, workspace, picks_clock,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    run = await _begin(api_client, limit=1)
    _data(*await _write(api_client, "PUT", "/picks/mode", {"daily_cap": 1}))
    page = _data(*await _next(api_client, run=run["run"], cursor=0, limit=2))
    assert page["batch"] == run["batch"] and page["next_cursor"] == 2
    assert _data(*await _next(api_client, run=run["run"], cursor=1, limit=1))["batch"] == []
    _data(*await _write(api_client, "PUT", "/picks/mode", {"daily_cap": 2}))
    page = _data(*await _next(api_client, run=run["run"], cursor=1))
    assert [posting["fit_rank"] for posting in page["batch"]] == [2]
    assert len(await _deliveries(db_session)) == 2


async def test_the_handoff_day_is_local_and_trials_count_apart(api_client, db_session, workspace, picks_clock):
    await update_top_picks_settings(db_session, daily_cap=2)
    await db_session.commit()
    picks_clock["now"] = picks_clock["now"].replace(hour=23, minute=59)
    yesterday = picks_clock["now"].date()
    run = await _begin(api_client, limit=1)
    picks_clock["now"] += timedelta(minutes=2)
    today = picks_clock["now"].date()
    trial = await _begin(api_client, host="codex", trial=True, limit=1)
    assert _data(*await _next(api_client, host="codex", run=trial["run"], cursor=1))["count"] == 2

    page = _data(*await _next(api_client, run=run["run"], cursor=0))
    assert page["count"] == 2
    first, second = (posting["job"] for posting in page["batch"])
    restarted = await _begin(api_client)
    assert restarted["count"] == 1
    deliveries = await _deliveries(db_session)
    assert deliveries[run["run"], first] == yesterday
    assert deliveries[run["run"], second] == today
    assert {day for (run_id, _), day in deliveries.items() if run_id == trial["run"]} == {today}
    assert (await _begin(api_client))["batch"] == []


async def test_a_legacy_queue_stays_charged_and_can_still_take_a_verdict(
    api_client, db_session, workspace, picks_clock,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    now = picks_clock["now"]
    staff = workspace["jobs"]["staff"]
    principal = workspace["jobs"]["principal"]
    legacy = PickRun(
        id="run_legacy", host="codex", brief_version=1, started_at=now,
        queue=[[staff, "h-staff"], [principal, "h-principal"]],
    )
    db_session.add_all([
        legacy,
        PickRun(
            id="run_legacy_later", brief_version=1, started_at=now + timedelta(minutes=5),
            queue=[[staff, "h-staff"]], finished_at=now + timedelta(minutes=6), outcome="stopped",
        ),
    ])
    await db_session.commit()

    page = _data(*await _next(api_client, host="codex", run=legacy.id, cursor=1))
    assert [(posting["job"], posting["fit_rank"]) for posting in page["batch"]] == [(principal, 2)]
    assert await _outcomes(api_client, {"run": legacy.id, "brief": {"version": 1}}, [_pick(principal)]) == {
        principal: None,
    }
    assert await _deliveries(db_session) == {}
    assert (await _begin(api_client))["count"] == 0
    picks_clock["now"] += timedelta(days=1)
    assert (await _begin(api_client))["count"] == 2


# --------------------------------------------------------------------------- #
# The mode
# --------------------------------------------------------------------------- #


async def test_no_run_begins_while_the_mode_is_off_but_a_trial_does(api_client, db_session, workspace):
    off = _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "off"}))
    assert off["state"] == "off"

    error = _refused(*await _write(api_client, "POST", "/picks/runs", {}), "mode_off")
    assert outcome("mode_off").exit_status == 4 and error["details"] == {"setting": "top_picks.state"}

    trial = await _begin(api_client, trial=True)
    assert trial["trial"] is True and trial["counts"]["handed"] == 3
    await _outcomes(api_client, trial, [_pick(workspace["jobs"]["staff"])])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": trial["run"], "outcome": "finished"}))

    # A trial's pick is kept apart: it is no pick, and its posting is still to be judged.
    assert _data(*await _read(api_client, "/picks"))["count"] == 0
    assert [row.trial for row in await _verdicts(db_session)] == [True]
    on = _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "on"}))
    assert on["state"] == "on"
    async with _fresh(db_session) as session:
        await session.execute(update(Job).values(first_seen=datetime.now(UTC)))
        await session.commit()
    assert workspace["jobs"]["staff"] in {posting["job"] for posting in (await _begin(api_client))["batch"]}


async def test_turning_the_mode_on_needs_an_active_brief_and_starts_its_clock(api_client, db_session, scratch_scope):
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()

    _refused(*await _write(api_client, "PUT", "/picks/mode", {"state": "on"}), "brief_required")
    _refused(*await _write(api_client, "POST", "/picks/runs", {"trial": True}), "brief_required")
    assert (await get_top_picks_settings(db_session)).state == "never_set_up"

    await briefs.patch(db_session, Patch(parts={"urgency": "open"}, reason="Setup.", if_revision=0, activate=True))
    await db_session.commit()
    before = datetime.now(UTC)
    on = _data(*await _write(api_client, "PUT", "/picks/mode", {
        "state": "on", "routine_host": "claude-code", "schedule": "daily 09:30  and 17:30",
    }))

    assert (on["state"], on["routine_host"], on["schedule"], on["daily_cap"]) == (
        "on", "claude-code", "daily 09:30 and 17:30", 1000,
    )
    assert datetime.fromisoformat(on["enabled_at"]) >= before
    # Turning it on again does not restart the clock; turning it off deletes nothing.
    again = _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "on"}))
    assert again["enabled_at"] == on["enabled_at"]
    off = _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "off"}))
    assert (off["enabled_at"], off["schedule"]) == (on["enabled_at"], on["schedule"])
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickBrief)) == 1


# --------------------------------------------------------------------------- #
# Setup, as the app mirrors it
# --------------------------------------------------------------------------- #


async def test_status_follows_the_setup_conversation_as_it_saves_each_part(api_client, db_session, scratch_scope):
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    db_session.add(make_company("google", "Google"))
    db_session.add(make_job("open", first_seen=datetime.now(UTC), last_seen=datetime.now(UTC)))
    await db_session.commit()

    async def setup() -> dict:
        told = _data(*await _read(api_client, "/picks/status"))["setup"]
        # The app's onboarding mirrors the conversation: it reads setup as the assistant is told it.
        shown = (await _state(api_client))["setup"]
        assert {key: shown[key] for key in ("next_step", "steps", "deferred")} == {
            key: told[key] for key in ("next_step", "steps", "deferred")
        }
        return told | {"started": shown["started"]}

    start = await setup()
    assert (start["next_step"], start["saved_parts"], start["started"]) == ("background", [], False)
    assert [step["id"] for step in start["steps"] if step["done"]] == ["connect"]

    reading = {"current": {"title": "Senior Product Manager"}, "years": 9}
    _data(*await _write(api_client, "PUT", "/background", {"reading": reading, "source": "spoken"}))
    begun = await setup()
    assert begun["next_step"] == "background", "a reading the person has not confirmed is not theirs yet"
    assert begun["started"] is True, "the conversation has saved something"
    _data(*await _write(api_client, "PUT", "/background", {"reading": reading, "source": "spoken", "confirmed": True}))
    assert (await setup())["next_step"] == "situation"

    saved = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "reason": "Where they stand.", "urgency": "open", "baseline": {"title": "Senior PM"},
    }))
    assert (saved["status"], saved["revision"]) == ("draft", 1)
    after_situation = await setup()
    assert (after_situation["next_step"], after_situation["saved_parts"]) == ("bar", ["urgency", "baseline"])

    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "What pulls and what rules.", "pulls": [{"text": "Owns a product", "weight": 3}],
        "rules": [], "tradeoffs": [{"text": "Scope over pay"}], "targets": {"companies": ["Stripe"]},
    }))
    assert (await setup())["next_step"] == "calibration"
    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 2, "reason": "Reactions and budget.", "budget": 3,
        "examples": [{"job": 1, "reaction": "wanted", "reason": "Platform scope"}],
    }))
    assert (await setup())["next_step"] == "confirm"

    active = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 3, "reason": "The person confirmed it.", "activate": True, "summary": "Open to a product to own.",
    }))
    assert (active["status"], active["summary"]) == ("active", "Open to a product to own.")
    status = _data(*await _read(api_client, "/picks/status"))
    assert status["setup"]["next_step"] == "trial" and status["state"] == "never_set_up"
    assert status["brief"] == {"active_version": 1, "draft_version": None, "calibrated": False}

    trial = await _begin(api_client, trial=True)
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": trial["run"], "outcome": "finished"}))
    assert (await setup())["next_step"] == "routine"
    _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "on", "routine_host": "claude-code"}))
    assert (await setup())["next_step"] == "routine", "the routine is set up once a run of it has finished"
    run = await _begin(api_client)
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))

    done = _data(*await _read(api_client, "/picks/status"))
    assert done["setup"]["next_step"] == "done" and all(step["done"] for step in done["setup"]["steps"])
    assert (done["state"], done["routine"]["health"], done["routine"]["host"]) == ("on", "healthy", "claude-code")


async def test_the_app_reads_a_stored_cv_as_setup_begun_and_the_stages_that_need_roles_as_waiting(
    api_client, db_session, scratch_scope, tmp_path, monkeypatch,
):
    monkeypatch.setattr(background_store, "documents_dir", lambda: tmp_path)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()

    fresh = (await _state(api_client))["setup"]
    assert (fresh["started"], fresh["next_step"], fresh["deferred"]) == (False, "background", ["calibration", "trial"])
    assert [step["id"] for step in fresh["steps"]] == [
        "connect", "background", "situation", "bar", "rules", "tradeoffs", "targets", "calibration", "budget",
        "confirm", "trial", "routine", "done",
    ]

    _data(*await _write(api_client, "POST", "/background/documents", {
        "filename": "CV.pdf", "content_base64": base64.b64encode(b"%PDF-1.7 CV").decode(),
    }))
    stored = (await _state(api_client))["setup"]
    assert (stored["started"], stored["next_step"]) == (True, "background"), "a CV is saved before it is read"

    db_session.add(make_company("google", "Google"))
    db_session.add(make_job("open", first_seen=datetime.now(UTC), last_seen=datetime.now(UTC)))
    await db_session.commit()
    assert (await _state(api_client))["setup"]["deferred"] == [], "an open role lets calibration and the trial run"


async def test_setup_reads_the_active_brief_and_the_draft_in_one_statement(db_session, workspace):
    """A confirm turns the draft into the active brief in one commit; two reads
    on either side of it would see neither. One statement sees one of them."""
    await briefs.patch(db_session, Patch(parts={"budget": 5}, reason="Fewer picks.", if_revision=0, target="draft"))
    await db_session.commit()
    seen: list[str] = []

    def record(_conn, _cursor, statement, _parameters, _context, _executemany):
        seen.append(statement)

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        got = await setup_store.stored(db_session, mode_on=True)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    reads = [statement for statement in seen if "FROM pick_brief " in statement or "FROM pick_brief\n" in statement]
    assert len(reads) == 1, reads
    assert got.facts.has_active_brief, "the draft is the brief being set up"
    assert got.facts.body.budget == briefs.Budget(count=5, per="month")
    assert got.started


async def test_status_says_what_the_app_already_knows_and_what_waits(api_client, db_session, workspace):
    db_session.add(Favorite(job_id=workspace["jobs"]["lead"]))
    await db_session.commit()

    status = _data(*await _read(api_client, "/picks/status"))

    assert status["routine"]["waiting"] == 3 and status["routine"]["health"] == "never_ran"
    assert status["budget"] == {
        "count": 3, "per": "month", "picks_this_period": 0, "per_month": 3,
        "draft_count": None, "draft_per": None,
    }
    assert status["known"]["has_background"] is True and status["known"]["background_confirmed"] is True
    assert (status["known"]["saved"], status["known"]["not_for_me"]) == (1, 0)
    # Four roles arrived on one day; the floor rules out the one under it.
    assert (status["volume"]["expected_per_day"], status["volume"]["busiest_day"]) == (3, 3)
    assert status["volume"]["by_rule"] == [{"rule": "r2", "removes_share": 0.25}]
    assert status["unseen_pick"] is False

    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(workspace["jobs"]["staff"])])
    assert _data(*await _read(api_client, "/picks/status"))["unseen_pick"] is True
    await update_top_picks_settings(db_session, last_opened_at=datetime.now(UTC))
    await db_session.commit()
    assert _data(*await _read(api_client, "/picks/status"))["unseen_pick"] is False


# --------------------------------------------------------------------------- #
# Hiding a pick, and putting it back
# --------------------------------------------------------------------------- #


async def _picked(api_client, workspace) -> None:
    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(workspace["jobs"]["staff"]), _pick(workspace["jobs"]["principal"])])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))


async def test_hiding_a_pick_removes_it_keeps_the_reason_and_can_be_put_back(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _picked(api_client, workspace)

    removed = await api_client.put(f"/api/jobs/{jobs['staff']}/feedback", json={
        "verdict": "dismissed", "reason": "pay_too_low", "reason_text": "  The base is   under what I hold. ",
    })
    assert removed.status_code == 200 and removed.json()["reason_text"] == "The base is under what I hold."
    # A role the person dismissed that no assistant picked is not a removed pick.
    await api_client.put(f"/api/jobs/{jobs['lead']}/feedback", json={"verdict": "dismissed", "reason": "wrong_role"})

    assert [row["job"] for row in _data(*await _read(api_client, "/picks"))["picks"]] == [jobs["principal"]]
    listed = _data(*await _read(api_client, "/picks", view="removed"))
    assert [row["job"] for row in listed["picks"]] == [jobs["staff"]]
    assert {key: listed["picks"][0]["reaction"][key] for key in ("kind", "reason", "reason_text")} == {
        "kind": "not_for_me", "reason": "pay_too_low", "reason_text": "The base is under what I hold.",
    }
    app = (await _radar(api_client, top_picks=True, dismissed_only=True, status=""))["items"]
    assert [(row["id"], row["company"], row["dismiss_reason"], row["dismiss_reason_text"]) for row in app] == [
        (jobs["staff"], "google", "pay_too_low", "The base is under what I hold."),
    ]
    assert app[0]["pick_reasons"][0] == {"opening": "Staff level", "rest": ", one step above your Senior role today."}
    board = (await api_client.get("/api/jobs", params={"status": "open"})).json()
    assert jobs["staff"] not in {row["id"] for row in board["items"]}, "the role left the Radar with the pick"

    # The next run is told what the person did, and why.
    reactions = (await _begin(api_client))["reactions"]
    assert [(row["job"], row["reaction"]["kind"], row["reaction"]["reason_text"]) for row in reactions] == [
        (jobs["staff"], "not_for_me", "The base is under what I hold."),
    ]

    back = await api_client.delete(f"/api/jobs/{jobs['staff']}/feedback")
    assert back.status_code == 200
    assert {row["job"] for row in _data(*await _read(api_client, "/picks"))["picks"]} == {
        jobs["staff"], jobs["principal"],
    }
    assert _data(*await _read(api_client, "/picks", view="removed"))["picks"] == []
    assert (await _radar(api_client, top_picks=True, dismissed_only=True, status=""))["total"] == 0
    board = (await api_client.get("/api/jobs", params={"status": "open"})).json()
    assert jobs["staff"] in {row["id"] for row in board["items"]}, "put back on the Radar as well"
    assert len(await _verdicts(db_session)) == 2, "removing and putting back never touched a verdict"


async def test_a_reaction_stays_in_the_next_run_until_a_run_applies_it(api_client, db_session, workspace):
    """A pass on a near miss the person reacted to does not swallow the reaction."""
    staff = workspace["jobs"]["staff"]
    near = _reason("Comparable base", ", the band matches what you hold.", "baseline")
    first = await _begin(api_client)
    assert await _outcomes(api_client, first, [
        {"job": staff, "verdict": "near_miss", "against_baseline": "comparable", "reasons": [near]},
    ]) == {staff: None}
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": first["run"], "outcome": "finished"}))
    assert (await api_client.put(f"/api/jobs/{staff}/favorite")).status_code == 200

    # The posting is rewritten, so the next run reads it as a new case and passes on it.
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == staff).values(content_hash="h-staff-rewritten"))
        await session.commit()
    second = await _begin(api_client)
    assert [(row["job"], row["verdict"], row["reaction"]["kind"]) for row in second["reactions"]] == [
        (staff, "near_miss", "saved"),
    ]
    assert staff in {posting["job"] for posting in second["batch"]}
    assert await _outcomes(api_client, second, [
        {"job": staff, "verdict": "pass", "pass_code": "not_better"},
    ]) == {staff: None}
    # The brief update failed, so the run stops instead of claiming the reaction was read.
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {
        "run": second["run"], "outcome": "stopped", "note": "The brief update failed.",
    }))
    assert [(row.verdict, row.superseded_at is None) for row in await _verdicts(db_session)] == [
        ("near_miss", False), ("pass", True),
    ]

    third = await _begin(api_client)
    assert [(row["job"], row["verdict"], row["reaction"]["kind"]) for row in third["reactions"]] == [
        (staff, "near_miss", "saved"),
    ], "the reaction is handed over until a run applies it"
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": third["run"], "outcome": "finished"}))
    assert (await _begin(api_client))["reactions"] == [], "a finished run closes the reaction window"


async def test_a_judgement_remove_ended_never_comes_back_with_a_later_reaction(api_client, db_session, workspace):
    """Remove ends every verdict and clears what it said. A role judged again
    under the next brief is relayed with that brief's verdict, or not at all,
    never with the judgement Remove ended."""
    staff = workspace["jobs"]["staff"]
    first = await _begin(api_client)
    assert await _outcomes(api_client, first, [_pick(staff)]) == {staff: None}
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": first["run"], "outcome": "finished"}))
    assert (await api_client.delete("/api/picks/setup")).status_code == 200
    async with _fresh(db_session) as session:
        await briefs.patch(session, Patch(
            parts=BRIEF, reason="Setup again.", if_revision=0, summary="Not looking. Wants a whole product.",
            activate=True,
        ))
        await update_top_picks_settings(session, state="on", enabled_at=datetime.now(UTC))
        await session.commit()

    second = await _begin(api_client)
    assert staff in {posting["job"] for posting in second["batch"]}, "the ended pick leaves the role to judge again"
    assert await _outcomes(api_client, second, [
        {"job": staff, "verdict": "pass", "pass_code": "not_better"},
    ]) == {staff: None}
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": second["run"], "outcome": "finished"}))
    # The person saves the role on the Board after that run began.
    assert (await api_client.put(f"/api/jobs/{staff}/favorite")).status_code == 200

    third = await _begin(api_client)

    assert third["reactions"] == [], "a pass was never shown, and the pick it followed was removed"


async def test_passed_over_reads_the_weeks_near_misses_passes_by_why_and_what_the_rules_ruled_out(
    api_client, db_session, workspace,
):
    jobs = workspace["jobs"]
    # Under the floor too, but it arrived before this week.
    db_session.add(make_job(
        "underpaid-earlier", title="Staff Product Manager, Search", first_seen=datetime.now(UTC) - timedelta(days=10),
        last_seen=datetime.now(UTC), content_hash="h-earlier", disclosed_base_min=150_000, disclosed_base_max=190_000,
        disclosed_currency="USD", disclosed_pay_basis="base", disclosed_pay_period="year",
    ))
    await db_session.commit()
    run = await _begin(api_client)
    near = _reason("Owns risk products", ", but the base tops out under the 210,000 you hold.")
    await _outcomes(api_client, run, [
        _pick(jobs["staff"]),
        {"job": jobs["principal"], "verdict": "near_miss", "against_baseline": "comparable", "reasons": [near]},
        {"job": jobs["lead"], "verdict": "pass", "pass_code": "hard_rule"},
    ])

    passed = (await api_client.get("/api/picks/passed")).json()
    assert passed["passed_this_week"] == 2, "the pick is not passed over"
    assert [(row["job_id"], row["reason"]) for row in passed["near_misses"]] == [
        (jobs["principal"], {"opening": "Owns risk products", "rest": ", but the base tops out under the 210,000 you hold."}),
    ]
    assert passed["passes"] == [{"code": "hard_rule", "count": 1}]
    assert passed["judged_rules"] == ["No on-call"]
    # The underpaid role states a base under the floor: no assistant read it.
    assert (passed["ruled_out"], passed["ruled_out_by_rule"]) == (1, [{"rule": "Base under 200,000", "count": 1}])

    # A near miss the person hid leaves the list.
    await api_client.put(f"/api/jobs/{jobs['principal']}/feedback", json={"verdict": "dismissed"})
    assert (await api_client.get("/api/picks/passed")).json()["near_misses"] == []

    # Verdicts from before the last seven days are not this week's.
    async with _fresh(db_session) as session:
        await session.execute(update(PickVerdict).values(created_at=datetime.now(UTC) - timedelta(days=8)))
        await session.commit()
    stale = (await api_client.get("/api/picks/passed")).json()
    assert (stale["passed_this_week"], stale["near_misses"], stale["passes"]) == (0, [], [])


async def test_a_dismissal_keeps_only_a_known_reason_and_a_short_line_of_the_persons_words(
    api_client, db_session, workspace,
):
    job = workspace["jobs"]["staff"]

    unknown = await api_client.put(f"/api/jobs/{job}/feedback", json={"verdict": "dismissed", "reason": "boring"})
    too_long = await api_client.put(f"/api/jobs/{job}/feedback", json={"verdict": "dismissed", "reason_text": "x" * 201})
    assert (unknown.status_code, too_long.status_code) == (422, 422)
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(JobFeedback)) == 0

    for reason in ("wrong_place", "pay_too_low"):
        assert (await api_client.put(f"/api/jobs/{job}/feedback", json={"verdict": "dismissed", "reason": reason})
                ).status_code == 200
    words_only = await api_client.put(f"/api/jobs/{job}/feedback", json={"verdict": "dismissed", "reason_text": "x" * 200})
    assert words_only.status_code == 200
    async with _fresh(db_session) as session:
        row = await session.scalar(select(JobFeedback))
        assert (row.reason, row.reason_text) == (None, "x" * 200), "a later mark replaces the earlier reason whole"


async def test_a_pick_a_new_hard_rule_rules_out_leaves_the_picks(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _picked(api_client, workspace)

    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "They will not work at Google.",
        "rules": [{"id": "r1", "text": "No on-call"},
                  {"id": "r2", "text": "Base under 200,000", "check": {"form": "min_base", "amount": 200_000}},
                  {"text": "Not Google", "check": {"form": "avoid_companies", "companies": ["google"]}}],
    }))

    assert [row["job"] for row in _data(*await _read(api_client, "/picks"))["picks"]] == [jobs["principal"]]


# --------------------------------------------------------------------------- #
# The brief and the background through their operations
# --------------------------------------------------------------------------- #


async def test_a_routine_write_names_its_run_and_cannot_change_what_only_the_person_decides(
    api_client, db_session, workspace,
):
    run = await _begin(api_client)
    stricter = {"if_revision": 1, "reason": "Two picks removed for travel.", "run": run["run"],
                "rules": [{"id": "r1", "text": "No on-call"}, {"text": "No travel"}]}

    error = _refused(*await _write(api_client, "PATCH", "/brief", stricter), "needs_the_person")
    assert outcome("needs_the_person").exit_status == 7 and error["details"] == {"parts": ["rules"]}
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickBrief)) == 1

    learned = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "Two picks removed for travel.", "run": run["run"],
        "proposed_rules": [{"text": "No travel", "reason": "Two picks were removed for travel."}],
    }))
    assert (learned["version"], learned["made_by"], learned["ids"]["proposed_rules"]) == (2, "routine", ["x1"])
    assert len(learned["body"]["rules"]) == 2

    # The same change without a run is the person's, and succeeds.
    by_person = _data(*await _write(api_client, "PATCH", "/brief", {
        **stricter, "run": None, "if_revision": learned["revision"],
    }))
    assert (by_person["version"], by_person["made_by"], by_person["ids"]["rules"]) == (3, "person", ["r1", "r3"])
    _refused(*await _write(api_client, "PATCH", "/brief", {**stricter, "run": "run_000000000000"}), "invalid_input")


async def test_a_revision_read_from_a_replaced_brief_never_applies_to_its_replacement(api_client, workspace):
    # Two callers read the active brief at revision 1; the first change replaces it.
    first = _data(*await _write(api_client, "PATCH", "/brief", {"if_revision": 1, "reason": "Budget.", "budget": 5}))
    assert first["version"] == 2 and first["revision"] != 1
    stale = _refused(*await _write(api_client, "PATCH", "/brief", {"if_revision": 1, "reason": "Budget.", "budget": 4}),
                     "revision_conflict")
    assert stale["details"] == {"expected_revision": 1, "current_revision": first["revision"]}
    assert _data(*await _read(api_client, "/brief"))["body"]["budget"] == {"count": 5, "per": "month"}, (
        "the stale change did not land"
    )

    # A draft made active takes no revision the brief has held either.
    draft = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "target": "draft", "reason": "A new draft.", "budget": 2,
    }))
    made = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": draft["revision"], "reason": "The person confirmed it.", "activate": True,
    }))
    assert made["status"] == "active" and made["revision"] not in (1, first["revision"])
    # With a draft beside it, the retry reads the brief the change named, not the draft.
    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "target": "draft", "reason": "Another draft.", "budget": 1,
    }))
    conflict = _refused(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": first["revision"], "target": "active", "reason": "Budget.", "budget": 9,
    }), "revision_conflict")
    assert conflict["next_actions"] == [{"operation": "brief.get", "arguments": {"which": "active"}}]
    assert conflict["details"]["current_revision"] == made["revision"]
    stale = _refused(*await _write(api_client, "PATCH", "/brief", {"if_revision": 1, "reason": "Budget.", "budget": 9}),
                     "revision_conflict")
    assert stale["next_actions"] == [{"operation": "brief.get", "arguments": {}}]

    # Stated against what it read, a change lands.
    assert _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": made["revision"], "target": "active", "reason": "Budget.", "budget": 4,
    }))["body"]["budget"] == {"count": 4, "per": "month"}


async def test_a_brief_patch_is_checked_against_the_briefs_schema_and_the_revision_it_read(api_client, workspace):
    bad = _refused(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "A rule.", "rules": [{"text": "Short commute", "check": {"form": "max_commute"}}],
    }), "invalid_input")
    assert bad["details"]["errors"][0]["location"][:3] == ["rules", "0", "check"]
    assert bad["next_actions"] == [{"operation": "brief.get", "arguments": {"view": "schema"}}]
    # A part past its bound names the brief's limit, not the count it was sent.
    many = _refused(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "Rules.", "rules": [{"text": f"Rule {n}"} for n in range(41)],
    }), "invalid_input")
    assert many["details"]["errors"] == [{"location": ["rules"], "type": "too_long", "limit": 40}]
    assert many["next_actions"] == [{"operation": "brief.get", "arguments": {"view": "schema"}}]

    stale = _refused(*await _write(api_client, "PATCH", "/brief", {"if_revision": 7, "reason": "Budget.", "budget": 5}),
                     "revision_conflict")
    assert stale["details"] == {"expected_revision": 7, "current_revision": 1}

    schema = _data(*await _read(api_client, "/brief", view="schema"))
    forms = {option["$ref"].rsplit("/", 1)[-1] for option in
             schema["parts_schema"]["$defs"]["Rule"]["properties"]["check"]["anyOf"][0]["oneOf"]}
    assert forms == {"MinBase", "MinTotal", "Places", "WorkModes", "MinLevel", "AvoidCompanies"}

    summary = _data(*await _read(api_client, "/brief", view="summary"))
    assert summary["body"] is None and summary["summary"] == "Not looking. Wants a whole product."
    assert summary["ids"] == {"rules": ["r1", "r2"], "pulls": ["p1", "p2"], "tradeoffs": ["t1"]}
    assert _data(*await _read(api_client, "/brief", which="draft"))["exists"] is False
    _refused(*await _read(api_client, "/brief", number=9), "not_found")
    history = _data(*await _read(api_client, "/brief/history"))
    assert [(row["version"], row["status"], row["reason"]) for row in history["versions"]] == [(1, "active", "Setup.")]


async def test_a_document_larger_than_the_usual_body_is_stored_and_no_other_operation_takes_one(
    api_client, db_session, workspace, tmp_path, monkeypatch,
):
    monkeypatch.setattr(background_store, "documents_dir", lambda: tmp_path)
    content = b"%PDF-1.7 " + b"Dana Reyes " * 140_000
    assert len(content) > MAX_BODY_BYTES
    body = {"filename": "Dana Reyes CV.pdf", "content_base64": base64.b64encode(content).decode()}

    added = _data(*await _write(api_client, "POST", "/background/documents", body))

    assert added["stored"] is True and added["document"]["size_bytes"] == len(content)
    async with _fresh(db_session) as session:
        row = await session.scalar(select(CandidateDocument))
    assert (tmp_path / row.stored_name).read_bytes() == content
    # The same file again, under a new key, is that document; Activity says nothing new was stored.
    again = _data(*await _write(api_client, "POST", "/background/documents", body))
    assert (again["stored"], again["document"]["id"]) == (False, added["document"]["id"])
    async with _fresh(db_session) as session:
        logged = (await session.scalars(
            select(AgentActivity).where(AgentActivity.operation == "background.add_document").order_by(AgentActivity.id)
        )).all()
    assert [row.subject["topic"] for row in logged] == ["background.document_added", "background.document_known"]
    # The larger bound is this operation's alone: another is refused for its size, before its shape is read.
    oversized = _refused(*await _write(api_client, "PUT", "/background", {
        "reading": {"scope": "x"}, "source": "spoken", "padding": "x" * MAX_BODY_BYTES,
    }), "invalid_input")
    assert "larger than the engine accepts" in oversized["message"] and "errors" not in oversized["details"]

    saved = _data(*await _write(api_client, "PUT", "/background", {
        "reading": {"current": {"title": "Senior Product Manager"}}, "source": "document",
        "document_id": added["document"]["id"], "confirmed": True,
    }))
    assert saved["document"]["filename"] == "Dana Reyes CV.pdf" and saved["version"] == 2
    assert _data(*await _read(api_client, "/background")) == saved

    _refused(*await _write(api_client, "POST", "/background/documents",
                           {"filename": "cv.exe", "content_base64": body["content_base64"]}), "invalid_input")
    _refused(*await _write(api_client, "POST", "/background/documents",
                           {"filename": "cv.pdf", "content_base64": "not base64!"}), "invalid_input")
    _refused(*await _write(api_client, "PUT", "/background", {
        "reading": {}, "source": "document", "document_id": 404,
    }), "not_found")
    assert len(list(tmp_path.iterdir())) == 1


async def test_each_write_is_listed_for_the_person_with_what_it_did(api_client, db_session, workspace):
    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(workspace["jobs"]["staff"]), {"job": workspace["jobs"]["lead"], "verdict": "pass"}])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))
    _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "off"}))

    async with _fresh(db_session) as session:
        rows = (await session.scalars(
            select(AgentActivity).where(AgentActivity.kind == "change").order_by(AgentActivity.id)
        )).all()
    assert [(row.operation, row.subject["topic"], row.action_group, row.host) for row in rows] == [
        ("picks.begin", "picks.began", "tuning_radar", "claude-code"),
        ("picks.decide", "picks.decided", "tuning_radar", "claude-code"),
        ("picks.finish", "picks.finished", "tuning_radar", "claude-code"),
        ("picks.switch", "picks.switched", "tuning_radar", "claude-code"),
    ]
    assert rows[1].subject == {"topic": "picks.decided", "run": run["run"], "saved": 1, "picks": 1, "refused": 1}
    assert rows[1].summary == "Judged 1 role: 1 top pick"
    assert rows[3].changes == [{"field": "state", "before": "on", "after": "off"}]


async def test_with_the_radar_group_off_no_run_begins(api_client, db_session, workspace):
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, groups={"tuning_radar": "off"}))
    await db_session.commit()

    error = _refused(*await _write(api_client, "POST", "/picks/runs", {}), "writes_disabled")

    assert error["details"]["setting"] == "agent_access.groups.tuning_radar"
    assert _data(*await _read(api_client, "/picks/status"))["state"] == "on", "reads stay open"


# --------------------------------------------------------------------------- #
# A data category the person does not share is absent
# --------------------------------------------------------------------------- #


async def _choose(db_session, **categories: str) -> None:
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories=categories))
    await db_session.commit()


async def test_status_counts_saves_and_dismissals_only_while_pursuits_are_shared(api_client, db_session, workspace):
    db_session.add(Favorite(job_id=workspace["jobs"]["lead"]))
    await db_session.commit()
    shared = _data(*await _read(api_client, "/picks/status"))
    assert shared["known"]["saved"] == 1 and shared["unseen_pick"] is False

    await _choose(db_session, private_pursuit="not_shared")
    kept = _data(*await _read(api_client, "/picks/status"))

    assert kept["known"]["saved"] is None and kept["known"]["not_for_me"] is None and kept["unseen_pick"] is None
    assert kept["routine"]["waiting"] == shared["routine"]["waiting"]


async def test_a_run_does_not_begin_while_postings_are_not_shared(api_client, db_session, workspace):
    await _choose(db_session, public_posting="not_shared")

    error = _refused(*await _write(api_client, "POST", "/picks/runs", {}), "category_disabled")

    assert error["details"]["category"] == "public_posting"
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickRun)) == 0
    await _choose(db_session)
    assert (await _begin(api_client))["count"] == 3


async def test_a_batch_leaves_the_estimate_out_while_market_statistics_are_not_shared(api_client, db_session, workspace):
    staff = workspace["jobs"]["staff"]
    estimates = {987_654, 876_543, 765_432}

    def bases(batch: list[dict]) -> set[int | None]:
        return {posting["estimated_pay"]["base_median"] if posting["estimated_pay"] else None for posting in batch}

    # Two postings in the run's first answer and one read on: every way a batch is answered.
    key = _key()
    shared = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 2}, key=key))
    shared_rest = _data(*await _next(api_client, run=shared["run"], cursor=2))["batch"]
    assert bases(shared["batch"]) | bases(shared_rest) == estimates
    assert None not in bases(shared["batch"]) and None not in bases(shared_rest)
    # Samples are drawn from the whole Board: the fourth role has no estimate to show.
    assert bases(_data(*await _read(api_client, "/picks/samples"))["samples"]) == estimates | {None}

    await _choose(db_session, market_statistic="not_shared")
    replayed = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 2}, key=key))
    assert replayed["run"] == shared["run"] and bases(replayed["batch"]) == {None}
    await _choose(db_session, public_posting="not_shared")
    _refused(*await _write(api_client, "POST", "/picks/runs", {"limit": 2}, key=key), "category_disabled")

    await _choose(db_session, market_statistic="not_shared")
    kept = await _begin(api_client, limit=2)
    rest = _data(*await _next(api_client, run=kept["run"], cursor=2))["batch"]
    samples = _data(*await _read(api_client, "/picks/samples"))["samples"]

    assert (len(kept["batch"]), len(rest), len(samples)) == (2, 1, 4)
    for batch in (kept["batch"], rest, samples):
        assert bases(batch) == {None}
    # The employer's own figure is the posting's, and stays.
    assert next(p for p in samples if p["job"] == staff)["stated_pay"]["base_max"] == 310_000
    assert not any(str(figure) in str(kept) + str(rest) + str(samples) for figure in estimates)


async def test_a_run_says_nothing_of_the_persons_reactions_while_pursuits_are_not_shared(api_client, db_session, workspace):
    await _picked(api_client, workspace)
    db_session.add(Favorite(job_id=workspace["jobs"]["staff"]))
    await db_session.commit()
    key = _key()

    shared = _data(*await _write(api_client, "POST", "/picks/runs", {}, key=key))
    assert [(row["job"], row["reaction"]["kind"]) for row in shared["reactions"]] == [(workspace["jobs"]["staff"], "saved")]
    assert shared["budget"]["picks"][0]["reaction"]["kind"] == "saved"

    await _choose(db_session, private_pursuit="not_shared")
    # The receipt keeps the answer whole; the replay under the new choice leaves the reactions out.
    replay = _data(*await _write(api_client, "POST", "/picks/runs", {}, key=key))
    fresh = await _begin(api_client)

    for answer in (replay, fresh):
        assert answer["reactions"] is None
        assert [row["reaction"] for row in answer["budget"]["picks"]] == [None, None]


async def test_the_list_leaves_out_postings_and_reactions_the_person_does_not_share(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _picked(api_client, workspace)
    await api_client.put(f"/api/jobs/{jobs['staff']}/feedback", json={"verdict": "dismissed", "reason": "company"})
    db_session.add(Favorite(job_id=jobs["principal"]))
    await db_session.commit()

    shared = _data(*await _read(api_client, "/picks"))
    assert [(row["job"], row["title"], row["reaction"]["kind"]) for row in shared["picks"]] == [
        (jobs["principal"], "Principal Product Manager, Risk", "saved"),
    ]

    await _choose(db_session, public_posting="not_shared")
    untitled = _data(*await _read(api_client, "/picks"))["picks"]
    assert [(row["job"], row["title"], row["company"]) for row in untitled] == [(jobs["principal"], None, None)]
    assert untitled[0]["reasons"] and untitled[0]["reaction"]["kind"] == "saved"

    await _choose(db_session, private_pursuit="not_shared")
    private = _data(*await _read(api_client, "/picks"))["picks"]
    # Leaving the removed pick out would say the person removed it.
    assert {row["job"] for row in private} == {jobs["staff"], jobs["principal"]}
    assert [row["reaction"] for row in private] == [None, None]
    error = _refused(*await _read(api_client, "/picks", view="removed"), "category_disabled")
    assert error["details"] == {
        "category": "private_pursuit", "setting": "agent_access.categories.private_pursuit", "field": "view",
    }


# --------------------------------------------------------------------------- #
# What the app's rail and Settings card read and change
# --------------------------------------------------------------------------- #


async def _state(api_client) -> dict:
    response = await api_client.get("/api/picks/state")
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_dot_is_lit_only_by_a_pick_newer_than_the_persons_last_visit(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    assert (await _state(api_client))["unseen_pick"] is False, "no pick, no dot"

    run = await _begin(api_client)
    await _outcomes(api_client, run, [
        _pick(jobs["staff"]), {"job": jobs["lead"], "verdict": "pass", "pass_code": "not_better"},
    ])
    assert (await _state(api_client))["unseen_pick"] is True

    opened = await api_client.post("/api/picks/opened")
    assert opened.status_code == 200 and opened.json()["unseen_pick"] is False
    assert (await _state(api_client))["unseen_pick"] is False, "a pick older than the visit lights nothing"
    assert _data(*await _read(api_client, "/picks/status"))["unseen_pick"] is False

    # A pass or a near miss made after the visit is not a pick.
    await _outcomes(api_client, run, [{
        "job": jobs["principal"], "verdict": "near_miss", "against_baseline": "comparable",
        "reasons": [_reason("Leads risk", ", but the posting names an on-call rotation.", "r1")],
    }])
    assert (await _state(api_client))["unseen_pick"] is False

    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["principal"]).values(content_hash="h-principal-2"))
        await session.commit()
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))
    later = await _begin(api_client)
    await _outcomes(api_client, later, [_pick(jobs["principal"])])
    state = await _state(api_client)
    assert state["unseen_pick"] is True, "a yes or no, however many picks are new"

    # The person removed the new pick themself: nothing is left to look at.
    await api_client.put(f"/api/jobs/{jobs['principal']}/feedback", json={"verdict": "dismissed"})
    assert (await _state(api_client))["unseen_pick"] is False


async def test_the_app_reads_how_far_the_open_run_has_read_and_nothing_once_it_closes(
    api_client, db_session, workspace,
):
    assert (await _state(api_client))["reading"] is None, "no run is open"

    # The run is handed three roles: the brief's base floor rules the fourth out.
    run = await _begin(api_client, limit=1)
    assert (await _state(api_client))["reading"] == {"read": 0, "total": 3, "picks": 0}, "handed, nothing judged yet"

    first = run["batch"][0]["job"]
    assert await _outcomes(api_client, run, [_pick(first)]) == {first: None}
    assert (await _state(api_client))["reading"] == {"read": 1, "total": 3, "picks": 1}
    # A verdict sent again for a role read already is refused and reads nothing more.
    second = _data(*await _next(api_client, run=run["run"], cursor=1))["batch"][0]["job"]
    assert await _outcomes(api_client, run, [
        _pick(first), {"job": second, "verdict": "pass", "pass_code": "not_better"},
    ]) == {first: "already_judged", second: None}
    assert (await _state(api_client))["reading"] == {"read": 2, "total": 3, "picks": 1}, "a role passed over is read, and no pick"

    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))
    assert (await _state(api_client))["reading"] is None, "a finished run reads as no run"

    # A run left open past the bound reads as abandoned before any write closes it.
    left = await _begin(api_client)
    assert (await _state(api_client))["reading"] == {"read": 0, "total": 1, "picks": 0}
    await db_session.execute(update(PickRun).where(PickRun.id == left["run"]).values(
        started_at=datetime.now(UTC) - ABANDONED_AFTER - timedelta(minutes=1),
    ))
    await db_session.commit()
    assert (await _state(api_client))["reading"] is None


async def test_setup_reads_when_an_assistant_last_called_top_picks_and_no_other_call(api_client, db_session, workspace):
    assert (await _state(api_client))["setup"]["last_call_at"] is None

    _data(*await _read(api_client, "/radar/summary"))
    assert (await _state(api_client))["setup"]["last_call_at"] is None, "a call outside Top picks is not setup"

    before = datetime.now(UTC)
    _data(*await _read(api_client, "/picks/status"))
    called = datetime.fromisoformat((await _state(api_client))["setup"]["last_call_at"])
    assert called >= before - timedelta(seconds=1)

    # A call the person's switches refuse still says an assistant is at it.
    await set_agent_access(db_session, AgentAccessConfig(enabled=False, allow_writes=True))
    await db_session.commit()
    refused_at = datetime.now(UTC)
    _refused(*await _read(api_client, "/picks/status"), "access_disabled")
    refused = datetime.fromisoformat((await _state(api_client))["setup"]["last_call_at"])
    assert refused > called and refused >= refused_at - timedelta(seconds=1)


async def test_the_settings_card_reads_who_checks_when_it_last_did_and_what_the_person_wants(api_client, workspace):
    await update_top_picks_settings_through(api_client)
    before = await _state(api_client)
    assert (before["state"], before["routine_host"], before["schedule"], before["last_check"]) == (
        "on", "claude-code", "daily 09:30 and 17:30", None,
    )
    assert before["brief_summary"] == "Not looking. Wants a whole product."

    run = await _begin(api_client)
    finished = _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))

    after = await _state(api_client)
    assert after["last_check"]["host"] == "claude-code" and after["last_check"]["outcome"] == "finished"
    assert datetime.fromisoformat(after["last_check"]["finished_at"]) == datetime.fromisoformat(finished["finished_at"])
    last_run = _data(*await _read(api_client, "/picks/status"))["routine"]["last_run"]
    assert (last_run["host"], last_run["run"]) == ("claude-code", run["run"])


async def update_top_picks_settings_through(api_client) -> None:
    _data(*await _write(api_client, "PUT", "/picks/mode", {
        "state": "on", "routine_host": "claude-code", "schedule": "daily 09:30 and 17:30",
    }))


async def test_pausing_in_the_app_starts_no_run_and_keeps_everything_saved(api_client, db_session, workspace):
    await _picked(api_client, workspace)
    async with _fresh(db_session) as session:
        runs_before = await session.scalar(select(func.count()).select_from(PickRun))

    paused = await api_client.put("/api/picks/mode", json={"state": "off"})
    assert paused.status_code == 200 and paused.json()["state"] == "off"

    _refused(*await _write(api_client, "POST", "/picks/runs", {}), "mode_off")
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(PickRun)) == runs_before, "no run was opened"
        assert await session.scalar(select(func.count()).select_from(PickBrief)) == 1
    assert len(await _verdicts(db_session)) == 2
    assert _data(*await _read(api_client, "/background"))["confirmed"] is True
    assert _data(*await _read(api_client, "/picks"))["count"] == 2, "the picks made before the pause stay"
    assert paused.json()["brief_summary"] == "Not looking. Wants a whole product."

    resumed = await api_client.put("/api/picks/mode", json={"state": "on"})
    assert resumed.json()["state"] == "on"
    assert (await _begin(api_client))["run"].startswith("run_")
    assert (await api_client.put("/api/picks/mode", json={"state": "paused"})).status_code == 422


@pytest.mark.parametrize("entry_point", ["app", "agent"])
async def test_pause_closes_active_routine_work_but_keeps_trials_and_saved_verdicts(
    api_client, db_session, workspace, entry_point, picks_clock,
):
    await update_top_picks_settings(db_session, daily_cap=3)
    await db_session.commit()
    key = _key()
    run = _data(*await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key))
    first = run["batch"][0]["job"]
    await _outcomes(api_client, run, [{"job": first, "verdict": "pass", "pass_code": "not_better"}])
    async with _fresh(db_session) as session:
        later = (await session.get(PickRun, run["run"])).queue[1][0]

    trial_response = await api_client.post(
        f"{PREFIX}/picks/runs", json={"limit": 1, "trial": True},
        headers={IDEMPOTENCY_KEY_HEADER: _key(), "X-RoleBand-Host": "codex"},
    )
    trial = _data(trial_response, trial_response.json())

    picks_clock["now"] += timedelta(minutes=5)
    if entry_point == "app":
        paused = await api_client.put("/api/picks/mode", json={"state": "off"})
        assert paused.status_code == 200 and paused.json()["state"] == "off"
    else:
        assert _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "off"}))["state"] == "off"

    for response in (
        await _next(api_client, run=run["run"], cursor=1),
        await _decide(api_client, run, [_pick(later)]),
        await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}),
        await _write(api_client, "POST", "/picks/runs", {"limit": 1}, key=key),
        await _write(api_client, "PATCH", "/brief", {
            "if_revision": 1, "reason": "A pull.", "run": run["run"], "pulls": [{"text": "Payments"}],
        }),
    ):
        assert _refused(*response, "invalid_input")["details"]["reason"] == "run_closed"
    saved = await _verdicts(db_session)
    assert [(row.job_id, row.verdict) for row in saved] == [(first, "pass")]
    async with _fresh(db_session) as session:
        closed = await session.get(PickRun, run["run"])
        assert (closed.outcome, closed.note) == ("abandoned", "Top picks was paused.")
        assert closed.started_at < closed.finished_at

    trial_page = _data(*await _next(api_client, run=trial["run"], cursor=1))
    assert trial_page["batch"]
    trial_job = trial_page["batch"][0]["job"]
    assert await _outcomes(api_client, trial, [
        {"job": trial_job, "verdict": "pass", "pass_code": "not_better"},
    ]) == {trial_job: None}

    picks_clock["now"] += timedelta(minutes=5)
    resumed = await api_client.put("/api/picks/mode", json={"state": "on"})
    assert resumed.status_code == 200 and resumed.json()["health"] == "never_ran"
    response = await _next(api_client, run=run["run"], cursor=1)
    assert _refused(*response, "invalid_input")["details"]["reason"] == "run_closed"
    after = await _begin(api_client)
    assert after["run"] != run["run"] and after["count"] == 2
    assert first not in [posting["job"] for posting in after["batch"]]


async def test_a_verdict_waiting_on_a_pause_cannot_land_after_it(api_client, db_session, workspace):
    run = await _begin(api_client)
    async with _fresh(db_session) as holder:
        await lock_picks(holder)
        task = asyncio.create_task(_decide(api_client, run, [_pick(workspace["jobs"]["staff"])]))
        await until_waiting(db_session.bind, task)
        assert not task.done(), "the verdict waits for the picks lock"
        await picks_mode.change(holder, state="off", now=datetime.now(UTC))
        await holder.commit()

    assert _refused(*await task, "invalid_input")["details"]["reason"] == "run_closed"
    assert await _verdicts(db_session) == []


async def test_a_run_left_open_in_an_already_paused_workspace_cannot_serve_work(api_client, db_session, workspace):
    run = await _begin(api_client, limit=1)
    await update_top_picks_settings(db_session, state="off")
    await db_session.commit()

    response = await _next(api_client, run=run["run"], cursor=1)
    assert _refused(*response, "invalid_input")["details"]["reason"] == "run_closed"

    assert (await api_client.put("/api/picks/mode", json={"state": "on"})).status_code == 200
    response = await _next(api_client, run=run["run"], cursor=1)
    assert _refused(*response, "invalid_input")["details"]["reason"] == "run_closed"


async def test_the_app_cannot_switch_on_a_mode_that_was_never_set_up(api_client, db_session, scratch_scope):
    refused = await api_client.put("/api/picks/mode", json={"state": "on"})

    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "invalid-input"
    assert (await get_top_picks_settings(db_session)).state == "never_set_up"
    state = await _state(api_client)
    setup = state.pop("setup")
    assert state == {
        "state": "never_set_up", "routine_host": None, "schedule": None, "last_check": None, "brief_summary": None,
        "unseen_pick": False, "health": "off", "waiting": 0, "read_this_week": 0, "passed_this_week": 0,
        "routine_host_connection": None, "daily_limit": 1000, "daily_limit_max": 5000, "reading": None,
    }
    assert (setup["started"], setup["next_step"]) == (False, "background")


async def test_remove_deletes_the_cv_the_reading_and_the_brief_and_nothing_else(
    api_client, db_session, workspace, tmp_path, monkeypatch,
):
    jobs = workspace["jobs"]
    monkeypatch.setattr(background_store, "documents_dir", lambda: tmp_path)
    added = _data(*await _write(api_client, "POST", "/background/documents", {
        "filename": "Dana Reyes CV.pdf", "content_base64": base64.b64encode(b"%PDF-1.7 Dana Reyes").decode(),
    }))
    _data(*await _write(api_client, "PUT", "/background", {
        "reading": {"current": {"title": "Senior Product Manager"}}, "source": "document",
        "document_id": added["document"]["id"], "confirmed": True,
    }))
    _data(*await _write(api_client, "PATCH", "/brief", {"if_revision": 1, "reason": "Budget.", "budget": 5}))
    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(jobs["staff"]), _pick(jobs["principal"])])
    # A finish note may repeat the person's facts too.
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {
        "run": run["run"], "outcome": "finished", "note": "Two above the 210,000 floor.",
    }))
    await api_client.put(f"/api/jobs/{jobs['lead']}/feedback", json={"verdict": "dismissed", "reason": "wrong_role"})
    db_session.add(Favorite(job_id=jobs["staff"]))
    await db_session.commit()
    open_run = await _begin(api_client)
    assert len(list(tmp_path.iterdir())) == 1
    async with _fresh(db_session) as session:
        held = (await session.scalars(select(CommandReceipt))).all()
    # Before Remove the receipts do hold the person's facts, so their absence after it means something.
    assert {"background.set", "background.add_document", "brief.patch", "picks.begin", "picks.finish"} <= {
        row.operation for row in held
    }
    assert "210000" in str([row.result for row in held]) and "Senior Product Manager" in str([row.result for row in held])

    removed = await api_client.delete("/api/picks/setup")

    assert removed.status_code == 200 and removed.json() == {
        "briefs": 2, "readings": 2, "documents": 1, "verdicts": 2, "told": 0,
    }
    assert list(tmp_path.iterdir()) == [], "the CV is gone from the disk"
    async with _fresh(db_session) as session:
        counts = {
            model.__tablename__: await session.scalar(select(func.count()).select_from(model))
            for model in (PickBrief, CandidateDocument, Job, Favorite, JobFeedback, PickVerdict, PickRun)
        }
        left_open = await session.get(PickRun, open_run["run"])
    assert (counts["pick_brief"], counts["candidate_document"]) == (0, 0)
    assert _data(*await _read(api_client, "/background"))["saved"] is False
    # The person's saved role, the roles they hid and the postings are untouched; that two roles were
    # read is still on record.
    assert (counts["jobs"], counts["favorites"], counts["job_feedback"], counts["pick_verdict"], counts["pick_run"]) == (
        4, 1, 1, 2, 2,
    )
    # What the verdicts said quoted the person ("above the 210,000 you hold"): none of it is left, anywhere.
    kept = await _verdicts(db_session)
    assert [(row.reasons, row.note, row.superseded_at is not None) for row in kept] == [([], None, True)] * 2
    async with _fresh(db_session) as session:
        for model in (PickVerdict, PickRun):
            rows = (await session.scalars(select(model))).all()
            assert "210,000" not in str([vars(row) for row in rows])
    # The receipts of the writes that saved the reading, the brief and the finish note repeated them:
    # gone with them.
    async with _fresh(db_session) as session:
        receipts = (await session.scalars(select(CommandReceipt))).all()
        finished = await session.get(PickRun, run["run"])
    assert {row.operation for row in receipts} == {"picks.decide"}, "other receipts stay"
    assert finished.note is None and finished.outcome == "finished"
    assert not any(word in str([row.result for row in receipts]) for word in ("210", "Senior Product Manager", "Dana"))
    # The Activity rows of those same writes list what they wrote, so they go
    # too; the rows of every other operation stay, and nothing that is left
    # holds the file's name, which can be the person's own.
    async with _fresh(db_session) as session:
        logged = (await session.scalars(select(AgentActivity))).all()
    assert not {row.operation for row in logged} & PERSONAL_WRITES, "the writes that saved her facts leave no row"
    assert "picks.decide" in {row.operation for row in logged}, "the rows of other operations stay"
    assert "Dana" not in str([(row.subject, row.changes, row.summary) for row in logged])
    assert _data(*await _read(api_client, "/picks"))["picks"] == [], "a pick with nothing left to say is no pick"
    assert (await _radar(api_client, top_picks=True, dismissed_only=True, status=""))["total"] == 0
    assert (left_open.outcome, left_open.note) == ("abandoned", "Top picks was removed.")
    board = (await api_client.get("/api/jobs", params={"status": "open"})).json()
    assert {row["id"] for row in board["items"]} == {jobs["staff"], jobs["principal"], jobs["underpaid"]}
    assert (await api_client.get("/api/jobs", params={"favorites_only": True})).json()["total"] == 1

    state = await _state(api_client)
    assert (state["state"], state["brief_summary"], state["routine_host"]) == ("never_set_up", None, None)
    assert (state["setup"]["started"], state["setup"]["next_step"]) == (False, "background"), "onboarding starts over"
    status = _data(*await _read(api_client, "/picks/status"))
    assert (status["setup"]["next_step"], status["setup"]["saved_parts"]) == ("background", [])
    _refused(*await _write(api_client, "POST", "/picks/runs", {}), "brief_required")
    # Removing again finds no CV, reading or brief, and fails nothing.
    assert (await api_client.delete("/api/picks/setup")).json() == {
        "briefs": 0, "readings": 0, "documents": 0, "verdicts": 2, "told": 0,
    }

    # Setting up again is a new brief with a number no verdict was made under, and the roles are read afresh.
    again = _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "reason": "Starting over.", "urgency": "open", "pulls": [{"text": "Owns a product"}],
        "activate": True,
    }))
    assert again["version"] == 3, "versions 1 and 2 were judged under, and are not given out again"
    _data(*await _write(api_client, "PUT", "/picks/mode", {"state": "on"}))
    fresh = await _begin(api_client)
    assert jobs["staff"] in {posting["job"] for posting in fresh["batch"]}
    assert await _outcomes(api_client, fresh, [_pick(jobs["staff"], [
        _reason("Owns pricing", " end to end."), _reason("Leads a team", " of six.", "urgency"),
    ])]) == {jobs["staff"]: None}
    assert [row["job"] for row in _data(*await _read(api_client, "/picks"))["picks"]] == [jobs["staff"]]


async def test_the_daily_limit_starts_at_a_thousand_and_the_person_changes_it_in_the_app_or_through_the_assistant(
    api_client, db_session, workspace,
):
    assert (await _state(api_client))["daily_limit"] == 1000
    assert _data(*await _read(api_client, "/picks/status"))["volume"]["daily_cap"] == 1000

    # Through the assistant, naming the limit alone: the mode and its clock stay as they were.
    before = await get_top_picks_settings(db_session)
    changed = _data(*await _write(api_client, "PUT", "/picks/mode", {"daily_cap": 2}))
    assert (changed["daily_cap"], changed["state"]) == (2, "on")
    assert datetime.fromisoformat(changed["enabled_at"]) == before.enabled_at
    async with _fresh(db_session) as session:
        listed = await session.scalar(
            select(AgentActivity).where(AgentActivity.operation == "picks.switch").order_by(AgentActivity.id.desc())
        )
    assert (listed.summary, listed.changes) == ("Changed the top picks settings", [])
    first = await _begin(api_client)
    assert first["counts"] == {"waiting": 3, "ruled_out_by_rules": 1, "handed": 2, "held_back": 1}

    # In the app: the same number, read back by both.
    in_app = await api_client.put("/api/picks/mode", json={"daily_limit": 300})
    assert in_app.status_code == 200 and (in_app.json()["daily_limit"], in_app.json()["state"]) == (300, "on")
    assert _data(*await _read(api_client, "/picks/status"))["volume"]["daily_cap"] == 300
    # The role the lower limit held back is read the same day once the limit allows it, beside the two
    # the first run was handed and never judged.
    assert (await _begin(api_client))["counts"] == {
        "waiting": 3, "ruled_out_by_rules": 1, "handed": 3, "held_back": 0,
    }

    for refused in ({"daily_limit": 0}, {"daily_limit": 5001}, {}):
        assert (await api_client.put("/api/picks/mode", json=refused)).status_code == 422
    _refused(*await _write(api_client, "PUT", "/picks/mode", {"daily_cap": 5001}), "invalid_input")
    assert (await _state(api_client))["daily_limit"] == 300

    # Pausing keeps the person's number; Remove returns it to the default.
    assert (await api_client.put("/api/picks/mode", json={"state": "off"})).json()["daily_limit"] == 300
    await api_client.delete("/api/picks/setup")
    assert (await _state(api_client))["daily_limit"] == 1000


async def test_the_first_run_after_setup_reads_the_roles_already_open_and_a_resumed_mode_reads_what_arrived_meanwhile(
    api_client, db_session, workspace,
):
    jobs = workspace["jobs"]
    # The mode was turned on a moment ago; every role on the Board was open hours before that.
    await update_top_picks_settings(db_session, enabled_at=datetime.now(UTC))
    await db_session.commit()

    status = _data(*await _read(api_client, "/picks/status"))
    assert status["routine"]["waiting"] == 3
    # They wait from when the mode was turned on, not from when they were first seen.
    assert datetime.fromisoformat(status["routine"]["oldest_waiting_since"]) > workspace["now"]
    first = await _begin(api_client)
    assert {posting["job"] for posting in first["batch"]} == {jobs["staff"], jobs["principal"], jobs["lead"]}
    await _outcomes(api_client, first, [
        {"job": posting["job"], "verdict": "pass", "pass_code": "not_better"} for posting in first["batch"]
    ])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": first["run"], "outcome": "finished"}))

    assert (await api_client.put("/api/picks/mode", json={"state": "off"})).json()["state"] == "off"
    arrived = make_job("arrived", company="stripe", title="Principal Product Manager, Identity",
                       level_band="principal", first_seen=datetime.now(UTC), last_seen=datetime.now(UTC),
                       content_hash="h-arrived")
    db_session.add(arrived)
    await db_session.commit()
    assert (await api_client.put("/api/picks/mode", json={"state": "on"})).json()["state"] == "on"

    resumed = await _begin(api_client)
    assert [posting["job"] for posting in resumed["batch"]] == [arrived.id], "seen during the pause, read after it"


# --------------------------------------------------------------------------- #
# The Top picks screen: the Radar's own list, narrowed to the picks
# --------------------------------------------------------------------------- #


async def _radar(api_client, **params) -> dict:
    response = await api_client.get("/api/jobs", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _judged(api_client, workspace) -> None:
    """Two picks (staff, then principal a little later), a pass and nothing on the fourth role."""
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(jobs["staff"])])
    await _outcomes(api_client, run, [
        _pick(jobs["principal"], [_reason("Leads risk", " for the whole company.", "p1"),
                                  _reason("Stripe", " is on your list.", "targets")]),
        {"job": jobs["lead"], "verdict": "pass", "pass_code": "not_better"},
    ])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": run["run"], "outcome": "finished"}))


async def test_the_radar_list_narrowed_to_picks_is_the_radars_rows_with_their_reasons(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)
    # The app reads its own list: the assistant's switches do not gate it and nothing is logged as the assistant's.
    await set_agent_access(db_session, AgentAccessConfig(enabled=False, allow_writes=False))
    await db_session.commit()
    async with _fresh(db_session) as session:
        logged = await session.scalar(select(func.count()).select_from(AgentActivity))

    picks = await _radar(api_client, top_picks=True)
    radar = await _radar(api_client)

    assert picks["total"] == 2 and radar["total"] == 4
    assert [row["id"] for row in picks["items"]] == [jobs["principal"], jobs["staff"]], "newest pick first"
    by_id = {row["id"]: row for row in radar["items"]}
    for row in picks["items"]:
        plain = by_id[row["id"]]
        assert {key: value for key, value in row.items() if key not in ("pick_reasons", "picked_at")} == plain
        assert "pick_reasons" not in plain and "picked_at" not in plain, "the Radar's own rows are unchanged"
    staff = next(row for row in picks["items"] if row["id"] == jobs["staff"])
    assert staff["pick_reasons"] == [
        {"opening": "Staff level", "rest": ", one step above your Senior role today."},
        {"opening": "240,000 to 310,000 base", "rest": ", above the 210,000 you hold."},
    ]
    assert datetime.fromisoformat(staff["picked_at"]) > workspace["now"]
    async with _fresh(db_session) as session:
        assert await session.scalar(select(func.count()).select_from(AgentActivity)) == logged

    # Every Radar control still narrows, orders and pages the picks.
    assert [row["id"] for row in (await _radar(api_client, top_picks=True, company="stripe"))["items"]] == [jobs["principal"]]
    async with _fresh(db_session) as session:
        await session.execute(update(Job).values(search_vector=func.to_tsvector("english", Job.title)))
        await session.commit()
    assert [row["id"] for row in (await _radar(api_client, top_picks=True, q="Pricing"))["items"]] == [jobs["staff"]]
    assert (await _radar(api_client, top_picks=True, q="Billing"))["total"] == 0, "a role that is no pick is not found"
    assert (await _radar(api_client, q="Billing"))["total"] == 1
    assert [row["id"] for row in (await _radar(api_client, top_picks=True, discloses_pay=True))["items"]] == [
        jobs["staff"],
    ]
    assert [row["id"] for row in (await _radar(api_client, top_picks=True, level_band="principal"))["items"]] == [
        jobs["principal"],
    ]
    by_title = await _radar(api_client, top_picks=True, sort="title", order="asc")
    assert [row["title"] for row in by_title["items"]] == [
        "Principal Product Manager, Risk", "Staff Product Manager, Pricing",
    ]
    oldest_first = await _radar(api_client, top_picks=True, order="asc")
    assert [row["id"] for row in oldest_first["items"]] == [jobs["staff"], jobs["principal"]]
    second = await _radar(api_client, top_picks=True, limit=1, offset=1)
    assert (second["total"], [row["id"] for row in second["items"]]) == (2, [jobs["staff"]])


async def test_newest_among_picks_is_the_newest_pick_not_the_newest_posting(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)
    # The staff role was posted last, but picked first.
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["staff"]).values(first_seen=datetime.now(UTC)))
        await session.commit()

    assert [row["id"] for row in (await _radar(api_client, top_picks=True))["items"]] == [
        jobs["principal"], jobs["staff"],
    ]
    # Control: on the Radar itself Newest is still the newest posting.
    assert (await _radar(api_client))["items"][0]["id"] == jobs["staff"]


async def test_removed_picks_read_newest_removal_first_not_newest_pick_first(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)
    assert [row["id"] for row in (await _radar(api_client, top_picks=True))["items"]] == [
        jobs["principal"], jobs["staff"],
    ]
    for job in (jobs["principal"], jobs["staff"]):
        await api_client.put(f"/api/jobs/{job}/feedback", json={"verdict": "dismissed", "reason": "company"})
    async with _fresh(db_session) as session:
        await session.execute(update(JobFeedback).where(JobFeedback.job_id == jobs["staff"]).values(
            created_at=datetime.now(UTC) + timedelta(minutes=5),
        ))
        await session.commit()

    removed = await _radar(api_client, top_picks=True, dismissed_only=True)

    assert [row["id"] for row in removed["items"]] == [jobs["staff"], jobs["principal"]]


async def test_hidden_picks_list_with_the_assistants_reasons_and_the_persons_own(
    api_client, db_session, workspace,
):
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)
    await api_client.put(f"/api/jobs/{jobs['staff']}/feedback", json={
        "verdict": "dismissed", "reason": "pay_too_low", "reason_text": "Under what I hold.",
    })
    await api_client.put(f"/api/jobs/{jobs['principal']}/feedback", json={"verdict": "dismissed"})
    # A role the person dismissed that no assistant picked is not a removed pick.
    await api_client.put(f"/api/jobs/{jobs['lead']}/feedback", json={"verdict": "dismissed", "reason": "wrong_role"})
    # Hidden carries no status: a removed pick whose posting closed stays listed.
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["principal"]).values(status="closed"))
        await session.commit()

    removed = await _radar(api_client, top_picks=True, dismissed_only=True, status="")

    by_id = {row["id"]: row for row in removed["items"]}
    assert set(by_id) == {jobs["staff"], jobs["principal"]}
    assert by_id[jobs["staff"]]["pick_reasons"][0] == {
        "opening": "Staff level", "rest": ", one step above your Senior role today.",
    }
    assert (by_id[jobs["staff"]]["dismiss_reason"], by_id[jobs["staff"]]["dismiss_reason_text"]) == (
        "pay_too_low", "Under what I hold.",
    )
    assert (by_id[jobs["principal"]]["dismiss_reason"], by_id[jobs["principal"]]["dismiss_reason_text"]) == (
        None, None,
    ), "removed without a reason"
    radar = await _radar(api_client, dismissed_only=True, status="")
    assert {row["id"] for row in radar["items"]} == {jobs["staff"], jobs["principal"], jobs["lead"]}
    assert not any("dismiss_reason" in row for row in radar["items"]), "the Radar's own rows are unchanged"
    picks = await _radar(api_client, top_picks=True)
    assert picks["total"] == 0 and removed["total"] == 2

    await api_client.delete(f"/api/jobs/{jobs['staff']}/feedback")

    assert [row["id"] for row in (await _radar(api_client, top_picks=True, dismissed_only=True, status=""))["items"]] == [
        jobs["principal"],
    ]
    put_back = (await _radar(api_client, top_picks=True))["items"]
    assert [row["id"] for row in put_back] == [jobs["staff"]]
    assert "dismiss_reason" not in put_back[0], "a pick that stands carries no reason for removing it"


async def test_a_role_top_picks_should_not_show_is_never_listed_as_a_pick(api_client, db_session, workspace):
    """A hidden role, a hidden company, a role outside the scope top picks reads,
    and a closed posting: each leaves the list, as it leaves the Radar."""
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)

    async def listed() -> set[int]:
        return {row["id"] for row in (await _radar(api_client, top_picks=True))["items"]}

    assert await listed() == {jobs["staff"], jobs["principal"]}

    await api_client.put(f"/api/jobs/{jobs['staff']}/feedback", json={"verdict": "dismissed", "reason": "company"})
    assert await listed() == {jobs["principal"]}, "Hiding removes it here as on the Radar"
    assert [row["id"] for row in (await _radar(api_client, top_picks=True, dismissed_only=True))["items"]] == [
        jobs["staff"]
    ]
    await api_client.delete(f"/api/jobs/{jobs['staff']}/feedback")

    async with _fresh(db_session) as session:
        await session.execute(update(TrackedCompany).where(TrackedCompany.slug == "stripe").values(visible=False))
        await session.commit()
    assert await listed() == {jobs["staff"]}, "a hidden company's role is no pick to show"
    async with _fresh(db_session) as session:
        await session.execute(update(TrackedCompany).where(TrackedCompany.slug == "stripe").values(visible=True))
        await session.commit()
    # The scope the list reads is top picks' own, so the Board's projection
    # alone no longer decides: a pick the person's own net still admits stays
    # listed where they read their picks
    # (`docs/decisions/0037-top-picks-reads-its-own-scope.md`).
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["staff"]).values(in_scope=False))
        await session.commit()
    assert await listed() == {jobs["staff"], jobs["principal"]}, "the Board's own flag does not decide here"
    _data(*await _write(api_client, "PATCH", "/picks/scope", {"if_revision": 1, "remove_levels": ["staff"]}))
    assert await listed() == {jobs["principal"]}, "a role the top picks scope leaves out is no pick to show"
    _data(*await _write(api_client, "PATCH", "/picks/scope", {"if_revision": 2, "add_levels": ["staff"]}))
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["staff"]).values(in_scope=True))
        await session.execute(update(Job).where(Job.id == jobs["principal"]).values(status="closed"))
        await session.commit()
    assert await listed() == {jobs["staff"]}, "nor a closed one"


async def test_only_a_pick_that_stands_is_listed(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    trial = await _begin(api_client, trial=True)
    await _outcomes(api_client, trial, [_pick(jobs["lead"])])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": trial["run"], "outcome": "finished"}))
    run = await _begin(api_client)
    await _outcomes(api_client, run, [
        _pick(jobs["staff"]),
        {"job": jobs["principal"], "verdict": "near_miss", "against_baseline": "comparable",
         "reasons": [_reason("Leads risk", ", but on call.", "r1")]},
    ])

    # Not the trial's pick, not the near miss, not the role nobody judged.
    assert [row["id"] for row in (await _radar(api_client, top_picks=True))["items"]] == [jobs["staff"]]

    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 1, "reason": "Not Google.",
        "rules": [{"id": "r1", "text": "No on-call"},
                  {"text": "Not Google", "check": {"form": "avoid_companies", "companies": ["google"]}}],
    }))
    assert (await _radar(api_client, top_picks=True))["total"] == 0, "a new hard rule takes the pick away at once"


async def test_the_filter_options_of_the_picks_offer_only_what_the_picks_contain(api_client, workspace):
    await _judged(api_client, workspace)

    picks = (await api_client.get("/api/facets", params={"top_picks": True})).json()
    radar = (await api_client.get("/api/facets")).json()

    assert (picks["total"], radar["total"]) == (2, 4)
    assert picks["counts"]["company"] == {"google": 1, "stripe": 1}
    assert radar["counts"]["company"] == {"google": 2, "stripe": 2}
    assert picks["counts"]["level_band"] == {"staff": 1, "principal": 1}
    assert radar["counts"]["level_band"] == {"staff": 2, "principal": 2}
    assert picks["counts"]["location_group"] == {"silicon_valley": 2}
    assert set(picks["families"]) == {"product_management"} and len(radar["families"]) > 1

    # A pick the person removed no longer offers its company.
    await api_client.put(f"/api/jobs/{workspace['jobs']['staff']}/feedback", json={"verdict": "dismissed"})
    removed = (await api_client.get("/api/facets", params={"top_picks": True})).json()
    assert (removed["total"], removed["counts"]["company"], set(removed["companies"])) == (1, {"stripe": 1}, {"stripe"})


async def test_the_picks_total_counts_a_place_set_through_its_picked_member(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    await _judged(api_client, workspace)
    # The staff pick turns out to be one place of a role listed at two, and the
    # other place was seen first: it would stand for the role on the Radar.
    async with _fresh(db_session) as session:
        elsewhere = make_job(
            "staff-nyc", title="Staff Product Manager, Pricing", first_seen=workspace["now"] - timedelta(days=1),
            last_seen=workspace["now"], content_hash="h-staff-nyc", locations=["New York, NY, USA"],
            location_groups=["nyc"],
        )
        session.add(elsewhere)
        place_set = JobPlaceSet(company="google", title="staff product manager pricing", text_hash="0" * 32, size=2,
                                places=["New York, NY, USA", "Mountain View, CA, USA"], rule_version="t1")
        session.add(place_set)
        await session.flush()
        session.add_all([JobPlaceSetMember(job_id=job_id, set_id=place_set.id, status="auto")
                         for job_id in (elsewhere.id, jobs["staff"])])
        await session.commit()

    picks = await _radar(api_client, top_picks=True)
    facets = (await api_client.get("/api/facets", params={"top_picks": True})).json()

    assert {row["id"] for row in picks["items"]} == {jobs["staff"], jobs["principal"]}
    assert facets["total"] == picks["total"] == 2
    assert facets["counts"]["company"] == {"google": 1, "stripe": 1}
    # Control: the Radar's own total counts the role once too.
    assert (await api_client.get("/api/facets")).json()["total"] == 4


async def test_rejected_pick_facets_count_the_marked_postings_each_option_lists(api_client, db_session, workspace):
    jobs = workspace["jobs"]
    run = await _begin(api_client)
    await _outcomes(api_client, run, [_pick(jobs[key]) for key in ("staff", "principal", "lead")])

    async with _fresh(db_session) as session:
        await set_enabled_locations(session, ["silicon_valley", "new_york", "united_states"])
        place_set = JobPlaceSet(
            company="stripe", title="product manager", text_hash="0" * 32, size=2,
            places=["New York, NY, USA", "Mountain View, CA, USA"], rule_version="t1",
        )
        session.add(place_set)
        await session.flush()
        for key in ("principal", "lead"):
            session.add(JobPlaceSetMember(job_id=jobs[key], set_id=place_set.id, status="auto"))
        await session.execute(update(Job).where(Job.id == jobs["principal"]).values(
            location_groups=["new_york", "united_states"],
        ))
        await session.execute(update(Job).where(Job.id == jobs["lead"]).values(
            location_groups=["silicon_valley", "united_states"],
        ))
        await session.commit()
    for key in ("principal", "lead", "underpaid"):
        response = await api_client.put(f"/api/jobs/{jobs[key]}/feedback", json={"verdict": "dismissed"})
        assert response.status_code == 200, response.text

    showing = {"top_picks": True, "dismissed_only": True, "status": ""}

    async def facets(**params):
        response = await api_client.get("/api/facets", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    assert (await facets(**showing))["counts"]["company"] == {"stripe": 2}
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["principal"]).values(status="closed"))
        await session.commit()

    rejected = await facets(**showing)
    assert rejected["total"] == 2
    assert set(rejected["companies"]) == {"stripe"}
    assert set(rejected["location_groups"]) == {"silicon_valley", "united_states", "new_york"}
    assert {row["id"] for row in (await _radar(api_client, **showing))["items"]} == {jobs["principal"], jobs["lead"]}
    for field, value, keys in [
        ("company", "stripe", ("principal", "lead")),
        ("location_group", "united_states", ("principal", "lead")),
        ("location_group", "new_york", ("principal",)),
        ("location_group", "silicon_valley", ("lead",)),
    ]:
        selected = await _radar(api_client, **showing, **{field: value})
        assert {row["id"] for row in selected["items"]} == {jobs[key] for key in keys}
        assert rejected["counts"][field][value] == selected["total"] == len(keys)
    assert (await facets(**{**showing, "status": "open"}))["counts"]["company"] == {"stripe": 1}

    active = await facets(top_picks=True)
    assert active["counts"]["company"] == {"google": 1}
    assert active["total"] == (await _radar(api_client, top_picks=True))["total"] == 1
    assert "new_york" not in active["location_groups"]
    assert (await facets())["counts"]["company"] == {"google": 2, "stripe": 1}
    assert (await facets(status="open"))["total"] == (await _radar(api_client))["total"] == 1
    assert (await facets(dismissed_only=True, status=""))["total"] == 3

    response = await api_client.delete(f"/api/jobs/{jobs['lead']}/feedback")
    assert response.status_code == 200, response.text
    assert (await facets(**showing))["counts"]["location_group"] == {"new_york": 1, "united_states": 1}

    async with _fresh(db_session) as session:
        await session.execute(update(TrackedCompany).where(TrackedCompany.slug == "stripe").values(visible=False))
        await session.commit()
    assert (await facets(**showing))["total"] == (await _radar(api_client, **showing))["total"] == 0


async def test_the_state_says_how_the_checks_stand_and_what_the_week_held(api_client, db_session, workspace, monkeypatch):
    jobs = workspace["jobs"]
    # Only a host `connect` sets up has files to read: asking about any other is a defect.
    connections: dict[str, str | None] = {"claude-code": "rule_missing", "codex": "connected"}
    monkeypatch.setattr(agent_hosts, "connection", lambda host: connections[host])
    before = await _state(api_client)
    assert (before["health"], before["waiting"], before["read_this_week"], before["passed_this_week"]) == (
        "never_ran", 3, 0, 0,
    )
    assert before["routine_host_connection"] is None, "no assistant is named as running the checks yet"

    await update_top_picks_settings_through(api_client)
    await _judged(api_client, workspace)
    after = await _state(api_client)
    assert (after["health"], after["waiting"], after["read_this_week"], after["passed_this_week"]) == (
        "healthy", 0, 3, 1,
    )
    assert after["routine_host_connection"] == "rule_missing", "it asks before each command"
    assert after["last_check"]["note"] is None

    # A role read twice this week counts once; one judged before the week does not count.
    async with _fresh(db_session) as session:
        await session.execute(update(Job).where(Job.id == jobs["lead"]).values(content_hash="h-lead-2"))
        await session.execute(
            update(PickVerdict).where(PickVerdict.job_id == jobs["principal"])
            .values(created_at=datetime.now(UTC) - timedelta(days=8))
        )
        await session.commit()
    again = await _begin(api_client)
    assert (await _state(api_client))["waiting"] == 1
    await _outcomes(api_client, again, [{"job": jobs["lead"], "verdict": "pass", "pass_code": "other"}])
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {
        "run": again["run"], "outcome": "stopped", "note": "The plan's limit was reached.",
    }))

    stopped = await _state(api_client)
    assert (stopped["read_this_week"], stopped["passed_this_week"]) == (2, 1)
    assert (stopped["health"], stopped["last_check"]["outcome"], stopped["last_check"]["note"]) == (
        "stopped_early", "stopped", "The plan's limit was reached.",
    )
    connections["claude-code"] = None
    assert (await _state(api_client))["routine_host_connection"] is None, "no longer connected"
