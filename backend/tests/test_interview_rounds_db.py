"""An application's interview rounds as a sequence, through the real routes on
real Postgres.

A round takes the next place when it is added, whatever its date, and keeps
that place and its calendar name when its date changes or goes; a round may
have no date yet, and then is on no day, never all-day, and never the next
interview. Each round keeps the preparation ticked for it, and a new round
starts from what the rounds before it prepared.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tracker.agents.operations import applications as agent_applications
from tracker.agents.operations import pursuits as agent_pursuits
from tracker.db.models import Job

pytestmark = pytest.mark.asyncio


def _iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


async def _job(db_session, req: str = "r1") -> Job:
    now = datetime.now(UTC)
    job = Job(
        company="openai", req_id=req, dedupe_key=f"openai:{req}", title=f"Staff PM {req}",
        url=f"https://careers.example.test/{req}", level_band="staff", status="open",
        first_seen=now - timedelta(days=5), last_seen=now, in_scope=True,
    )
    db_session.add(job)
    await db_session.commit()
    return job


async def _add(api_client, job_id: int, label: str, at: datetime | None, **fields) -> dict:
    body = {"label": label, **({"scheduled_at": _iso(at)} if at is not None else {}), **fields}
    response = await api_client.post(f"/api/jobs/{job_id}/pursuit/interviews", json=body)
    assert response.status_code == 200, response.text
    return response.json()["interview"]


async def _patch(api_client, job_id: int, interview_id: int, **fields):
    return await api_client.patch(f"/api/jobs/{job_id}/pursuit/interviews/{interview_id}", json=fields)


async def _rounds(api_client, job_id: int) -> list[dict]:
    response = await api_client.get(f"/api/applications/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()["interviews"]


async def _card(api_client, job_id: int) -> dict:
    response = await api_client.get("/api/applications")
    assert response.status_code == 200, response.text
    return next(card for card in response.json()["applications"] if card["job_id"] == job_id)


async def _three_rounds(api_client, db_session) -> tuple[Job, dict, dict, dict]:
    """A role at Interviewing with a screen in two days, a technical round
    whose date is not known yet, and a final round in nine days."""
    job = await _job(db_session)
    await api_client.put(f"/api/jobs/{job.id}/pursuit", json={"stage": "interviewing"})
    now = datetime.now(UTC)
    screen = await _add(api_client, job.id, "Screen", now + timedelta(days=2))
    technical = await _add(api_client, job.id, "Technical", None, format="video")
    final = await _add(api_client, job.id, "Final", now + timedelta(days=9), format="onsite")
    return job, screen, technical, final


async def test_three_rounds_keep_their_sequence_when_the_middle_one_has_no_date(api_client, db_session):
    job, screen, technical, final = await _three_rounds(api_client, db_session)

    rounds = await _rounds(api_client, job.id)

    assert [(r["label"], r["position"]) for r in rounds] == [("Screen", 1), ("Technical", 2), ("Final", 3)]
    assert rounds[1]["scheduled_at"] is None and rounds[1]["all_day"] is False
    assert len({r["calendar_uid"] for r in rounds}) == 3
    card = await _card(api_client, job.id)
    # The next interview is the soonest one with a date; the undated round is
    # named on its own, for the person to get a date for.
    assert card["next_interview"]["id"] == screen["id"]
    assert card["unscheduled_round"] == {
        "id": technical["id"], "position": 2, "calendar_uid": technical["calendar_uid"],
        "label": "Technical", "scheduled_at": None, "all_day": False, "format": "video", "link": None,
    }
    assert card["awaiting_outcome"] is None


async def test_an_undated_round_is_on_no_day_of_the_calendar(api_client, db_session):
    job, screen, _technical, final = await _three_rounds(api_client, db_session)
    now = datetime.now(UTC)

    response = await api_client.get(
        "/api/applications/calendar",
        params={"start": _iso(now - timedelta(days=1)), "end": _iso(now + timedelta(days=30))},
    )

    assert response.status_code == 200, response.text
    assert [i["interview_id"] for i in response.json()["items"] if i["kind"] == "interview"] == [
        screen["id"], final["id"],
    ]


async def test_the_assistants_reads_name_an_undated_round_by_its_place(api_client, db_session):
    job, screen, technical, _final = await _three_rounds(api_client, db_session)

    item = await agent_pursuits.pursuit_of(db_session, job.id)
    board, _, _ = await agent_applications.board(
        db_session, agent_applications.BoardInput(), workspace_id="test"
    )
    card = next(c for c in board.applications if c.job_id == job.id)

    for read in (item, card):
        assert read.unscheduled_round is not None
        assert read.unscheduled_round.id == technical["id"]
        assert read.unscheduled_round.position == 2
        assert read.unscheduled_round.scheduled_at is None
        assert read.next_interview is not None and read.next_interview.position == 1
    assert item.model_dump(mode="json")["unscheduled_round"] == (await _card(api_client, job.id))["unscheduled_round"]


async def test_a_new_date_keeps_the_rounds_identity_and_its_place(api_client, db_session):
    job, screen, technical, final = await _three_rounds(api_client, db_session)
    now = datetime.now(UTC)

    # The technical round is booked after the final one, and the final one
    # moves before the screen: neither changes its place.
    moved = await _patch(api_client, job.id, technical["id"], scheduled_at=_iso(now + timedelta(days=20)))
    assert moved.status_code == 200, moved.text
    moved = await _patch(api_client, job.id, final["id"], scheduled_at=_iso(now + timedelta(days=1)), all_day=True)
    assert moved.status_code == 200, moved.text

    rounds = await _rounds(api_client, job.id)
    assert [(r["id"], r["position"], r["calendar_uid"]) for r in rounds] == [
        (screen["id"], 1, screen["calendar_uid"]),
        (technical["id"], 2, technical["calendar_uid"]),
        (final["id"], 3, final["calendar_uid"]),
    ]
    card = await _card(api_client, job.id)
    assert card["next_interview"]["id"] == final["id"]
    assert card["unscheduled_round"] is None


async def test_a_date_taken_away_leaves_the_round_in_its_place_and_not_all_day(api_client, db_session):
    job, screen, _technical, _final = await _three_rounds(api_client, db_session)
    dated = await _patch(api_client, job.id, screen["id"], all_day=True)
    assert dated.status_code == 200 and dated.json()["interview"]["all_day"] is True

    cleared = await _patch(api_client, job.id, screen["id"], scheduled_at=None)

    assert cleared.status_code == 200, cleared.text
    round_ = cleared.json()["interview"]
    assert (round_["position"], round_["scheduled_at"], round_["all_day"]) == (1, None, False)
    assert round_["calendar_uid"] == screen["calendar_uid"]
    # The first undated round in the sequence is now the screen.
    assert (await _card(api_client, job.id))["unscheduled_round"]["id"] == screen["id"]


async def test_removing_a_round_closes_up_the_ones_after_it(api_client, db_session):
    job, screen, technical, final = await _three_rounds(api_client, db_session)

    response = await api_client.delete(f"/api/jobs/{job.id}/pursuit/interviews/{screen['id']}")
    assert response.status_code == 200, response.text
    added = await _add(api_client, job.id, "Team lunch", None)

    rounds = await _rounds(api_client, job.id)
    assert [(r["id"], r["position"]) for r in rounds] == [
        (technical["id"], 1), (final["id"], 2), (added["id"], 3),
    ]


async def test_a_new_round_starts_from_what_the_rounds_before_it_prepared(api_client, db_session):
    job, screen, technical, _final = await _three_rounds(api_client, db_session)
    ticked = await _patch(api_client, job.id, screen["id"], prepared=["skill:python", "pay", "skill:python"])
    assert ticked.status_code == 200, ticked.text
    assert ticked.json()["interview"]["prepared"] == ["skill:python", "pay"]
    ticked = await _patch(api_client, job.id, technical["id"], prepared=["company", "pay"])
    assert ticked.status_code == 200, ticked.text

    carried = await _add(api_client, job.id, "Panel", None)
    chosen = await _add(api_client, job.id, "Founder chat", None, prepared=[])

    assert carried["prepared"] == ["skill:python", "pay", "company"]
    assert chosen["prepared"] == []
    # Each round keeps its own: ticking on the new one changes no other.
    await _patch(api_client, job.id, carried["id"], prepared=["company"])
    rounds = {r["id"]: r["prepared"] for r in await _rounds(api_client, job.id)}
    assert rounds[screen["id"]] == ["skill:python", "pay"]
    assert rounds[technical["id"]] == ["company", "pay"]


@pytest.mark.parametrize(
    "body",
    [
        {"label": "Screen", "all_day": True},
        {"label": "Screen", "prepared": ["skill:Python"]},
        {"label": "Screen", "prepared": ["notes"]},
        {"label": "Screen", "prepared": [f"skill:s{n}" for n in range(41)]},
        {"label": ""},
    ],
    ids=["all-day-without-a-day", "upper-case-slug", "unknown-key", "too-many", "no-name"],
)
async def test_a_round_that_cannot_be_kept_is_refused(api_client, db_session, body):
    job = await _job(db_session)
    await api_client.put(f"/api/jobs/{job.id}/pursuit", json={"stage": "interviewing"})

    response = await api_client.post(f"/api/jobs/{job.id}/pursuit/interviews", json=body)

    assert response.status_code == 422, response.text
    assert await _rounds(api_client, job.id) == []


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"all_day": True}, "all_day"),
        ({"all_day": True, "scheduled_at": None}, None),
        ({"prepared": None}, None),
        ({"label": None}, None),
    ],
    ids=["all-day-on-an-undated-round", "all-day-and-no-day", "null-prepared", "null-name"],
)
async def test_an_edit_that_cannot_be_kept_changes_nothing(api_client, db_session, fields, field):
    job, _screen, technical, _final = await _three_rounds(api_client, db_session)
    await _patch(api_client, job.id, technical["id"], prepared=["pay"])
    before = await _rounds(api_client, job.id)

    response = await _patch(api_client, job.id, technical["id"], **fields)

    assert response.status_code == 422, response.text
    if field is not None:
        assert response.json()["detail"]["params"]["field"] == field
    assert await _rounds(api_client, job.id) == before


async def test_a_round_is_reached_only_through_its_own_role(api_client, db_session):
    job, screen, _technical, _final = await _three_rounds(api_client, db_session)
    other = await _job(db_session, "r2")

    response = await _patch(api_client, other.id, screen["id"], scheduled_at=None)

    assert response.status_code == 404
    assert (await _rounds(api_client, job.id))[0]["scheduled_at"] is not None
