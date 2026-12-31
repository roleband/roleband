"""A CV the person's assistant made waits for them, through the real routes on
real Postgres.

The assistant puts a draft on a role; the person chooses it, takes the choice
back or discards it. Until they choose it, it is never sent, and it never puts
aside a CV they chose. The role's one CV step says which of the two there is to
do: make a CV, or review one.
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.barriers import until_waiting
from tracker.agents import role_documents
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.agents.pursuits import lock_role_writes, remove_from_pipeline
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.api.routers import applications as applications_router
from tracker.db.models import AgentActivity, CommandReceipt, Job, PursuitDocument
from tracker.picks.lock import lock_picks
from tracker.settings_store import TAILOR_CV_STEP_CHOICE

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
FIRST = b"%PDF-1.7\n% Jane Doe, first draft\n%%EOF\n"
SECOND = b"%PDF-1.7\n% Jane Doe, second draft, one page\n%%EOF\n"
OWN = b"%PDF-1.7\n% Jane Doe, the CV she made\n%%EOF\n"
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "d18c4f70a6be_cv_draft_review.py"


@pytest_asyncio.fixture
async def role(db_session) -> int:
    job = Job(company="acme", req_id="r1", dedupe_key="acme:r1", title="Staff PM", url="https://careers.example.test/r1",
              status="open", level_band="staff", first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True)
    db_session.add(job)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    return job.id


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch) -> Path:
    where = tmp_path / "role-documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: where)
    return where


_keys = iter(range(10_000))


async def _draft(api_client, role: int, content: bytes = FIRST, name: str = "CV for Acme.pdf", key: str | None = None):
    return await api_client.post(
        f"{PREFIX}/pursuits/{role}/documents/cv-draft",
        json={"filename": name, "content_base64": base64.b64encode(content).decode()},
        headers={IDEMPOTENCY_KEY_HEADER: key or f"draft-cv-{next(_keys):05d}"},
    )


async def _drafted(api_client, role: int, content: bytes = FIRST, name: str = "CV for Acme.pdf") -> dict[str, Any]:
    response = await _draft(api_client, role, content, name)
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _move(api_client, role: int, stage: str) -> None:
    response = await api_client.put(f"/api/jobs/{role}/pursuit", json={"stage": stage})
    assert response.status_code == 200, response.text


async def _keep_own(api_client, role: int, replaces: int | None = None) -> int:
    response = await api_client.post(f"/api/jobs/{role}/pursuit/documents", json={
        "kind": "cv", "filename": "My CV.pdf", "content_base64": base64.b64encode(OWN).decode(), "replaces": replaces,
    })
    assert response.status_code == 200, response.text
    return response.json()["documents"]["drafts"][0]["id"]


async def _detail(api_client, role: int) -> dict[str, Any]:
    response = await api_client.get(f"/api/applications/{role}")
    assert response.status_code == 200, response.text
    return response.json()


async def _held(api_client, role: int) -> dict[str, Any]:
    documents = (await _detail(api_client, role))["documents"]
    return {
        "drafts": [d["id"] for d in documents["drafts"]],
        "for_review": [d["id"] for d in documents["for_review"]],
        "sent": [[d["id"] for d in sent["documents"]] for sent in documents["submissions"]],
    }


async def _steps(api_client, role: int) -> list[tuple[str | None, str]]:
    return [(s["kind"], s["text"]) for s in (await _detail(api_client, role))["application"]["steps"]]


async def _choice(api_client, method: str, role: int, document_id: int, replaces: int | None = None):
    body = {"json": {"replaces": replaces}} if method == "PUT" else {}
    return await api_client.request(method, f"/api/jobs/{role}/pursuit/documents/{document_id}/choice", **body)


async def _tick(api_client, role: int, step: int, done: bool, choose_draft: int | None = None) -> None:
    response = await api_client.patch(f"/api/jobs/{role}/pursuit/steps/{step}", json={"done": done, "choose_draft": choose_draft})
    assert response.status_code == 200, response.text


async def _history(api_client, role: int) -> list[dict[str, Any]]:
    items = (await api_client.get(f"/api/applications/{role}/activity")).json()["items"]
    return [i for i in items if i["kind"] == "event"]


# --- a draft lands ----------------------------------------------------------------------


async def test_a_draft_waits_and_turns_the_cv_step_into_the_one_to_review_it(api_client, role, folder):
    await _move(api_client, role, "researching")
    data = await _drafted(api_client, role)

    assert data == {"opportunity_id": role, "document_id": data["document_id"], "replaced_draft": False, "chosen_cv_kept": False}
    assert await _held(api_client, role) == {"drafts": [], "for_review": [data["document_id"]], "sent": []}
    card = (await _detail(api_client, role))["application"]
    assert [(s["kind"], s["text"]) for s in card["steps"]] == [("review_cv", "Review your CV")]
    assert card["next_action"] == "Review your CV"
    assert card["stage"] == "researching"
    # The person reads the file the assistant made.
    read = await api_client.get(f"/api/jobs/{role}/pursuit/documents/{data['document_id']}")
    assert read.status_code == 200 and read.content == FIRST


async def test_history_names_the_draft_as_the_assistants_and_no_next_step_change(api_client, role):
    await _move(api_client, role, "researching")
    await _drafted(api_client, role)

    latest = (await _history(api_client, role))[0]
    assert latest["actor"] == "agent"
    assert latest["documents"] == [{"kind": "cv", "action": "drafted", "filename": "CV for Acme.pdf"}]
    assert latest["changed"] == ["documents"] and latest["step"] is None


async def test_each_draft_takes_the_place_of_the_last_and_its_file_goes(api_client, role, folder):
    await _move(api_client, role, "researching")
    await _drafted(api_client, role)
    second = await _drafted(api_client, role, SECOND)

    assert second["replaced_draft"] is True
    assert (await _held(api_client, role))["for_review"] == [second["document_id"]]
    assert [f.read_bytes() for f in folder.iterdir()] == [SECOND]


async def test_the_same_write_sent_again_keeps_one_draft(api_client, db_session, role, folder):
    await _move(api_client, role, "researching")
    first = await _draft(api_client, role, key="retry-key-01")
    again = await _draft(api_client, role, key="retry-key-01")

    assert again.json()["meta"]["replayed"] is True and again.json()["data"] == first.json()["data"]
    assert await db_session.scalar(select(text("count(*)")).select_from(PursuitDocument)) == 1
    assert len(list(folder.iterdir())) == 1


async def test_a_draft_moves_no_stage_and_adds_no_step_but_meets_the_person_when_they_prepare(api_client, role):
    await _move(api_client, role, "saved")
    await _drafted(api_client, role)
    detail = (await _detail(api_client, role))["application"]
    assert (detail["stage"], detail["steps"]) == ("saved", [])

    await _move(api_client, role, "researching")
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]


async def test_a_draft_brings_back_no_step_the_person_did_not_want(api_client, role):
    off = await api_client.put(f"/api/settings/view-choices/{TAILOR_CV_STEP_CHOICE}", json={"value": False})
    assert off.status_code == 200, off.text
    await _move(api_client, role, "researching")
    await _drafted(api_client, role)
    assert await _steps(api_client, role) == []


# --- what the person chose is theirs ----------------------------------------------------


async def test_a_draft_stands_beside_the_cv_the_person_chose_and_never_in_its_place(api_client, role, folder):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    data = await _drafted(api_client, role)

    assert data["chosen_cv_kept"] is True
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [data["document_id"]], "sent": []}
    assert (await api_client.get(f"/api/jobs/{role}/pursuit/documents/{own}")).content == OWN


async def test_applying_sends_the_chosen_cv_and_leaves_the_draft_waiting(api_client, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    data = await _drafted(api_client, role)
    await _move(api_client, role, "applied")
    assert await _held(api_client, role) == {"drafts": [], "for_review": [data["document_id"]], "sent": [[own]]}


async def test_applying_never_sends_a_draft_nobody_chose(api_client, role):
    await _move(api_client, role, "researching")
    data = await _drafted(api_client, role)
    await _move(api_client, role, "applied")

    assert await _held(api_client, role) == {"drafts": [], "for_review": [data["document_id"]], "sent": []}
    # Mark as sent takes no draft that waits either.
    marked = await api_client.post(f"/api/jobs/{role}/pursuit/submissions")
    assert marked.status_code == 409 and marked.json()["detail"]["code"] == "nothing-to-send"


@pytest.mark.parametrize("own", [False, True])
async def test_undo_of_applying_leaves_the_draft_waiting_and_its_step_open(api_client, role, own):
    """A draft that waits stands in the way of no Undo."""
    await _move(api_client, role, "researching")
    mine = await _keep_own(api_client, role) if own else None
    draft = (await _drafted(api_client, role))["document_id"]
    before = await _held(api_client, role), await _steps(api_client, role)

    moved = (await api_client.put(f"/api/jobs/{role}/pursuit", json={"stage": "applied"})).json()
    assert await _held(api_client, role) == {"drafts": [], "for_review": [draft], "sent": [[mine]] if own else []}
    assert await _steps(api_client, role) == [], "Review your CV is a step the move ticks"
    undone = await api_client.post(f"/api/jobs/{role}/pursuit/moves/{moved['move_id']}/undo")
    assert undone.status_code == 200, undone.text

    assert (await _held(api_client, role), await _steps(api_client, role)) == before
    assert before[0] == {"drafts": [mine] if own else [], "for_review": [draft], "sent": []}


async def test_a_persons_own_file_never_takes_the_place_of_a_draft_that_waits(api_client, role):
    await _move(api_client, role, "researching")
    data = await _drafted(api_client, role)
    refused = await api_client.post(f"/api/jobs/{role}/pursuit/documents", json={
        "kind": "cv", "filename": "My CV.pdf", "content_base64": base64.b64encode(OWN).decode(),
        "replaces": data["document_id"],
    })
    assert refused.status_code == 404
    own = await _keep_own(api_client, role)
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [data["document_id"]], "sent": []}


# --- choosing, taking it back, discarding -------------------------------------------------


async def test_choosing_the_draft_makes_it_the_one_to_send_and_finishes_the_step(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    chosen = await _choice(api_client, "PUT", role, draft)

    assert chosen.status_code == 200, chosen.text
    assert [d["id"] for d in chosen.json()["documents"]["drafts"]] == [draft]
    assert await _steps(api_client, role) == []
    latest = (await _history(api_client, role))[0]
    assert latest["actor"] == "user"
    assert [d["action"] for d in latest["documents"]] == ["chosen"]
    assert (latest["step"]["kind"], latest["step"]["action"]) == ("review_cv", "done")

    await _move(api_client, role, "applied")
    assert await _held(api_client, role) == {"drafts": [], "for_review": [], "sent": [[draft]]}


async def test_choosing_twice_tells_it_once(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    await _choice(api_client, "PUT", role, draft)
    told = len(await _history(api_client, role))
    assert (await _choice(api_client, "PUT", role, draft)).status_code == 200
    assert len(await _history(api_client, role)) == told


async def test_choosing_a_draft_over_another_cv_puts_that_one_aside_with_its_file(api_client, role, folder):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    draft = (await _drafted(api_client, role))["document_id"]
    chosen = await _choice(api_client, "PUT", role, draft, replaces=own)
    assert chosen.status_code == 200, chosen.text
    assert await _held(api_client, role) == {"drafts": [draft], "for_review": [], "sent": []}
    assert [f.read_bytes() for f in folder.iterdir()] == [FIRST]


async def test_a_choice_never_deletes_a_cv_the_person_was_not_shown(api_client, role, folder):
    """Two windows: one shows the draft with no CV chosen, the other adds one."""
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    first = await _keep_own(api_client, role)
    for seen in (None, 999_999):
        refused = await _choice(api_client, "PUT", role, draft, replaces=seen)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "document-held"
    second = await _keep_own(api_client, role, replaces=first)
    refused = await _choice(api_client, "PUT", role, draft, replaces=first)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "document-held"
    assert await _held(api_client, role) == {"drafts": [second], "for_review": [draft], "sent": []}
    assert sorted(f.read_bytes() for f in folder.iterdir()) == sorted([FIRST, OWN])


async def test_a_choice_that_names_a_cv_gone_since_deletes_nothing_and_lands(api_client, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    draft = (await _drafted(api_client, role))["document_id"]
    await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{own}")
    assert (await _choice(api_client, "PUT", role, draft, replaces=own)).status_code == 200
    assert (await _held(api_client, role))["drafts"] == [draft]


async def test_a_choice_says_what_it_saw_it_replace(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    silent = await api_client.put(f"/api/jobs/{role}/pursuit/documents/{draft}/choice", json={})
    assert silent.status_code == 422
    assert (await _held(api_client, role))["for_review"] == [draft]


async def test_a_choice_taken_back_leaves_the_draft_waiting_and_the_step_open(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    await _choice(api_client, "PUT", role, draft)
    back = await _choice(api_client, "DELETE", role, draft)

    assert back.status_code == 200, back.text
    assert await _held(api_client, role) == {"drafts": [], "for_review": [draft], "sent": []}
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]


async def test_a_choice_is_not_taken_back_over_a_newer_draft(api_client, role):
    await _move(api_client, role, "researching")
    first = (await _drafted(api_client, role))["document_id"]
    await _choice(api_client, "PUT", role, first)
    second = (await _drafted(api_client, role, SECOND))["document_id"]
    refused = await _choice(api_client, "DELETE", role, first)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "draft-held"
    assert await _held(api_client, role) == {"drafts": [first], "for_review": [second], "sent": []}


async def test_a_sent_copy_and_another_roles_document_are_no_choice(api_client, db_session, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    await _choice(api_client, "PUT", role, draft)
    await _move(api_client, role, "applied")
    for method in ("PUT", "DELETE"):
        refused = await _choice(api_client, method, role, draft)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "document-sent"
        assert (await _choice(api_client, method, role, 999_999)).status_code == 404


async def test_a_discarded_draft_gives_the_step_back_to_making_one(api_client, role, folder):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    gone = await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{draft}")
    assert gone.status_code == 200
    assert await _held(api_client, role) == {"drafts": [], "for_review": [], "sent": []}
    assert await _steps(api_client, role) == [("tailor_cv", "Tailor your CV")]
    assert list(folder.iterdir()) == []


# --- the step's own tick ----------------------------------------------------------------


async def _step_id(api_client, role: int) -> int:
    return (await _detail(api_client, role))["application"]["steps"][0]["id"]


async def test_the_persons_tick_of_review_your_cv_chooses_the_draft_and_opening_it_again_does_not(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    for _ in range(2):  # The step opened again names the same draft, so it can be ticked again.
        done = await api_client.patch(f"/api/jobs/{role}/pursuit/steps/{step}", json={"done": True, "choose_draft": draft})
        assert done.status_code == 200, done.text
        assert [doc["id"] for doc in done.json()["documents"]["drafts"]] == [draft]
        assert (await _held(api_client, role))["drafts"] == [draft]
        assert (await _detail(api_client, role))["application"]["cv_to_review"] is None, "the chosen CV waits for no one"

        reopened = await api_client.patch(f"/api/jobs/{role}/pursuit/steps/{step}", json={"done": False})
        assert reopened.status_code == 200
        assert reopened.json()["step"]["kind"] == "review_cv"
        assert [doc["id"] for doc in reopened.json()["documents"]["for_review"]] == [draft]
        assert (await _held(api_client, role))["for_review"] == [draft]


async def test_a_tick_that_does_not_name_the_draft_leaves_it_waiting(api_client, role):
    """The page showed Tailor your CV, and the draft landed under it."""
    await _move(api_client, role, "researching")
    step = await _step_id(api_client, role)
    draft = (await _drafted(api_client, role))["document_id"]
    await _tick(api_client, role, step, done=True)
    assert await _held(api_client, role) == {"drafts": [], "for_review": [draft], "sent": []}
    assert await _steps(api_client, role) == []


async def test_a_steps_answer_is_one_moment_of_the_role(api_client, db_session, role, monkeypatch):
    """A draft that lands as a step's change is answered waits for that change,
    so the step and the documents beside it never tell of two moments."""
    await _move(api_client, role, "researching")
    step = await _step_id(api_client, role)
    read = applications_router.documents_of_role
    landing: list[asyncio.Task] = []

    async def as_a_draft_lands(session, job_id):
        landing.append(asyncio.create_task(_draft(api_client, role)))
        await until_waiting(db_session.bind, landing[0])
        return await read(session, job_id)

    monkeypatch.setattr(applications_router, "documents_of_role", as_a_draft_lands)
    answer = (await api_client.patch(f"/api/jobs/{role}/pursuit/steps/{step}", json={"text": "Tailor it"})).json()
    assert (answer["step"]["kind"], answer["documents"]["for_review"]) == (None, [])
    assert (await asyncio.wait_for(landing[0], 10)).status_code == 200


async def test_a_choice_answers_the_step_it_finished_and_none_it_did_not(api_client, role):
    """Another window chose the draft, had a newer one, and opened the step
    again: chosen here once more, the draft stays chosen and the step open."""
    await _move(api_client, role, "researching")
    first = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    chosen = (await _choice(api_client, "PUT", role, first)).json()
    assert (chosen["step"]["id"], chosen["step"]["done_at"] is not None) == (step, True)
    again = (await _choice(api_client, "PUT", role, first)).json()
    assert again["step"] == chosen["step"], "asked twice, as after an answer that was lost"

    later = (await _drafted(api_client, role, SECOND))["document_id"]
    await _tick(api_client, role, step, done=False)
    stale = (await _choice(api_client, "PUT", role, first)).json()
    assert stale["step"] is None
    assert await _held(api_client, role) == {"drafts": [first], "for_review": [later], "sent": []}
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]


async def test_only_a_tick_chooses(api_client, role):
    await _move(api_client, role, "researching")
    step = await _step_id(api_client, role)
    for body in ({"choose_draft": 1}, {"done": False, "choose_draft": 1}, {"done": True, "choose_draft": True}):
        refused = await api_client.patch(f"/api/jobs/{role}/pursuit/steps/{step}", json=body)
        assert refused.status_code == 422, body


@pytest.mark.parametrize("since", ["another draft took its place", "it was discarded"])
async def test_a_tick_that_names_a_draft_that_no_longer_waits_changes_nothing(api_client, role, since):
    """The board shows the step alone, so nothing on it says that the draft the
    person read is not the one that waits."""
    await _move(api_client, role, "researching")
    read = (await _drafted(api_client, role))["document_id"]
    card = (await _detail(api_client, role))["application"]
    assert card["cv_to_review"] == read
    if since == "it was discarded":
        assert (await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{read}")).status_code == 200
        waits, step = [], ("tailor_cv", "Tailor your CV")
    else:
        waits, step = [(await _drafted(api_client, role, SECOND))["document_id"]], ("review_cv", "Review your CV")
    told = len(await _history(api_client, role))

    refused = await api_client.patch(
        f"/api/jobs/{role}/pursuit/steps/{card['steps'][0]['id']}", json={"done": True, "choose_draft": read},
    )
    assert refused.status_code == 404 and refused.json()["detail"]["code"] == "document-not-found"
    assert await _steps(api_client, role) == [step]
    assert len(await _history(api_client, role)) == told
    await _move(api_client, role, "applied")
    assert await _held(api_client, role) == {"drafts": [], "for_review": waits, "sent": []}


async def test_a_tick_beside_a_cv_the_person_chose_is_a_tick_alone(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    own = await _keep_own(api_client, role)
    # The person's own file ticked the step; opened again, it is about the draft that still waits.
    done = (await _detail(api_client, role))["done_steps"][0]["id"]
    await _tick(api_client, role, done, done=False)
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]
    await _tick(api_client, role, done, done=True, choose_draft=draft)
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [draft], "sent": []}
    assert await _steps(api_client, role) == []


async def _chosen_after_the_step_was_done(api_client, role: int) -> tuple[int, int]:
    """A draft chosen in the reader over the person's own CV, whose keeping
    had ticked the review step before: that choice ticked nothing."""
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    own = await _keep_own(api_client, role)
    assert (await _choice(api_client, "PUT", role, draft, replaces=own)).status_code == 200
    assert await _held(api_client, role) == {"drafts": [draft], "for_review": [], "sent": []}
    return draft, step


async def test_a_choice_taken_back_opens_no_step_it_did_not_finish(api_client, role):
    draft, _ = await _chosen_after_the_step_was_done(api_client, role)
    assert (await _choice(api_client, "DELETE", role, draft)).status_code == 200
    assert (await _held(api_client, role))["for_review"] == [draft]
    assert await _steps(api_client, role) == []


async def test_a_choice_taken_back_turns_the_open_step_to_the_draft_that_waits_again(api_client, role):
    """The step was opened again while the draft stood chosen, so it says to make a CV."""
    draft, step = await _chosen_after_the_step_was_done(api_client, role)
    await _tick(api_client, role, step, done=False)
    assert await _steps(api_client, role) == [("tailor_cv", "Tailor your CV")]
    assert (await _choice(api_client, "DELETE", role, draft)).status_code == 200
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]


async def test_a_step_opened_again_takes_back_no_choice_it_did_not_make(api_client, role):
    draft, step = await _chosen_after_the_step_was_done(api_client, role)
    await _tick(api_client, role, step, done=False)
    assert await _held(api_client, role) == {"drafts": [draft], "for_review": [], "sent": []}


async def test_a_step_opened_again_says_what_there_is_to_do_now(api_client, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    step = (await _detail(api_client, role))["done_steps"][0]["id"]
    draft = (await _drafted(api_client, role))["document_id"]
    await _tick(api_client, role, step, done=False)
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]

    # Choosing the draft finishes that step, so taking the choice back opens it.
    await _choice(api_client, "PUT", role, draft, replaces=own)
    assert await _steps(api_client, role) == []
    await _choice(api_client, "DELETE", role, draft)
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]

    await _tick(api_client, role, step, done=True, choose_draft=draft)
    await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{draft}")
    await _tick(api_client, role, step, done=False)
    assert await _steps(api_client, role) == [("tailor_cv", "Tailor your CV")]
    assert (await _detail(api_client, role))["application"]["next_action"] == "Tailor your CV"


async def test_a_choice_made_in_the_reader_is_taken_back_by_opening_its_step_again(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    await _choice(api_client, "PUT", role, draft)
    await _tick(api_client, role, step, done=False)
    assert await _held(api_client, role) == {"drafts": [], "for_review": [draft], "sent": []}


async def test_opening_the_review_step_again_leaves_the_file_that_took_the_drafts_place(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    await _choice(api_client, "PUT", role, draft)
    own = await _keep_own(api_client, role, replaces=draft)
    await _tick(api_client, role, step, done=False)
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [], "sent": []}
    assert await _steps(api_client, role) == [("tailor_cv", "Tailor your CV")]
    assert "unchosen" not in json.dumps(await _history(api_client, role))


async def test_opening_a_step_that_chose_nothing_leaves_the_persons_own_cv(api_client, role):
    """The step was ticked by the person's own file, and its draft is gone since."""
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    own = await _keep_own(api_client, role)
    await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{draft}")
    await _tick(api_client, role, step, done=False)
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [], "sent": []}


async def test_the_persons_own_cv_is_no_choice_to_take_back(api_client, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    told = len(await _history(api_client, role))
    assert (await _choice(api_client, "DELETE", role, own)).status_code == 200
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [], "sent": []}
    assert len(await _history(api_client, role)) == told


async def test_a_new_day_on_the_review_step_chooses_nothing(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    dated = await api_client.patch(
        f"/api/jobs/{role}/pursuit/steps/{step}", json={"due": (NOW + timedelta(days=2)).isoformat()},
    )
    assert dated.json()["step"]["kind"] == "review_cv"
    assert (await _held(api_client, role))["for_review"] == [draft]


async def test_an_assistants_tick_never_chooses_its_own_draft(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    pursuit = (await api_client.get(f"{PREFIX}/pursuits/{role}")).json()["data"]
    done = await api_client.post(
        f"{PREFIX}/pursuits/{role}/steps/{pursuit['steps'][0]['id']}/done",
        json={"if_revision": pursuit["revision"]}, headers={IDEMPOTENCY_KEY_HEADER: "tick-review-01"},
    )
    assert done.status_code == 200, done.text
    assert await _held(api_client, role) == {"drafts": [], "for_review": [draft], "sent": []}


async def test_a_cv_step_opened_again_says_what_there_is_to_do_now(api_client, role):
    """The role's CVs may have changed while the step was done."""
    await _move(api_client, role, "researching")
    step = await _step_id(api_client, role)
    await _tick(api_client, role, step, done=True)
    draft = (await _drafted(api_client, role))["document_id"]
    await _tick(api_client, role, step, done=False)
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]

    await _choice(api_client, "PUT", role, draft)
    await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{draft}")
    await _tick(api_client, role, step, done=False)
    detail = await _detail(api_client, role)
    assert await _steps(api_client, role) == [("tailor_cv", "Tailor your CV")]
    assert detail["application"]["next_action"] == "Tailor your CV"


async def test_choosing_waits_for_a_background_being_removed(api_client, db_session, role):
    """Remove clears the reading of every draft, so a choice that deletes one and
    changes another would each hold what the other waits for."""
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    own = await _keep_own(api_client, role)
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as holder:
        await lock_picks(holder)
        choice = asyncio.create_task(_choice(api_client, "PUT", role, draft, replaces=own))
        await until_waiting(db_session.bind, choice)
        assert not choice.done(), "the choice touches no draft while Remove holds the picks lock"
        await holder.rollback()
    assert (await choice).status_code == 200
    assert await _held(api_client, role) == {"drafts": [draft], "for_review": [], "sent": []}


# --- what an assistant is told, and what is kept of it --------------------------------------


async def test_the_assistant_reads_which_cv_waits_and_can_read_its_bytes(api_client, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    listed = (await api_client.get(f"{PREFIX}/pursuits/{role}/documents")).json()["data"]
    assert (listed["drafts"], [d["id"] for d in listed["for_review"]]) == ([], [draft])
    board = (await api_client.get(f"{PREFIX}/applications")).json()["data"]
    assert [card["cv_to_review"] for card in board["applications"]] == [draft]
    part = (await api_client.get(f"{PREFIX}/pursuits/{role}/documents/{draft}/file", params={"tier": "full"})).json()["data"]
    assert base64.b64decode(part["content_base64"]) == FIRST


async def test_no_record_of_the_write_keeps_the_files_name(api_client, db_session, role):
    await _move(api_client, role, "researching")
    await _drafted(api_client, role, name="Jane Doe, private name.pdf")
    receipt = await db_session.scalar(select(CommandReceipt).where(CommandReceipt.operation == "pursuits.draft_cv"))
    row = await db_session.scalar(select(AgentActivity).where(AgentActivity.operation == "pursuits.draft_cv"))
    assert "private name" not in str(receipt.result) and "private name" not in f"{row.subject}{row.summary}{row.changes}"
    assert row.subject == {"topic": "pursuit.cv_drafted", "title": "Staff PM", "company": "acme", "opportunity_id": role}


async def test_the_activity_names_no_posting_the_person_does_not_share(api_client, db_session, role):
    await _move(api_client, role, "researching")
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories={"public_posting": "not_shared"}))
    await db_session.commit()
    await _drafted(api_client, role)
    row = await db_session.scalar(select(AgentActivity).where(AgentActivity.operation == "pursuits.draft_cv"))
    assert row.subject == {"topic": "pursuit.cv_drafted", "opportunity_id": role}
    assert "Staff PM" not in row.summary


@pytest.mark.parametrize(("name", "content", "reason"), [
    ("CV.pages", FIRST, "unsupported_type"), ("CV.pdf", b"", None), ("CV.pdf", b"x" * (10 * 1024 * 1024 + 1), "too_large"),
])
async def test_a_file_a_role_does_not_keep_is_refused_and_leaves_nothing(api_client, role, folder, name, content, reason):
    await _move(api_client, role, "researching")
    refused = await _draft(api_client, role, content, name)
    body = refused.json()
    assert body["ok"] is False and body["error"]["code"] == "invalid_input", body
    if reason:
        assert body["error"]["details"]["reason"] == reason
    assert (await _held(api_client, role))["for_review"] == []
    assert not folder.exists() or list(folder.iterdir()) == []


async def test_a_file_name_keeps_no_control_character(api_client, role):
    await _move(api_client, role, "researching")
    await _drafted(api_client, role, name="CV\x00 for\n Acme.pdf")
    documents = (await _detail(api_client, role))["documents"]
    assert [d["filename"] for d in documents["for_review"]] == ["CV for Acme.pdf"]


async def test_a_role_with_no_pursuit_is_not_found(api_client, role):
    refused = await _draft(api_client, role)
    assert refused.status_code == 404 and refused.json()["error"]["code"] == "not_found"


async def test_a_draft_does_not_bring_back_a_role_the_person_took_out(api_client, role, folder):
    await _move(api_client, role, "interviewing")
    assert (await api_client.delete(f"/api/jobs/{role}/favorite")).status_code == 200
    refused = await _draft(api_client, role)
    assert refused.status_code == 404 and refused.json()["error"]["code"] == "not_found"
    assert (await api_client.get(f"/api/applications/{role}")).status_code == 404
    assert not folder.exists() or list(folder.iterdir()) == []

    # Their Undo still puts it back where it was.
    assert (await api_client.put(f"/api/jobs/{role}/favorite?restore=true")).status_code == 200
    detail = await _detail(api_client, role)
    assert detail["application"]["stage"] == "interviewing" and detail["documents"]["for_review"] == []


# --- two writers at once ----------------------------------------------------------------


@pytest.mark.parametrize("lock", [
    pytest.param(lambda session, role: lock_role_writes(session, role), id="the role's other writes"),
    pytest.param(lambda session, role: lock_picks(session), id="removing the background"),
])
@pytest.mark.parametrize("write", ["draft", "choose"])
async def test_a_write_waits_for_the_one_before_it(api_client, db_session, role, lock, write):
    """Two writes at once would leave two drafts, or stop each other where
    clearing the background and a choice touch the same documents in turn."""
    await _move(api_client, role, "researching")
    first = (await _drafted(api_client, role))["document_id"]
    async with AsyncSession(db_session.bind) as other:
        await lock(other, role)
        call = asyncio.create_task(
            _draft(api_client, role, SECOND) if write == "draft" else _choice(api_client, "PUT", role, first)
        )
        await until_waiting(db_session.bind, call)
        assert not call.done(), "it went ahead while another write held the lock"
        await other.commit()
    assert (await asyncio.wait_for(call, 10)).status_code == 200


async def test_a_draft_that_waited_for_the_roles_removal_does_not_undo_it(api_client, db_session, role, folder):
    """The role is in the pipeline as the draft is sent, and out of it once the
    draft's turn comes."""
    await _move(api_client, role, "interviewing")
    async with AsyncSession(db_session.bind) as other:
        await remove_from_pipeline(other, role)
        call = asyncio.create_task(_draft(api_client, role))
        await until_waiting(db_session.bind, call)
        assert not call.done(), "it went ahead while the removal held the lock"
        await other.commit()
    refused = await asyncio.wait_for(call, 10)
    assert refused.status_code == 404 and refused.json()["error"]["code"] == "not_found"
    assert (await api_client.get(f"/api/applications/{role}")).status_code == 404
    assert not folder.exists() or list(folder.iterdir()) == []


async def test_a_tick_that_waited_for_a_new_draft_does_not_choose_it(api_client, db_session, role, folder):
    """The draft the tick names waits as the tick is sent, and another has its
    place once the tick's turn comes."""
    await _move(api_client, role, "researching")
    read = (await _drafted(api_client, role))["document_id"]
    step = await _step_id(api_client, role)
    async with AsyncSession(db_session.bind) as other:
        drafted = await role_documents.draft_cv(
            other, role, filename="CV for Acme.pdf", content=SECOND, now=datetime.now(UTC), via="codex", directory=folder,
        )
        waits = drafted.document.id
        call = asyncio.create_task(api_client.patch(
            f"/api/jobs/{role}/pursuit/steps/{step}", json={"done": True, "choose_draft": read},
        ))
        await until_waiting(db_session.bind, call)
        assert not call.done(), "it went ahead while the new draft held the lock"
        await other.commit()
    refused = await asyncio.wait_for(call, 10)
    assert refused.status_code == 404 and refused.json()["detail"]["code"] == "document-not-found"
    assert await _held(api_client, role) == {"drafts": [], "for_review": [waits], "sent": []}
    assert await _steps(api_client, role) == [("review_cv", "Review your CV")]


@pytest.mark.parametrize("config", [
    {"allow_writes": False},
    {"allow_writes": True, "groups": {"tracking_progress": "off"}},
])
async def test_a_draft_needs_the_persons_leave_to_change_their_pipeline(api_client, db_session, role, config):
    await _move(api_client, role, "researching")
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, **config))
    await db_session.commit()
    assert (await _draft(api_client, role)).json()["ok"] is False
    assert (await _held(api_client, role))["for_review"] == []


@pytest.mark.parametrize("withheld", ["candidate", "private_pursuit"])
async def test_a_draft_needs_the_pursuit_and_the_background_shared(api_client, db_session, role, withheld):
    await _move(api_client, role, "researching")
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={withheld: "not_shared"},
    ))
    await db_session.commit()
    refused = (await _draft(api_client, role)).json()
    assert refused["ok"] is False and refused["error"]["code"] == "category_disabled", refused
    assert (await _held(api_client, role))["for_review"] == []


# --- the table's own rules, and the upgrade --------------------------------------------------


async def test_the_table_refuses_a_sent_copy_that_waits(api_client, db_session, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    await _move(api_client, role, "applied")
    with pytest.raises(IntegrityError, match="ck_pursuit_document_review"):
        await db_session.execute(text("UPDATE pursuit_documents SET awaiting_review = true WHERE id = :id"), {"id": own})
    await db_session.rollback()


async def test_the_table_refuses_a_draft_that_waits_and_was_chosen(api_client, db_session, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    with pytest.raises(IntegrityError, match="ck_pursuit_document_review"):
        await db_session.execute(text("UPDATE pursuit_documents SET chosen_at = now() WHERE id = :id"), {"id": draft})
    await db_session.rollback()


async def _run(db_session, step: str) -> None:
    spec = importlib.util.spec_from_file_location("cv_draft_review", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def apply(connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()

    await (await db_session.connection()).run_sync(apply)
    await db_session.commit()


async def test_the_upgrade_leaves_a_kept_cv_chosen_and_going_back_refuses_to_lose_a_draft(api_client, db_session, role):
    await _move(api_client, role, "researching")
    own = await _keep_own(api_client, role)
    await _run(db_session, "downgrade")
    await _run(db_session, "upgrade")
    # Read and write on the upgraded rows.
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [], "sent": []}
    draft = (await _drafted(api_client, role))["document_id"]
    assert await _held(api_client, role) == {"drafts": [own], "for_review": [draft], "sent": []}

    with pytest.raises(RuntimeError, match="1 drafts wait"):
        await _run(db_session, "downgrade")
    await db_session.rollback()
    assert (await _held(api_client, role))["for_review"] == [draft]


async def test_going_back_words_a_finished_review_step_as_the_older_code_knows_it(api_client, db_session, role):
    await _move(api_client, role, "researching")
    draft = (await _drafted(api_client, role))["document_id"]
    await _choice(api_client, "PUT", role, draft)
    await _run(db_session, "downgrade")
    steps = (await db_session.execute(text("SELECT kind, text, done_at IS NOT NULL FROM pursuit_steps"))).all()
    await _run(db_session, "upgrade")
    assert [tuple(step) for step in steps] == [("tailor_cv", "Tailor your CV", True)]
    assert (await _held(api_client, role))["drafts"] == [draft]
