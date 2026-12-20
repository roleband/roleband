"""The funnel and the week through their real routes, on real Postgres.

Each history is written through the pipeline's own routes, then its moves are
dated: the record reads the rows those writes leave, so a change to how a
write records a move shows here. The rules are decision 0054's.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from tracker.agents import pipeline_record
from tracker.agents import pursuits as store
from tracker.db.models import Favorite, Job, Pursuit, PursuitEvent

pytestmark = pytest.mark.asyncio

NOW = datetime.now(UTC).replace(microsecond=0)
DAY = timedelta(days=1)


async def _job(db_session, req: str) -> Job:
    job = Job(
        company="acme", req_id=req, dedupe_key=f"acme:{req}", title=f"Product Manager {req}",
        url=f"https://careers.example.test/{req}", level_band="senior", status="open",
        first_seen=NOW - 30 * DAY, last_seen=NOW, in_scope=True,
    )
    db_session.add(job)
    await db_session.commit()
    return job


async def _history(
    api_client, db_session, req: str, moves: list[tuple[str, datetime]], *, starred_at: datetime | None
) -> int:
    """A role starred at `starred_at` (or never: then its first move saves
    it, in the same write), moved through `moves` by the person from the
    dashboard, each move dated as given. Answers the job id."""
    job = await _job(db_session, req)
    if starred_at is not None:
        assert (await api_client.put(f"/api/jobs/{job.id}/favorite")).status_code == 200
    for stage, _ in moves:
        response = await api_client.put(f"/api/jobs/{job.id}/pursuit", json={"stage": stage})
        assert response.status_code == 200, response.text
    await _date(db_session, job.id, [at for _, at in moves], starred_at=starred_at)
    return job.id


async def _date(db_session, job_id: int, times: list[datetime], *, starred_at: datetime | None) -> None:
    if not times:
        await db_session.execute(update(Favorite).where(Favorite.job_id == job_id).values(created_at=starred_at))
        await db_session.commit()
        return
    pursuit_id = await db_session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id))
    events = (
        await db_session.scalars(
            select(PursuitEvent.id)
            .where(PursuitEvent.pursuit_id == pursuit_id, pipeline_record.stage_changes())
            .order_by(PursuitEvent.id)
        )
    ).all()
    assert len(events) == len(times), "every move is one event that changes the stage"
    for event_id, at in zip(events, times, strict=True):
        await db_session.execute(update(PursuitEvent).where(PursuitEvent.id == event_id).values(created_at=at))
    await db_session.execute(update(Pursuit).where(Pursuit.id == pursuit_id).values(created_at=times[0]))
    await db_session.execute(
        update(Favorite).where(Favorite.job_id == job_id).values(created_at=starred_at or times[0])
    )
    await db_session.commit()


async def _funnel(api_client) -> dict[str, dict]:
    response = await api_client.get("/api/applications/funnel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert [s["stage"] for s in body["stages"]] == list(pipeline_record.STAGE_ORDER)
    return {s["stage"]: s | {"applications": body["applications"]} for s in body["stages"]}


async def _week(api_client, start: datetime, end: datetime) -> dict:
    response = await api_client.get(
        "/api/applications/week", params={"start": start.isoformat(), "end": end.isoformat()}
    )
    assert response.status_code == 200, response.text
    return response.json()


# --- the funnel ----------------------------------------------------------------------


async def test_an_empty_pipeline_lists_every_stage_at_zero(api_client, db_session):
    funnel = await _funnel(api_client)

    for stage in pipeline_record.STAGE_ORDER:
        assert funnel[stage]["reached"] == 0 and funnel[stage]["here_now"] == 0
        assert funnel[stage]["time_in_stage"] is None and funnel[stage]["stopped"] == []
    assert funnel["saved"]["applications"] == 0


async def test_a_skipped_stage_stays_in_the_funnel_empty(api_client, db_session):
    await _history(
        api_client, db_session, "a",
        [("researching", NOW - 20 * DAY), ("applied", NOW - 15 * DAY), ("interviewing", NOW - 5 * DAY)],
        starred_at=NOW - 25 * DAY,
    )
    await _history(api_client, db_session, "b", [("applied", NOW - 10 * DAY)], starred_at=NOW - 12 * DAY)

    funnel = await _funnel(api_client)

    assert funnel["networking"] == {
        "stage": "networking", "reached": 0, "here_now": 0, "time_in_stage": None, "stopped": [],
        "applications": 2,
    }
    assert [funnel[s]["reached"] for s in ("saved", "researching", "applied", "interviewing", "offer")] == [
        2, 1, 2, 1, 0,
    ]
    assert funnel["applied"]["here_now"] == 1 and funnel["interviewing"]["here_now"] == 1


async def test_time_in_stage_is_the_median_of_each_applications_finished_stays(api_client, db_session):
    for req, days in (("a", 2), ("b", 4), ("c", 9)):
        await _history(
            api_client, db_session, req,
            [("applied", NOW - 20 * DAY), ("interviewing", NOW - (20 - days) * DAY)],
            starred_at=NOW - 21 * DAY,
        )
    # Still at Applied: no time until it leaves, however long it has been there.
    await _history(api_client, db_session, "d", [("applied", NOW - 60 * DAY)], starred_at=NOW - 61 * DAY)

    applied = (await _funnel(api_client))["applied"]

    assert applied["time_in_stage"] == {"median_days": 4.0, "measured": 3}
    assert applied["reached"] == 4 and applied["here_now"] == 1


async def test_an_application_that_revisits_a_stage_counts_once_with_its_stays_added(api_client, db_session):
    await _history(
        api_client, db_session, "a",
        [
            ("applied", NOW - 30 * DAY),
            ("interviewing", NOW - 27 * DAY),  # 3 days at Applied
            ("applied", NOW - 20 * DAY),
            ("interviewing", NOW - 15 * DAY),  # 5 more
            ("rejected", NOW - 10 * DAY),
        ],
        starred_at=NOW - 31 * DAY,
    )

    funnel = await _funnel(api_client)

    assert funnel["applied"]["reached"] == 1
    assert funnel["applied"]["time_in_stage"] == {"median_days": 8.0, "measured": 1}
    assert funnel["interviewing"]["reached"] == 1
    assert funnel["interviewing"]["time_in_stage"] == {"median_days": 12.0, "measured": 1}
    assert funnel["interviewing"]["stopped"] == [{"ending": "rejected", "count": 1}]
    assert funnel["applied"]["stopped"] == []


async def test_an_application_back_in_a_stage_it_left_gives_that_stage_no_time_yet(api_client, db_session):
    await _history(
        api_client, db_session, "a",
        [("applied", NOW - 30 * DAY), ("interviewing", NOW - 27 * DAY), ("applied", NOW - 20 * DAY)],
        starred_at=NOW - 31 * DAY,
    )

    applied = (await _funnel(api_client))["applied"]

    assert applied["time_in_stage"] is None and applied["here_now"] == 1


async def test_an_application_recorded_straight_at_applied_names_no_stage_between(api_client, db_session):
    # Saved and moved in one write: Considering and Applied begin together.
    await _history(api_client, db_session, "a", [("applied", NOW - 3 * DAY)], starred_at=None)

    funnel = await _funnel(api_client)

    assert funnel["saved"]["reached"] == 1 and funnel["applied"]["reached"] == 1
    assert funnel["researching"]["reached"] == 0 and funnel["networking"]["reached"] == 0
    assert funnel["saved"]["time_in_stage"] == {"median_days": 0.0, "measured": 1}
    # Its clock at Applied started when it was recorded.
    assert funnel["applied"]["time_in_stage"] is None and funnel["applied"]["here_now"] == 1


async def test_applications_stop_at_the_last_stage_they_were_moving_in(api_client, db_session):
    await _history(
        api_client, db_session, "rejected",
        [("applied", NOW - 9 * DAY), ("interviewing", NOW - 8 * DAY), ("rejected", NOW - 7 * DAY)],
        starred_at=NOW - 10 * DAY,
    )
    # An ending changed to another keeps the stage it was reached from.
    await _history(
        api_client, db_session, "changed",
        [("offer", NOW - 9 * DAY), ("declined", NOW - 8 * DAY), ("accepted", NOW - 7 * DAY)],
        starred_at=NOW - 10 * DAY,
    )
    # Reopened: open again, so it stopped nowhere.
    await _history(
        api_client, db_session, "reopened",
        [("applied", NOW - 9 * DAY), ("withdrawn", NOW - 8 * DAY), ("applied", NOW - 7 * DAY)],
        starred_at=NOW - 10 * DAY,
    )
    # Reopened and ended again: stops where it left last.
    await _history(
        api_client, db_session, "again",
        [("applied", NOW - 9 * DAY), ("rejected", NOW - 8 * DAY), ("interviewing", NOW - 7 * DAY),
         ("withdrawn", NOW - 6 * DAY)],
        starred_at=NOW - 10 * DAY,
    )
    # Unstarred straight from Considering: it never started.
    await _history(api_client, db_session, "never", [], starred_at=NOW - 10 * DAY)
    await _history(api_client, db_session, "gave-up", [("withdrawn", NOW - 5 * DAY)], starred_at=NOW - 10 * DAY)

    funnel = await _funnel(api_client)

    assert funnel["interviewing"]["stopped"] == [
        {"ending": "withdrawn", "count": 1}, {"ending": "rejected", "count": 1},
    ]
    assert funnel["offer"]["stopped"] == [{"ending": "accepted", "count": 1}]
    assert funnel["applied"]["stopped"] == []
    assert funnel["saved"]["stopped"] == [{"ending": "withdrawn", "count": 1}]
    assert funnel["declined"]["reached"] == 1 and funnel["declined"]["here_now"] == 0
    assert funnel["accepted"]["here_now"] == 1 and funnel["accepted"]["time_in_stage"] is None
    assert funnel["applied"]["here_now"] == 1


async def test_a_role_unstarred_at_considering_has_left_the_funnel(api_client, db_session):
    job_id = await _history(api_client, db_session, "a", [], starred_at=NOW - 5 * DAY)
    note = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"notes": "Ask Sam about the team"})
    assert note.status_code == 200, note.text
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200

    funnel = await _funnel(api_client)

    assert funnel["saved"]["applications"] == 0 and funnel["saved"]["reached"] == 0


async def _dated_latest(db_session, job_id: int, kind: str, at: datetime) -> None:
    """Dates the role's latest event of one kind."""
    pursuit_id = await db_session.scalar(select(Pursuit.id).where(Pursuit.job_id == job_id))
    event_id = await db_session.scalar(
        select(PursuitEvent.id)
        .where(PursuitEvent.pursuit_id == pursuit_id, PursuitEvent.event_type == kind)
        .order_by(PursuitEvent.id.desc())
        .limit(1)
    )
    await db_session.execute(update(PursuitEvent).where(PursuitEvent.id == event_id).values(created_at=at))
    await db_session.commit()


async def test_a_role_out_of_the_pipeline_leaves_the_funnel_and_returns_with_the_stages_it_reached(
    api_client, db_session
):
    job_id = await _history(
        api_client, db_session, "a", [("applied", NOW - 20 * DAY), ("interviewing", NOW - 17 * DAY)],
        starred_at=NOW - 21 * DAY,
    )
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200
    await _dated_latest(db_session, job_id, "removed", NOW - 15 * DAY)

    assert (await _funnel(api_client))["saved"]["applications"] == 0

    assert (await api_client.put(f"/api/jobs/{job_id}/favorite")).status_code == 200
    await _dated_latest(db_session, job_id, "returned", NOW - 2 * DAY)
    funnel = await _funnel(api_client)
    week = await _week(api_client, NOW - 6 * DAY, NOW + DAY)

    assert funnel["interviewing"]["reached"] == 1 and funnel["saved"]["here_now"] == 1
    # Interviewing ran from its move to the removal, not to the return.
    assert funnel["interviewing"]["time_in_stage"] == {"median_days": 2.0, "measured": 1}
    assert [(m["job_id"], m["from_stage"], m["to_stage"], m["actor"]) for m in week["moved"]] == [
        (job_id, None, "saved", None),
    ]


async def test_a_role_saved_again_keeps_the_day_it_was_first_starred(api_client, db_session):
    job_id = await _history(api_client, db_session, "a", [("applied", NOW - 20 * DAY)], starred_at=NOW - 22 * DAY)
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200
    await _dated_latest(db_session, job_id, "removed", NOW - 15 * DAY)
    assert (await api_client.put(f"/api/jobs/{job_id}/favorite")).status_code == 200
    await _dated_latest(db_session, job_id, "returned", NOW - 2 * DAY)

    record = next(r for r in await pipeline_record.records(db_session) if r.job_id == job_id)

    # Considering ran from the first star to the move, not from the move.
    assert [(stay.stage, stay.start) for stay in record.stays[:2]] == [
        ("saved", NOW - 22 * DAY), ("applied", NOW - 20 * DAY),
    ]


async def test_an_assistant_that_brings_a_removed_role_back_is_named_in_the_week(api_client, db_session):
    job_id = await _history(api_client, db_session, "a", [("applied", NOW - 20 * DAY)], starred_at=NOW - 21 * DAY)
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200
    await _dated_latest(db_session, job_id, "removed", NOW - 15 * DAY)
    await store.upsert_pursuit(db_session, job_id, store.PursuitUpdate(priority=2), actor="agent")
    await db_session.commit()

    week = await _week(api_client, NOW - 6 * DAY, NOW + DAY)

    assert [(m["job_id"], m["to_stage"], m["actor"]) for m in week["moved"]] == [(job_id, "saved", "agent")]


async def test_a_removal_undone_leaves_the_record_as_it_was(api_client, db_session):
    job_id = await _history(
        api_client, db_session, "a", [("applied", NOW - 10 * DAY), ("interviewing", NOW - 4 * DAY)],
        starred_at=NOW - 11 * DAY,
    )
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200
    assert (await api_client.put(f"/api/jobs/{job_id}/favorite", params={"restore": "true"})).status_code == 200

    funnel = await _funnel(api_client)
    week = await _week(api_client, NOW - 3 * DAY, NOW + DAY)

    assert funnel["interviewing"]["here_now"] == 1 and funnel["interviewing"]["time_in_stage"] is None
    assert funnel["applied"]["time_in_stage"] == {"median_days": 6.0, "measured": 1}
    assert week["moved"] == []


async def test_a_removal_undone_at_considering_is_not_a_move(api_client, db_session):
    job_id = await _history(api_client, db_session, "a", [], starred_at=NOW - 11 * DAY)
    assert (await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"notes": "Read the posting"})).status_code == 200
    assert (await api_client.delete(f"/api/jobs/{job_id}/favorite")).status_code == 200
    assert (await api_client.put(f"/api/jobs/{job_id}/favorite", params={"restore": "true"})).status_code == 200

    week = await _week(api_client, NOW - 3 * DAY, NOW + DAY)

    assert (await _funnel(api_client))["saved"]["here_now"] == 1
    assert week["moved"] == []


async def test_a_write_that_keeps_the_stage_is_not_a_move(api_client, db_session):
    job_id = await _history(
        api_client, db_session, "a", [("applied", NOW - 10 * DAY), ("interviewing", NOW - 4 * DAY)],
        starred_at=NOW - 11 * DAY,
    )
    for body in ({"notes": "Panel next"}, {"priority": 5}, {"stage": "interviewing"}):
        response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json=body)
        assert response.status_code == 200, response.text

    funnel = await _funnel(api_client)
    week = await _week(api_client, NOW - 3 * DAY, NOW + DAY)

    assert funnel["interviewing"]["reached"] == 1 and funnel["applied"]["time_in_stage"]["median_days"] == 6.0
    assert week["moved"] == []


# --- the week ------------------------------------------------------------------------


async def test_the_week_and_the_funnel_count_the_same_moves(api_client, db_session):
    start, end = NOW - 6 * DAY, NOW + DAY
    await _history(
        api_client, db_session, "a",
        [("researching", NOW - 5 * DAY), ("applied", NOW - 4 * DAY), ("interviewing", NOW - 3 * DAY),
         ("applied", NOW - 2 * DAY), ("interviewing", NOW - DAY)],
        starred_at=NOW - 5 * DAY,
    )
    await _history(api_client, db_session, "b", [("applied", NOW - 2 * DAY)], starred_at=None)
    await _history(
        api_client, db_session, "c", [("networking", NOW - 3 * DAY), ("rejected", NOW - DAY)],
        starred_at=NOW - 4 * DAY,
    )

    funnel = await _funnel(api_client)
    week = await _week(api_client, start, end)

    reached = {stage: s["reached"] for stage, s in funnel.items() if s["reached"]}
    by_stage: dict[str, set[int]] = {}
    for move in week["moved"]:
        by_stage.setdefault(move["to_stage"], set()).add(move["job_id"])
    assert {stage: len(jobs) for stage, jobs in by_stage.items()} == reached == {
        "saved": 3, "researching": 1, "networking": 1, "applied": 2, "interviewing": 1, "rejected": 1,
    }
    assert len(week["moved"]) == 11


async def test_the_funnel_counts_the_stages_each_application_page_lists_as_reached(api_client, db_session):
    jobs = [
        await _history(
            api_client, db_session, "revisits",
            [("applied", NOW - 9 * DAY), ("interviewing", NOW - 8 * DAY), ("applied", NOW - 7 * DAY)],
            starred_at=NOW - 10 * DAY,
        ),
        await _history(api_client, db_session, "straight", [("applied", NOW - 3 * DAY)], starred_at=None),
        await _history(
            api_client, db_session, "reopened",
            [("networking", NOW - 6 * DAY), ("rejected", NOW - 5 * DAY), ("networking", NOW - 4 * DAY)],
            starred_at=NOW - 7 * DAY,
        ),
        await _history(api_client, db_session, "starred", [], starred_at=NOW - 2 * DAY),
    ]

    listed: dict[str, int] = {}
    for job_id in jobs:
        response = await api_client.get(f"/api/applications/{job_id}")
        assert response.status_code == 200, response.text
        for stage in {r["stage"] for r in response.json()["stages_reached"]}:
            listed[stage] = listed.get(stage, 0) + 1
    funnel = await _funnel(api_client)

    assert {stage: s["reached"] for stage, s in funnel.items() if s["reached"]} == listed == {
        "saved": 4, "networking": 1, "applied": 2, "interviewing": 1, "rejected": 1,
    }


async def test_the_week_leaves_out_what_moved_before_it(api_client, db_session):
    start = NOW - 6 * DAY
    job_id = await _history(
        api_client, db_session, "a", [("applied", NOW - 20 * DAY), ("interviewing", NOW - 2 * DAY)],
        starred_at=NOW - 21 * DAY,
    )

    week = await _week(api_client, start, NOW + DAY)

    assert [(m["job_id"], m["from_stage"], m["to_stage"]) for m in week["moved"]] == [
        (job_id, "applied", "interviewing"),
    ]
    assert week["moved"][0]["actor"] == "user"


async def test_the_week_lists_moves_newest_first_and_one_roles_moves_of_one_day_in_order(api_client, db_session):
    morning = NOW - 2 * DAY
    busy = await _history(
        api_client, db_session, "busy",
        [("applied", morning), ("interviewing", morning + timedelta(hours=3)), ("applied", morning + timedelta(hours=7))],
        starred_at=NOW - 10 * DAY,
    )
    other = await _history(api_client, db_session, "other", [("applied", NOW - DAY)], starred_at=NOW - 10 * DAY)
    # Two moves stamped with one instant: the later one still leads.
    at_once = NOW - 3 * DAY
    twice = await _history(
        api_client, db_session, "twice", [("researching", at_once), ("applied", at_once)], starred_at=NOW - 10 * DAY
    )

    week = await _week(api_client, NOW - 6 * DAY, NOW + DAY)

    assert [(m["job_id"], m["from_stage"], m["to_stage"]) for m in week["moved"]] == [
        (other, "saved", "applied"),
        (busy, "interviewing", "applied"),
        (busy, "applied", "interviewing"),
        (busy, "saved", "applied"),
        (twice, "researching", "applied"),
        (twice, "saved", "researching"),
    ]


async def test_a_move_an_assistant_made_says_so(api_client, db_session):
    job_id = await _history(api_client, db_session, "a", [("applied", NOW - 10 * DAY)], starred_at=NOW - 11 * DAY)
    await store.upsert_pursuit(db_session, job_id, store.PursuitUpdate(stage="interviewing"), actor="agent")
    await db_session.commit()

    week = await _week(api_client, NOW - 6 * DAY, NOW + DAY)

    assert [(m["to_stage"], m["actor"]) for m in week["moved"]] == [("interviewing", "agent")]


async def test_what_did_not_move_is_the_work_in_hand_longest_waiting_first(api_client, db_session):
    start = NOW - 6 * DAY
    waiting = await _history(api_client, db_session, "waiting", [("applied", NOW - 20 * DAY)], starred_at=NOW - 21 * DAY)
    longer = await _history(api_client, db_session, "longer", [("offer", NOW - 30 * DAY)], starred_at=NOW - 31 * DAY)
    await _history(api_client, db_session, "moved", [("applied", NOW - 2 * DAY)], starred_at=NOW - 21 * DAY)
    await _history(api_client, db_session, "considering", [], starred_at=NOW - 40 * DAY)
    await _history(
        api_client, db_session, "ended", [("applied", NOW - 30 * DAY), ("rejected", NOW - 20 * DAY)],
        starred_at=NOW - 31 * DAY,
    )

    week = await _week(api_client, start, NOW + DAY)

    assert [(s["job_id"], s["stage"]) for s in week["still"]] == [(longer, "offer"), (waiting, "applied")]
    assert datetime.fromisoformat(week["still"][1]["since"]) == NOW - 20 * DAY


async def test_what_is_due_is_open_and_dated_before_a_week_past_the_end(api_client, db_session):
    end = NOW + DAY
    job_id = await _history(api_client, db_session, "a", [("applied", NOW - 10 * DAY)], starred_at=NOW - 11 * DAY)
    ended = await _history(
        api_client, db_session, "b", [("applied", NOW - 10 * DAY), ("rejected", NOW - 2 * DAY)],
        starred_at=NOW - 11 * DAY,
    )

    async def step(job: int, text: str, due: datetime | None) -> int:
        body = {"text": text, **({"due": due.isoformat()} if due is not None else {})}
        response = await api_client.post(f"/api/jobs/{job}/pursuit/steps", json=body)
        assert response.status_code == 200, response.text
        return response.json()["step"]["id"]

    late = await step(job_id, "Send the portfolio", NOW - 2 * DAY)
    soon = await step(job_id, "Thank-you note", NOW + 3 * DAY)
    await step(job_id, "Quarterly check-in", end + 8 * DAY)
    await step(job_id, "Someday", None)
    done = await step(job_id, "Already sent", NOW + 2 * DAY)
    assert (await api_client.patch(f"/api/jobs/{job_id}/pursuit/steps/{done}", json={"done": True})).status_code == 200
    await step(ended, "Owed nothing", NOW + DAY)
    for label, at, outcome in (("Panel", NOW + 4 * DAY, None), ("Screen", NOW + 2 * DAY, "cancelled")):
        response = await api_client.post(
            f"/api/jobs/{job_id}/pursuit/interviews",
            json={"label": label, "scheduled_at": at.isoformat(), **({"outcome": outcome} if outcome else {})},
        )
        assert response.status_code == 200, response.text

    due = (await _week(api_client, NOW - 6 * DAY, end))["due"]

    assert [(d["kind"], d["text"]) for d in due] == [
        ("step", "Send the portfolio"),
        ("step", "Thank-you note"),
        ("interview", "Panel"),
    ]
    assert [d.get("step_id") for d in due[:2]] == [late, soon]
    assert {d["company"] for d in due} == {"acme"}


async def test_an_all_day_round_stays_due_all_its_day_and_a_timed_one_twelve_hours(api_client, db_session):
    # Read in the afternoon: an all-day round is stored at its day's midnight,
    # fifteen hours back, as a timed round that began then would be.
    job_id = await _history(api_client, db_session, "a", [("interviewing", NOW - 10 * DAY)], starred_at=NOW - 11 * DAY)
    for label, at, all_day in (
        ("Onsite day", NOW - timedelta(hours=15), True),
        ("Morning screen", NOW - timedelta(hours=15), False),
        ("Yesterday's onsite", NOW - timedelta(hours=40), True),
        ("Lunch chat", NOW - timedelta(hours=3), False),
    ):
        response = await api_client.post(
            f"/api/jobs/{job_id}/pursuit/interviews",
            json={"label": label, "scheduled_at": at.isoformat(), "all_day": all_day},
        )
        assert response.status_code == 200, response.text

    due = (await _week(api_client, NOW - 6 * DAY, NOW + DAY))["due"]

    assert [(d["text"], d["all_day"]) for d in due] == [("Onsite day", True), ("Lunch chat", False)]


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-12-01T00:00:00", "2026-12-08T00:00:00"),
        ("2026-12-08T00:00:00+00:00", "2026-12-01T00:00:00+00:00"),
        ("2026-12-01T00:00:00+00:00", "2026-12-08T02:00:00+00:00"),
    ],
)
async def test_a_week_that_is_not_one_is_refused(api_client, start, end):
    response = await api_client.get("/api/applications/week", params={"start": start, "end": end})

    assert response.status_code == 422, response.text


async def test_a_week_an_hour_longer_across_a_clock_change_is_read(api_client, db_session):
    response = await api_client.get(
        "/api/applications/week",
        params={"start": "2026-10-25T00:00:00+02:00", "end": "2026-11-01T00:00:00+01:00"},
    )

    assert response.status_code == 200, response.text
