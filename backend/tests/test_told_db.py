"""What the person told their assistants, through the real routes on real Postgres.

The point of it is that nobody asks twice: what was said for one role reaches
the next. So each test here fails when an answer stays with its role, is lost
to a later save, comes back after it was corrected or forgotten, or is read by
someone the person does not share it with.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import delete, select, text, update

from tests.test_agent_writes_db import _fresh, _until_waiting
from tracker.agents import told, told_search
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations import cv_notes as notes_operation
from tracker.agents.operations.told import HANDED_BYTES, PAGE_BYTES
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import (
    AgentActivity,
    Base,
    CommandReceipt,
    Job,
    JobLineage,
    PickBrief,
    Pursuit,
    PursuitCvNotes,
    PursuitInterview,
    ToldEntry,
)
from tracker.scope import first_setup

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0)
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "e7a3c9d1f582_told_entries.py"
TEAM = {"words": "I led twelve engineers at Harrowgate Systems", "topic": "team size, people management", "asked": "How big was the team?"}
LAYOFF = {"words": "Tidewell closed its Oslo office in March", "topic": "reason for leaving"}
#: A word no other text holds.
MARK = "Quillfeather"

_keys = iter(range(100_000))


@pytest_asyncio.fixture
async def roles(db_session) -> tuple[int, int]:
    """Two roles at two companies, both in the pipeline."""
    jobs = [
        Job(company=company, req_id=f"r{at}", dedupe_key=f"{company}:r{at}", title=title, url=f"https://careers.example.test/r{at}",
            status="open", level_band="staff", first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
            description_text=posting)
        for at, (company, title, posting) in enumerate((
            ("acme", "Engineering Manager", "You lead a team of engineers"),
            ("globex", "Head of Platform", "Experience running Kafka clusters\nYou manage people across two offices"),
        ))
    ]
    db_session.add_all(jobs)
    await db_session.flush()
    db_session.add_all(Pursuit(job_id=job.id, stage="researching") for job in jobs)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    await db_session.commit()
    return jobs[0].id, jobs[1].id


def _key() -> dict[str, str]:
    return {IDEMPOTENCY_KEY_HEADER: f"told-{next(_keys):06d}"}


async def _save(api_client, *entries: dict[str, Any]) -> list[dict[str, str]]:
    response = await api_client.post(f"{PREFIX}/told", json={"entries": list(entries)}, headers=_key())
    assert response.status_code == 200, response.text
    return response.json()["data"]["entries"]


async def _find(api_client, *words: str, **wanted: Any) -> list[dict[str, Any]]:
    response = await api_client.get(f"{PREFIX}/told", params={"words": list(words), **wanted})
    assert response.status_code == 200, response.text
    return response.json()["data"]["items"]


async def _forget(api_client, *refs: str):
    return await api_client.post(f"{PREFIX}/told/forget", json={"refs": list(refs)}, headers=_key())


async def _notes(api_client, role: int) -> dict[str, Any]:
    response = await api_client.get(f"{PREFIX}/pursuits/{role}/cv-notes")
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _save_notes(api_client, role: int, revision: int = 0, **notes: Any) -> None:
    response = await api_client.put(f"{PREFIX}/pursuits/{role}/cv-notes", json={"if_revision": revision, **notes}, headers=_key())
    assert response.status_code == 200, response.text


async def _told(api_client) -> list[dict[str, Any]]:
    """The list the person sees in the app."""
    response = await api_client.get("/api/told")
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def _holding(db_session, words: str) -> set[str]:
    """Every table a row of which holds these words."""
    await db_session.rollback()
    return {
        table.name for table in Base.metadata.sorted_tables
        if await db_session.scalar(text(f'SELECT count(*) FROM "{table.name}" AS row WHERE row::text ILIKE :words'), {"words": f"%{words}%"})
    }


# --- the next role starts from it ---------------------------------------------------------


async def test_the_next_role_starts_from_what_was_said_on_the_last(api_client, roles):
    first, second = roles
    (saved,) = await _save(api_client, {**TEAM, "opportunity_id": first})
    assert saved["outcome"] == "kept"

    notes = await _notes(api_client, second)
    assert (notes["revision"], notes["told"], notes["told_before_left_out"]) == (0, [], 0)
    (before,) = notes["told_before"]
    assert (before["ref"], before["words"], before["topic"], before["told_at_exact"]) == (saved["ref"], TEAM["words"], TEAM["topic"], True)
    assert before["role"] == {"opportunity_id": first, "title": "Engineering Manager", "company": "acme"}

    here = await _notes(api_client, first)
    assert (here["told"], here["told_before"]) == ([TEAM["words"]], []), "said for this role, so not handed over twice"


async def test_an_assistant_with_the_old_instructions_feeds_the_next_role_too(api_client, roles):
    first, second = roles
    await _save_notes(api_client, first, told=[TEAM["words"], LAYOFF["words"]])
    assert [entry["words"] for entry in (await _notes(api_client, second))["told_before"]] == [LAYOFF["words"], TEAM["words"]]
    assert (await _notes(api_client, first))["told"] == [TEAM["words"], LAYOFF["words"]], "in the order they were said"


@pytest.mark.parametrize("later", ({}, {"told": []}, {"told": ["Never ran Kubernetes"]}))
async def test_a_later_save_of_the_notes_loses_nothing_that_was_said(api_client, roles, later):
    first, second = roles
    await _save_notes(api_client, first, told=[TEAM["words"]])
    await _save_notes(api_client, first, 1, **later)
    assert TEAM["words"] in [entry["words"] for entry in (await _notes(api_client, second))["told_before"]]


async def test_what_matters_most_to_this_posting_comes_first(api_client, roles):
    first, second = roles
    await _save(api_client, {"words": "I ran three Kafka clusters at Tidewell", "topic": "event streaming", "opportunity_id": first})
    await _save(api_client, {"words": "Tidewell closed down in March", "topic": "reason for leaving", "opportunity_id": first})
    await _save(api_client, {"words": "No photo on my CV, ever", "topic": "CV style", "pinned": True})
    await _save(api_client, {"words": "I speak some Norwegian", "topic": "languages"})
    handed = (await _notes(api_client, second))["told_before"]
    assert [entry["topic"] for entry in handed] == ["CV style", "event streaming", "languages", "reason for leaving"]
    assert [entry["pinned"] for entry in handed] == [True, False, False, False]


async def test_a_long_history_is_handed_over_in_part_and_says_so(api_client, roles):
    for batch in range(4):
        await _save(api_client, *(
            {"words": f"Fact {batch}-{at}: " + "a detail of the work at Harrowgate " * 12, "topic": "history"} for at in range(20)
        ))
    await _save(api_client, {"words": "I can start in May", "topic": "start date", "pinned": True})
    response = await api_client.get(f"{PREFIX}/pursuits/{roles[1]}/cv-notes")
    notes = response.json()["data"]
    assert notes["told_before"][0]["topic"] == "start date", "the pinned one is never the one left out"
    assert len(notes["told_before"]) + notes["told_before_left_out"] == 81 and notes["told_before_left_out"] > 0
    assert len(response.content) < HANDED_BYTES + 2_000


async def test_a_role_posted_again_is_the_same_role(api_client, roles, db_session):
    first, second = roles
    await _save(api_client, {**TEAM, "opportunity_id": first})
    line = JobLineage(company="acme", root_job_id=first, first_seen=NOW, last_seen=NOW)
    db_session.add(line)
    await db_session.flush()
    await db_session.execute(update(Job).where(Job.id.in_(roles)).values(lineage_id=line.id))
    await db_session.commit()
    notes = await _notes(api_client, second)
    assert (notes["told"], notes["told_before"]) == ([TEAM["words"]], [])
    assert [item["words"] for item in await _find(api_client, opportunity_id=second)] == [TEAM["words"]]


async def test_an_answer_outlives_the_role_it_came_up_on(api_client, roles, db_session):
    first, second = roles
    await _save(api_client, {**TEAM, "opportunity_id": first})
    await db_session.execute(delete(Job).where(Job.id == first))
    await db_session.commit()
    (before,) = (await _notes(api_client, second))["told_before"]
    assert before["role"] == {"opportunity_id": None, "title": "Engineering Manager", "company": "acme"}


@pytest.mark.parametrize("gone", (False, True))
async def test_a_correction_keeps_the_role_as_it_was_named(api_client, roles, db_session, gone):
    first, _ = roles
    (saved,) = await _save(api_client, {**TEAM, "opportunity_id": first})
    job = Job.id == first
    await db_session.execute(delete(Job).where(job) if gone else update(Job).where(job).values(title="Something else"))
    await db_session.commit()
    answer = await api_client.put(f"/api/told/{saved['ref'].partition(':')[2]}", json={"words": "I led thirteen engineers"})
    (shown,) = answer.json()["items"]
    assert shown["role"] == {"job_id": None if gone else first, "title": "Engineering Manager", "company": "acme"}


# --- kept once, and corrected -------------------------------------------------------------


async def test_the_same_answer_is_kept_once_however_it_is_sent(api_client, roles):
    first, second = roles
    (saved,) = await _save(api_client, {**TEAM, "opportunity_id": first})
    (again,) = await _save(api_client, {**TEAM, "words": "  i led TWELVE engineers at Harrowgate Systems. ", "opportunity_id": second})
    assert again == {"ref": saved["ref"], "outcome": "already_kept"}
    await _save_notes(api_client, second, told=[TEAM["words"]])
    assert [item["words"] for item in await _find(api_client)] == [TEAM["words"]]


async def test_a_correction_leads_and_an_old_list_never_brings_the_old_words_back(api_client, roles):
    first, second = roles
    await _save_notes(api_client, first, told=["I led five people at Harrowgate"])
    ((old, *_),) = ([item["ref"] for item in await _find(api_client, "people")],)
    (new,) = await _save(api_client, {"words": "I led seven people at Harrowgate", "topic": "team size", "replaces": [old]})

    await _save_notes(api_client, first, 1, told=["I led five people at Harrowgate"])

    assert (await _notes(api_client, first))["told"] == [] and new["ref"] != old
    assert [entry["words"] for entry in (await _notes(api_client, second))["told_before"]] == ["I led seven people at Harrowgate"]
    (found,) = await _find(api_client, "five")
    assert (found["ref"], found["words"], found["earlier"]) == (new["ref"], "I led seven people at Harrowgate", ["I led five people at Harrowgate"])


async def test_one_correction_may_settle_several_answers(api_client, roles):
    refs = [saved["ref"] for saved in await _save(
        api_client, {"words": "My notice is one month", "topic": "notice", "pinned": True}, {"words": "My notice is six weeks", "topic": "notice"})]
    await _save(api_client, {"words": "My notice is three months", "topic": "notice", "replaces": refs})
    (found,) = await _find(api_client, "notice")
    assert (found["words"], len(found["earlier"]), found["pinned"]) == ("My notice is three months", 2, True)


async def test_old_words_said_again_name_the_correction_and_replace_it_only_when_asked(api_client, roles):
    (five,) = await _save(api_client, {"words": "I led five people", "topic": "team size"})
    (seven,) = await _save(api_client, {"words": "I led seven people", "topic": "team size", "replaces": [five["ref"]]})
    (again,) = await _save(api_client, {"words": "I led five people", "topic": "team size"})
    assert again == {"ref": seven["ref"], "outcome": "corrected_since"}
    assert [item["words"] for item in await _find(api_client)] == ["I led seven people"]

    (back,) = await _save(api_client, {"words": "I led five people", "topic": "team size", "replaces": [seven["ref"]]})
    assert back["outcome"] == "kept"
    (found,) = await _find(api_client)
    assert (found["words"], found["earlier"]) == ("I led five people", ["I led seven people", "I led five people"])


async def test_a_ref_of_old_words_corrects_what_leads_now(api_client, roles):
    (one,) = await _save(api_client, {"words": "I led five people", "topic": "team size"})
    await _save(api_client, {"words": "I led seven people", "topic": "team size", "replaces": [one["ref"]]})
    await _save(api_client, {"words": "I led nine people", "topic": "team size", "replaces": [one["ref"]]})
    assert [item["words"] for item in await _find(api_client)] == ["I led nine people"]


@pytest.mark.parametrize("first", (0, 1))
async def test_two_answers_that_correct_one_line_both_lead(api_client, roles, first):
    """A line may hold two things, and each is then corrected in words of its own."""
    (both,) = await _save(api_client, {"words": "I led five at Tidewell and my notice is one month", "topic": "team"})
    answers = [
        {"words": "I led seven at Tidewell", "topic": "team", "replaces": [both["ref"]]},
        {"words": "My notice is three months", "topic": "notice", "replaces": [both["ref"]]},
    ]
    saved = await _save(api_client, answers[first], answers[1 - first])
    assert [one["outcome"] for one in saved] == ["kept", "kept"]
    assert {item["words"] for item in await _find(api_client)} == {"I led seven at Tidewell", "My notice is three months"}


@pytest.mark.parametrize("first", (0, 1))
async def test_what_is_said_again_stands_beside_a_correction_of_it(api_client, roles, first):
    (five,) = await _save(api_client, {"words": "I led five at Tidewell", "topic": "team"})
    entries = [
        {"words": "I led five at Tidewell", "topic": "team"},
        {"words": "Two more reported to me by contract", "topic": "team", "replaces": [five["ref"]]},
    ]
    await _save(api_client, entries[first], entries[1 - first])
    assert {item["words"] for item in await _find(api_client)} == {entry["words"] for entry in entries}


@pytest.mark.parametrize(("entry", "status", "field"), (
    ({**TEAM, "replaces": ["told:999999"]}, 404, "replaces"),
    ({**TEAM, "opportunity_id": 999_999}, 404, "opportunity_id"),
    ({**TEAM, "replaces": ["comment:3"]}, 422, None),
    ({**TEAM, "words": "   "}, 422, None),
    ({**TEAM, "words": "x" * 601}, 422, None),
    ({"words": MARK}, 422, None),
))
async def test_a_save_that_cannot_be_kept_keeps_none_of_it(api_client, roles, entry, status, field):
    refused = await api_client.post(f"{PREFIX}/told", json={"entries": [LAYOFF, entry]}, headers=_key())
    assert refused.status_code == status and refused.json()["error"]["details"].get("field", None) == field, refused.text
    assert MARK not in refused.text and await _find(api_client) == []


# --- forgotten, and deleted ---------------------------------------------------------------


async def test_what_is_forgotten_reaches_no_assistant_again(api_client, roles, db_session):
    first, second = roles
    await _save_notes(api_client, first, told=[f"My manager at {MARK} was let go"])
    (old,) = await _find(api_client, MARK)
    (new,) = await _save(api_client, {"words": f"My manager at {MARK} left on her own", "topic": "references", "replaces": [old["ref"]], "opportunity_id": first})
    gone = await _forget(api_client, old["ref"])
    assert gone.json()["data"] == {"refs": [new["ref"]], "still_in": []}, "the words that led went, not only the old ones"

    await _save_notes(api_client, first, 1, told=[f"My manager at {MARK} was let go"])
    answers = [
        gone, await _forget(api_client, new["ref"]),
        await api_client.get(f"{PREFIX}/told", params={"words": [MARK]}), await api_client.get(f"{PREFIX}/told"),
        *[await api_client.get(f"{PREFIX}/pursuits/{role}/cv-notes") for role in roles],
        await api_client.post(f"{PREFIX}/told", json={"entries": [{**TEAM, "replaces": [new["ref"]]}]}, headers=_key()),
    ]
    assert [answer.status_code for answer in answers] == [200, 404, 200, 200, 200, 200, 404]
    assert not [answer.text for answer in answers if MARK in answer.text]
    assert await _holding(db_session, MARK) == {"told_entries"}, "no receipt and no Activity row repeats it"

    (mine,) = await _told(api_client)
    assert (mine["hidden"], mine["words"]) == (True, f"My manager at {MARK} left on her own"), "the person still has it"


async def test_forgetting_names_the_other_places_that_say_it(api_client, roles):
    first, second = roles
    await api_client.post(f"/api/jobs/{first}/pursuit/comments", json={"body": "Told them I led twelve engineers at Harrowgate."})
    await api_client.post(f"/api/jobs/{first}/pursuit/comments", json={"body": "Call back on Monday."})
    await _save_notes(api_client, second, open=[{"question": "Were the twelve engineers at Harrowgate Systems yours?", "why": "You led them."}])
    (saved,) = await _save(api_client, TEAM)
    places = (await _forget(api_client, saved["ref"])).json()["data"]["still_in"]
    assert {(place["source"], place["opportunity_id"]) for place in places} == {("comment", first), ("cv_notes", second)}


async def test_forgetting_names_another_entry_that_says_it(api_client, roles):
    one, other, _ = await _save(
        api_client, {"words": "I was laid off from Tidewell", "topic": "leaving"},
        {"words": "Tidewell laid me off in March", "topic": "leaving"}, {"words": "I speak Dutch at home", "topic": "languages"},
    )
    places = (await _forget(api_client, one["ref"])).json()["data"]["still_in"]
    assert [(place["ref"], place["source"]) for place in places] == [(other["ref"], "told")]


async def test_said_again_after_it_was_forgotten_it_stands(api_client, roles):
    (saved,) = await _save(api_client, TEAM)
    await _forget(api_client, saved["ref"])
    (again,) = await _save(api_client, TEAM)
    assert again == {"ref": saved["ref"], "outcome": "kept"}
    assert [item["words"] for item in await _find(api_client)] == [TEAM["words"]]


async def test_what_the_person_deletes_is_left_in_no_table(api_client, roles, db_session):
    first, _ = roles
    line = f"I was let go from {MARK}"
    notes = PursuitCvNotes(
        pursuit_id=await db_session.scalar(select(Pursuit.id).where(Pursuit.job_id == first)), revision=1, about_draft=False,
        open_questions=[], told=[line, "I can start in May"], points=[], quotes_checked=False, saved_at=NOW)
    db_session.add(notes)
    await db_session.commit()
    (old,) = await _save(api_client, {"words": line, "topic": "reason for leaving", "opportunity_id": first})
    await _save(api_client, {"words": f"I left {MARK} on my own", "topic": "reason for leaving", "replaces": [old["ref"]]}, LAYOFF)
    assert await _holding(db_session, MARK) == {"told_entries", "pursuit_cv_notes"}

    entry = next(item for item in await _told(api_client) if MARK in item["words"])
    left = await api_client.delete(f"/api/told/{entry['id']}")
    assert [item["words"] for item in left.json()["items"]] == [LAYOFF["words"]]
    assert await _holding(db_session, MARK) == set()
    assert await db_session.scalar(select(PursuitCvNotes.told)) == ["I can start in May"], "only its own line goes from the notes"

    assert (await api_client.delete("/api/told")).json() == {"deleted": 1}
    assert await _told(api_client) == [] and await _holding(db_session, "start in May") == set()


@pytest.mark.parametrize("everything", (False, True))
async def test_a_save_prepared_before_the_person_deleted_an_entry_cannot_bring_it_back(api_client, roles, db_session, everything):
    """An assistant holds the notes it read, and the line in them, for as long as its conversation lasts."""
    first, second = roles
    line = f"I was let go from {MARK}"
    await _save_notes(api_client, first, told=[line])
    await _save_notes(api_client, second)
    (entry,) = await _told(api_client)
    assert (await api_client.delete("/api/told" if everything else f"/api/told/{entry['id']}")).status_code == 200

    for role in roles:
        late = await api_client.put(f"{PREFIX}/pursuits/{role}/cv-notes", json={"if_revision": 1, "told": [line]}, headers=_key())
        assert late.status_code == 409, late.text
    assert await _told(api_client) == [] and await _holding(db_session, MARK) == set()

    # Said again, it is kept: the assistant read what stands now and the person told it anew.
    await _save_notes(api_client, first, (await _notes(api_client, first))["revision"], told=[line])
    assert [item["words"] for item in await _told(api_client)] == [line]


@pytest.mark.parametrize("everything", (False, True))
async def test_nor_can_the_first_notes_on_a_role(api_client, roles, db_session, everything):
    """A role without notes has a revision of its own to read, and a delete moves it on."""
    line = f"I was let go from {MARK}"
    (saved,) = await _save(api_client, {"words": line, "topic": "reason for leaving"})
    read = [(await _notes(api_client, role))["revision"] for role in roles]
    assert (await api_client.delete("/api/told" if everything else f"/api/told/{saved['ref'].partition(':')[2]}")).status_code == 200

    for role, revision in zip(roles, read, strict=True):
        late = await api_client.put(f"{PREFIX}/pursuits/{role}/cv-notes", json={"if_revision": revision, "told": [line]}, headers=_key())
        assert late.status_code == 409, late.text
    assert await _told(api_client) == [] and await _holding(db_session, MARK) == set()

    now = await _notes(api_client, roles[0])
    assert now["saved_at"] is None
    await _save_notes(api_client, roles[0], now["revision"], told=[line])
    assert [item["words"] for item in await _told(api_client)] == [line]


@pytest.mark.parametrize("everything", (False, True))
@pytest.mark.parametrize("has_notes", (False, True))
async def test_nor_can_notes_read_while_it_was_being_deleted(api_client, roles, db_session, monkeypatch, has_notes, everything):
    line = f"I was let go from {MARK}"
    (saved,) = await _save(api_client, {"words": line, "topic": "reason for leaving"})
    if has_notes:
        await _save_notes(api_client, roles[0])
    read_entries = notes_operation.handed_over

    async def then_deleted(*args, **options):
        answer = await read_entries(*args, **options)
        async with _fresh(db_session) as deleting:
            await (told.remove_all(deleting) if everything else told.remove(deleting, int(saved["ref"].partition(":")[2])))
            await deleting.commit()
        return answer

    monkeypatch.setattr(notes_operation, "handed_over", then_deleted)
    read = await _notes(api_client, roles[0])
    assert [entry["words"] for entry in read["told_before"]] == [line], "it was read before the delete"

    late = await api_client.put(f"{PREFIX}/pursuits/{roles[0]}/cv-notes", json={"if_revision": read["revision"], "told": [line]}, headers=_key())
    assert late.status_code == 409, late.text
    assert await _told(api_client) == []


async def test_a_save_that_waits_for_a_delete_sees_it(api_client, roles, db_session):
    line = f"I was let go from {MARK}"
    await _save_notes(api_client, roles[0], told=[line])
    (entry,) = await _told(api_client)
    async with _fresh(db_session) as deleting:
        await told.remove(deleting, entry["id"])
        save = asyncio.create_task(api_client.put(
            f"{PREFIX}/pursuits/{roles[0]}/cv-notes", json={"if_revision": 1, "told": [line]}, headers=_key()))
        await _until_waiting(db_session.bind, 1)
        await deleting.commit()
    assert (await save).status_code == 409
    assert await _told(api_client) == []


async def test_a_correction_to_words_another_entry_holds_is_spelled_as_the_person_wrote_it(api_client, roles):
    (one, _) = await _save(api_client, {"words": "My notice is one month", "topic": "notice"}, {"words": "my notice is three months", "topic": "notice"})
    answer = await api_client.put(f"/api/told/{one['ref'].partition(':')[2]}", json={"words": "My notice is three months."})
    (shown,) = answer.json()["items"]
    assert (shown["words"], [older["words"] for older in shown["earlier"]]) == ("My notice is three months.", ["My notice is one month"])


async def test_the_person_may_spell_the_same_answer_better(api_client, roles):
    (saved,) = await _save(api_client, {"words": "i ran kafka at tidewell", "topic": "tools"})
    answer = await api_client.put(f"/api/told/{saved['ref'].partition(':')[2]}", json={"words": "I ran Kafka at Tidewell."})
    assert answer.status_code == 200
    (shown,) = await _told(api_client)
    assert (shown["words"], shown["earlier"]) == ("I ran Kafka at Tidewell.", [])
    assert [item["words"] for item in await _find(api_client)] == ["I ran Kafka at Tidewell."]


async def test_the_person_may_go_back_to_words_they_corrected(api_client, roles):
    """An assistant's old list never wins over a correction; the person's own words always do."""
    (three,) = await _save(api_client, {"words": "My notice is three months", "topic": "notice"})
    await _save(api_client, {"words": "My notice is one month", "topic": "notice", "replaces": [three["ref"]]})
    (other,) = await _save(api_client, {"words": "My notice is two months", "topic": "notice"})
    answer = await api_client.put(f"/api/told/{other['ref'].partition(':')[2]}", json={"words": "My notice is three months"})
    assert answer.status_code == 200
    shown = {item["words"]: [older["words"] for older in item["earlier"]] for item in answer.json()["items"]}
    assert shown["My notice is three months"] == ["My notice is two months"]


@pytest.mark.parametrize("field", ("words", "topic", "asked"))
async def test_a_character_the_database_cannot_hold_is_refused(api_client, roles, field):
    response = await api_client.post(f"{PREFIX}/told", json={"entries": [{**TEAM, field: "I led\x00five"}]}, headers=_key())
    assert response.status_code == 422, response.text
    assert await _find(api_client) == []


async def test_the_person_cannot_correct_with_a_character_the_database_cannot_hold(api_client, roles):
    (saved,) = await _save(api_client, TEAM)
    answer = await api_client.put(f"/api/told/{saved['ref'].partition(':')[2]}", json={"words": "I led\x00five"})
    assert answer.status_code == 422
    assert [item["words"] for item in await _told(api_client)] == [TEAM["words"]]


async def test_the_person_corrects_pins_and_gives_back(api_client, roles):
    (saved,) = await _save(api_client, {**TEAM, "opportunity_id": roles[0]})
    await _forget(api_client, saved["ref"])
    (mine,) = await _told(api_client)
    assert (mine["made_by"], mine["hidden"], mine["role"]["company"]) == ("assistant", True, "acme")
    (back,) = (await api_client.patch(f"/api/told/{mine['id']}", json={"hidden": False, "pinned": True})).json()["items"]
    assert (back["hidden"], back["pinned"]) == (False, True)

    (fixed,) = (await api_client.put(f"/api/told/{mine['id']}", json={"words": "I led eleven engineers at Harrowgate"})).json()["items"]
    assert (fixed["words"], fixed["made_by"], fixed["pinned"], fixed["topic"]) == (
        "I led eleven engineers at Harrowgate", "person", True, TEAM["topic"])
    assert [older["words"] for older in fixed["earlier"]] == [TEAM["words"]]
    assert [item["words"] for item in await _find(api_client, "twelve")] == ["I led eleven engineers at Harrowgate"]

    for response in (
        await api_client.put(f"/api/told/{mine['id']}", json={"words": "Old words have no correction"}),
        await api_client.patch(f"/api/told/{mine['id']}", json={"pinned": False}), await api_client.delete(f"/api/told/{mine['id']}"),
    ):
        assert response.status_code == 404 and response.json()["detail"]["code"] == "told-not-found"


# --- one search over the person's own words -----------------------------------------------


async def test_one_search_reads_everything_the_person_wrote(api_client, roles, db_session):
    first, second = roles
    await api_client.put(f"/api/jobs/{first}/pursuit", json={"stage": "researching", "notes": "Audit: I carried it alone."})
    await api_client.post(f"/api/jobs/{first}/pursuit/comments", json={"body": "The audit had two findings."})
    await api_client.put(f"/api/jobs/{second}/feedback", json={"verdict": "dismissed", "reason_text": "Too much audit work"})
    pursuit = await db_session.scalar(select(Pursuit.id).where(Pursuit.job_id == first))
    db_session.add_all([
        PursuitInterview(pursuit_id=pursuit, position=1, label="Hiring manager", notes="Asked about the ISO audit in 2024."),
        PickBrief(version=1, status="active", made_by="person", body={
            "rules": [{"id": "r1", "text": "No audit firms"}], "tradeoffs": [{"id": "t1", "text": "Less audit over more pay"}], "pulls": [{"id": "p1", "text": "Likes audit tooling", "source": "inferred"}],
        }),
    ])
    await db_session.commit()
    await _save(api_client, {"words": "I passed an ISO 27001 audit", "topic": "audit"})

    found = await _find(api_client, "audit")
    assert {(item["source"], item["by"]) for item in found} == {
        ("told", "person"), ("role_notes", "either"), ("comment", "person"), ("dismissal", "person"),
        ("interview_notes", "person"), ("brief", "person"), ("brief", "assistant"), ("brief", "either"),
    }
    assert {item["source"] for item in found} == set(told_search.SOURCES)
    assert {item["source"] for item in found if item["at_exact"]} == {"told", "comment", "dismissal"}
    assert await _find(api_client, "kubernetes") == []
    assert {item["source"] for item in await _find(api_client, "audit", source=["comment", "told"])} == {"comment", "told"}
    on_first = await _find(api_client, "audit", opportunity_id=first)
    assert {item["source"] for item in on_first} == {"role_notes", "comment", "interview_notes"}
    assert await _find(api_client, "audit", since=(NOW + timedelta(days=2)).date().isoformat()) == []


async def test_a_long_note_answers_with_the_part_that_fits(api_client, roles):
    filler = "We spoke about the weather and the office for a while. " * 30
    await api_client.put(f"/api/jobs/{roles[0]}/pursuit", json={"stage": "researching", "notes": f"{filler}\nI closed the phishing incident in six hours.\n{filler}"})
    (found,) = await _find(api_client, "phishing incident")
    assert "six hours" in found["words"] and len(found["words"]) <= told_search.PASSAGE and found["cut"] is True


async def test_an_entry_corrected_many_times_still_fits_its_page(api_client, roles):
    (ref,) = [saved["ref"] for saved in await _save(api_client, {"words": f"0 {'é' * 590}", "topic": "history"})]
    for at in range(1, 9):
        (saved,) = await _save(api_client, {"words": f"{at} {'é' * 590}", "topic": "history", "replaces": [ref]})
        ref = saved["ref"]
    response = await api_client.get(f"{PREFIX}/told", params={"limit": 1})
    (found,) = response.json()["data"]["items"]
    assert len(response.text.encode()) < PAGE_BYTES
    # The newest of them, in order, and the number of the rest.
    assert [older[0] for older in found["earlier"]] == ["7", "6"] and found["earlier_left_out"] == 6


async def test_wordings_that_json_spells_longer_are_counted_as_it_spells_them(api_client, roles):
    odd = "\x01" * 590
    (saved,) = await _save(api_client, {"words": f"0 {odd}", "topic": "history", "asked": odd[:400]})
    for at in range(1, 4):
        (saved,) = await _save(api_client, {"words": f"{at} {odd}", "topic": "history", "asked": odd[:400], "replaces": [saved["ref"]]})
    response = await api_client.get(f"{PREFIX}/told", params={"limit": 1})
    (found,) = response.json()["data"]["items"]
    assert len(json.dumps(found, ensure_ascii=False).encode()) <= PAGE_BYTES
    assert (found["words"][0], len(found["earlier"]) + found["earlier_left_out"]) == ("3", 3)


async def test_a_list_is_read_page_by_page_and_once(api_client, roles):
    for batch in range(2):
        await _save(api_client, *({"words": f"Fact {batch * 20 + at} of my work", "topic": "history"} for at in range(20)))
    seen, cursor = [], None
    while True:
        page = (await api_client.get(f"{PREFIX}/told", params={"limit": 15, **({"cursor": cursor} if cursor else {})})).json()
        assert page["data"]["total"] == 40
        seen += [item["words"] for item in page["data"]["items"]]
        cursor = page["meta"]["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 40 == len(set(seen)) and seen[0] == "Fact 39 of my work"


# --- who may read and change it -----------------------------------------------------------


@pytest.mark.parametrize("withheld", ("private_pursuit", "candidate"))
async def test_without_both_shared_no_assistant_reads_or_writes_it(api_client, roles, db_session, withheld):
    (saved,) = await _save(api_client, {"words": f"I worked at {MARK}", "topic": "history"})
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories={withheld: "not_shared"}))
    await db_session.commit()
    for answer in (
        await api_client.get(f"{PREFIX}/told"), await api_client.get(f"{PREFIX}/pursuits/{roles[1]}/cv-notes"),
        await api_client.post(f"{PREFIX}/told", json={"entries": [TEAM]}, headers=_key()), await _forget(api_client, saved["ref"]),
    ):
        assert answer.json()["error"]["code"] == "category_disabled" and MARK not in answer.text, answer.text
    assert [item["words"] for item in await _told(api_client)] == [f"I worked at {MARK}"], "the person reads it all the same"


async def test_postings_not_shared_leave_the_role_out_of_what_was_said_on_it(api_client, roles, db_session):
    first, second = roles
    await _save(api_client, {**TEAM, "opportunity_id": first})
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, categories={"public_posting": "not_shared"}))
    await db_session.commit()
    (found,), (before,) = await _find(api_client), (await _notes(api_client, second))["told_before"]
    assert found["role"] == before["role"] == {"opportunity_id": first}
    assert found["words"] == before["words"] == TEAM["words"]


async def test_holding_back_findings_stops_saving_and_forgetting_not_reading(api_client, roles, db_session):
    (saved,) = await _save(api_client, TEAM)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True, groups={"keeping_findings": "off"}))
    await db_session.commit()
    for refused in (
        await api_client.post(f"{PREFIX}/told", json={"entries": [LAYOFF]}, headers=_key()), await _forget(api_client, saved["ref"]),
    ):
        assert refused.json()["error"]["code"] == "writes_disabled", refused.text
    assert [item["words"] for item in await _find(api_client)] == [TEAM["words"]]


async def test_activity_counts_what_was_kept_and_repeats_none_of_it(api_client, roles, db_session):
    saved = await _save(api_client, {"words": f"I worked at {MARK}", "topic": MARK, "asked": MARK}, LAYOFF)
    await _save(api_client, LAYOFF, TEAM)
    await _forget(api_client, saved[0]["ref"])
    rows = list(await db_session.scalars(select(AgentActivity).where(AgentActivity.kind == "change").order_by(AgentActivity.id)))
    assert [(row.subject, row.summary) for row in rows] == [
        ({"topic": "told.kept", "count": 2}, "Kept 2 things you told it"), ({"topic": "told.kept", "count": 1}, "Kept 1 thing you told it"),
        ({"topic": "told.forgotten", "count": 1}, "Forgot 1 thing you told it"),
    ]
    receipts = list(await db_session.scalars(select(CommandReceipt)))
    assert len(receipts) == 3 and MARK not in str([receipt.result for receipt in receipts])


# --- removing the CV and preferences ------------------------------------------------------


@pytest.mark.parametrize("with_told", (False, True))
async def test_removing_the_cv_takes_what_was_told_only_when_asked(api_client, roles, db_session, with_told):
    await _save(api_client, TEAM, LAYOFF)
    removed = await api_client.delete("/api/picks/setup", params={"with_told": with_told} if with_told else {})
    assert removed.status_code == 200 and removed.json()["told"] == (2 if with_told else 0)
    assert len(await _told(api_client)) == (0 if with_told else 2)


async def test_removing_the_cv_takes_what_was_said_in_first_setup(api_client, roles, db_session):
    said = await api_client.patch(
        f"{PREFIX}/radar/setup/draft", json={"said_about": "rules", "said": f"Never {MARK} again", "pay_floor_declined": True}, headers=_key())
    assert said.status_code == 200, said.text
    assert await _holding(db_session, MARK) == {"app_settings"}
    await api_client.delete("/api/picks/setup")
    assert await _holding(db_session, MARK) == set()
    assert (await first_setup.read(db_session)).pay_floor is not None, "the answers that set the Board stay"


# --- the migration ------------------------------------------------------------------------


async def test_what_the_notes_hold_is_carried_over_once_and_going_back_refuses(api_client, roles, db_session):
    spec = importlib.util.spec_from_file_location("told_migration", MIGRATION)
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
    pursuits = {job: own for own, job in await db_session.execute(select(Pursuit.id, Pursuit.job_id))}
    for role, lines, day in ((roles[0], ["I led twelve", "I can start in May"], 9), (roles[1], ["i led  TWELVE."], 2)):
        db_session.add(PursuitCvNotes(
            pursuit_id=pursuits[role], revision=1, about_draft=False, open_questions=[], told=lines, points=[],
            quotes_checked=False, saved_at=NOW - timedelta(days=day)))
    await db_session.commit()
    await run("upgrade")

    assert [(item["words"], item["told_at_exact"], item["role"]["company"]) for item in await _told(api_client)] == [
        ("i led  TWELVE.", False, "globex"), ("I can start in May", False, "acme"),
    ], "one answer on two roles is one entry, under its newest day"
    assert await db_session.scalar(select(PursuitCvNotes.told).where(PursuitCvNotes.pursuit_id == pursuits[roles[0]])) == [
        "I led twelve", "I can start in May"], "the notes keep theirs"
    with pytest.raises(RuntimeError, match="2 things"):
        await run("downgrade")
    await db_session.rollback()
    assert len(list(await db_session.scalars(select(ToldEntry)))) == 2
