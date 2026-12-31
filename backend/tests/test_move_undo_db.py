"""Undo of a stage move through the real routes, on real Postgres.

The contract is what the person sees: undone, a move leaves the role, the
board, the funnel and the week as they were, dates included, whatever the move
did with it. An Undo that cannot give that back changes nothing and says why.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tracker.agents import pursuits as store
from tracker.agents import role_documents
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.agents.receipts import RevisionConflict
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import (
    Favorite,
    Job,
    Notification,
    Pursuit,
    PursuitComment,
    PursuitEvent,
    PursuitOffer,
)
from tracker.notifications import pursuit_due
from tracker.notifications.tracked import tracked_job_ids
from tracker.picks import verdicts
from tracker.user_profile import offer as offers

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape", "folder")]

NOW = datetime.now(UTC).replace(microsecond=0)
DAY = timedelta(days=1)
CV = b"%PDF-1.7\n% Jane Doe\n%%EOF\n"
OFFER = {"revision": 0, "terms": {
    "company": "acme", "listed": True, "base": 200_000, "bonus_pct": None, "vehicle": "rsu", "grant_unit": "dollars",
    "grant": None, "strike": None, "price": None, "vesting": None, "sign_on": [None, None],
}}
ROUND = {"label": "Recruiter screen", "scheduled_at": (NOW + 2 * DAY).isoformat(), "format": "video"}


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is not None else NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def reminders_clock(monkeypatch) -> None:
    """The reminders count their days to `NOW`: every move and every Undo writes
    their words again, and "no news in 21 days" must not turn 22 at a midnight
    between the two. What the person does keeps the running clock, by which an
    Undo tells what came after the move."""
    monkeypatch.setattr(pursuit_due, "datetime", _Clock)


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    where = tmp_path / "role-documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: where)
    return where


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    jobs = [
        Job(company="acme", req_id=f"r{n}", dedupe_key=f"acme:r{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/r{n}", status="open", level_band="staff",
            first_seen=NOW - 30 * DAY, last_seen=NOW, in_scope=True)
        for n in (1, 2)
    ]
    db_session.add_all(jobs)
    await db_session.commit()
    return jobs[0].id, jobs[1].id


async def _ok(answer) -> dict[str, Any]:
    response = await answer
    assert response.status_code == 200, response.text
    return response.json()


async def _star(api_client, job: int) -> None:
    await _ok(api_client.put(f"/api/jobs/{job}/favorite"))


async def _move(api_client, job: int, stage: str, **more: Any) -> int | None:
    """Moves the role as the dashboard does; answers the move's id."""
    return (await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"stage": stage, **more})))["move_id"]


def _undo(api_client, job: int, move: int | None):
    return api_client.post(f"/api/jobs/{job}/pursuit/moves/{move}/undo")


async def _keep(api_client, job: int, kind: str = "cv", replaces: int | None = None) -> int:
    answer = await _ok(api_client.post(f"/api/jobs/{job}/pursuit/documents", json={
        "kind": kind, "filename": f"My {kind}.pdf", "content_base64": base64.b64encode(CV).decode(), "replaces": replaces,
    }))
    return next(d["id"] for d in answer["documents"]["drafts"] if d["kind"] == kind)


async def _step(api_client, job: int, step: int, **change: Any) -> None:
    await _ok(api_client.patch(f"/api/jobs/{job}/pursuit/steps/{step}", json=change))


async def _detail(api_client, job: int) -> dict[str, Any] | None:
    response = await api_client.get(f"/api/applications/{job}")
    return None if response.status_code == 404 else response.json()


async def _steps(api_client, job: int) -> list[str | None]:
    detail = await _detail(api_client, job)
    assert detail is not None
    return [step["kind"] for step in detail["application"]["steps"]]


async def _seen(api_client, db_session, job: int) -> dict[str, Any]:
    """All the app shows of the role and of the pipeline it is in, and what the
    rest of the app takes the role for."""
    span = {"start": (NOW - 3 * DAY).isoformat(), "end": (NOW + 3 * DAY).isoformat()}
    posting = await _ok(api_client.get(f"/api/jobs/{job}"))
    # The board's read promises no order: each view sorts its cards.
    board = (await _ok(api_client.get("/api/applications")))["applications"]
    seen = {
        "role": await _detail(api_client, job),
        "board": sorted(board, key=lambda card: card["job_id"]),
        "funnel": await _ok(api_client.get("/api/applications/funnel")),
        "week": await _ok(api_client.get("/api/applications/week", params=span)),
        "posting": {key: posting[key] for key in ("is_favorite", "pursuit")},
        "notifications": await _ok(api_client.get("/api/notifications", params={"limit": 50})),
        "reaction": await verdicts.reactions_of(db_session, [job]),
        "followed for changes": await tracked_job_ids(db_session),
    }
    await db_session.rollback()
    return seen


#: Every column that dates something the person or the engine did to a role.
_DATES = {
    "favorites": ("created_at",), "pursuits": ("created_at", "updated_at"), "pursuit_events": ("created_at",),
    "pursuit_steps": ("created_at", "done_at"), "pursuit_interviews": ("created_at", "updated_at"),
    "pursuit_submissions": ("sent_at",),
}


async def _three_weeks_later(db_session) -> None:
    """All that happened so far happened three weeks ago, so that a clock an
    Undo restarts shows, and the reminders that raised have been read."""
    for table, columns in _DATES.items():
        sets = ", ".join(f"{column} = {column} - interval '21 days'" for column in columns)
        await db_session.execute(text(f"UPDATE {table} SET {sets}"))
    await store.generate_pursuit_due_notifications(db_session)
    await db_session.execute(update(Notification).values(read_at=NOW - DAY, created_at=NOW - 2 * DAY))
    await db_session.commit()


async def _events(db_session) -> list[tuple[str, str | None, str]]:
    rows = await db_session.execute(
        select(PursuitEvent.event_type, PursuitEvent.from_stage, PursuitEvent.to_stage).order_by(PursuitEvent.id)
    )
    return [tuple(row) for row in rows.all()]


# --- undone, a move never happened -------------------------------------------------------


async def _only_starred(api_client, job):
    await _star(api_client, job)


async def _considering(api_client, job):
    await _star(api_client, job)
    await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"notes": "Ask Sam about the team"}))


async def _preparing(api_client, job):
    await _considering(api_client, job)
    await _move(api_client, job, "researching")
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/steps", json={"text": "Call Sam", "due": (NOW + DAY).isoformat()}))


async def _with_documents(api_client, job):
    """A CV and a letter to send, and the CV step open again."""
    await _preparing(api_client, job)
    await _keep(api_client, job, "cv")
    await _keep(api_client, job, "letter")
    detail = await _detail(api_client, job)
    await _step(api_client, job, detail["done_steps"][0]["id"], done=False)


async def _applied(api_client, job):
    await _with_documents(api_client, job)
    await _move(api_client, job, "applied")


async def _interviewing(api_client, job):
    await _applied(api_client, job)
    await _move(api_client, job, "interviewing", interview=ROUND)


async def _gone_quiet(api_client, job):
    """Applied to, with nothing planned: three weeks on, the company is silent."""
    await _considering(api_client, job)
    await _move(api_client, job, "applied")


async def _overdue(api_client, job):
    await _gone_quiet(api_client, job)
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/steps", json={"text": "Call Sam", "due": (NOW - DAY).isoformat()}))


async def _rejected(api_client, job):
    await _applied(api_client, job)
    await _move(api_client, job, "rejected")


async def _in_researching_with_the_step_off(api_client, job):
    choice = "/api/settings/view-choices/pipeline.tailor-cv-step"
    await _ok(api_client.put(choice, json={"value": False}))
    await _considering(api_client, job)
    await _move(api_client, job, "researching")
    await _ok(api_client.put(choice, json={"value": True}))


@pytest.mark.parametrize(("start", "stage", "more"), [
    (_only_starred, "researching", {}),
    (_only_starred, "applied", {}),
    (_only_starred, "interviewing", {"interview": ROUND}),
    (_considering, "researching", {}),
    (_considering, "applied", {}),
    (_preparing, "applied", {}),
    (_preparing, "saved", {}),
    (_with_documents, "applied", {}),
    (_with_documents, "interviewing", {"interview": ROUND}),
    (_applied, "interviewing", {"interview": ROUND}),
    (_applied, "researching", {}),
    (_applied, "withdrawn", {}),
    (_gone_quiet, "withdrawn", {}),
    (_gone_quiet, "offer", {}),
    (_gone_quiet, "interviewing", {"interview": ROUND}),
    (_overdue, "rejected", {}),
    (_overdue, "offer", {}),
    (_interviewing, "interviewing", {"interview": ROUND | {"label": "Second round"}}),
    (_interviewing, "offer", {}),
    (_rejected, "applied", {}),
    (_rejected, "offer", {}),
    (_rejected, "withdrawn", {}),
    (_in_researching_with_the_step_off, "applied", {}),
    (_in_researching_with_the_step_off, "role_closed", {}),
])
async def test_undone_the_app_shows_what_it_showed_before_the_move(api_client, db_session, roles, start, stage, more):
    job, other = roles
    await start(api_client, job)
    await _move(api_client, other, "applied")
    await _three_weeks_later(db_session)
    before = await _seen(api_client, db_session, job)

    move = await _move(api_client, job, stage, **more)
    assert await _seen(api_client, db_session, job) != before, "the move shows"
    answer = await _ok(_undo(api_client, job, move))

    assert await _seen(api_client, db_session, job) == before
    assert answer == {"pursuit": before["posting"]["pursuit"], "is_favorite": True}


@pytest.mark.parametrize("stage", ["applied", "researching"])
async def test_after_an_undo_the_next_move_does_what_a_first_move_does(api_client, db_session, roles, stage):
    """A move to Applied puts a role past its Tailor your CV step, and one to
    Researching gives it the step. Undone, Researching gives it one: not none,
    and not two."""
    undone, untouched = roles
    for job in roles:
        await _considering(api_client, job)
    await _ok(_undo(api_client, undone, await _move(api_client, undone, stage)))
    for job in roles:
        await _move(api_client, job, "researching")
        assert await _steps(api_client, job) == ["tailor_cv"]


async def test_a_role_the_move_put_in_the_pipeline_leaves_it_again(api_client, db_session, roles):
    job, _ = roles
    before = await _seen(api_client, db_session, job)
    move = await _move(api_client, job, "researching")
    await _three_weeks_later(db_session)

    assert (await _ok(_undo(api_client, job, move)))["is_favorite"] is False
    assert await _seen(api_client, db_session, job) == before

    # Saved for real later, its record starts then, not at the move undone.
    await _star(api_client, job)
    detail = await _detail(api_client, job)
    assert detail["application"]["stage"] == "saved" and detail["application"]["steps"] == []
    assert datetime.fromisoformat(detail["application"]["stage_since"]) >= NOW and detail["application"]["pursuit_id"] is None
    week = (await _seen(api_client, db_session, job))["week"]
    assert [(m["from_stage"], m["to_stage"]) for m in week["moved"]] == [(None, "saved")]


@pytest.mark.parametrize(("start", "stage", "more"), [
    (_preparing, "applied", {}), (_with_documents, "interviewing", {"interview": ROUND}), (_considering, "researching", {}),
])
async def test_a_removed_role_the_move_brought_back_is_out_again(api_client, db_session, roles, start, stage, more):
    job, _ = roles
    await start(api_client, job)
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    await _three_weeks_later(db_session)
    before = await _seen(api_client, db_session, job)

    await _ok(_undo(api_client, job, await _move(api_client, job, stage, **more)))
    assert await _seen(api_client, db_session, job) == before and before["role"] is None

    # Saved again, it comes back that day, not the day of the move undone.
    await _three_weeks_later(db_session)
    await _star(api_client, job)
    week = (await _seen(api_client, db_session, job))["week"]
    assert [(m["from_stage"], m["to_stage"]) for m in week["moved"]] == [(None, "saved")]


async def test_a_removed_role_brought_back_and_undone_still_has_its_removal_to_undo(api_client, db_session, roles):
    job, _ = roles
    await _preparing(api_client, job)
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    await _three_weeks_later(db_session)
    await _ok(_undo(api_client, job, await _move(api_client, job, "applied")))

    await _ok(api_client.put(f"/api/jobs/{job}/favorite", params={"restore": "true"}))
    detail = await _detail(api_client, job)
    assert detail["application"]["stage"] == "researching"
    assert datetime.fromisoformat(detail["application"]["stage_since"]) < NOW - 20 * DAY


async def test_an_ended_role_keeps_the_stage_it_ended_from_past_moves_undone(api_client, db_session, roles):
    """Reopened to Offer and ended again, both by mistake and both undone: it
    was rejected at Applied."""
    job, _ = roles
    await _rejected(api_client, job)
    before = await _seen(api_client, db_session, job)
    reopened = await _move(api_client, job, "offer")
    ended = await _move(api_client, job, "declined")
    for move in (ended, reopened):
        await _ok(_undo(api_client, job, move))
    assert await _seen(api_client, db_session, job) == before
    assert before["role"]["application"]["ended_at_stage"] == "applied"


async def test_history_tells_the_move_and_its_undo(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    move = await _move(api_client, job, "applied")
    await _ok(_undo(api_client, job, move))

    latest, moved = [i for i in (await _ok(api_client.get(f"/api/applications/{job}/activity")))["items"]][:2]
    assert (moved["id"], moved["event_type"], moved["to_stage"]) == (move, "updated", "applied")
    assert (latest["event_type"], latest["actor"]) == ("undone", "user")
    assert (latest["from_stage"], latest["to_stage"]) == ("applied", "researching")
    assert latest["changed"] == ["documents", "stage", "steps"]
    assert [(d["kind"], d["action"]) for d in latest["documents"]] == [("cv", "unsent"), ("letter", "unsent")]
    assert latest["step"]["action"] == "reopened"


async def test_an_earlier_send_and_a_step_ticked_before_the_move_stand(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    await _move(api_client, job, "applied")
    await _move(api_client, job, "researching")
    second = await _keep(api_client, job)
    await _keep(api_client, job, "letter")
    before = await _detail(api_client, job)
    assert len(before["documents"]["submissions"]) == 1
    assert before["application"]["steps"][0]["kind"] is None and len(before["done_steps"]) == 1

    await _ok(_undo(api_client, job, await _move(api_client, job, "applied")))
    after = await _detail(api_client, job)
    assert after["documents"] == before["documents"] and after["documents"]["drafts"][0]["id"] == second
    assert after["done_steps"] == before["done_steps"]


# --- what someone changed since is theirs -------------------------------------------------


@pytest.mark.parametrize("touch", ["ticked", "renamed", "dated", "deleted"])
async def test_a_step_the_person_touched_since_stays_and_no_second_comes(api_client, db_session, roles, touch):
    job, _ = roles
    await _considering(api_client, job)
    move = await _move(api_client, job, "researching")
    step = (await _detail(api_client, job))["application"]["steps"][0]["id"]
    if touch == "deleted":
        await _ok(api_client.delete(f"/api/jobs/{job}/pursuit/steps/{step}"))
    else:
        change = {"ticked": {"done": True}, "renamed": {"text": "Ask Sam for the CV"}, "dated": {"due": (NOW + DAY).isoformat()}}
        await _step(api_client, job, step, **change[touch])

    async def held() -> tuple[list, list]:
        detail = await _detail(api_client, job)
        return detail["application"]["steps"], detail["done_steps"]

    before = await held()
    await _ok(_undo(api_client, job, move))
    assert await held() == before
    await _move(api_client, job, "researching")
    assert await held() == before, "it had its step, whatever became of it"


async def test_a_step_opened_and_ticked_again_since_the_move_stays_ticked(api_client, db_session, roles):
    job, _ = roles
    await _preparing(api_client, job)
    step = next(s["id"] for s in (await _detail(api_client, job))["application"]["steps"] if s["kind"])
    move = await _move(api_client, job, "applied")
    await _step(api_client, job, step, done=False)
    await _step(api_client, job, step, done=True)
    await _ok(_undo(api_client, job, move))
    assert [s["id"] for s in (await _detail(api_client, job))["done_steps"]] == [step]


@pytest.mark.parametrize("change", [{"notes": "Ask about the roadmap"}, {"prepared": ["company"]}, {"outcome": "cancelled"}, None])
async def test_a_round_worked_on_since_the_move_stays(api_client, db_session, roles, change):
    job, _ = roles
    await _applied(api_client, job)
    move = await _move(api_client, job, "interviewing", interview=ROUND)
    [round_] = (await _detail(api_client, job))["interviews"]
    if change is not None:
        await _ok(api_client.patch(f"/api/jobs/{job}/pursuit/interviews/{round_['id']}", json=change))
    await _ok(_undo(api_client, job, move))
    detail = await _detail(api_client, job)
    assert detail["application"]["stage"] == "applied"
    assert [r["id"] for r in detail["interviews"]] == ([] if change is None else [round_["id"]])


async def test_a_send_taken_back_in_the_reader_already_is_no_obstacle(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    before = (await _detail(api_client, job))["documents"]
    move = await _move(api_client, job, "applied")
    [sent] = (await _detail(api_client, job))["documents"]["submissions"]
    await _ok(api_client.delete(f"/api/jobs/{job}/pursuit/submissions/{sent['id']}"))
    await _ok(_undo(api_client, job, move))
    detail = await _detail(api_client, job)
    assert detail["documents"] == before and detail["application"]["stage"] == "researching"


async def test_notes_and_comments_written_since_stay(api_client, db_session, roles):
    job, _ = roles
    await _considering(api_client, job)
    move = await _move(api_client, job, "applied")
    await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"notes": "They called back"}))
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/comments", json={"body": "Spoke with Sam"}))
    answer = await _ok(_undo(api_client, job, move))
    assert (answer["pursuit"]["stage"], answer["pursuit"]["notes"]) == ("saved", "They called back")
    assert (await _detail(api_client, job))["application"]["comment_count"] == 1


async def test_a_draft_the_assistant_made_since_keeps_waiting(api_client, db_session, roles):
    """It turned the step the move added into the one to review it: still the
    engine's step, so it goes, and the next move into Researching gives it."""
    job, _ = roles
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    await _considering(api_client, job)
    move = await _move(api_client, job, "researching")
    await _ok(api_client.post(
        f"{PREFIX}/pursuits/{job}/documents/cv-draft", headers={IDEMPOTENCY_KEY_HEADER: "draft-for-undo-01"},
        json={"filename": "CV for Acme.pdf", "content_base64": base64.b64encode(CV).decode()},
    ))
    assert await _steps(api_client, job) == ["review_cv"]
    # Applied to and undone, it is still the step to review that draft.
    await _ok(_undo(api_client, job, await _move(api_client, job, "applied")))
    assert await _steps(api_client, job) == ["review_cv"]
    await _ok(_undo(api_client, job, move))
    assert await _steps(api_client, job) == []
    assert len((await _detail(api_client, job))["documents"]["for_review"]) == 1
    await _move(api_client, job, "researching")
    assert await _steps(api_client, job) == ["review_cv"]


async def test_a_step_opened_again_says_what_there_is_to_do_now(api_client, db_session, roles):
    """Ticked as Tailor your CV, and the assistant's draft came after: undone,
    the step is to review that draft."""
    job, _ = roles
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    await _considering(api_client, job)
    await _move(api_client, job, "researching")
    assert await _steps(api_client, job) == ["tailor_cv"]
    move = await _move(api_client, job, "applied")
    await _ok(api_client.post(
        f"{PREFIX}/pursuits/{job}/documents/cv-draft", headers={IDEMPOTENCY_KEY_HEADER: "draft-for-undo-02"},
        json={"filename": "CV for Acme.pdf", "content_base64": base64.b64encode(CV).decode()},
    ))
    await _ok(_undo(api_client, job, move))
    assert await _steps(api_client, job) == ["review_cv"]


# --- an Undo that cannot be whole changes nothing -----------------------------------------


async def _refused(api_client, db_session, job: int, move: int | None, code: str, status: int = 409) -> None:
    before, events = await _seen(api_client, db_session, job), await _events(db_session)
    response = await _undo(api_client, job, move)
    assert response.status_code == status and response.json()["detail"]["code"] == code, response.text
    assert await _seen(api_client, db_session, job) == before and await _events(db_session) == events


async def test_a_role_moved_since_is_left_where_it_is(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    first = await _move(api_client, job, "applied")
    second = await _move(api_client, job, "offer")
    await _refused(api_client, db_session, job, first, "moved-since")

    # Back at the stage the first move gave it, by a move of its own.
    third = await _move(api_client, job, "applied")
    await _refused(api_client, db_session, job, first, "moved-since")

    # With every later move undone, the first can be.
    for move in (third, second, first):
        await _ok(_undo(api_client, job, move))
    assert (await _detail(api_client, job))["application"]["stage"] == "researching"


async def test_a_role_taken_out_since_stays_out_until_it_is_put_back(api_client, db_session, roles):
    job, _ = roles
    await _preparing(api_client, job)
    move = await _move(api_client, job, "applied")
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    await _refused(api_client, db_session, job, move, "moved-since")

    await _ok(api_client.put(f"/api/jobs/{job}/favorite", params={"restore": "true"}))
    await _ok(_undo(api_client, job, move))
    assert (await _detail(api_client, job))["application"]["stage"] == "researching"


async def test_an_assistants_move_since_is_not_taken_back(api_client, db_session, roles):
    job, _ = roles
    move = await _move(api_client, job, "applied")
    await store.upsert_pursuit(db_session, job, store.PursuitUpdate(stage="interviewing"), actor="agent")
    await db_session.commit()
    await _refused(api_client, db_session, job, move, "moved-since")


async def test_a_newer_draft_refuses_and_leaves_the_step_ticked_and_the_role_applied_to(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    move = await _move(api_client, job, "applied")
    newer = await _keep(api_client, job)
    await _refused(api_client, db_session, job, move, "draft-held")
    await _ok(api_client.delete(f"/api/jobs/{job}/pursuit/documents/{newer}"))
    await _ok(_undo(api_client, job, move))


async def test_only_a_move_of_this_role_is_undone(api_client, db_session, roles):
    job, other = roles
    await _considering(api_client, job)
    elsewhere = await _move(api_client, other, "applied")
    note = await db_session.scalar(select(func.max(PursuitEvent.id)).where(PursuitEvent.id < elsewhere))
    for move in (elsewhere, note, 999_999):
        await _refused(api_client, db_session, job, move, "move-not-found", 404)
    assert (await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"notes": "More"})))["move_id"] is None
    assert await _move(api_client, job, "saved") is None, "it stood there already"


async def test_an_undo_that_fails_part_way_leaves_the_move_whole(api_client, db_session, roles, monkeypatch):
    """The last thing an Undo does is reconcile the reminders. An engine that
    stops there has written nothing."""
    job, _ = roles
    await _with_documents(api_client, job)
    move = await _move(api_client, job, "applied")
    before, events = await _seen(api_client, db_session, job), await _events(db_session)

    async def stops(session) -> None:
        raise RuntimeError("the engine stopped")

    with monkeypatch.context() as patched:
        patched.setattr(store, "generate_pursuit_due_notifications", stops)
        with pytest.raises(RuntimeError):
            await _undo(api_client, job, move)
    assert await _seen(api_client, db_session, job) == before and await _events(db_session) == events
    await _ok(_undo(api_client, job, move))


async def test_an_undo_sent_twice_is_one_undo(api_client, db_session, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    before = await _seen(api_client, db_session, job)
    move = await _move(api_client, job, "applied")
    first = await _ok(_undo(api_client, job, move))
    events = await _events(db_session)
    assert await _ok(_undo(api_client, job, move)) == first
    assert await _events(db_session) == events and await _seen(api_client, db_session, job) == before

    # Moved again since, the late second Undo still has nothing to take back.
    again = await _move(api_client, job, "applied")
    assert (await _ok(_undo(api_client, job, move)))["pursuit"]["stage"] == "applied"
    await _ok(_undo(api_client, job, again))
    assert await _seen(api_client, db_session, job) == before


async def test_two_undos_at_once_write_one(db_session, api_client, roles):
    job, _ = roles
    await _with_documents(api_client, job)
    move = await _move(api_client, job, "applied")
    assert move is not None
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as one, factory() as two:
        await store.undo_move(one, job, move)
        late = asyncio.create_task(store.undo_move(two, job, move))
        await until_waiting(db_session.bind, late)
        await one.commit()
        assert (await late).pursuit.stage == "researching"
        await two.commit()
    assert [kind for kind, _, _ in await _events(db_session)].count("undone") == 1


@pytest.mark.parametrize("attach", [False, True])
async def test_an_offer_being_saved_as_the_move_is_undone_is_kept(api_client, db_session, roles, attach):
    """The role's pursuit is the Offer move's own, and would go with it. The
    offer is not there to see until it commits."""
    job, _ = roles
    move = await _move(api_client, job, "offer")
    assert move is not None
    revision = 0
    if attach:
        saved = {**OFFER["terms"], "company": ""}
        await offers.save_offer(db_session, {"inputs": saved, "answered": [], "started_from": None}, NOW)
        await db_session.commit()
        revision = await db_session.scalar(select(PursuitOffer.revision))
        await db_session.rollback()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as saving, factory() as undoing:
        if attach:
            await offers.attach_calculator_offer(saving, job, expected_revision=revision, now=datetime.now(UTC))
        else:
            await offers.write_application_offer(
                saving, job, {"terms": OFFER["terms"]}, expected_revision=0, now=datetime.now(UTC)
            )
        late = asyncio.create_task(store.undo_move(undoing, job, move))
        await until_waiting(db_session.bind, late)
        assert not late.done()
        await saving.commit()
        undone = await late
        await undoing.commit()
    assert undone.pursuit is not None and undone.saved
    assert await db_session.scalar(select(func.count()).select_from(PursuitOffer).where(PursuitOffer.pursuit_id.is_not(None))) == 1


async def test_an_offer_saved_behind_the_undo_finds_no_application(api_client, db_session, roles):
    """The Undo came first, and took the pursuit: the save is refused as one for
    a role not in the pipeline, never a fault."""
    job, _ = roles
    move = await _move(api_client, job, "offer")
    assert move is not None
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as undoing, factory() as saving:
        await store.undo_move(undoing, job, move)
        late = asyncio.create_task(offers.write_application_offer(
            saving, job, {"terms": OFFER["terms"]}, expected_revision=0, now=datetime.now(UTC)
        ))
        await until_waiting(db_session.bind, late)
        await undoing.commit()
        with pytest.raises(LookupError):
            await late


async def test_a_row_written_without_the_roles_lock_is_waited_for_too(api_client, db_session, roles):
    job, _ = roles
    move = await _move(api_client, job, "applied")
    assert move is not None
    pursuit_id = await db_session.scalar(select(Pursuit.id))
    await db_session.rollback()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as writing, factory() as undoing:
        writing.add(PursuitComment(pursuit_id=pursuit_id, actor="user", body="Spoke with Sam"))
        await writing.flush()
        late = asyncio.create_task(store.undo_move(undoing, job, move))
        await until_waiting(db_session.bind, late)
        await writing.commit()
        assert (await late).pursuit is not None
        await undoing.commit()
    assert (await _detail(api_client, job))["application"]["comment_count"] == 1


async def test_an_assistant_that_read_the_role_before_the_undo_writes_over_nothing_after_it(api_client, db_session, roles):
    """The pursuit it read is gone and the person has begun another. Its
    revision must not read as the one the assistant holds."""
    job, _ = roles
    seen = []
    for _ in range(2):
        move = await _move(api_client, job, "applied")
        seen.append(await db_session.scalar(select(Pursuit.revision)))
        await db_session.rollback()
        assert (await _ok(_undo(api_client, job, move)))["pursuit"] is None
    assert seen[1] > seen[0]
    await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"notes": "Sam referred me"}))
    for revision in (0, *seen):
        with pytest.raises(RevisionConflict):
            await store.upsert_pursuit(
                db_session, job, store.PursuitUpdate(notes="A summary"), actor="agent", expected_revision=revision
            )
        await db_session.rollback()
    now = await db_session.scalar(select(Pursuit.revision))
    await db_session.rollback()
    await store.upsert_pursuit(db_session, job, store.PursuitUpdate(notes="A summary"), actor="agent", expected_revision=now)
    assert await db_session.scalar(select(Pursuit.revision)) == now + 1


async def test_a_removal_and_its_restore_since_are_no_work_on_the_role(api_client, db_session, roles):
    job, _ = roles
    before = await _seen(api_client, db_session, job)
    move = await _move(api_client, job, "applied")
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    await _ok(api_client.put(f"/api/jobs/{job}/favorite", params={"restore": "true"}))
    assert (await _ok(_undo(api_client, job, move))) == {"pursuit": None, "is_favorite": False}
    assert await _seen(api_client, db_session, job) == before


# --- a move and its interview are one write -----------------------------------------------


async def test_a_round_the_engine_refuses_moves_nothing(api_client, db_session, roles):
    job, _ = roles
    await _applied(api_client, job)
    before = await _seen(api_client, db_session, job)
    for bad in ({"label": ""}, {"label": "Call", "link": "zoom"}, {"label": "Call", "all_day": True}):
        response = await api_client.put(f"/api/jobs/{job}/pursuit", json={"stage": "interviewing", "interview": bad})
        assert response.status_code == 422
    alone = await api_client.put(f"/api/jobs/{job}/pursuit", json={"interview": ROUND})
    assert alone.status_code == 422, "a round of its own has its own route"
    assert await _seen(api_client, db_session, job) == before


async def test_a_move_that_fails_after_its_round_keeps_neither(api_client, db_session, roles, monkeypatch):
    job, _ = roles
    await _applied(api_client, job)
    before = await _seen(api_client, db_session, job)

    async def stops(session) -> None:
        raise RuntimeError("the engine stopped")

    with monkeypatch.context() as patched:
        patched.setattr(store, "generate_pursuit_due_notifications", stops)
        with pytest.raises(RuntimeError):
            await _move(api_client, job, "interviewing", interview=ROUND)
    assert await _seen(api_client, db_session, job) == before


# --- a record the move created ------------------------------------------------------------


async def test_a_pursuit_only_the_move_made_goes_with_it(api_client, db_session, roles):
    """Left behind, the empty row would tell Top picks, duplicates and alerts
    that the person pursued a role they never did."""
    starred, not_saved = roles
    await _star(api_client, starred)
    for job in roles:
        move = await _move(api_client, job, "applied")
        answer = await _ok(_undo(api_client, job, move))
        assert answer == {"pursuit": None, "is_favorite": job == starred}
        assert await _ok(_undo(api_client, job, move)) == answer, "sent twice, one Undo"
    assert (await db_session.scalars(select(Favorite.job_id))).all() == [starred]
    assert (await db_session.scalars(select(Pursuit.job_id))).all() == []
    assert (await db_session.scalars(select(PursuitEvent.id))).all() == []
    assert await _detail(api_client, not_saved) is None


@pytest.mark.parametrize("returned", [False, True])
@pytest.mark.parametrize("added", ["comment", "notes", "step", "round", "cv", "priority", "offer", "proposal"])
async def test_a_role_worked_on_since_the_move_that_saved_it_stays_saved(api_client, db_session, roles, added, returned):
    """The move put it in the pipeline, and by now the person has made it
    theirs: the stage goes back, the role and what they added stay in view."""
    job, _ = roles
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    if returned:
        await _move(api_client, job, "applied")
        await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
        await _three_weeks_later(db_session)
    move = await _move(api_client, job, "networking")
    base = f"/api/jobs/{job}/pursuit"
    await {
        "comment": lambda: _ok(api_client.post(f"{base}/comments", json={"body": "Spoke with Sam"})),
        "notes": lambda: _ok(api_client.put(base, json={"notes": "They called back"})),
        "step": lambda: _ok(api_client.post(f"{base}/steps", json={"text": "Call Sam"})),
        "round": lambda: _ok(api_client.post(f"{base}/interviews", json=ROUND)),
        "cv": lambda: _keep(api_client, job),
        "priority": lambda: _ok(api_client.put(base, json={"priority": 5})),
        "offer": lambda: _ok(api_client.put(f"{base}/offer", json=OFFER)),
        "proposal": lambda: _ok(api_client.post(
            f"{PREFIX}/pursuits/{job}/proposals", headers={IDEMPOTENCY_KEY_HEADER: "proposal-for-undo-02"},
            json={"kind": "round_add", "message_id": "<b@mail.example.com>", "round": {"label": "Panel"}},
        )),
    }[added]()

    answer = await _ok(_undo(api_client, job, move))
    assert answer["is_favorite"] is True and answer["pursuit"]["stage"] == "saved"
    detail = await _detail(api_client, job)
    assert detail is not None and detail["application"]["stage"] == "saved"
    held = {
        "comment": detail["application"]["comment_count"] == 1, "notes": answer["pursuit"]["notes"] == "They called back",
        "step": "Call Sam" in [s["text"] for s in detail["application"]["steps"]], "round": len(detail["interviews"]) == 1,
        "cv": len(detail["documents"]["drafts"]) == 1, "priority": detail["application"]["priority"] == 5,
        "offer": await db_session.scalar(select(func.count()).select_from(PursuitOffer)) == 1,
        "proposal": len(detail["proposals"]) == 1,
    }
    assert held[added]
    if returned:
        # It came back to the pipeline that day, for good: a later removal is one of its own.
        week = (await _seen(api_client, db_session, job))["week"]
        assert (None, "saved") in [(m["from_stage"], m["to_stage"]) for m in week["moved"]]
        await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
        await _ok(api_client.put(f"/api/jobs/{job}/favorite", params={"restore": "true"}))
        assert (await _detail(api_client, job))["application"]["stage"] == "saved"


@pytest.mark.parametrize("returned", [False, True])
@pytest.mark.parametrize("more", [{"notes": "Sam referred me"}, {"priority": 5}, {"next_action": "Call Sam"}])
async def test_what_the_moving_write_said_besides_stays(api_client, db_session, roles, more, returned):
    job, _ = roles
    if returned:
        await _considering(api_client, job)
        await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    move = await _move(api_client, job, "applied", **more)
    answer = await _ok(_undo(api_client, job, move))
    assert answer["is_favorite"] is True
    assert {**answer["pursuit"], **more} == answer["pursuit"] and answer["pursuit"]["stage"] == "saved"


@pytest.mark.parametrize("returned", [False, True])
@pytest.mark.parametrize("more", [{"notes": "Sam referred me"}, {"priority": 5}, {"next_action": "Call Sam"}])
async def test_what_a_later_move_said_besides_stays_past_both_undos(api_client, db_session, roles, more, returned):
    job, _ = roles
    if returned:
        await _considering(api_client, job)
        await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    first = await _move(api_client, job, "applied")
    second = await _move(api_client, job, "offer", **more)
    for move in (second, first):
        answer = await _ok(_undo(api_client, job, move))
        assert answer["is_favorite"] is True
        assert {**answer["pursuit"], **more} == answer["pursuit"]
    assert answer["pursuit"]["stage"] == "saved"


@pytest.mark.parametrize("more", [{"notes": "Sam referred me"}, {"priority": 5}, {"next_action": "Email Ann"}])
@pytest.mark.parametrize("with_the_move", [True, False])
async def test_what_an_undo_leaves_keeps_the_moment_it_was_written(api_client, db_session, roles, more, with_the_move):
    """Said in the moving write or after it, the edit is the role's last
    activity. The Undo is none."""
    job, _ = roles
    await _preparing(api_client, job)
    move = await _move(api_client, job, "applied", **(more if with_the_move else {}))
    if not with_the_move:
        await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json=more))
    written = (await _seen(api_client, db_session, job))["posting"]["pursuit"]["updated_at"]
    answer = await _ok(_undo(api_client, job, move))
    assert answer["pursuit"]["updated_at"] == written


async def test_what_a_role_holds_is_never_deleted_whatever_its_date_says(api_client, db_session, roles):
    """The computer's clock was set back between the move and the comment."""
    job, _ = roles
    move = await _move(api_client, job, "applied")
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/comments", json={"body": "Spoke with Sam"}))
    await db_session.execute(text("UPDATE pursuit_comments SET created_at = created_at - interval '1 day'"))
    await db_session.commit()
    assert (await _ok(_undo(api_client, job, move)))["is_favorite"] is True
    assert (await _detail(api_client, job))["application"]["comment_count"] == 1


async def test_every_table_that_hangs_from_a_pursuit_counts_as_something_on_it():
    """An Undo reads them from the schema. A key it could not see would let it
    hide, or delete, what the table holds."""
    hanging = {
        table.name for table in Pursuit.metadata.tables.values()
        if any(key.column.table is Pursuit.__table__ for key in table.foreign_keys)
    } - {"pursuit_events"}
    read = {key.table.name for key in store.hanging_from_a_pursuit()}
    assert read == hanging and {"pursuit_comments", "pursuit_documents", "pursuit_offers", "pursuit_steps"} <= hanging


async def _landing_behind(db_session, job: int, stage: str, save) -> int:
    """A save whose request began before the move and waited for it: it lands
    after the move and is dated before it. Answers the move's id."""
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as saving, factory() as moving:
        assert await saving.get(Job, job) is not None
        began = datetime.now(UTC)
        written = await store.write_pursuit(moving, job, store.PursuitUpdate(stage=stage), actor="user")
        late = asyncio.create_task(save(saving, began))
        await until_waiting(db_session.bind, late)
        assert not late.done()
        await moving.commit()
        await late
        await saving.commit()
    assert written.move_id is not None
    return written.move_id


async def test_a_round_saved_as_the_role_came_back_keeps_it_in_view(api_client, db_session, roles):
    job, _ = roles
    await _considering(api_client, job)
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    move = await _landing_behind(
        db_session, job, "researching",
        lambda session, _: store.add_interview(session, job, store.InterviewWrite(**ROUND), actor="user"),
    )
    assert (await _ok(_undo(api_client, job, move)))["is_favorite"] is True
    assert len((await _detail(api_client, job))["interviews"]) == 1


async def test_a_cv_saved_as_the_role_was_applied_to_leaves_its_step_done(api_client, db_session, roles):
    job, _ = roles
    await _considering(api_client, job)
    await _move(api_client, job, "researching")
    payload = role_documents.DocumentWrite(kind="cv", filename="cv.pdf", content_base64=base64.b64encode(CV).decode())
    move = await _landing_behind(
        db_session, job, "applied", lambda session, began: role_documents.attach_document(session, job, payload, now=began)
    )
    await _ok(_undo(api_client, job, move))
    detail = await _detail(api_client, job)
    assert len(detail["documents"]["drafts"]) == 1
    assert detail["application"]["steps"] == [] and len(detail["done_steps"]) == 1


# --- reminders ------------------------------------------------------------------------------


async def test_a_dismissed_reminder_stays_dismissed_and_one_newly_owed_rings(api_client, db_session, roles):
    job, _ = roles
    await _overdue(api_client, job)
    base = f"/api/jobs/{job}/pursuit/steps"
    again = (await _ok(api_client.post(base, json={"text": "Send the form", "due": (NOW - 2 * DAY).isoformat()})))["step"]["id"]
    await _three_weeks_later(db_session)
    reminder = await db_session.scalar(select(Notification.id).where(Notification.source_id != again))
    await db_session.rollback()
    await _ok(api_client.post(f"/api/notifications/{reminder}/dismiss"))
    move = await _move(api_client, job, "withdrawn")
    # One given a new day meanwhile, past already: a new debt, though the step is the same.
    await _step(api_client, job, again, due=(NOW - DAY).isoformat())
    # Planned meanwhile, on a role that owes nothing where it stands.
    await _ok(api_client.post(base, json={"text": "Email Ann", "due": (NOW - DAY).isoformat()}))
    await _ok(_undo(api_client, job, move))

    await db_session.rollback()
    rows = (await db_session.execute(
        select(Notification.id, Notification.read_at, Notification.dismissed_at).order_by(Notification.id)
    )).all()
    assert [(row.id == reminder, row.read_at is None, row.dismissed_at is None) for row in rows] == [
        (True, False, False), (False, True, True), (False, True, True),
    ]


async def test_a_reminder_that_stood_through_the_move_keeps_what_was_done_with_it(api_client, db_session, roles):
    """The move left it standing. The step was given another day and its own
    back since, which rings anew, and that one was dismissed."""
    job, _ = roles
    await _overdue(api_client, job)
    [step] = (await _detail(api_client, job))["application"]["steps"]
    await _three_weeks_later(db_session)
    move = await _move(api_client, job, "offer")
    await _step(api_client, job, step["id"], due=(NOW + DAY).isoformat())
    await _step(api_client, job, step["id"], due=step["due"])
    again = await db_session.scalar(select(Notification.id))
    await db_session.rollback()
    await _ok(api_client.post(f"/api/notifications/{again}/dismiss"))
    await _ok(_undo(api_client, job, move))
    [row] = (await db_session.execute(select(Notification.id, Notification.dismissed_at))).all()
    assert row.id == again and row.dismissed_at is not None


@pytest.mark.parametrize("start", [_overdue, _gone_quiet])
async def test_undo_of_a_removal_rings_nothing_either(api_client, db_session, roles, start):
    job, _ = roles
    await start(api_client, job)
    await _three_weeks_later(db_session)
    before = (await _seen(api_client, db_session, job))["notifications"]
    assert before["items"], "a reminder was read"
    await _ok(api_client.delete(f"/api/jobs/{job}/favorite"))
    assert (await _seen(api_client, db_session, job))["notifications"] != before
    await _ok(api_client.put(f"/api/jobs/{job}/favorite", params={"restore": "true"}))
    assert (await _seen(api_client, db_session, job))["notifications"] == before


# --- what else came since the move -----------------------------------------------------------


async def test_a_cv_kept_since_the_move_leaves_its_step_done(api_client, db_session, roles):
    job, _ = roles
    await _considering(api_client, job)
    await _move(api_client, job, "researching")
    move = await _move(api_client, job, "applied")
    cv = await _keep(api_client, job)
    await _ok(_undo(api_client, job, move))
    detail = await _detail(api_client, job)
    assert detail["application"]["stage"] == "researching"
    assert [d["id"] for d in detail["documents"]["drafts"]] == [cv]
    assert detail["application"]["steps"] == [] and len(detail["done_steps"]) == 1, "the CV is made"


async def test_a_round_an_assistant_proposed_a_change_to_stays_with_its_proposal(api_client, db_session, roles):
    job, _ = roles
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    await _applied(api_client, job)
    move = await _move(api_client, job, "interviewing", interview=ROUND)
    [round_] = (await _detail(api_client, job))["interviews"]
    await _ok(api_client.post(
        f"{PREFIX}/pursuits/{job}/proposals", headers={IDEMPOTENCY_KEY_HEADER: "proposal-for-undo-01"},
        json={"kind": "round_cancel", "message_id": "<a@mail.example.com>", "interview_id": round_["id"]},
    ))
    await _ok(_undo(api_client, job, move))
    detail = await _detail(api_client, job)
    assert detail["application"]["stage"] == "applied"
    assert [r["id"] for r in detail["interviews"]] == [round_["id"]] and len(detail["proposals"]) == 1


async def test_a_round_that_only_closed_up_is_no_edit(api_client, db_session, roles):
    """Deleting an earlier round moves the added one up a place, and undoing
    the added one moves a later one up: neither is work on it."""
    job, _ = roles
    await _applied(api_client, job)
    base = f"/api/jobs/{job}/pursuit/interviews"
    first = (await _ok(api_client.post(base, json={"label": "Screen"})))["interview"]["id"]
    move = await _move(api_client, job, "interviewing", interview=ROUND)
    third = (await _ok(api_client.post(base, json={"label": "Panel"})))["interview"]
    await _ok(api_client.delete(f"{base}/{first}"))
    await _ok(_undo(api_client, job, move))
    [left] = (await _detail(api_client, job))["interviews"]
    assert (left["id"], left["position"], left["updated_at"]) == (third["id"], 1, third["updated_at"])
