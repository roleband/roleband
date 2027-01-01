"""The posting as it read when an application was recorded as sent, through the
real routes on real Postgres.

The employer edits a posting after the person applied to it, and a scan writes
the new words over the job's. The words each send was recorded with stay with
it, whichever way it was sent, and go with a send taken back. A role's first
send answers for the application, and a later one only when it is named. A send
that kept none says so, and is never answered with the posting's words now.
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
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tests.factories import make_enriched
from tracker.agents import role_documents
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import PREFIX
from tracker.db.models import Job, PursuitSubmission, ScrapeRun
from tracker.db.repo import upsert_job
from tracker.platform.locks import lock_role_writes
from tracker.schema import JobDescriptionSection

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape", "folder")]

NOW = datetime.now(UTC).replace(microsecond=0)
FILES = {
    "cv": ("Jane CV.pdf", b"%PDF-1.7\n% Jane Doe\n%%EOF\n"),
    "letter": ("Jane letter.txt", b"Dear Acme,\nI would like to apply."),
}
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "c5b2e8d4f613_submission_posting.py"
THEN = "Run the ledger team\nFive years with double-entry systems"
SECTIONS = [{"key": "responsibilities", "title": "What you'll do", "content": THEN, "lines": ["paragraph", "item"]}]
LATER = "Run the payroll team\nTen years with payroll systems"


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    where = tmp_path / "role-documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: where)
    return where


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    """A role whose posting was read, and one whose text never was."""
    read, unread = (
        Job(company="acme", req_id=f"s{n}", dedupe_key=f"acme:s{n}", title=title,
            url=f"https://careers.example.test/s{n}", status="open", level_band="staff",
            first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True, **words)
        for n, title, words in (
            (1, "Ledger Lead", {"description_text": THEN, "description_sections": SECTIONS}),
            (2, "Treasury Lead", {}),
        )
    )
    db_session.add_all([read, unread])
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    return read.id, unread.id


async def _ok(answer) -> dict[str, Any]:
    response = await answer
    assert response.status_code == 200, response.text
    return response.json()


async def _move(api_client, job: int, stage: str) -> int:
    return (await _ok(api_client.put(f"/api/jobs/{job}/pursuit", json={"stage": stage})))["move_id"]


async def _keep(api_client, job: int, kind: str = "cv") -> None:
    filename, content = FILES[kind]
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/documents", json={
        "kind": kind, "filename": filename, "content_base64": base64.b64encode(content).decode(), "replaces": None,
    }))


async def _apply(api_client, job: int, way: str = "move") -> int:
    """Send the role's CV, by the move to Applied or by Mark as sent after it.
    Answers the move's id."""
    await _move(api_client, job, "researching")
    if way == "move":
        await _keep(api_client, job)
        return await _move(api_client, job, "applied")
    move = await _move(api_client, job, "applied")
    await _keep(api_client, job)
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/submissions"))
    return move


async def _sends(api_client, job: int) -> list[dict[str, Any]]:
    return (await _ok(api_client.get(f"/api/applications/{job}")))["documents"]["submissions"]


async def _shown(api_client, job: int, submission: int) -> dict[str, Any]:
    return await _ok(api_client.get(f"/api/jobs/{job}/pursuit/submissions/{submission}/posting"))


async def _asked(api_client, job: int, **params: Any) -> tuple[int, dict[str, Any]]:
    response = await api_client.get(f"{PREFIX}/pursuits/{job}/sent-posting", params=params)
    return response.status_code, response.json()


async def _employer_edits(db_session, job: int) -> None:
    """A scan reads the posting again, with a new title and new words."""
    row = await db_session.get(Job, job)
    edited = make_enriched(company=row.company, req_id=row.req_id, title="Payroll Lead")
    edited.raw.description_sections = [JobDescriptionSection(key="responsibilities", title="Your work", content=LATER)]
    run = ScrapeRun(started_at=NOW, status="ok")
    db_session.add(run)
    await db_session.flush()
    await upsert_job(db_session, run, edited, {row.dedupe_key: row})
    await db_session.commit()
    await db_session.refresh(row)
    assert row.title == "Payroll Lead" and row.description_text and "payroll systems" in row.description_text


@pytest.mark.parametrize("way", ["move", "mark"])
async def test_a_posting_edited_after_the_send_still_reads_as_it_did(api_client, db_session, roles, way):
    job, _ = roles
    await _apply(api_client, job, way)

    await _employer_edits(db_session, job)

    [sent] = await _sends(api_client, job)
    assert sent["posting"] == "kept"
    assert await _shown(api_client, job, sent["id"]) == {
        "kept": "kept", "title": "Ledger Lead", "description_text": THEN, "description_sections": SECTIONS,
    }
    # The assistant reads the same without naming the send.
    status, body = await _asked(api_client, job)
    assert status == 200, body
    data = body["data"]
    assert (data["submission_id"], data["kept"], data["title"], data["description"]) == (
        sent["id"], "kept", "Ledger Lead", THEN,
    )
    assert data["description_sections"] == [{"key": "responsibilities", "title": "What you'll do", "content": THEN}]
    assert (data["continue_with"], data["omitted_sections"], data["other_submissions"]) == ([], 0, [])
    assert body["warnings"] == []
    listed = await _ok(api_client.get(f"{PREFIX}/pursuits/{job}/documents"))
    assert [one["posting"] for one in listed["data"]["submissions"]] == ["kept"]


async def test_a_letter_marked_sent_after_the_employers_edit_never_answers_for_the_application(
    api_client, db_session, roles,
):
    """The person applied with a CV, the employer rewrote the posting, and the
    letter was marked as sent only then: its send keeps words the person did
    not apply to."""
    job, _ = roles
    await _apply(api_client, job)
    await _employer_edits(db_session, job)
    await _keep(api_client, job, "letter")
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/submissions"))

    letter, applied = await _sends(api_client, job)
    assert [[one["kind"] for one in sent["documents"]] for sent in (applied, letter)] == [["cv"], ["letter"]]
    # On the page, each send's own reader shows the posting of its own day.
    assert (await _shown(api_client, job, applied["id"]))["description_text"] == THEN
    later = await _shown(api_client, job, letter["id"])
    assert later["title"] == "Payroll Lead" and "payroll systems" in later["description_text"]

    # An assistant that names no send reads the application, and is told of the other.
    data = (await _asked(api_client, job))[1]["data"]
    assert (data["submission_id"], data["title"], data["description"]) == (applied["id"], "Ledger Lead", THEN)
    assert data["sent_at"] < letter["sent_at"]
    assert data["other_submissions"] == [{"id": letter["id"], "sent_at": letter["sent_at"], "posting": "kept"}]
    # Named, the other answers with its own words and names the first.
    data = (await _asked(api_client, job, submission_id=letter["id"]))[1]["data"]
    assert (data["submission_id"], data["title"]) == (letter["id"], "Payroll Lead")
    assert [one["id"] for one in data["other_submissions"]] == [applied["id"]]


async def test_a_move_that_waited_out_a_scan_keeps_the_posting_the_scan_wrote(api_client, db_session, roles):
    """The move reads the job before it waits for the role, so what it holds of
    the posting by its turn is older than the send it records."""
    job, _ = roles
    await _move(api_client, job, "researching")
    await _keep(api_client, job)
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as holding:
        await lock_role_writes(holding, job)
        move = asyncio.create_task(_move(api_client, job, "applied"))
        await until_waiting(db_session.bind, move)
        assert not move.done()
        await _employer_edits(db_session, job)
        await holding.rollback()
    await move

    [sent] = await _sends(api_client, job)
    kept = await _shown(api_client, job, sent["id"])
    assert kept["title"] == "Payroll Lead" and "payroll systems" in kept["description_text"]


async def test_a_posting_whose_text_was_never_read_keeps_its_title_and_says_so(api_client, db_session, roles):
    _, unread = roles
    await _apply(api_client, unread)
    await _employer_edits(db_session, unread)

    [sent] = await _sends(api_client, unread)
    assert sent["posting"] == "no_text"
    assert await _shown(api_client, unread, sent["id"]) == {
        "kept": "no_text", "title": "Treasury Lead", "description_text": None, "description_sections": [],
    }
    data = (await _asked(api_client, unread))[1]["data"]
    assert (data["kept"], data["title"], data["description"], data["description_sections"]) == (
        "no_text", "Treasury Lead", None, [],
    )


@pytest.mark.parametrize("back", ["undo", "take_back"])
async def test_the_copy_goes_with_a_send_taken_back(api_client, db_session, roles, back):
    job, _ = roles
    move = await _apply(api_client, job)
    [sent] = await _sends(api_client, job)

    if back == "undo":
        await _ok(api_client.post(f"/api/jobs/{job}/pursuit/moves/{move}/undo"))
    else:
        await _ok(api_client.delete(f"/api/jobs/{job}/pursuit/submissions/{sent['id']}"))

    assert await db_session.scalar(select(func.count()).select_from(PursuitSubmission)) == 0
    gone = await api_client.get(f"/api/jobs/{job}/pursuit/submissions/{sent['id']}/posting")
    assert gone.status_code == 404
    status, body = await _asked(api_client, job)
    assert status == 404 and body["error"]["code"] == "not_found"


async def test_a_send_is_read_through_its_own_role_alone(api_client, roles):
    job, other = roles
    await _apply(api_client, job)
    [sent] = await _sends(api_client, job)
    assert (await api_client.get(f"/api/jobs/{other}/pursuit/submissions/{sent['id']}/posting")).status_code == 404
    await _move(api_client, other, "researching")
    status, body = await _asked(api_client, other, submission_id=sent["id"])
    assert status == 404 and "Ledger" not in json.dumps(body)


async def test_a_long_posting_reads_in_parts_that_join_to_the_whole(api_client, db_session, roles):
    job, _ = roles
    long = "\n".join(f"Line {n}: keep the ledger's “{n}” balance, naïvely or not" for n in range(900))
    (await db_session.get(Job, job)).description_text = long
    await db_session.commit()
    await _apply(api_client, job)

    parts, params = [], {"tier": "small"}
    while True:
        status, body = await _asked(api_client, job, **params)
        assert status == 200, body
        data = body["data"]
        assert len(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()) <= DETAIL_BUDGET_BYTES["small"]
        assert data["description_from"] == sum(map(len, parts)) and data["description_chars"] == len(long)
        assert (data["description_sections"], data["omitted_sections"]) == ([], len(SECTIONS))
        parts.append(data["description"])
        if not data["continue_with"]:
            break
        [action] = data["continue_with"]
        assert action["operation"] == "pursuits.sent_posting"
        params = {key: value for key, value in action["arguments"].items() if key != "opportunity_id"}
        assert params["submission_id"] == data["submission_id"]
    assert len(parts) > 2 and "".join(parts) == long

    status, body = await _asked(api_client, job, description_from=len(long) + 1)
    assert status == 422 and body["error"]["details"]["reason"] == "past_end"


@pytest.mark.parametrize("text", [None, "Keep the ledger balanced."])
async def test_what_stands_beside_the_text_is_held_to_the_budget_too(api_client, db_session, roles, text):
    """Nothing is left to cut when the text is not there, or was read to its end."""
    job, _ = roles
    row = await db_session.get(Job, job)
    row.title, row.description_text, row.description_sections = "Ledger " * 3000, text, []
    await db_session.commit()
    await _apply(api_client, job)

    status, body = await _asked(api_client, job, description_from=len(text or ""))
    assert status == 422 and body["error"]["details"]["reason"] == "over_budget", body
    assert (await _asked(api_client, job, tier="standard"))[0] == 200


async def test_sections_with_no_room_beside_the_text_are_said_to_be_left_out(api_client, db_session, roles):
    """The text fits the small tier, and the text with its sections does not."""
    job, _ = roles
    words = "Keep the ledger balanced with the team. " * 110
    row = await db_session.get(Job, job)
    row.description_text = f"{words}\n\n{words}"
    row.description_sections = [{"key": "about", "title": f"Part {n}", "content": words} for n in (1, 2)]
    await db_session.commit()
    await _apply(api_client, job)

    status, body = await _asked(api_client, job)
    assert status == 200, body
    data = body["data"]
    assert data["description"] == f"{words}\n\n{words}" and data["continue_with"] == []
    assert (data["description_sections"], data["omitted_sections"]) == ([], 2)
    assert body["meta"]["truncated"] is True
    assert [one["code"] for one in body["warnings"]] == ["truncated"]

    # A tier with room for both has both, and nothing to say.
    body = (await _asked(api_client, job, tier="standard"))[1]
    assert [one["title"] for one in body["data"]["description_sections"]] == ["Part 1", "Part 2"]
    assert (body["data"]["omitted_sections"], body["warnings"], body["meta"]["truncated"]) == (0, [], False)


@pytest.mark.parametrize("withheld", ["private_pursuit", "public_posting"])
async def test_an_assistant_reads_it_only_while_pursuits_and_postings_are_shared(api_client, db_session, roles, withheld):
    job, _ = roles
    await _apply(api_client, job)
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=False, categories={withheld: "not_shared"},
    ))
    await db_session.commit()

    status, body = await _asked(api_client, job)

    assert status == 403 and body["error"]["code"] == "category_disabled"
    assert body["error"]["details"]["category"] == withheld
    assert "Ledger" not in json.dumps(body) and not body.get("data")


async def test_an_assistant_reads_it_with_the_background_kept_back(api_client, db_session, roles):
    """A posting is nothing of the person's background."""
    job, _ = roles
    await _apply(api_client, job)
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=False, categories={"candidate": "not_shared"},
    ))
    await db_session.commit()
    status, body = await _asked(api_client, job)
    assert status == 200 and body["data"]["description"] == THEN


async def _migrate(db_session, step: str) -> None:
    spec = importlib.util.spec_from_file_location("submission_posting_migration", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def apply(connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()

    await (await db_session.connection()).run_sync(apply)
    await db_session.commit()


async def test_a_send_from_before_the_upgrade_says_none_was_kept_and_going_back_loses_none(api_client, db_session, roles):
    job, _ = roles
    await _move(api_client, job, "applied")
    await _migrate(db_session, "downgrade")
    try:
        await db_session.execute(text("""
            WITH sent AS (
                INSERT INTO pursuit_submissions (pursuit_id, sent_at)
                SELECT id, :at FROM pursuits WHERE job_id = :job RETURNING id, pursuit_id
            )
            INSERT INTO pursuit_documents (pursuit_id, submission_id, kind, filename, media_type, size_bytes, sha256, stored_name)
            SELECT pursuit_id, id, 'cv', 'Old CV.pdf', 'application/pdf', 1, :sha, 'old.pdf' FROM sent
        """), {"job": job, "at": NOW - timedelta(days=30), "sha": "a" * 64})
        await db_session.commit()
    finally:
        # The tables every other test shares come back whatever failed above.
        await db_session.rollback()
        await _migrate(db_session, "upgrade")

    # Never the posting as it reads now.
    [old] = await _sends(api_client, job)
    assert old["posting"] == "not_kept"
    assert await _shown(api_client, job, old["id"]) == {
        "kept": "not_kept", "title": None, "description_text": None, "description_sections": [],
    }
    status, body = await _asked(api_client, job)
    assert status == 200 and body["data"]["kept"] == "not_kept" and "ledger" not in json.dumps(body).lower()

    # With none kept, going back loses nothing; with one kept, it is refused.
    await _migrate(db_session, "downgrade")
    await _migrate(db_session, "upgrade")
    await _keep(api_client, job)
    await _ok(api_client.post(f"/api/jobs/{job}/pursuit/submissions"))
    with pytest.raises(RuntimeError, match="1 applications hold the posting"):
        await _migrate(db_session, "downgrade")
    await db_session.rollback()
    [latest, _] = await _sends(api_client, job)
    assert (await _shown(api_client, job, latest["id"]))["description_text"] == THEN
    # The one that kept none still answers for the application, and names the one that did.
    data = (await _asked(api_client, job))[1]["data"]
    assert (data["submission_id"], data["kept"]) == (old["id"], "not_kept")
    assert [(one["id"], one["posting"]) for one in data["other_submissions"]] == [(latest["id"], "kept")]
