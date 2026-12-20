"""An assistant reads a role's CV and cover letter, and the reading of the
person's background each was made from, through the real agent routes on real
Postgres.

Each kept file names the reading that stood when the person kept it; the
name moves with it into the application it went with, so a newer reading
never rewrites what a sent copy was made from. Both reads need the pursuit
and the background shared, and neither shows where or under which name a
file is stored.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tracker.agents import role_documents
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations import documents
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import PREFIX
from tracker.db.models import Job, PursuitDocument
from tracker.picks import background
from tracker.picks.background import Reading
from tracker.picks.lock import lock_picks

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
CV_ONE = b"%PDF-1.7\n% Jane Doe, CV for Acme\n%%EOF\n"
CV_TWO = b"%PDF-1.7\n% Jane Doe, CV for Acme, second round\n%%EOF\n"
LETTER = b"Dear Acme,\nI would like to apply.\n"
BACKGROUND_FILE = b"%PDF-1.7\n% Jane Doe, the CV she gave setup\n%%EOF\n"


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    jobs = [
        Job(company="acme", req_id=f"e{n}", dedupe_key=f"acme:e{n}", title=f"Staff PM {n}",
            url=f"https://careers.example.test/e{n}", status="open", level_band="staff",
            first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True)
        for n in (1, 2)
    ]
    db_session.add_all(jobs)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    return jobs[0].id, jobs[1].id


@pytest.fixture
def folders(tmp_path, monkeypatch) -> tuple[Path, Path]:
    documents = tmp_path / "role-documents"
    readings = tmp_path / "documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: documents)
    monkeypatch.setattr(background, "documents_dir", lambda: readings)
    return documents, readings


async def _reading(session, folder: Path, *, title: str, source: str, confirmed: bool, with_file: bool) -> int:
    document_id = None
    if with_file:
        stored, _ = await background.store_document(
            session, filename="Jane Doe CV.pdf", content=BACKGROUND_FILE, now=NOW, directory=folder,
        )
        document_id = stored.id
    row = await background.save_reading(
        session, Reading.model_validate({"current": {"title": title, "employer": "Initech"}, "years": 9}),
        source=source, document_id=document_id, confirmed=confirmed, host=None, now=datetime.now(UTC),
    )
    await session.commit()
    return row.version


async def _pipeline(api_client, job_id: int) -> None:
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": "researching"})
    assert response.status_code == 200, response.text


async def _kept(api_client, job_id: int, kind: str, content: bytes, filename: str, replaces: int | None = None) -> int:
    response = await api_client.post(
        f"/api/jobs/{job_id}/pursuit/documents",
        json={"kind": kind, "filename": filename, "content_base64": base64.b64encode(content).decode(),
              "replaces": replaces},
    )
    assert response.status_code == 200, response.text
    return next(d["id"] for d in response.json()["documents"]["drafts"] if d["kind"] == kind)


async def _send(api_client, job_id: int) -> None:
    response = await api_client.post(f"/api/jobs/{job_id}/pursuit/submissions")
    assert response.status_code == 200, response.text


async def _documents(api_client, job_id: int) -> tuple[int, dict]:
    response = await api_client.get(f"{PREFIX}/pursuits/{job_id}/documents")
    return response.status_code, response.json()


async def _file_part(api_client, job_id: int, document_id: int, **params) -> tuple[int, dict]:
    response = await api_client.get(f"{PREFIX}/pursuits/{job_id}/documents/{document_id}/file", params=params)
    return response.status_code, response.json()


def _data(body: dict) -> dict:
    assert body["ok"] is True, body["error"]
    return body["data"]


# --- the evidence each file names --------------------------------------------------------


async def test_each_copy_names_the_reading_that_stood_when_it_was_kept(db_session, api_client, roles, folders):
    job, _ = roles
    _, readings = folders
    await _pipeline(api_client, job)
    first = await _reading(db_session, readings, title="Product Lead", source="document", confirmed=True,
                           with_file=True)
    sent_cv = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    letter = await _kept(api_client, job, "letter", LETTER, "Letter to Acme.txt")
    await _send(api_client, job)

    # A newer reading, then a new draft: the draft names it, the copies that went keep theirs.
    second = await _reading(db_session, readings, title="Director of Product", source="spoken", confirmed=False,
                            with_file=False)
    draft = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v2.pdf")

    status, body = await _documents(api_client, job)
    assert status == 200, body
    data = _data(body)
    assert data["opportunity_id"] == job
    [draft_doc] = data["drafts"]
    assert (draft_doc["id"], draft_doc["kind"], draft_doc["filename"]) == (draft, "cv", "Jane CV v2.pdf")
    assert draft_doc["evidence"]["version"] == second
    assert draft_doc["evidence"]["source"] == "spoken" and draft_doc["evidence"]["confirmed"] is False
    assert draft_doc["evidence"]["superseded_at"] is None and draft_doc["evidence"]["document"] is None

    [submission] = data["submissions"]
    copies = {doc["id"]: doc for doc in submission["documents"]}
    assert set(copies) == {sent_cv, letter}
    for doc in copies.values():
        evidence = doc["evidence"]
        assert evidence["version"] == first and evidence["source"] == "document" and evidence["confirmed"] is True
        assert evidence["superseded_at"] is not None, "a newer reading took its place"
        assert evidence["document"]["filename"] == "Jane Doe CV.pdf"
        assert evidence["document"]["size_bytes"] == len(BACKGROUND_FILE)
    assert copies[sent_cv]["size_bytes"] == len(CV_ONE) and copies[letter]["media_type"] == "text/plain"

    # Where and under which name a file is stored, and its hash, are not in the list.
    text = json.dumps(body)
    for row in (await db_session.execute(
        PursuitDocument.__table__.select().where(PursuitDocument.pursuit_id.isnot(None))
    )).mappings():
        assert row["stored_name"] not in text and row["sha256"] not in text
    assert "stored_name" not in text and "sha256" not in text and "role-documents" not in text


async def test_a_file_kept_with_no_reading_names_none_and_a_removed_background_takes_its_name(
    db_session, api_client, roles, folders,
):
    job, _ = roles
    _, readings = folders
    await _pipeline(api_client, job)
    unread = await _kept(api_client, job, "letter", LETTER, "Letter.txt")
    await _reading(db_session, readings, title="Product Lead", source="minimal", confirmed=True, with_file=False)
    read = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")

    drafts = {doc["id"]: doc for doc in _data((await _documents(api_client, job))[1])["drafts"]}
    assert drafts[unread]["evidence"] is None, "no reading stood: none is guessed"
    assert drafts[read]["evidence"]["source"] == "minimal"

    # The person removes their background: the files stay, naming no reading.
    await background.remove_all(db_session, directory=readings)
    await db_session.commit()
    drafts = {doc["id"]: doc for doc in _data((await _documents(api_client, job))[1])["drafts"]}
    assert set(drafts) == {unread, read}
    assert drafts[read]["evidence"] is None


async def test_evidence_is_the_reading_a_document_still_names_when_it_is_read(
    db_session, api_client, roles, folders,
):
    job, _ = roles
    _, readings = folders
    await _pipeline(api_client, job)
    first = await _reading(db_session, readings, title="Product Lead", source="minimal", confirmed=True, with_file=False)
    document = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    assert (await db_session.get(PursuitDocument, document)).background_version == first

    # Removing the background clears the link, and the next reading takes the
    # same number. A listing that read the link before both changes asks for
    # its evidence after them: the evidence is the link as it stands then.
    await background.remove_all(db_session, directory=readings)
    await db_session.commit()
    again = await _reading(db_session, readings, title="Staff PM", source="minimal", confirmed=False, with_file=False)
    assert again == first
    assert await documents._evidence(db_session, [document]) == {}


@pytest.mark.parametrize("replacing", [False, True], ids=["new", "replacing-a-draft-that-names-it"])
async def test_a_document_kept_while_the_background_is_removed_names_no_reading(
    db_session, api_client, roles, folders, replacing,
):
    job, _ = roles
    _, readings = folders
    await _pipeline(api_client, job)
    await _reading(db_session, readings, title="Product Lead", source="minimal", confirmed=True, with_file=False)
    # A draft that names the reading: Remove clears its link, so it waits on
    # an upload that deletes it, and the upload must not then wait on Remove.
    replaces = await _kept(api_client, job, "cv", CV_TWO, "Jane CV v1.pdf") if replacing else None

    # The upload waits for the picks lock that Remove holds, then reads that no
    # reading stands, instead of naming one Remove deletes before it commits.
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as holder:
        await lock_picks(holder)
        upload = asyncio.create_task(_kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf", replaces=replaces))
        await until_waiting(db_session.bind, upload)
        assert not upload.done(), "the upload reads the reading under the picks lock"
        await background.remove_all(holder, directory=readings)
        await holder.commit()
    document = await upload
    rows = (await db_session.scalars(select(PursuitDocument).where(PursuitDocument.pursuit_id.is_not(None)))).all()
    assert [(row.id, row.background_version) for row in rows] == [(document, None)]


# --- the file's bytes ------------------------------------------------------------------


async def test_a_file_reads_in_parts_that_join_to_the_bytes_the_person_kept(db_session, api_client, roles, folders):
    job, _ = roles
    await _pipeline(api_client, job)
    # Larger than a small tier's part, and not a multiple of three bytes.
    content = b"%PDF-1.7\n" + os.urandom(3 * DETAIL_BUDGET_BYTES["small"] // 4 * 3 + 1) + b"\n%%EOF\n"
    document = await _kept(api_client, job, "cv", content, "Jane CV.pdf")

    parts: list[bytes] = []
    params: dict = {"tier": "small"}
    calls = 0
    while True:
        status, body = await _file_part(api_client, job, document, **params)
        assert status == 200, body
        calls += 1
        assert len(json.dumps(body["data"], separators=(",", ":")).encode()) <= DETAIL_BUDGET_BYTES["small"]
        data = _data(body)
        assert data["offset"] == sum(len(part) for part in parts)
        assert data["manifest"] == {
            "document_id": document, "kind": "cv", "filename": "Jane CV.pdf", "media_type": "application/pdf",
            "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(),
        }
        parts.append(base64.b64decode(data["content_base64"]))
        if not data["continue_with"]:
            break
        [action] = data["continue_with"]
        assert action["operation"] == "pursuits.document_file"
        params = {key: value for key, value in action["arguments"].items()
                  if key not in ("opportunity_id", "document_id")}
    assert calls > 2
    assert b"".join(parts) == content

    # A whole small file comes in one part, and a sent copy reads like a draft.
    letter = await _kept(api_client, job, "letter", LETTER, "Letter.txt")
    await _send(api_client, job)
    status, body = await _file_part(api_client, job, letter)
    assert status == 200 and _data(body)["continue_with"] == []
    assert base64.b64decode(_data(body)["content_base64"]) == LETTER


async def test_a_part_of_another_file_and_a_document_of_another_role_are_refused(
    db_session, api_client, roles, folders,
):
    mine, theirs = roles
    await _pipeline(api_client, mine)
    await _pipeline(api_client, theirs)
    document = await _kept(api_client, mine, "cv", CV_ONE, "Jane CV.pdf")
    other = await _kept(api_client, theirs, "cv", CV_TWO, "Other CV.pdf")

    status, body = await _file_part(api_client, mine, other)
    assert status == 404 and body["error"]["code"] == "not_found"
    assert "Other CV" not in json.dumps(body)

    status, body = await _file_part(api_client, mine, document, file_from=3, file_sha256="0" * 64)
    assert status == 409 and body["error"]["code"] == "revision_conflict"
    assert body["error"]["next_actions"][0]["arguments"] == {"opportunity_id": mine, "document_id": document,
                                                              "tier": "small"}

    status, body = await _file_part(api_client, mine, document, file_from=3)
    assert status == 422 and body["error"]["code"] == "invalid_input"

    # A file cut short on disk is refused at the part it ends early, never
    # answered with a part that names the same offset again.
    stored = folders[0] / (await db_session.get(PursuitDocument, document)).stored_name
    stored.write_bytes(CV_ONE[:10])
    status, body = await _file_part(api_client, mine, document, file_from=6, file_sha256=hashlib.sha256(CV_ONE).hexdigest())
    assert status == 500 and body["error"]["code"] == "internal_error", body
    status, body = await _file_part(api_client, mine, document, file_from=12, file_sha256=hashlib.sha256(CV_ONE).hexdigest())
    assert status == 500 and body["error"]["code"] == "internal_error", body

    # A file gone from the folder is not found, not a crash.
    (folders[0] / (await db_session.get(PursuitDocument, document)).stored_name).unlink()
    status, body = await _file_part(api_client, mine, document)
    assert status == 404 and body["error"]["code"] == "not_found"


async def test_a_role_with_no_pursuit_has_no_documents_to_read(api_client, roles, folders):
    job, _ = roles
    status, body = await _documents(api_client, job)
    assert status == 404 and body["error"]["code"] == "not_found"


# --- what the person shares ------------------------------------------------------------


@pytest.mark.parametrize("withheld", ["candidate", "private_pursuit"])
async def test_both_reads_need_the_pursuit_and_the_background_shared(
    db_session, api_client, roles, folders, withheld,
):
    job, _ = roles
    await _pipeline(api_client, job)
    document = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=False, categories={withheld: "not_shared"},
    ))
    await db_session.commit()

    # Every part is admitted on its own: a later part, asked for after the
    # person stopped sharing, is refused like the first.
    later = {"file_from": 3, "file_sha256": hashlib.sha256(CV_ONE).hexdigest()}
    for status, body in (
        await _documents(api_client, job), await _file_part(api_client, job, document),
        await _file_part(api_client, job, document, **later),
    ):
        assert status == 403, body
        assert body["error"]["code"] == "category_disabled"
        assert body["error"]["details"]["category"] == withheld
        assert "Jane CV" not in json.dumps(body) and not body.get("data")

    # Discovery says so before any call: both reads are unavailable.
    unavailable = (await api_client.get(f"{PREFIX}/capabilities")).json()["data"]["unavailable_by_reason"]
    assert {"pursuits.documents", "pursuits.document_file"} <= set(unavailable["category_disabled"])


async def test_a_file_the_sweep_holds_reads_back_whole_for_the_assistant(db_session, api_client, roles, folders):
    job, _ = roles
    await _pipeline(api_client, job)
    document = await _kept(api_client, job, "cv", CV_ONE, "Jane CV.pdf")
    stored = (await db_session.get(PursuitDocument, document)).stored_name
    hold = folders[0] / role_documents.HELD
    hold.mkdir()
    (folders[0] / stored).replace(hold / stored)

    status, body = await _file_part(api_client, job, document)

    assert status == 200, body
    assert base64.b64decode(_data(body)["content_base64"]) == CV_ONE
    assert (folders[0] / stored).exists() and not (hold / stored).exists()
