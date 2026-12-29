"""A role's Tailor your CV step and the CV the person keeps with it, through
the real routes on real Postgres.

The first move into Researching or Networking adds one undated step of kind
`tailor_cv`, once per role, unless the person switched it off on the
Preferences page. A CV the person gives the role ticks that step; a move to
Applied ticks it, and the person's move that applies sends the CV. The file
lives in its own folder, only for this account, and is read back and
discarded by id under its role. `test_role_documents_db.py` holds the cover
letter and the copies each application sent.
"""

from __future__ import annotations

import base64
import importlib.util
import stat
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tracker.agents import role_documents
from tracker.agents.pursuits import TAILOR_CV_WORDS
from tracker.db.models import Job, Pursuit, PursuitDocument, PursuitEvent, PursuitStep
from tracker.platform.stored_files import unlink_unless_committed, write_new

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    jobs = [
        Job(company="acme", req_id=f"r{n}", dedupe_key=f"acme:r{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/r{n}", status="open", level_band="staff",
            first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True)
        for n in (1, 2)
    ]
    db_session.add_all(jobs)
    await db_session.commit()
    return jobs[0].id, jobs[1].id


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    where = tmp_path / "role-documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: where)
    return where


async def _move(api_client, job_id: int, stage: str, **extra: Any) -> None:
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": stage, **extra})
    assert response.status_code == 200, response.text


async def _detail(api_client, job_id: int) -> dict:
    response = await api_client.get(f"/api/applications/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()


async def _open_steps(api_client, job_id: int) -> list[dict]:
    return (await _detail(api_client, job_id))["application"]["steps"]


async def _attach(api_client, job_id: int, content: bytes = PDF, filename: str = "My CV.pdf"):
    return await api_client.post(
        f"/api/jobs/{job_id}/pursuit/documents",
        json={"kind": "cv", "filename": filename, "content_base64": base64.b64encode(content).decode()},
    )


def _draft(answer: dict) -> dict | None:
    """The role's CV draft in a documents answer or a detail."""
    documents = answer["documents"]
    return next((d for d in documents["drafts"] if d["kind"] == "cv"), None)


def _sent_cv(detail: dict) -> tuple[str, dict] | None:
    """The latest application's sent day and its CV."""
    for submission in detail["documents"]["submissions"]:
        for copy in submission["documents"]:
            if copy["kind"] == "cv":
                return submission["sent_at"], copy
    return None


async def _switch(api_client, on: bool) -> None:
    response = await api_client.put("/api/settings/view-choices/pipeline.tailor-cv-step", json={"value": on})
    assert response.status_code == 200, response.text


# --- the step -------------------------------------------------------------------


async def test_a_move_names_the_step_it_ticked_so_an_undo_opens_that_step_alone(api_client, db_session, roles, folder):
    """The dashboard's Undo of a move that applied opens the step the move
    named. A step the person ticked before the move is not the move's."""
    job, other = roles

    async def move(job_id: int, stage: str) -> int | None:
        response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": stage})
        assert response.status_code == 200, response.text
        return response.json()["ticked_step_id"]

    async def tick(job_id: int, step_id: int, done: bool) -> None:
        response = await api_client.patch(f"/api/jobs/{job_id}/pursuit/steps/{step_id}", json={"done": done})
        assert response.status_code == 200, response.text

    assert await move(job, "researching") is None, "the move that adds the step ticks none"
    [step] = await _open_steps(api_client, job)
    assert await move(job, "applied") == step["id"]
    assert await _open_steps(api_client, job) == []
    await tick(job, step["id"], done=False)
    assert await move(job, "researching") is None
    assert await _open_steps(api_client, job) == [step], "the one step, as it was"
    assert (await _detail(api_client, job))["done_steps"] == []

    await move(other, "researching")
    [own] = await _open_steps(api_client, other)
    await tick(other, own["id"], done=True)
    assert await move(other, "applied") is None


async def test_reaching_researching_adds_one_undated_tailor_step(api_client, db_session, roles, folder):
    job, other = roles
    await _move(api_client, job, "saved")
    assert await _open_steps(api_client, job) == []

    await _move(api_client, job, "researching")

    steps = await _open_steps(api_client, job)
    assert [(s["text"], s["kind"], s["due"]) for s in steps] == [(TAILOR_CV_WORDS, "tailor_cv", None)]
    card = (await _detail(api_client, job))["application"]
    assert card["next_action"] == TAILOR_CV_WORDS and card["next_action_due"] is None
    # History says the move added it, with its kind for the dashboard's words.
    activity = (await api_client.get(f"/api/applications/{job}/activity")).json()["items"]
    event = next(item for item in activity if item["kind"] == "event")
    assert event["to_stage"] == "researching" and "stage" in event["changed"]
    assert event["step"]["action"] == "added" and event["step"]["kind"] == "tailor_cv"
    # Another role is untouched.
    response = await api_client.get(f"/api/applications/{other}")
    assert response.status_code == 404


async def test_networking_counts_and_a_role_created_there_gets_the_step(api_client, db_session, roles, folder):
    job, _ = roles

    await _move(api_client, job, "networking")

    assert [s["kind"] for s in await _open_steps(api_client, job)] == ["tailor_cv"]


async def test_the_step_is_added_once_per_role_even_after_it_is_deleted(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    step_id = (await _open_steps(api_client, job))[0]["id"]
    await _move(api_client, job, "networking")
    assert len(await _open_steps(api_client, job)) == 1

    response = await api_client.delete(f"/api/jobs/{job}/pursuit/steps/{step_id}")
    assert response.status_code == 200
    await _move(api_client, job, "saved")
    await _move(api_client, job, "researching")

    assert await _open_steps(api_client, job) == []


async def test_the_switch_off_adds_no_step(api_client, db_session, roles, folder):
    job, other = roles
    await _switch(api_client, False)

    await _move(api_client, job, "researching")
    assert await _open_steps(api_client, job) == []

    # On again, a role that never had one gets it on its next preparing move.
    await _switch(api_client, True)
    await _move(api_client, job, "networking")
    await _move(api_client, other, "researching")
    assert [s["kind"] for s in await _open_steps(api_client, job)] == ["tailor_cv"]
    assert [s["kind"] for s in await _open_steps(api_client, other)] == ["tailor_cv"]


async def test_a_stage_write_naming_a_step_keeps_that_step_its_own(api_client, db_session, roles, folder):
    """The one-step write's words go to a step of their own, never over the
    Tailor your CV step the same move adds, and History tells the write's step."""
    job, _ = roles

    await _move(api_client, job, "researching", next_action="Call Sam", next_action_due=(NOW + timedelta(days=1)).isoformat())

    steps = await _open_steps(api_client, job)
    assert [(s["text"], s["kind"]) for s in steps] == [("Call Sam", None), (TAILOR_CV_WORDS, "tailor_cv")]
    activity = (await api_client.get(f"/api/applications/{job}/activity")).json()["items"]
    event = next(item for item in activity if item["kind"] == "event")
    assert event["step"]["text"] == "Call Sam"


async def test_applying_ticks_the_step_and_ending_leaves_it_open(api_client, db_session, roles, folder):
    job, other = roles
    await _move(api_client, job, "researching")
    await _move(api_client, other, "researching")

    await _move(api_client, job, "applied")
    await _move(api_client, other, "withdrawn")

    assert await _open_steps(api_client, job) == []
    done = (await _detail(api_client, job))["done_steps"]
    assert [(s["kind"], s["done_at"] is not None) for s in done] == [("tailor_cv", True)]
    assert [s["kind"] for s in await _open_steps(api_client, other)] == ["tailor_cv"]


async def test_a_role_with_a_cv_already_gets_no_step(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "saved")
    assert (await _attach(api_client, job)).status_code == 200

    await _move(api_client, job, "researching")

    assert await _open_steps(api_client, job) == []


# --- the CV -----------------------------------------------------------------------


async def test_a_cv_you_made_is_kept_for_this_account_and_ticks_the_step(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")

    response = await _attach(api_client, job, filename="../../Jane Doe CV.PDF")

    assert response.status_code == 200, response.text
    cv = _draft(response.json())
    assert cv is not None and cv["filename"] == "Jane Doe CV.PDF" and cv["kind"] == "cv"
    assert cv["media_type"] == "application/pdf" and cv["size_bytes"] == len(PDF)
    assert response.json()["documents"]["submissions"] == []
    files = list(folder.iterdir())
    assert len(files) == 1 and files[0].read_bytes() == PDF and files[0].suffix == ".pdf"
    if sys.platform != "win32":  # Windows has no POSIX file modes.
        assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    detail = await _detail(api_client, job)
    assert detail["documents"] == {"drafts": [cv], "for_review": [], "submissions": []}
    assert detail["application"]["steps"] == []
    assert [s["kind"] for s in detail["done_steps"]] == ["tailor_cv"]


async def test_the_file_reads_back_under_its_role_only(api_client, db_session, roles, folder):
    job, other = roles
    await _move(api_client, job, "researching")
    await _move(api_client, other, "researching")
    cv_id = _draft((await _attach(api_client, job)).json())["id"]

    response = await api_client.get(f"/api/jobs/{job}/pursuit/documents/{cv_id}")

    assert response.status_code == 200
    assert response.content == PDF
    assert response.headers["content-type"].startswith("application/pdf")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    elsewhere = await api_client.get(f"/api/jobs/{other}/pursuit/documents/{cv_id}")
    assert elsewhere.status_code == 404 and elsewhere.json()["detail"]["code"] == "document-not-found"


async def test_a_role_keeps_one_cv_draft_unless_the_new_one_names_it(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    first = _draft((await _attach(api_client, job)).json())["id"]

    second = await _attach(api_client, job, b"another", "Other.txt")
    assert second.status_code == 409 and second.json()["detail"]["code"] == "document-held"
    assert len(list(folder.iterdir())) == 1

    gone = await api_client.delete(f"/api/jobs/{job}/pursuit/documents/{first}")
    assert gone.status_code == 200 and gone.json()["documents"]["drafts"] == []
    assert list(folder.iterdir()) == []
    detail = await _detail(api_client, job)
    assert detail["documents"] == {"drafts": [], "for_review": [], "submissions": []}
    # The step it ticked stays ticked.
    assert detail["application"]["steps"] == [] and len(detail["done_steps"]) == 1
    again = await api_client.get(f"/api/jobs/{job}/pursuit/documents/{first}")
    assert again.status_code == 404

    # A file's extension is read whatever its case.
    third = await _attach(api_client, job, b"# Jane\n", "cv.MD")
    assert third.status_code == 200 and _draft(third.json())["media_type"] == "text/markdown"


@pytest.mark.parametrize(
    ("filename", "content", "reason"),
    [
        ("cv.html", b"<p>hi</p>", "unsupported_type"),
        ("cv", b"text", "unsupported_type"),
        ("cv.pdf", b"", None),
        ("cv.pdf", b"x" * (role_documents.MAX_DOCUMENT_BYTES + 1), "too_large"),
    ],
)
async def test_a_file_it_does_not_keep_is_refused_and_leaves_nothing(
    api_client, db_session, roles, folder, filename, content, reason
):
    job, _ = roles
    await _move(api_client, job, "researching")

    response = await _attach(api_client, job, content, filename)

    # An empty file never reaches the store: the request needs some content.
    assert response.status_code == 422, response.text
    if reason is not None:
        assert response.json()["detail"]["code"] == "document-refused"
        assert response.json()["detail"]["params"]["reason"] == reason
    assert not folder.exists() or list(folder.iterdir()) == []
    assert (await _detail(api_client, job))["documents"] == {"drafts": [], "for_review": [], "submissions": []}
    assert [s["kind"] for s in await _open_steps(api_client, job)] == ["tailor_cv"]


async def test_text_that_is_not_base64_is_refused(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")

    response = await api_client.post(
        f"/api/jobs/{job}/pursuit/documents",
        json={"kind": "cv", "filename": "cv.pdf", "content_base64": "not base64!"},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["params"]["reason"] == "not_base64"


async def test_a_role_not_in_the_pipeline_takes_no_cv(api_client, db_session, roles, folder):
    job, _ = roles

    response = await _attach(api_client, job)

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "application-not-found"
    assert not folder.exists()


async def test_applying_sends_the_cv(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    cv = _draft((await _attach(api_client, job)).json())

    await _move(api_client, job, "applied")

    detail = await _detail(api_client, job)
    assert detail["documents"]["drafts"] == []
    sent_at, copy = _sent_cv(detail)
    assert copy == cv, "the draft itself is the copy that went"
    # A later move keeps the day it was sent, and sends nothing more.
    await _move(api_client, job, "interviewing")
    later = await _detail(api_client, job)
    assert _sent_cv(later) == (sent_at, cv) and len(later["documents"]["submissions"]) == 1


async def test_a_write_that_rolls_back_leaves_no_file(db_session, roles, folder):
    job, _ = roles
    from tracker.agents.pursuits import PursuitUpdate, upsert_pursuit

    await upsert_pursuit(db_session, job, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()
    payload = role_documents.DocumentWrite(kind="cv", filename="cv.pdf", content_base64=base64.b64encode(PDF).decode())

    await role_documents.attach_document(db_session, job, payload, now=NOW)
    assert len(list(folder.iterdir())) == 1
    await db_session.rollback()

    assert list(folder.iterdir()) == []
    assert (await db_session.scalars(select(PursuitDocument))).all() == []
    step = await db_session.scalar(select(PursuitStep).where(PursuitStep.kind == "tailor_cv"))
    assert step is not None and step.done_at is None


async def test_a_session_closed_without_commit_leaves_no_file_and_a_savepoint_is_not_its_end(db_session, tmp_path):
    factory = async_sessionmaker(db_session.bind, class_=AsyncSession)
    async with factory() as session:
        await session.execute(text("select 1"))
        dropped = write_new(tmp_path, "dropped.pdf", PDF)
        unlink_unless_committed(session, dropped)
        async with session.begin_nested():
            await session.execute(text("select 1"))
        assert dropped.exists(), "a savepoint ending is not the transaction's end"
    assert not dropped.exists()

    async with factory() as session:
        await session.execute(text("select 1"))
        kept = write_new(tmp_path, "kept.pdf", PDF)
        unlink_unless_committed(session, kept)
        await session.commit()
        # The next transaction on the same session is not the file's.
        await session.execute(text("select 1"))
        await session.rollback()
    assert kept.read_bytes() == PDF


async def test_a_role_applied_to_before_it_was_prepared_never_gets_the_step(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "applied")
    await _move(api_client, job, "researching")
    assert [s for s in await _open_steps(api_client, job) if s["kind"] == "tailor_cv"] == []


async def test_only_the_persons_move_that_applies_sends_the_cv(api_client, db_session, roles, folder):
    late, returned = roles
    # Kept after applying, the CV is not said to have gone, nor by a later move.
    await _move(api_client, late, "researching")
    await _move(api_client, late, "applied")
    response = await _attach(api_client, late)
    assert response.status_code == 200
    assert response.json()["documents"]["submissions"] == []
    await _move(api_client, late, "interviewing")
    detail = await _detail(api_client, late)
    assert _draft(detail) is not None and detail["documents"]["submissions"] == []

    # Coming back from an ending is not applying.
    await _move(api_client, returned, "researching")
    assert (await _attach(api_client, returned)).status_code == 200
    await _move(api_client, returned, "withdrawn")
    await _move(api_client, returned, "applied")
    assert (await _detail(api_client, returned))["documents"]["submissions"] == []


async def test_an_assistants_move_to_applied_ticks_the_step_and_leaves_the_cv_unsent(
    api_client, db_session, roles, folder
):
    from tracker.agents.pursuits import PursuitUpdate, upsert_pursuit

    with_cv, with_step = roles
    await _move(api_client, with_cv, "researching")
    assert (await _attach(api_client, with_cv)).status_code == 200
    await _move(api_client, with_step, "researching")

    for job in roles:
        await upsert_pursuit(db_session, job, PursuitUpdate(stage="applied"), actor="agent")
    await db_session.commit()

    # Whether the CV went is the person's to say: the CV is theirs alone.
    detail = await _detail(api_client, with_cv)
    assert _draft(detail) is not None and detail["documents"]["submissions"] == []
    assert await _open_steps(api_client, with_step) == []
    assert [s["kind"] for s in (await _detail(api_client, with_step))["done_steps"]] == ["tailor_cv"]


def _upgrade_step():
    path = Path(__file__).parents[1] / "alembic" / "versions" / "b3e7d2a9c4f1_tailor_cv_step.py"
    spec = importlib.util.spec_from_file_location("tailor_cv_step_upgrade", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.MARK_ROLES_PAST_THE_STEP


async def test_the_upgrade_puts_a_role_applied_to_already_past_the_step(api_client, db_session, folder):
    """A role that reached a stage after applying before the step existed,
    even one back at Saved since, gets no step on a later move to Researching;
    a role that never reached one does."""
    jobs = [
        Job(company="acme", req_id=f"u{n}", dedupe_key=f"acme:u{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/u{n}", status="open", level_band="staff",
            first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True)
        for n in range(4)
    ]
    db_session.add_all(jobs)
    await db_session.flush()
    stages = {"interviewing": jobs[0], "saved": jobs[1], "withdrawn": jobs[2]}
    pursuits = {stage: Pursuit(job_id=job.id, stage=stage, priority=3) for stage, job in stages.items()}
    never = Pursuit(job_id=jobs[3].id, stage="saved", priority=3)
    db_session.add_all([*pursuits.values(), never])
    await db_session.flush()
    moves = {"saved": [("saved", "applied"), ("applied", "saved")], "withdrawn": [("saved", "withdrawn")]}
    db_session.add_all([
        PursuitEvent(pursuit_id=pursuits[stage].id, actor="user", event_type="updated", from_stage=a, to_stage=b, detail={})
        for stage, steps in moves.items() for a, b in steps
    ])
    await db_session.commit()

    await db_session.execute(_upgrade_step())
    await db_session.commit()

    for job in jobs:
        await _move(api_client, job.id, "researching")
    kinds = {job.id: [s["kind"] for s in await _open_steps(api_client, job.id)] for job in jobs}
    assert kinds == {jobs[0].id: [], jobs[1].id: [], jobs[2].id: ["tailor_cv"], jobs[3].id: ["tailor_cv"]}


async def _send(api_client, job_id: int):
    return await api_client.post(f"/api/jobs/{job_id}/pursuit/submissions")


async def _take_back(api_client, job_id: int, submission_id: int):
    return await api_client.delete(f"/api/jobs/{job_id}/pursuit/submissions/{submission_id}")


async def test_the_person_marks_a_cv_sent_and_takes_it_back(api_client, db_session, roles, folder):
    job, other = roles
    await _move(api_client, job, "researching")
    await _move(api_client, job, "applied")
    cv = _draft((await _attach(api_client, job)).json())

    marked = await _send(api_client, job)
    assert marked.status_code == 200, marked.text
    documents = marked.json()["documents"]
    assert documents["drafts"] == []
    [submission] = documents["submissions"]
    assert submission["documents"] == [cv] and submission["sent_at"] is not None
    assert (await _detail(api_client, job))["documents"] == documents
    # Said again with nothing left to send, nothing changes.
    again = await _send(api_client, job)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "nothing-to-send"
    assert (await _detail(api_client, job))["documents"] == documents

    # Another role's route never reaches it.
    await _move(api_client, other, "researching")
    elsewhere = await _take_back(api_client, other, submission["id"])
    assert elsewhere.status_code == 404 and elsewhere.json()["detail"]["code"] == "submission-not-found"

    taken_back = await _take_back(api_client, job, submission["id"])
    assert taken_back.status_code == 200
    assert taken_back.json()["documents"] == {"drafts": [cv], "for_review": [], "submissions": []}
    assert len(list(folder.iterdir())) == 1, "the file stays"


async def test_a_day_keeps_the_step_the_engines_and_new_words_make_it_the_persons(
    api_client, db_session, roles, folder
):
    job, _ = roles
    await _move(api_client, job, "researching")
    step_id = (await _open_steps(api_client, job))[0]["id"]
    due = (NOW + timedelta(days=2)).isoformat()

    dated = await api_client.patch(f"/api/jobs/{job}/pursuit/steps/{step_id}", json={"text": TAILOR_CV_WORDS, "due": due})
    assert dated.status_code == 200 and dated.json()["step"]["kind"] == "tailor_cv"
    calendar = await api_client.get(
        "/api/applications/calendar",
        params={"start": NOW.isoformat(), "end": (NOW + timedelta(days=7)).isoformat()},
    )
    item = next(one for one in calendar.json()["items"] if one["kind"] == "step")
    assert item["step_kind"] == "tailor_cv"

    reworded = await api_client.patch(f"/api/jobs/{job}/pursuit/steps/{step_id}", json={"text": "Tailor the CV with Sam"})
    assert reworded.json()["step"]["kind"] is None
    # Now the person's own, applying leaves it open.
    await _move(api_client, job, "applied")
    assert [s["text"] for s in await _open_steps(api_client, job)] == ["Tailor the CV with Sam"]


# --- History ----------------------------------------------------------------------


async def _history(api_client, job_id: int) -> list[dict]:
    """Each recorded change, oldest first: who made it, the stage it left the
    role in, and what it did to the documents."""
    response = await api_client.get(f"/api/applications/{job_id}/activity")
    assert response.status_code == 200, response.text
    events = [item for item in response.json()["items"] if item["kind"] == "event"]
    return [
        {"actor": e["actor"], "stage": e["to_stage"], "documents": e["documents"],
         "changed": "documents" in e["changed"], "step": (e["step"] or {}).get("action")}
        for e in reversed(events)
    ]


async def test_history_tells_every_change_the_person_makes_to_the_cv(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    cv = _draft((await _attach(api_client, job, filename="Acme CV.pdf")).json())
    await _move(api_client, job, "applied")
    submission = (await _detail(api_client, job))["documents"]["submissions"][0]
    await _take_back(api_client, job, submission["id"])
    await _send(api_client, job)
    await _take_back(api_client, job, (await _detail(api_client, job))["documents"]["submissions"][0]["id"])
    assert (await api_client.delete(f"/api/jobs/{job}/pursuit/documents/{cv['id']}")).status_code == 200

    def told(action: str) -> list[dict]:
        return [{"kind": "cv", "action": action, "filename": "Acme CV.pdf"}]

    assert await _history(api_client, job) == [
        {"actor": "user", "stage": "researching", "documents": [], "changed": False, "step": "added"},
        # The CV and the step it ticks are one change, told once.
        {"actor": "user", "stage": "researching", "documents": told("added"), "changed": True, "step": "done"},
        # The move that applies tells the send it made.
        {"actor": "user", "stage": "applied", "documents": told("sent"), "changed": True, "step": None},
        {"actor": "user", "stage": "applied", "documents": told("unsent"), "changed": True, "step": None},
        {"actor": "user", "stage": "applied", "documents": told("sent"), "changed": True, "step": None},
        {"actor": "user", "stage": "applied", "documents": told("unsent"), "changed": True, "step": None},
        {"actor": "user", "stage": "applied", "documents": told("discarded"), "changed": True, "step": None},
    ]


async def test_history_records_no_cv_change_that_did_not_happen(api_client, db_session, roles, folder):
    from tracker.agents.pursuits import PursuitUpdate, upsert_pursuit

    job, by_assistant = roles
    await _move(api_client, job, "researching")
    await _move(api_client, job, "applied")
    cv = _draft((await _attach(api_client, job)).json())
    before = await _history(api_client, job)

    # Opening the file, and sending twice, change nothing more than one send.
    assert (await api_client.get(f"/api/jobs/{job}/pursuit/documents/{cv['id']}")).status_code == 200
    await _send(api_client, job)
    await _send(api_client, job)
    # A later move leaves the send as it was, so it tells none.
    await _move(api_client, job, "interviewing")
    history = await _history(api_client, job)
    assert history[: len(before)] == before
    assert [(e["stage"], [d["action"] for d in e["documents"]]) for e in history[len(before):]] == [
        ("applied", ["sent"]), ("interviewing", []),
    ]

    # An assistant's move leaves the CV unsent, and its event says nothing of it.
    await _move(api_client, by_assistant, "researching")
    await _attach(api_client, by_assistant)
    await upsert_pursuit(db_session, by_assistant, PursuitUpdate(stage="applied"), actor="agent")
    await db_session.commit()
    last = (await _history(api_client, by_assistant))[-1]
    assert last == {"actor": "agent", "stage": "applied", "documents": [], "changed": False, "step": None}
