"""Proposals to a role's interview rounds, through the real routes on real
Postgres.

An assistant proposes from a recruiter's mail (`pursuits.propose`); the person
accepts or dismisses on the role's page. Nothing changes before the answer,
no answer moves the role's stage, the same message is one proposal however
often it is read, and a dismissed one stays dismissed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio

from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import Job

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
THURSDAY = (NOW + timedelta(days=3)).replace(hour=15, minute=0, second=0)


def _iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    """Two roles at Interviewing, each with a screen in two days."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    jobs = [
        Job(company=company, req_id=f"r{n}", dedupe_key=f"{company}:r{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/r{n}", status="open", level_band="staff",
            first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True)
        for n, company in ((1, "acme"), (2, "globex"))
    ]
    db_session.add_all(jobs)
    await db_session.commit()
    return jobs[0].id, jobs[1].id


async def _interviewing(api_client, job_id: int) -> int:
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": "interviewing"})
    assert response.status_code == 200, response.text
    response = await api_client.post(
        f"/api/jobs/{job_id}/pursuit/interviews", json={"label": "Screen", "scheduled_at": _iso(NOW + timedelta(days=2))}
    )
    assert response.status_code == 200, response.text
    return response.json()["interview"]["id"]


async def _propose(api_client, job_id: int, body: dict[str, Any], n: int) -> tuple[int, dict]:
    response = await api_client.post(
        f"{PREFIX}/pursuits/{job_id}/proposals", json=body, headers={IDEMPOTENCY_KEY_HEADER: f"idk_{n:032d}"}
    )
    return response.status_code, response.json()


def _new_round(message: str = "<m1@mail.example.test>") -> dict[str, Any]:
    return {
        "kind": "round_add", "message_id": message,
        "round": {"label": "Technical", "scheduled_at": _iso(THURSDAY), "format": "video"},
        "reason": "The recruiter asks to meet the team on Thursday at 3pm.",
    }


async def _detail(api_client, job_id: int) -> dict:
    response = await api_client.get(f"/api/applications/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _history(api_client, job_id: int) -> list[dict]:
    response = await api_client.get(f"/api/applications/{job_id}/activity")
    assert response.status_code == 200, response.text
    return [item for item in response.json()["items"] if item["kind"] == "event"]


async def _pipeline(api_client, job_id: int) -> tuple[str, list[tuple[str, str | None, str | None]]]:
    detail = await _detail(api_client, job_id)
    return detail["application"]["stage"], [
        (r["label"], r["scheduled_at"], r["outcome"]) for r in detail["interviews"]
    ]


async def _answer(api_client, job_id: int, proposal_id: int, verb: str):
    return await api_client.post(f"/api/jobs/{job_id}/pursuit/proposals/{proposal_id}/{verb}")


async def test_a_proposal_from_mail_waits_and_changes_nothing(api_client, db_session, roles):
    job, _ = roles
    await _interviewing(api_client, job)
    before, history = await _pipeline(api_client, job), await _history(api_client, job)

    status, body = await _propose(api_client, job, _new_round(), 1)

    assert status == 200, body
    assert body["data"]["status"] == "pending" and body["data"]["created"] is True
    detail = await _detail(api_client, job)
    assert [(p["kind"], p["source"], p["actor"], p["fields"]["label"]) for p in detail["proposals"]] == [
        ("round_add", "mail", "agent", "Technical")
    ]
    assert detail["proposals"][0]["reason"] == "The recruiter asks to meet the team on Thursday at 3pm."
    assert await _pipeline(api_client, job) == before
    assert await _history(api_client, job) == history


async def test_the_same_message_read_twice_is_one_proposal(api_client, db_session, roles):
    job, _ = roles
    await _interviewing(api_client, job)

    _, first = await _propose(api_client, job, _new_round(), 1)
    status, again = await _propose(api_client, job, _new_round(), 2)

    assert status == 200
    assert again["data"]["id"] == first["data"]["id"] and again["data"]["created"] is False
    assert len((await _detail(api_client, job))["proposals"]) == 1
    # Another message is another proposal.
    _, other = await _propose(api_client, job, _new_round("<m2@mail.example.test>"), 3)
    assert other["data"]["created"] is True and other["data"]["id"] != first["data"]["id"]


async def test_a_dismissed_proposal_leaves_the_pipeline_and_is_never_raised_again(api_client, db_session, roles):
    job, _ = roles
    await _interviewing(api_client, job)
    board_before = (await api_client.get("/api/applications")).json()
    _, proposed = await _propose(api_client, job, _new_round(), 1)
    before, history = await _pipeline(api_client, job), await _history(api_client, job)

    response = await _answer(api_client, job, proposed["data"]["id"], "dismiss")

    assert response.status_code == 200, response.text
    assert response.json()["proposal"]["status"] == "dismissed"
    assert await _pipeline(api_client, job) == before
    assert await _history(api_client, job) == history
    assert (await api_client.get("/api/applications")).json() == board_before
    assert (await _detail(api_client, job))["proposals"] == []

    _, again = await _propose(api_client, job, _new_round(), 2)

    assert again["data"]["status"] == "dismissed" and again["data"]["created"] is False
    assert (await _detail(api_client, job))["proposals"] == []
    # An answered proposal is answered once.
    assert (await _answer(api_client, job, proposed["data"]["id"], "accept")).json()["detail"]["code"] == (
        "proposal-answered"
    )


async def test_accepting_a_new_round_adds_it_last_and_tells_history_where_it_came_from(api_client, db_session, roles):
    job, _ = roles
    await _interviewing(api_client, job)
    _, proposed = await _propose(api_client, job, _new_round(), 1)

    response = await _answer(api_client, job, proposed["data"]["id"], "accept")

    assert response.status_code == 200, response.text
    added = response.json()["interview"]
    assert (added["label"], added["position"], added["format"]) == ("Technical", 2, "video")
    assert datetime.fromisoformat(added["scheduled_at"]) == THURSDAY
    stage, rounds = await _pipeline(api_client, job)
    assert stage == "interviewing" and [r[0] for r in rounds] == ["Screen", "Technical"]
    told = (await _history(api_client, job))[0]
    assert told["source"] == "mail" and told["from_stage"] == told["to_stage"] == "interviewing"
    assert told["interview"]["action"] == "added" and told["interview"]["label"] == "Technical"
    assert (await _detail(api_client, job))["proposals"] == []
    second = await _answer(api_client, job, proposed["data"]["id"], "accept")
    assert second.status_code == 409 and second.json()["detail"]["code"] == "proposal-answered"
    assert second.json()["detail"]["message"] == "the proposal is accepted already"


async def test_accepting_a_round_leaves_the_stage_where_the_person_put_it(api_client, db_session, roles):
    job, _ = roles
    response = await api_client.put(f"/api/jobs/{job}/pursuit", json={"stage": "applied"})
    assert response.status_code == 200, response.text
    _, proposed = await _propose(api_client, job, _new_round(), 1)

    response = await _answer(api_client, job, proposed["data"]["id"], "accept")

    assert response.status_code == 200, response.text
    stage, rounds = await _pipeline(api_client, job)
    assert stage == "applied" and [r[0] for r in rounds] == ["Technical"]
    told = (await _history(api_client, job))[0]
    assert told["from_stage"] == told["to_stage"] == "applied" and told["interview"]["action"] == "added"


async def test_one_message_moving_two_rounds_is_a_proposal_for_each(api_client, db_session, roles):
    job, _ = roles
    screen = await _interviewing(api_client, job)
    response = await api_client.post(
        f"/api/jobs/{job}/pursuit/interviews", json={"label": "Team", "scheduled_at": _iso(NOW + timedelta(days=4))}
    )
    team = response.json()["interview"]["id"]
    mail = "<moves@mail.example.test>"

    def moved(round_id: int, days: int) -> dict[str, Any]:
        return {"kind": "round_date", "message_id": mail, "interview_id": round_id,
                "date": {"scheduled_at": _iso(THURSDAY + timedelta(days=days))}}

    _, first = await _propose(api_client, job, moved(screen, 1), 1)
    _, second = await _propose(api_client, job, moved(team, 2), 2)
    assert first["data"]["created"] is True and second["data"]["created"] is True
    assert first["data"]["id"] != second["data"]["id"]
    # Read again, each is the proposal kept, and a dismissed one stays dismissed.
    await _answer(api_client, job, first["data"]["id"], "dismiss")
    _, again = await _propose(api_client, job, moved(screen, 1), 3)
    assert (again["data"]["id"], again["data"]["created"]) == (first["data"]["id"], False)
    assert [p["id"] for p in (await _detail(api_client, job))["proposals"]] == [second["data"]["id"]]


async def test_one_message_adding_two_rounds_is_a_proposal_for_each_and_the_same_round_again_is_one(
    api_client, db_session, roles,
):
    job, _ = roles
    await _interviewing(api_client, job)
    mail = "<two-rounds@mail.example.test>"

    def added(label: str) -> dict[str, Any]:
        return {"kind": "round_add", "message_id": mail, "round": {"label": label}}

    _, technical = await _propose(api_client, job, added("Technical"), 1)
    _, manager = await _propose(api_client, job, added("Hiring manager"), 2)
    assert technical["data"]["created"] is True and manager["data"]["created"] is True
    assert technical["data"]["id"] != manager["data"]["id"]
    # The same round from the same message, named with other spacing or case, is the one kept.
    _, again = await _propose(api_client, job, added(" hiring  MANAGER "), 3)
    assert (again["data"]["id"], again["data"]["created"]) == (manager["data"]["id"], False)

    # A message id holding a space and a name are never read as another pair.
    def pair(message: str, label: str) -> dict[str, Any]:
        return {"kind": "round_add", "message_id": message, "round": {"label": label}}

    _, spaced = await _propose(api_client, job, pair("<a b>", "c"), 4)
    _, other = await _propose(api_client, job, pair("<a", "b> c"), 5)
    assert spaced["data"]["created"] is True and other["data"]["created"] is True
    assert spaced["data"]["id"] != other["data"]["id"]


async def test_accepting_a_new_date_or_a_cancellation_changes_that_round_in_its_place(api_client, db_session, roles):
    job, _ = roles
    screen = await _interviewing(api_client, job)
    moved = THURSDAY + timedelta(days=1)
    _, dated = await _propose(api_client, job, {
        "kind": "round_date", "message_id": "<m3@mail.example.test>", "interview_id": screen,
        "date": {"scheduled_at": _iso(moved)},
    }, 1)
    _, cancel = await _propose(api_client, job, {
        "kind": "round_cancel", "message_id": "<m4@mail.example.test>", "interview_id": screen,
    }, 2)

    await _answer(api_client, job, dated["data"]["id"], "accept")
    rounds = (await _detail(api_client, job))["interviews"]
    assert [(r["id"], r["position"]) for r in rounds] == [(screen, 1)]
    assert datetime.fromisoformat(rounds[0]["scheduled_at"]) == moved

    await _answer(api_client, job, cancel["data"]["id"], "accept")
    stage, after = await _pipeline(api_client, job)
    assert stage == "interviewing" and after[0][2] == "cancelled"
    assert [e["interview"]["action"] for e in (await _history(api_client, job))[:2]] == ["cancelled", "dated"]


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "round_add", "message_id": "<x@t>", "interview_id": 1, "round": {"label": "Final"}},
        {"kind": "round_add", "message_id": "<x@t>"},
        {"kind": "round_date", "message_id": "<x@t>", "interview_id": 1},
        {"kind": "round_cancel", "message_id": "<x@t>"},
        {"kind": "round_add", "message_id": "", "round": {"label": "Final"}},
        {"kind": "round_add", "message_id": "<x@t>", "round": {"label": "Final", "link": "javascript:alert(1)"}},
        {"kind": "round_add", "message_id": "<x@t>", "round": {"label": "Final", "all_day": True}},
        {"kind": "round_add", "message_id": "<x@t>", "round": {"label": "Final"}, "reason": "x" * 501},
    ],
    ids=["add-with-round-id", "add-without-round", "date-without-date", "cancel-without-round", "no-message",
         "link-not-web", "all-day-without-day", "reason-too-long"],
)
async def test_a_proposal_that_does_not_fit_its_kind_is_refused(api_client, db_session, roles, body):
    job, _ = roles
    await _interviewing(api_client, job)

    status, refused = await _propose(api_client, job, body, 1)

    assert refused["ok"] is False and refused["error"]["code"] == "invalid_input"
    assert status == outcome("invalid_input").http_status
    assert (await _detail(api_client, job))["proposals"] == []


async def test_a_proposal_names_a_round_of_its_own_role_on_the_board(api_client, db_session, roles):
    job, other = roles
    await _interviewing(api_client, job)
    elsewhere = await _interviewing(api_client, other)

    _, wrong_round = await _propose(api_client, job, {
        "kind": "round_cancel", "message_id": "<m5@t>", "interview_id": elsewhere,
    }, 1)
    assert wrong_round["error"]["code"] == "not_found"

    response = await api_client.post(
        f"{PREFIX}/pursuits/999999/proposals", json=_new_round(), headers={IDEMPOTENCY_KEY_HEADER: f"idk_{2:032d}"}
    )
    assert response.json()["error"]["code"] == "not_found"

    _, proposed = await _propose(api_client, job, _new_round(), 3)
    misplaced = await _answer(api_client, other, proposed["data"]["id"], "accept")
    assert misplaced.status_code == 404 and misplaced.json()["detail"]["code"] == "proposal-not-found"
    assert [p["id"] for p in (await _detail(api_client, job))["proposals"]] == [proposed["data"]["id"]]


async def test_with_writes_off_an_assistant_cannot_propose(api_client, db_session, roles):
    job, _ = roles
    await _interviewing(api_client, job)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await db_session.commit()

    _, refused = await _propose(api_client, job, _new_round(), 1)

    assert refused["ok"] is False and refused["error"]["code"] == "writes_disabled"
    assert (await _detail(api_client, job))["proposals"] == []
