"""An assistant's notes on the CV it makes for a role, through the real routes
on real Postgres.

A new conversation goes on from them, so what is saved comes back whole; two
conversations never overwrite each other unseen; and a quote that is not in the
posting or in the draft refuses them all, because the person reads those quotes
as their own CV and the employer's own words.
"""

from __future__ import annotations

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
from sqlalchemy import select

from tests.cv_files import docx_of, pdf_of
from tracker.agents import cv_notes, document_text, role_documents
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import AgentActivity, CommandReceipt, Job

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "a94e7c2b5d13_cv_notes.py"
POSTING = (
    "Minimum qualifications\n\nDeep experience with relational databases such as PostgreSQL\n"
    "Experience with Kafka or another event\nlog at scale\nContributions to an open source project"
)
CV = pdf_of(
    ["Jane Doe", "Harrowgate Systems", "Moved the orders database, 40 TB on Postgre-", "SQL, to replicated storage"],
    ["Tidewell Analytics", "Wrote the compaction scheduler in Go"],
)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
QUOTES = json.loads((Path(__file__).parent / "fixtures" / "cv_quotes.json").read_text())
TOLD = "The feed carries 40 million events a day, not 4 billion"
QUESTION = {"question": "Was the ledger ever audited?", "why": "The posting asks for it."}


@pytest_asyncio.fixture
async def role(db_session) -> int:
    job = Job(company="acme", req_id="r1", dedupe_key="acme:r1", title="Staff Engineer", url="https://careers.example.test/r1",
              status="open", level_band="staff", first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
              description_text=POSTING)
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


async def _pursue(api_client, role: int) -> None:
    response = await api_client.put(f"/api/jobs/{role}/pursuit", json={"stage": "researching"})
    assert response.status_code == 200, response.text


async def _draft(api_client, role: int, content: bytes = CV, name: str = "Jane Doe CV.pdf") -> int:
    response = await api_client.post(
        f"{PREFIX}/pursuits/{role}/documents/cv-draft",
        json={"filename": name, "content_base64": base64.b64encode(content).decode()},
        headers={IDEMPOTENCY_KEY_HEADER: f"draft-{next(_keys):05d}"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["document_id"]


async def _save(api_client, role: int, revision: int = 0, key: str | None = None, **notes: Any):
    return await api_client.put(
        f"{PREFIX}/pursuits/{role}/cv-notes", json={"if_revision": revision, **notes},
        headers={IDEMPOTENCY_KEY_HEADER: key or f"notes-{next(_keys):05d}"},
    )


async def _saved(api_client, role: int, revision: int = 0, **notes: Any) -> dict[str, Any]:
    response = await _save(api_client, role, revision, **notes)
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _read(api_client, role: int) -> dict[str, Any]:
    response = await api_client.get(f"{PREFIX}/pursuits/{role}/cv-notes")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _point(asks: str = "Experience with Kafka or another event log at scale", standing: str = "thin",
           lines: tuple[dict[str, str], ...] = (), note: str = "") -> dict[str, Any]:
    return {"asks": asks, "standing": standing, "lines": list(lines), "note": note}


STRONG = _point("Deep experience with relational databases such as PostgreSQL", "strong", (
    {"text": "Moved the orders database, 40 TB on PostgreSQL, to replicated storage", "place": "Harrowgate Systems"},
))


# --- a new conversation goes on from them -------------------------------------------------


async def test_what_is_saved_comes_back_whole_with_the_page_of_each_line(api_client, role):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    go = _point("Contributions to an open source project", "thin", ({"text": "Wrote the compaction scheduler in Go"},), "Not public.")
    saved = await _saved(api_client, role, document_id=document, open=[QUESTION], told=[TOLD], points=[STRONG, go],
                         score=60, usual_score=45)
    assert saved == {"opportunity_id": role, "revision": 1, "quotes": "checked"}
    read = await _read(api_client, role)
    assert (read["revision"], read["document_id"], read["of_earlier_draft"], read["quotes"]) == (1, document, False, "checked")
    assert (read["open"], read["told"], read["score"], read["usual_score"]) == ([QUESTION], [TOLD], 60, 45)
    assert [(point["standing"], [(line["place"], line["page"]) for line in point["lines"]]) for point in read["points"]] == [
        ("strong", [("Harrowgate Systems", 1)]), ("thin", [("", 2)]),
    ]


async def test_notes_before_a_draft_hold_the_questions_and_what_was_told(api_client, role):
    await _pursue(api_client, role)
    assert (await _read(api_client, role))["revision"] == 0, "none were saved yet, and that is no error"
    saved = await _saved(api_client, role, open=[QUESTION], told=[TOLD], points=[_point()], usual_score=45)
    assert saved["quotes"] == "not_checked"
    read = await _read(api_client, role)
    assert (read["document_id"], read["of_earlier_draft"], read["score"], read["usual_score"]) == (None, False, None, 45)


async def test_a_save_replaces_the_whole_set(api_client, role):
    await _pursue(api_client, role)
    await _saved(api_client, role, open=[QUESTION], told=[TOLD])
    await _saved(api_client, role, 1, told=["Never ran Kubernetes"])
    read = await _read(api_client, role)
    assert (read["revision"], read["open"]) == (2, [])
    assert read["told"] == [TOLD, "Never ran Kubernetes"], "what the person said is no part of the set"


async def test_a_second_conversation_never_overwrites_notes_it_did_not_read(api_client, role):
    await _pursue(api_client, role)
    await _saved(api_client, role, told=[TOLD])
    refused = await _save(api_client, role, 0, told=["Another chat's notes"])
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "revision_conflict" and error["details"] == {"expected_revision": 0, "current_revision": 1}
    assert error["next_actions"][0]["operation"] == "pursuits.cv_notes"
    assert (await _read(api_client, role))["told"] == [TOLD]


async def test_the_same_save_sent_twice_lands_once(api_client, role):
    await _pursue(api_client, role)
    first = await _save(api_client, role, 0, key="same-notes-1", told=[TOLD])
    again = await _save(api_client, role, 0, key="same-notes-1", told=[TOLD])
    assert again.status_code == 200 and again.json()["data"] == first.json()["data"]
    assert (await _read(api_client, role))["revision"] == 1


# --- a quote is real, or nothing is saved ------------------------------------------------


@pytest.mark.parametrize(("point", "field", "source"), (
    (_point("Ten years of Kafka in production"), "points[1].asks", "posting"),
    (_point(lines=({"text": "Moved the orders database, 400 TB on PostgreSQL"},)), "points[1].lines[0].text", "cv"),
    (_point(lines=({"text": "Wrote the compaction scheduler in Go", "place": "Google"},)), "points[1].lines[0].place", "cv"),
))
async def test_a_quote_that_is_not_there_refuses_the_save_and_says_which(api_client, role, point, field, source):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    refused = await _save(api_client, role, document_id=document, points=[STRONG, point])
    assert refused.status_code == 422, refused.text
    details = refused.json()["error"]["details"]
    assert details == {"reason": "quote_not_found", "quotes": [{"field": field, "source": source}]}
    assert (await _read(api_client, role))["revision"] == 0


async def test_a_quote_of_punctuation_alone_is_no_quote(api_client, role):
    await _pursue(api_client, role)
    assert (await _save(api_client, role, points=[_point("...")])).status_code == 422


@pytest.mark.parametrize("case", QUOTES, ids=lambda case: f"{case['quote']} in {case['held']}")
async def test_a_quote_is_found_by_the_rules_the_page_marks_it_with(case):
    """`cvMarks.test.ts` reads the same cases."""
    assert (cv_notes._Source("Jane Doe", case["held"]).page_of(case["quote"]) == 2) is case["found"]


async def test_a_draft_deleted_between_two_reads_is_not_found(api_client, role, monkeypatch, db_session):
    """Another session discards the draft right after its row was read."""
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    find = role_documents.document_on

    async def then_discarded(session, job_id, document_id):
        row = await find(session, job_id, document_id)
        monkeypatch.setattr(role_documents, "document_on", find)
        assert (await api_client.delete(f"/api/jobs/{role}/pursuit/documents/{document}")).status_code == 200
        return row

    monkeypatch.setattr(role_documents, "document_on", then_discarded)
    refused = await _save(api_client, role, document_id=document, points=[STRONG])
    assert refused.status_code == 404 and refused.json()["error"]["code"] == "not_found"


async def test_a_cv_sent_while_it_is_read_takes_no_notes(api_client, role, monkeypatch):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    chosen = await api_client.put(f"/api/jobs/{role}/pursuit/documents/{document}/choice", json={"replaces": None})
    assert chosen.status_code == 200
    read = document_text.read_text

    async def sent_meanwhile(content: bytes, media_type: str):
        applied = await api_client.put(f"/api/jobs/{role}/pursuit", json={"stage": "applied"})
        assert applied.status_code == 200
        return await read(content, media_type)

    monkeypatch.setattr(cv_notes, "read_text", sent_meanwhile)
    refused = await _save(api_client, role, document_id=document, points=[STRONG], score=60)
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["reason"] == "sent"
    assert (await _read(api_client, role))["revision"] == 0


@pytest.mark.parametrize("told", ("", "   ", "x" * 601))
async def test_an_empty_or_endless_fact_is_refused(api_client, role, told):
    await _pursue(api_client, role)
    refused = await _save(api_client, role, told=[TOLD, told])
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "invalid_input"


async def test_a_word_file_is_checked_and_names_no_page(api_client, role):
    await _pursue(api_client, role)
    document = await _draft(api_client, role, docx_of("Harrowgate Systems", "Moved the orders database, 40 TB on PostgreSQL, to replicated storage"), "Jane Doe CV.docx")
    assert (await _saved(api_client, role, document_id=document, points=[STRONG]))["quotes"] == "checked"
    assert (await _read(api_client, role))["points"][0]["lines"][0]["page"] is None


@pytest.mark.parametrize(("content", "name"), (
    (b"%PDF-1.7\n% nothing a reader can follow\n%%EOF\n", "CV.pdf"),
    (pdf_of([]), "Scan.pdf"),
    (b"PK\x03\x04 cut short", "CV.docx"),
    (b"{\\rtf1 Jane Doe}", "CV.rtf"),
))
async def test_a_file_that_cannot_be_read_never_passes_for_checked(api_client, role, content, name):
    """The notes are still kept: a scan is a CV the person may well send."""
    await _pursue(api_client, role)
    document = await _draft(api_client, role, content, name)
    assert (await _saved(api_client, role, document_id=document, points=[STRONG], score=60))["quotes"] == "not_checked"
    read = await _read(api_client, role)
    assert read["quotes"] == "not_checked" and read["points"][0]["lines"][0]["page"] is None


async def test_a_long_file_is_not_read():
    long = pdf_of(*[["A page"]] * (document_text.MAX_PAGES + 1))
    assert await document_text.read_text(long, "application/pdf") is None
    assert await document_text.read_text(pdf_of(["A page"]), "application/pdf") is not None


@pytest.mark.parametrize("encoding", ("utf-8", "utf-16"))
async def test_a_word_file_that_declares_entities_is_not_read(encoding):
    """A short file whose entities would unpack to a great deal of text."""
    body = (
        f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE d [<!ENTITY a "{"Jane Doe " * 50}">]>'
        '<w:document xmlns:w="urn:w"><w:t>&a;&a;&a;</w:t></w:document>'
    )
    assert await document_text.read_text(docx_of(xml=body.encode(encoding)), WORD) is None
    plain = f'<?xml version="1.0" encoding="{encoding}"?><w:document xmlns:w="urn:w"><w:t>Jane Doe</w:t></w:document>'
    read = await document_text.read_text(docx_of(xml=plain.encode(encoding)), WORD)
    assert read is not None and read.pages[0].split() == ["Jane", "Doe"]


def _run(words: str) -> str:
    return f"<w:r><w:t>{words}</w:t></w:r>"


@pytest.mark.parametrize(("paragraph", "quote", "found"), (
    # Word cuts a line into runs anywhere, inside a number or a word too.
    (_run("Kept uptime at 99") + _run(".9% and saved 1,") + _run("200 hours"), "uptime at 99.9% and saved 1,200 hours", True),
    (_run("Post") + _run("greSQL"), "PostgreSQL", True),
    (_run("Ran 1") + _run("40 closes"), "40 closes", False),
    # What stands between two runs, and between two paragraphs, parts them.
    (_run("Since 2019") + "<w:r><w:tab/></w:r>" + _run("3 engineers"), "3 engineers", True),
    (_run("Since 2019") + '<w:r><w:ptab w:alignment="right"/></w:r>' + _run("3 engineers"), "3 engineers", True),
    (_run("Since 2019") + "<w:r><w:br/></w:r>" + _run("3 engineers"), "3 engineers", True),
    (_run("Since 2019") + "<w:r><w:cr/></w:r>" + _run("3 engineers"), "3 engineers", True),
    (_run("Since 2019") + '<w:r><w:sym w:font="Symbol" w:char="F0B7"/></w:r>' + _run("3 engineers"), "3 engineers", True),
    *(
        (_run("555 0100") + f"<w:r><w:{shown}/></w:r>" + _run("12 Main Street"), quote, True)
        for shown in ("drawing", "pict", "object", "footnoteReference", "endnoteReference")
        for quote in ("555 0100", "12 Main Street")
    ),
    (_run("Since 2019") + "</w:p><w:p>" + _run("3 engineers"), "3 engineers", True),
    (_run("Since 2019") + f"<w:r><w:txbxContent><w:p>{_run('3 engineers')}</w:p></w:txbxContent></w:r>" + _run("7 teams"), "3 engineers", True),
    (_run("Since 2019") + f"<w:r><w:txbxContent><w:p>{_run('3 engineers in 4')}</w:p></w:txbxContent></w:r>" + _run("7 teams"), "7 teams", True),
    (_run("Led it 2017") + "<w:r><w:noBreakHyphen/></w:r>" + _run("2021 there"), "Led it 2017", True),
    (_run("churn by ") + "<w:r><w:noBreakHyphen/></w:r>" + _run("5%"), "churn by 5%", False),
))
async def test_a_word_file_reads_as_it_shows(paragraph, quote, found):
    space = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = f'<w:document xmlns:w="{space}"><w:body><w:p>{paragraph}</w:p></w:body></w:document>'
    read = await document_text.read_text(docx_of(xml=xml.encode()), WORD)
    assert (cv_notes._Source(*read.pages).page_of(quote) is not None) is found


async def test_a_file_of_more_words_than_a_cv_holds_is_not_read(monkeypatch):
    monkeypatch.setattr(document_text, "MAX_CHARS", 100)
    assert await document_text.read_text(b"Jane Doe " * 11, "text/plain") is not None
    for content, media_type in (
        (b"Jane Doe " * 12, "text/plain"), (docx_of("Jane Doe " * 12), WORD), (pdf_of(["Jane Doe " * 6], ["Jane Doe " * 6]), "application/pdf"),
    ):
        assert await document_text.read_text(content, media_type) is None, media_type


async def test_a_word_file_that_unpacks_too_large_is_not_read(monkeypatch):
    monkeypatch.setattr(document_text, "MAX_XML_BYTES", 200)
    assert await document_text.read_text(docx_of("Jane Doe " * 100), WORD) is None


# --- the score is one draft's ------------------------------------------------------------


async def test_a_new_draft_has_no_score_until_it_is_read_too(api_client, role):
    await _pursue(api_client, role)
    await _saved(api_client, role, document_id=await _draft(api_client, role), points=[STRONG], score=60, usual_score=45)
    await _draft(api_client, role)
    read = await _read(api_client, role)
    assert (read["document_id"], read["of_earlier_draft"]) == (None, True)


async def test_the_score_stays_with_a_draft_the_person_chose(api_client, role):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    await _saved(api_client, role, document_id=document, score=60)
    chosen = await api_client.put(f"/api/jobs/{role}/pursuit/documents/{document}/choice", json={"replaces": None})
    assert chosen.status_code == 200
    read = await _read(api_client, role)
    assert (read["document_id"], read["score"], read["of_earlier_draft"]) == (document, 60, False)
    await _saved(api_client, role, 1, document_id=document, score=65)


@pytest.mark.parametrize("notes", ({"score": 60}, {"points": [STRONG]}))
async def test_a_score_and_a_line_of_a_cv_name_the_draft_they_are_from(api_client, role, notes):
    await _pursue(api_client, role)
    refused = await _save(api_client, role, **notes)
    assert refused.status_code == 422 and refused.json()["error"]["details"]["reason"] == "needs_document"


@pytest.mark.parametrize("score", (62, -5, 105))
async def test_a_score_is_in_fives_from_0_to_100(api_client, role, score):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    assert (await _save(api_client, role, document_id=document, score=score)).status_code == 422


async def test_a_file_of_the_persons_own_and_one_of_another_role_are_never_read(api_client, role, db_session):
    other = Job(company="acme", req_id="r2", dedupe_key="acme:r2", title="Other", url="https://careers.example.test/r2",
                level_band="staff", status="open", first_seen=NOW, last_seen=NOW, in_scope=True)
    db_session.add(other)
    await db_session.commit()
    for one in (role, other.id):
        await _pursue(api_client, one)
    elsewhere = await _draft(api_client, other.id)
    own = (await api_client.post(f"/api/jobs/{role}/pursuit/documents", json={
        "kind": "cv", "filename": "Mine.pdf", "content_base64": base64.b64encode(CV).decode(), "replaces": None,
    })).json()["documents"]["drafts"][0]["id"]
    for document in (elsewhere, own):
        refused = await _save(api_client, role, document_id=document, score=60)
        assert refused.status_code == 404, refused.text


async def test_a_role_outside_the_pipeline_has_no_notes(api_client, role):
    assert (await _save(api_client, role, told=[TOLD])).status_code == 404
    assert (await api_client.get(f"{PREFIX}/pursuits/{role}/cv-notes")).status_code == 404


async def test_a_role_taken_out_of_the_pipeline_keeps_its_notes_and_takes_no_new_ones(api_client, role):
    await _pursue(api_client, role)
    saved = await _saved(api_client, role, told=[TOLD])
    assert (await api_client.delete(f"/api/jobs/{role}/favorite")).status_code == 200
    refused = await _save(api_client, role, saved["revision"], told=["Something newer."])
    assert refused.status_code == 404
    assert refused.json()["error"]["code"] == "not_found"
    assert (await _read(api_client, role))["told"] == [TOLD]
    await _pursue(api_client, role)
    await _saved(api_client, role, saved["revision"], told=["Something newer."])


# --- the person's words stay in the notes ------------------------------------------------


async def test_no_word_of_the_notes_reaches_a_receipt_a_row_or_a_refusal(api_client, role, db_session):
    await _pursue(api_client, role)
    document = await _draft(api_client, role)
    await _saved(api_client, role, document_id=document, open=[QUESTION], told=[TOLD], points=[STRONG], score=60)
    refused = await _save(api_client, role, 1, document_id=document, points=[_point("Forty secret words")])
    assert "secret" not in refused.text
    receipts = (await db_session.scalars(select(CommandReceipt).where(CommandReceipt.operation == "pursuits.save_cv_notes"))).all()
    rows = (await db_session.scalars(select(AgentActivity).where(AgentActivity.operation == "pursuits.save_cv_notes"))).all()
    assert len(receipts) == len(rows) == 1
    kept = json.dumps([receipts[0].result, rows[0].subject, rows[0].changes, rows[0].summary])
    for words in ("40 million", "ledger", "orders database", "relational"):
        assert words not in kept
    assert rows[0].subject == {"topic": "pursuit.cv_noted", "title": "Staff Engineer", "company": "acme", "opportunity_id": role}


@pytest.mark.parametrize("withheld", ("candidate", "private_pursuit"))
async def test_the_notes_need_the_pursuit_and_the_background_shared(api_client, role, db_session, withheld):
    await _pursue(api_client, role)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories={withheld: "not_shared"}))
    await db_session.commit()
    for answer in (await _save(api_client, role, told=[TOLD]), await api_client.get(f"{PREFIX}/pursuits/{role}/cv-notes")):
        assert answer.json()["error"]["code"] == "category_disabled", answer.text


async def test_the_dashboard_reads_the_notes_with_the_role(api_client, role):
    assert (await api_client.get(f"/api/applications/{role}")).status_code == 404
    await _pursue(api_client, role)
    assert (await api_client.get(f"/api/applications/{role}")).json()["cv_notes"] is None
    document = await _draft(api_client, role)
    await _saved(api_client, role, document_id=document, open=[QUESTION], points=[STRONG], score=60, usual_score=45)
    notes = (await api_client.get(f"/api/applications/{role}")).json()["cv_notes"]
    assert (notes["document_id"], notes["score"], notes["usual_score"], notes["open"]) == (document, 60, 45, [QUESTION])
    assert notes["points"][0]["lines"][0]["page"] == 1


# --- the migration ------------------------------------------------------------------------


async def test_going_back_refuses_to_delete_notes_and_works_with_none(api_client, role, db_session):
    spec = importlib.util.spec_from_file_location("cv_notes_migration", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    async def run(step: str) -> None:
        def apply(connection) -> None:
            with Operations.context(MigrationContext.configure(connection)):
                getattr(module, step)()

        await (await db_session.connection()).run_sync(apply)
        await db_session.commit()

    await run("downgrade")
    await run("upgrade")
    await _pursue(api_client, role)
    await _saved(api_client, role, told=[TOLD])
    with pytest.raises(RuntimeError, match="1 roles hold"):
        await run("downgrade")
    await db_session.rollback()
    assert (await _read(api_client, role))["told"] == [TOLD]
