"""The CV and cover letter a role keeps, and the copies each application sent,
through the real routes on real Postgres.

A role holds one draft of each kind. Sending, by the person's move that
applies or by Mark as sent, freezes the drafts as the copies of a new
submission; a later draft never touches them. The upgrade turns a sent CV
into a submission of its own and leaves a ready one as the draft.
"""

from __future__ import annotations

import base64
import importlib.util
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest
import pytest_asyncio
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tracker.agents import role_documents
from tracker.agents.pursuits import PursuitUpdate, upsert_pursuit
from tracker.db.models import Job, PursuitDocument, PursuitEvent, PursuitSubmission

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
CV_ONE = b"%PDF-1.7\n% Jane Doe, first CV\n%%EOF\n"
CV_TWO = b"%PDF-1.7\n% Jane Doe, second CV, with the Acme project\n%%EOF\n"
CV_THREE = b"%PDF-1.7\n% Jane Doe, third CV\n%%EOF\n"
LETTER_ONE = b"Dear Acme,\nI would like to apply.\n"
VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"
MIGRATION = VERSIONS / "f64528a1b69f_role_submissions.py"
#: The later upgrade of the same table. Going back passes it first and coming
#: forward ends on it, so the table every other test shares is whole again.
LATER = VERSIONS / "d18c4f70a6be_cv_draft_review.py"


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    jobs = [
        Job(company="acme", req_id=f"d{n}", dedupe_key=f"acme:d{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/d{n}", status="open", level_band="staff",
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


async def _move(api_client, job_id: int, stage: str) -> None:
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": stage})
    assert response.status_code == 200, response.text


async def _documents(api_client, job_id: int) -> dict:
    response = await api_client.get(f"/api/applications/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()["documents"]


async def _keep(api_client, job_id: int, kind: str, content: bytes, filename: str, replaces: int | None = None):
    return await api_client.post(
        f"/api/jobs/{job_id}/pursuit/documents",
        json={"kind": kind, "filename": filename, "content_base64": base64.b64encode(content).decode(),
              "replaces": replaces},
    )


async def _kept(api_client, job_id: int, kind: str, content: bytes, filename: str, replaces: int | None = None) -> dict:
    response = await _keep(api_client, job_id, kind, content, filename, replaces)
    assert response.status_code == 200, response.text
    return next(d for d in response.json()["documents"]["drafts"] if d["kind"] == kind)


async def _send(api_client, job_id: int):
    return await api_client.post(f"/api/jobs/{job_id}/pursuit/submissions")


async def _bytes(api_client, job_id: int, document_id: int) -> bytes:
    response = await api_client.get(f"/api/jobs/{job_id}/pursuit/documents/{document_id}")
    assert response.status_code == 200, response.text
    return response.content


def _sent(documents: dict) -> list[list[tuple[str, str]]]:
    """Each application sent, the latest first, as the kind and file name of each copy."""
    return [[(d["kind"], d["filename"]) for d in s["documents"]] for s in documents["submissions"]]


# --- the letter beside the CV ----------------------------------------------------------


async def test_a_letter_is_kept_beside_the_cv_and_goes_with_it(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")

    letter = await _kept(api_client, job, "letter", LETTER_ONE, "Acme letter.txt")
    # The Tailor your CV step waits for a CV: a letter alone does not tick it.
    steps = (await api_client.get(f"/api/applications/{job}")).json()["application"]["steps"]
    assert [s["kind"] for s in steps] == ["tailor_cv"]
    cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")

    documents = await _documents(api_client, job)
    assert documents["drafts"] == [cv, letter], "the CV first, then the letter"
    assert letter["media_type"] == "text/plain"

    await _move(api_client, job, "applied")

    documents = await _documents(api_client, job)
    assert documents["drafts"] == []
    assert [s["documents"] for s in documents["submissions"]] == [[cv, letter]]
    assert await _bytes(api_client, job, letter["id"]) == LETTER_ONE


# --- two applications, two versions -----------------------------------------------------


async def test_an_application_sent_twice_keeps_both_versions(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    first_cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    first_letter = await _kept(api_client, job, "letter", LETTER_ONE, "Acme letter.txt")
    await _move(api_client, job, "applied")

    # The person sends a second version, with a new CV and no new letter.
    second_cv = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")
    response = await _send(api_client, job)
    assert response.status_code == 200, response.text

    documents = response.json()["documents"]
    assert documents["drafts"] == []
    assert _sent(documents) == [
        [("cv", "Jane CV v2.pdf")],
        [("cv", "Jane CV.pdf"), ("letter", "Acme letter.txt")],
    ]
    latest, earlier = documents["submissions"]
    assert latest["sent_at"] >= earlier["sent_at"] and latest["id"] != earlier["id"]
    assert await _bytes(api_client, job, first_cv["id"]) == CV_ONE
    assert await _bytes(api_client, job, second_cv["id"]) == CV_TWO
    assert await _bytes(api_client, job, first_letter["id"]) == LETTER_ONE
    assert len(list(folder.iterdir())) == 3


async def test_editing_the_draft_after_a_send_leaves_the_sent_copy_alone(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    sent_cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    await _move(api_client, job, "applied")
    sent_file = next(p for p in folder.iterdir())

    draft = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")
    replacement = await _kept(api_client, job, "cv", CV_THREE, "Jane CV v3.pdf", replaces=draft["id"])

    documents = await _documents(api_client, job)
    assert documents["drafts"] == [replacement]
    assert _sent(documents) == [[("cv", "Jane CV.pdf")]]
    assert documents["submissions"][0]["documents"] == [sent_cv]
    assert await _bytes(api_client, job, sent_cv["id"]) == CV_ONE
    assert await _bytes(api_client, job, replacement["id"]) == CV_THREE
    # The draft put aside is gone, file and all; the sent copy's file is untouched.
    gone = await api_client.get(f"/api/jobs/{job}/pursuit/documents/{draft['id']}")
    assert gone.status_code == 404
    assert sent_file.read_bytes() == CV_ONE
    assert sorted(p.read_bytes() for p in folder.iterdir()) == sorted([CV_ONE, CV_THREE])
    # History tells the draft put in the other's place.
    items = (await api_client.get(f"/api/applications/{job}/activity")).json()["items"]
    told = [d for item in items if item["kind"] == "event" for d in item["documents"]]
    assert {"kind": "cv", "action": "replaced", "filename": "Jane CV v3.pdf"} in told


# --- what a sent copy refuses --------------------------------------------------------


async def test_a_sent_copy_is_never_replaced_or_discarded(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    sent_cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    await _move(api_client, job, "applied")
    before = await _documents(api_client, job)

    replaced = await _keep(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf", replaces=sent_cv["id"])
    assert replaced.status_code == 409 and replaced.json()["detail"]["code"] == "document-sent"
    discarded = await api_client.delete(f"/api/jobs/{job}/pursuit/documents/{sent_cv['id']}")
    assert discarded.status_code == 409 and discarded.json()["detail"]["code"] == "document-sent"

    assert await _documents(api_client, job) == before
    assert [p.read_bytes() for p in folder.iterdir()] == [CV_ONE]


async def test_a_draft_is_replaced_only_when_the_write_names_it(api_client, db_session, roles, folder):
    job, other = roles
    await _move(api_client, job, "researching")
    await _move(api_client, other, "researching")
    cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    letter = await _kept(api_client, job, "letter", LETTER_ONE, "Acme letter.txt")
    elsewhere = await _kept(api_client, other, "cv", CV_TWO, "Other CV.pdf")

    unnamed = await _keep(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")
    assert unnamed.status_code == 409 and unnamed.json()["detail"]["code"] == "document-held"
    # A letter's id does not name the CV draft, nor another role's CV this one's.
    wrong_kind = await _keep(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf", replaces=letter["id"])
    assert wrong_kind.status_code == 404 and wrong_kind.json()["detail"]["code"] == "document-not-found"
    wrong_role = await _keep(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf", replaces=elsewhere["id"])
    assert wrong_role.status_code == 404
    unknown_kind = await _keep(api_client, job, "portfolio", CV_TWO, "Jane.pdf")
    assert unknown_kind.status_code == 422

    assert (await _documents(api_client, job))["drafts"] == [cv, letter]
    assert (await _documents(api_client, other))["drafts"] == [elsewhere]
    assert len(list(folder.iterdir())) == 3


async def test_mark_as_sent_needs_a_draft_and_a_take_back_needs_room(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    await _move(api_client, job, "applied")
    nothing = await _send(api_client, job)
    assert nothing.status_code == 409 and nothing.json()["detail"]["code"] == "nothing-to-send"
    assert (await _documents(api_client, job))["submissions"] == []

    first = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    submission = (await _send(api_client, job)).json()["documents"]["submissions"][0]
    newer = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")

    # The sent CV would come back as a second CV draft: refused, nothing moves.
    refused = await api_client.delete(f"/api/jobs/{job}/pursuit/submissions/{submission['id']}")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "draft-held"
    documents = await _documents(api_client, job)
    assert documents["drafts"] == [newer] and documents["submissions"][0]["documents"] == [first]

    # With the newer draft discarded, the send comes back as the draft.
    assert (await api_client.delete(f"/api/jobs/{job}/pursuit/documents/{newer['id']}")).status_code == 200
    taken_back = await api_client.delete(f"/api/jobs/{job}/pursuit/submissions/{submission['id']}")
    assert taken_back.status_code == 200
    assert taken_back.json()["documents"] == {"drafts": [first], "for_review": [], "submissions": []}
    assert await db_session.scalar(select(func.count()).select_from(PursuitSubmission)) == 0


async def test_a_move_names_the_send_it_made_so_an_undo_takes_back_that_one_alone(api_client, db_session, roles, folder):
    """The dashboard's Undo of a move that applied: the send the move named is
    taken back, then the stage. Every earlier send stands."""
    job, _ = roles

    async def move(stage: str) -> int | None:
        response = await api_client.put(f"/api/jobs/{job}/pursuit", json={"stage": stage})
        assert response.status_code == 200, response.text
        return response.json()["submission_id"]

    assert await move("researching") is None
    earlier = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    first = await move("applied")
    assert await move("interviewing") is None, "the role was applied to already: nothing is sent again"
    assert await move("researching") is None
    cv = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")
    letter = await _kept(api_client, job, "letter", LETTER_ONE, "Acme letter.txt")

    sent = await move("applied")
    documents = await _documents(api_client, job)
    assert sent != first and [s["id"] for s in documents["submissions"]] == [sent, first]

    assert (await api_client.delete(f"/api/jobs/{job}/pursuit/submissions/{sent}")).status_code == 200
    assert await move("researching") is None
    documents = await _documents(api_client, job)
    assert documents["drafts"] == [cv, letter]
    assert [(s["id"], s["documents"]) for s in documents["submissions"]] == [(first, [earlier])]


async def test_a_role_not_in_the_pipeline_has_nothing_to_send(api_client, db_session, roles, folder):
    job, _ = roles
    response = await _send(api_client, job)
    assert response.status_code == 404 and response.json()["detail"]["code"] == "application-not-found"


# --- a write that fails leaves nothing behind -------------------------------------------


async def test_a_file_write_that_fails_leaves_no_row_and_no_file(api_client, db_session, roles, folder, monkeypatch):
    job, _ = roles
    await _move(api_client, job, "researching")

    def full_disk(where: Path, name: str, content: bytes) -> Path:
        where.mkdir(parents=True, exist_ok=True)
        (where / name).write_bytes(content[:4])
        (where / name).unlink()
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(role_documents, "write_new", full_disk)
    with pytest.raises(OSError):
        await _keep(api_client, job, "cv", CV_ONE, "Jane CV.pdf")

    assert await db_session.scalar(select(func.count()).select_from(PursuitDocument)) == 0
    assert list(folder.iterdir()) == []
    events = (await db_session.scalars(select(PursuitEvent))).all()
    assert all("documents" not in (e.detail or {}) for e in events)
    steps = (await api_client.get(f"/api/applications/{job}")).json()["application"]["steps"]
    assert [s["kind"] for s in steps] == ["tailor_cv"], "the step stays open"


async def test_a_row_that_fails_to_save_removes_the_file_it_wrote(db_session, roles, folder, monkeypatch):
    job, _ = roles
    await upsert_pursuit(db_session, job, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()
    payload = role_documents.DocumentWrite(kind="cv", filename="cv.pdf", content_base64=base64.b64encode(CV_ONE).decode())

    real_flush = db_session.flush

    async def failing_flush(*args, **kwargs):
        if any(isinstance(row, PursuitDocument) for row in db_session.new):
            raise RuntimeError("the database went away")
        return await real_flush(*args, **kwargs)

    monkeypatch.setattr(db_session, "flush", failing_flush)
    with pytest.raises(RuntimeError):
        await role_documents.attach_document(db_session, job, payload, now=NOW)
    await db_session.rollback()

    assert list(folder.iterdir()) == []
    assert await db_session.scalar(select(func.count()).select_from(PursuitDocument)) == 0


async def test_a_replacement_that_rolls_back_keeps_the_draft_it_would_replace(db_session, roles, folder):
    job, _ = roles
    await upsert_pursuit(db_session, job, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()
    first = await role_documents.attach_document(
        db_session, job, role_documents.DocumentWrite(
            kind="cv", filename="cv.pdf", content_base64=base64.b64encode(CV_ONE).decode()), now=NOW,
    )
    await db_session.commit()
    first_id, first_name = first.id, first.stored_name

    await role_documents.attach_document(
        db_session, job, role_documents.DocumentWrite(
            kind="cv", filename="cv2.pdf", content_base64=base64.b64encode(CV_TWO).decode(), replaces=first_id,
        ), now=NOW,
    )
    assert len(list(folder.iterdir())) == 2
    await db_session.rollback()

    assert [p.name for p in folder.iterdir()] == [first_name]
    rows = (await db_session.scalars(select(PursuitDocument))).all()
    assert [(r.id, r.filename) for r in rows] == [(first_id, "cv.pdf")]


async def test_a_discard_that_rolls_back_keeps_the_draft_and_its_file(db_session, roles, folder):
    job, _ = roles
    await upsert_pursuit(db_session, job, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()
    draft = await role_documents.attach_document(
        db_session, job, role_documents.DocumentWrite(
            kind="cv", filename="cv.pdf", content_base64=base64.b64encode(CV_ONE).decode()), now=NOW,
    )
    await db_session.commit()
    draft_id, stored = draft.id, draft.stored_name

    await role_documents.discard_draft(db_session, job, draft_id)
    await db_session.rollback()

    # The person's only copy is still on disk, and the row still finds it.
    assert (folder / stored).read_bytes() == CV_ONE
    assert [r.id for r in (await db_session.scalars(select(PursuitDocument))).all()] == [draft_id]
    # Committed, the discard takes both.
    await role_documents.discard_draft(db_session, job, draft_id)
    await db_session.commit()
    assert not (folder / stored).exists()
    assert (await db_session.scalars(select(PursuitDocument))).all() == []


async def test_a_replaced_file_that_will_not_go_leaves_the_replacement_kept(
    api_client, db_session, roles, folder, monkeypatch,
):
    job, _ = roles
    await _move(api_client, job, "researching")
    first = await _kept(api_client, job, "cv", CV_ONE, "cv.pdf")
    [old_file] = list(folder.iterdir())
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self.name == old_file.name:
            raise PermissionError(13, "in use by another program")
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    response = await _keep(api_client, job, "cv", CV_TWO, "cv2.pdf", replaces=first["id"])

    # The replacement committed: the request says so, and the new draft reads.
    assert response.status_code == 200, response.text
    [draft] = (await _documents(api_client, job))["drafts"]
    assert draft["filename"] == "cv2.pdf"
    assert await _bytes(api_client, job, draft["id"]) == CV_TWO
    # The old file stays in the private folder with no row naming it.
    assert old_file.exists()


# --- the upgrade from one CV per role ----------------------------------------------------


def _migration(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(db_session, step: str) -> None:
    path = (LATER, MIGRATION) if step == "downgrade" else (MIGRATION, LATER)
    modules = [_migration(one) for one in path]

    def apply(connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            for module in modules:
                getattr(module, step)()

    await (await db_session.connection()).run_sync(apply)
    await db_session.commit()


async def _old_cv(db_session, pursuit_id: int, name: str, content: bytes, folder: Path, sent_at: datetime | None) -> int:
    """A CV row as the schema before the upgrade kept it, with its file."""
    stored = f"{name}.pdf"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / stored).write_bytes(content)
    return await db_session.scalar(text("""
        INSERT INTO pursuit_documents (pursuit_id, kind, filename, media_type, size_bytes, sha256, stored_name, attached_at, sent_at)
        VALUES (:p, 'cv', :f, 'application/pdf', :n, :h, :s, :a, :sent) RETURNING id
    """), {"p": pursuit_id, "f": f"{name}.pdf", "n": len(content), "h": "a" * 64, "s": stored,
           "a": NOW - timedelta(days=3), "sent": sent_at})


async def test_the_upgrade_turns_a_sent_cv_into_a_submission_and_keeps_a_ready_one_as_the_draft(
    api_client, db_session, roles, folder
):
    sent_role, ready_role = roles
    for job in roles:
        await upsert_pursuit(db_session, job, PursuitUpdate(stage="applied"), actor="user")
    await db_session.commit()
    pursuits = dict((await db_session.execute(text("SELECT job_id, id FROM pursuits"))).all())

    await _run(db_session, "downgrade")
    try:
        went = NOW - timedelta(days=2)
        sent_id = await _old_cv(db_session, pursuits[sent_role], "Sent CV", CV_ONE, folder, went)
        ready_id = await _old_cv(db_session, pursuits[ready_role], "Ready CV", CV_TWO, folder, None)
        # An event told the CV's send before letters were kept.
        await db_session.execute(text("""
            INSERT INTO pursuit_events (pursuit_id, actor, event_type, from_stage, to_stage, detail)
            VALUES (:p, 'user', 'updated', 'researching', 'applied',
                    '{"changed": ["cv", "stage"], "cv": {"action": "sent", "filename": "Sent CV.pdf"}}')
        """), {"p": pursuits[sent_role]})
        await db_session.commit()
    finally:
        await _run(db_session, "upgrade")

    # Read: the sent CV is the copy of one application, dated the day it went.
    sent = await _documents(api_client, sent_role)
    assert sent["drafts"] == []
    [submission] = sent["submissions"]
    assert datetime.fromisoformat(submission["sent_at"]) == went
    assert [(d["id"], d["kind"], d["filename"]) for d in submission["documents"]] == [(sent_id, "cv", "Sent CV.pdf")]
    assert await _bytes(api_client, sent_role, sent_id) == CV_ONE
    ready = await _documents(api_client, ready_role)
    assert [(d["id"], d["filename"]) for d in ready["drafts"]] == [(ready_id, "Ready CV.pdf")]
    assert ready["submissions"] == []
    items = (await api_client.get(f"/api/applications/{sent_role}/activity")).json()["items"]
    old = next(i for i in items if i["kind"] == "event" and i["documents"])
    assert old["documents"] == [{"kind": "cv", "action": "sent", "filename": "Sent CV.pdf"}]
    assert old["changed"] == ["documents", "stage"]

    # Write: the upgraded rows take a letter, a new draft, a send and a refusal.
    refused = await api_client.delete(f"/api/jobs/{sent_role}/pursuit/documents/{sent_id}")
    assert refused.status_code == 409
    await _kept(api_client, sent_role, "cv", CV_THREE, "New CV.pdf")
    await _kept(api_client, sent_role, "letter", LETTER_ONE, "Letter.txt")
    assert (await _send(api_client, sent_role)).status_code == 200
    assert _sent(await _documents(api_client, sent_role)) == [
        [("cv", "New CV.pdf"), ("letter", "Letter.txt")], [("cv", "Sent CV.pdf")],
    ]
    replaced = await _kept(api_client, ready_role, "cv", CV_THREE, "Ready CV v2.pdf", replaces=ready_id)
    assert (await _send(api_client, ready_role)).status_code == 200
    assert _sent(await _documents(api_client, ready_role)) == [[("cv", "Ready CV v2.pdf")]]
    assert await _bytes(api_client, ready_role, replaced["id"]) == CV_THREE


async def test_the_downgrade_refuses_to_lose_a_letter_or_a_second_cv(api_client, db_session, roles, folder):
    job, _ = roles
    await _move(api_client, job, "researching")
    await _kept(api_client, job, "letter", LETTER_ONE, "Letter.txt")

    with pytest.raises(RuntimeError, match="cover letters"):
        await _run(db_session, "downgrade")
    await db_session.rollback()

    await _kept(api_client, job, "cv", CV_ONE, "CV.pdf")
    await _move(api_client, job, "applied")
    await _kept(api_client, job, "cv", CV_TWO, "CV v2.pdf")
    await db_session.execute(text("DELETE FROM pursuit_documents WHERE kind = 'letter'"))
    await db_session.commit()
    with pytest.raises(RuntimeError, match="more than one CV"):
        await _run(db_session, "downgrade")
    await db_session.rollback()
    # Still at the new schema: the role's history reads as it did.
    assert _sent(await _documents(api_client, job)) == [[("cv", "CV.pdf")]]


def _left(folder: Path, name: str, *, hours_old: float) -> Path:
    """A file in `folder` with no row, as a stop between a commit and its
    delete leaves one, last written `hours_old` hours before `NOW`."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(CV_ONE)
    _date(path, hours_old=hours_old)
    return path


def _date(path: Path, *, hours_old: float) -> None:
    written = (NOW - timedelta(hours=hours_old)).timestamp()
    os.utime(path, (written, written))


async def test_the_sweep_holds_a_file_no_row_names_and_keeps_every_other(api_client, db_session, roles, folder):
    for job in roles:
        await _move(api_client, job, "researching")
    draft = await _kept(api_client, roles[0], "cv", CV_ONE, "cv.pdf")
    await _move(api_client, roles[0], "applied")
    letter = await _kept(api_client, roles[1], "letter", LETTER_ONE, "letter.txt")
    kept = set(await db_session.scalars(select(PursuitDocument.stored_name)))
    assert len(kept) == 2, (draft, letter)
    for name in kept:
        _date(folder / name, hours_old=24 * 60)
    orphan = _left(folder, "0123456789abcdef-01234567.pdf", hours_old=2)
    young = _left(folder, "fedcba9876543210-76543210.docx", hours_old=0.5)
    edge = _left(folder, "1111111111111111-22222222.pdf", hours_old=role_documents.SWEEP_GRACE.total_seconds() / 3600)
    foreign = _left(folder, "notes.pdf", hours_old=48)
    other = _left(folder, "0123456789abcdef-01234567.pdf.bak", hours_old=48)
    (folder / "aaaaaaaaaaaaaaaa-bbbbbbbb.txt").mkdir()

    swept = await role_documents.sweep_unnamed(db_session, now=NOW)

    assert swept == role_documents.Swept(held=1, returned=0, deleted=0)
    assert not orphan.exists()
    assert (folder / role_documents.HELD / orphan.name).read_bytes() == CV_ONE, "held, not deleted"
    assert young.exists(), "a file younger than the grace may still be waiting for its row"
    assert edge.exists(), "a file exactly as old as the grace is kept"
    assert foreign.exists() and other.exists(), "a name the engine does not make is not the sweep's"
    assert (folder / "aaaaaaaaaaaaaaaa-bbbbbbbb.txt").is_dir()
    assert all((folder / name).exists() for name in kept), "a sent copy and a draft keep their files"
    assert set(await db_session.scalars(select(PursuitDocument.stored_name))) == kept
    assert await _bytes(api_client, roles[1], letter["id"]) == LETTER_ONE


async def test_a_held_file_is_deleted_after_its_hold_and_given_back_to_a_row_that_names_it(
    api_client, db_session, roles, folder,
):
    await _move(api_client, roles[0], "researching")
    draft = await _kept(api_client, roles[0], "cv", CV_ONE, "cv.pdf")
    stored = await db_session.scalar(select(PursuitDocument.stored_name).where(PursuitDocument.id == draft["id"]))
    hold = folder / role_documents.HELD
    hold.mkdir()
    (folder / stored).replace(hold / stored)
    held_days = role_documents.HOLD_FOR.days
    expired = _left(hold, "0123456789abcdef-01234567.pdf", hours_old=24 * (held_days + 1))
    waiting = _left(hold, "fedcba9876543210-76543210.pdf", hours_old=24 * (held_days - 1))

    swept = await role_documents.sweep_unnamed(db_session, now=NOW)

    assert swept == role_documents.Swept(held=0, returned=1, deleted=1)
    assert not expired.exists()
    assert waiting.exists()
    assert (folder / stored).read_bytes() == CV_ONE and not (hold / stored).exists()


async def test_a_row_whose_file_is_held_reads_its_bytes_back(api_client, db_session, roles, folder):
    await _move(api_client, roles[0], "researching")
    draft = await _kept(api_client, roles[0], "cv", CV_ONE, "cv.pdf")
    stored = await db_session.scalar(select(PursuitDocument.stored_name).where(PursuitDocument.id == draft["id"]))
    hold = folder / role_documents.HELD
    hold.mkdir()
    (folder / stored).replace(hold / stored)

    assert await _bytes(api_client, roles[0], draft["id"]) == CV_ONE
    assert (folder / stored).exists() and not (hold / stored).exists()


async def test_the_sweep_reads_a_missing_or_empty_folder_as_nothing_to_do(db_session, folder):
    nothing = role_documents.Swept(0, 0, 0)
    assert await role_documents.sweep_unnamed(db_session, now=NOW) == nothing
    folder.mkdir(parents=True)
    assert await role_documents.sweep_unnamed(db_session, now=NOW) == nothing


@pytest.mark.skipif(sys.platform == "win32", reason="a mode change cannot deny listing a folder on Windows")
async def test_a_folder_that_cannot_be_listed_is_left_and_the_sweep_does_nothing(db_session, folder):
    nothing = role_documents.Swept(0, 0, 0)
    orphan = _left(folder, "0123456789abcdef-01234567.pdf", hours_old=2)
    folder.chmod(0)
    try:
        assert await role_documents.sweep_unnamed(db_session, now=NOW) == nothing
    finally:
        folder.chmod(0o700)
    assert orphan.exists()


async def test_a_discard_cut_off_before_its_delete_leaves_a_file_the_next_start_holds(
    api_client, db_session, roles, folder, monkeypatch,
):
    from tracker.api import app as composition

    for job in roles:
        await _move(api_client, job, "researching")
    draft = await _kept(api_client, roles[0], "cv", CV_ONE, "cv.pdf")
    stored = await db_session.scalar(select(PursuitDocument.stored_name).where(PursuitDocument.id == draft["id"]))
    monkeypatch.setattr(role_documents, "unlink_once_committed", lambda _session, _path: None)
    response = await api_client.delete(f"/api/jobs/{roles[0]}/pursuit/documents/{draft['id']}")
    assert response.status_code in (200, 204), response.text
    left = folder / stored
    assert left.exists(), "the stop this test stands for came between the commit and the delete"
    written = (datetime.now(UTC) - timedelta(hours=2)).timestamp()
    os.utime(left, (written, written))
    kept = await _kept(api_client, roles[1], "cv", CV_TWO, "cv.pdf")
    standing = await db_session.scalar(select(PursuitDocument.stored_name).where(PursuitDocument.id == kept["id"]))
    os.utime(folder / standing, (written, written))

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr(composition, "get_session_factory", lambda: factory)
    monkeypatch.setattr(composition, "enable_shared_pacing", lambda _folder: None)
    monkeypatch.setattr(composition, "PACKAGED", False)
    monkeypatch.delenv(composition.PORT_SESSION_ENV, raising=False)
    monkeypatch.setattr(composition.get_settings(), "search_semantic_enabled", False)
    async with composition._engine_lifespan(composition.app):
        assert not left.exists()
        assert (folder / role_documents.HELD / stored).exists()
        assert (folder / standing).exists()
