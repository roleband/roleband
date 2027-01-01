"""An assistant reads back the CV the person stored about themselves, through
the real agent routes on real Postgres.

The bytes come back whole, in parts that name the file they belong to. The
background is what opens it: not shared, no part is answered. A file that is
gone is said to be gone, and nothing says where or under which name it was kept.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
import pytest_asyncio

from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import PREFIX
from tracker.db.models import CandidateDocument
from tracker.picks import background
from tracker.picks.background import Reading

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime(2026, 5, 4, 9, 0, tzinfo=UTC)
CV = b"%PDF-1.7\n% Robin Castellan, the CV given at setup\n%%EOF\n"
OLDER = b"%PDF-1.7\n% Robin Castellan, an older CV\n%%EOF\n"


@pytest_asyncio.fixture(autouse=True)
async def shared(db_session) -> None:
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await ensure_workspace_id(db_session)
    await db_session.commit()


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch) -> Path:
    kept = tmp_path / "documents"
    monkeypatch.setattr(background, "documents_dir", lambda: kept)
    return kept


async def _stored(session, content: bytes, filename: str = "Robin Castellan CV.pdf") -> CandidateDocument:
    row, _ = await background.store_document(session, filename=filename, content=content, now=NOW)
    await session.commit()
    return row


async def _reading(session, *, document_id: int | None) -> None:
    await background.save_reading(
        session, Reading.model_validate({"current": {"title": "Product Lead"}}),
        source="spoken" if document_id is None else "document", document_id=document_id, confirmed=True, host=None,
        now=NOW,
    )
    await session.commit()


async def _part(api_client, **params) -> tuple[int, dict]:
    response = await api_client.get(f"{PREFIX}/background/document-file", params=params)
    return response.status_code, response.json()


async def _content(api_client, **params) -> bytes:
    status, body = await _part(api_client, **params)
    assert status == 200 and body["data"]["continue_with"] == [], body
    return base64.b64decode(body["data"]["content_base64"])


async def test_the_stored_cv_reads_back_whole_in_parts_that_name_it(db_session, api_client):
    # Larger than a small tier's part, and not a multiple of three bytes.
    content = b"%PDF-1.7\n" + os.urandom(3 * DETAIL_BUDGET_BYTES["small"] // 4 * 3 + 1) + b"\n%%EOF\n"
    row = await _stored(db_session, content)

    parts: list[bytes] = []
    params: dict = {"tier": "small"}
    while True:
        status, body = await _part(api_client, **params)
        assert status == 200, body
        data = body["data"]
        assert len(json.dumps(data, separators=(",", ":")).encode()) <= DETAIL_BUDGET_BYTES["small"]
        assert data["offset"] == sum(len(part) for part in parts)
        assert data["manifest"] == {
            "document_id": row.id, "filename": "Robin Castellan CV.pdf", "media_type": "application/pdf",
            "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(),
            "added_at": "2026-05-04T09:00:00Z",
        }
        assert row.stored_name not in json.dumps(body)
        parts.append(base64.b64decode(data["content_base64"]))
        if not data["continue_with"]:
            break
        assert body["warnings"][0]["code"] == "page_shortened"
        if len(parts) == 1:
            # A CV stored between two parts never joins the one being read.
            await _stored(db_session, CV, "Newer CV.pdf")
        [action] = data["continue_with"]
        assert action["operation"] == "background.document_file"
        params = action["arguments"]
    assert len(parts) > 2 and b"".join(parts) == content


async def test_the_file_read_is_the_one_the_reading_came_from_or_else_the_last_one_stored(db_session, api_client):
    older = await _stored(db_session, OLDER, "Older CV.pdf")
    newer = await _stored(db_session, CV)
    assert await _content(api_client) == CV
    # No reading names a file: the last one stored is all there is to go by.
    await _reading(db_session, document_id=None)
    assert await _content(api_client) == CV

    await _reading(db_session, document_id=older.id)
    assert await _content(api_client) == OLDER
    assert await _content(api_client, document_id=newer.id) == CV

    # One fact corrected in conversation: that reading names no file, and the
    # CV they confirmed is still the one, not the other they stored.
    await _reading(db_session, document_id=None)
    assert await _content(api_client) == OLDER

    # A reading whose file is gone gives way to the one before it.
    await _reading(db_session, document_id=newer.id)
    assert await _content(api_client) == CV
    newer.removed_at = NOW
    await db_session.commit()
    assert await _content(api_client) == OLDER


async def test_a_file_that_is_gone_is_refused_and_never_answered_empty(db_session, api_client, folder):
    status, body = await _part(api_client)
    assert (status, body["error"]["code"], body["error"]["details"]["reason"]) == (404, "not_found", "not_stored")

    row = await _stored(db_session, CV)
    path = folder / row.stored_name
    # Cut short on disk, it is refused at the part it ends early.
    path.write_bytes(CV[:10])
    status, body = await _part(api_client)
    assert (status, body["error"]["code"]) == (500, "internal_error"), body
    path.unlink()
    for params in ({}, {"document_id": row.id}):
        status, body = await _part(api_client, **params)
        assert (status, body["error"]["code"], body["error"]["details"]["reason"]) == (404, "not_found", "file_missing")
        assert body["data"] is None and row.stored_name not in json.dumps(body)

    # Given again, the same bytes are back under the same id.
    assert (await _stored(db_session, CV)).id == row.id
    assert await _content(api_client, document_id=row.id) == CV


async def test_a_removed_cv_is_not_read_by_its_id_or_as_the_last_one_stored(db_session, api_client, folder):
    row = await _stored(db_session, CV)
    await _reading(db_session, document_id=row.id)
    # The mark alone closes it, whether or not its file has gone yet.
    row.removed_at = NOW
    await db_session.commit()
    assert (folder / row.stored_name).exists()
    for params in ({}, {"document_id": row.id}):
        status, body = await _part(api_client, **params)
        assert (status, body["error"]["details"]["reason"]) == (404, "not_stored"), body


async def test_a_part_under_another_files_hash_is_refused(db_session, api_client):
    row = await _stored(db_session, CV)
    status, body = await _part(api_client, document_id=row.id, file_from=3, file_sha256="0" * 64)
    assert status == 409 and body["error"]["code"] == "revision_conflict"
    assert body["error"]["next_actions"][0]["arguments"] == {"document_id": row.id, "tier": "small"}
    status, body = await _part(api_client, file_from=3)
    assert status == 422 and body["error"]["code"] == "invalid_input"


async def test_no_part_is_read_while_the_background_is_not_shared(db_session, api_client):
    row = await _stored(db_session, CV)
    # The pipeline and the rest stay shared: the background alone decides.
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=False, categories={"candidate": "not_shared"},
    ))
    await db_session.commit()

    later = {"document_id": row.id, "file_from": 3, "file_sha256": hashlib.sha256(CV).hexdigest()}
    for params in ({}, {"document_id": row.id}, later):
        status, body = await _part(api_client, **params)
        assert status == 403 and body["error"]["code"] == "category_disabled", body
        assert body["error"]["details"]["category"] == "candidate"
        assert "Robin" not in json.dumps(body) and not body.get("data")
    unavailable = (await api_client.get(f"{PREFIX}/capabilities")).json()["data"]["unavailable_by_reason"]
    assert "background.document_file" in unavailable["category_disabled"]

    # The background alone opens it: the pipeline kept back closes nothing here.
    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=False, categories={"private_pursuit": "not_shared"},
    ))
    await db_session.commit()
    assert await _content(api_client) == CV
