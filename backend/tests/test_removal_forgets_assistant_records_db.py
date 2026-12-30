"""What a person removes from an application leaves no copy in an assistant's
records: deleting a step, deleting a round, or clearing the notes takes that
role's receipts and Activity rows that hold it, and leaves every other role's.

A row written before Activity named its role is found through its write's
receipt, so each test strips the role from the subjects first."""

from __future__ import annotations

from typing import Any, NamedTuple

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.factories import add_pursuit, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import AgentActivity, CommandReceipt

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

_keys = iter(range(1, 10_000))


def _key() -> dict[str, str]:
    return {IDEMPOTENCY_KEY_HEADER: "idk_" + f"{next(_keys):032x}"}


@pytest_asyncio.fixture
async def roles(db_session, api_client, scratch_scope) -> dict[str, int]:
    """Two applications under way, Acme's and Globex's, with assistants let in."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    acme, globex = make_job("a1", company="acme"), make_job("g1", company="globex")
    db_session.add_all([acme, globex])
    await db_session.flush()
    for job in (acme, globex):
        await add_pursuit(db_session, job.id, stage="applied")
    await db_session.commit()
    return {"acme": acme.id, "globex": globex.id}


async def _revision(api_client, job_id: int) -> int:
    response = await api_client.get(f"{PREFIX}/pursuits/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()["data"]["revision"]


async def _write(api_client, method: str, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = await api_client.request(method, f"{PREFIX}{path}", json=body, headers=_key())
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _add_step(api_client, job_id: int, text: str) -> None:
    await _write(api_client, "POST", f"/pursuits/{job_id}/steps", {"if_revision": await _revision(api_client, job_id), "text": text})


async def _set_notes(api_client, job_id: int, notes: str) -> None:
    await _write(api_client, "PATCH", f"/pursuits/{job_id}", {"if_revision": await _revision(api_client, job_id), "notes": notes})


async def _strip_roles(db_session, *names: str) -> None:
    """Drop `names` (the role, by default) from every row's subject, as rows
    written before they were named carry neither."""
    gone = set(names or ("opportunity_id",))
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        for row in await session.scalars(select(AgentActivity)):
            row.subject = {key: value for key, value in row.subject.items() if key not in gone}
        await session.commit()


class Kept(NamedTuple):
    """Each store as one text to search: a copy kept in one never stands in
    for a copy the other lost."""

    receipts: str
    activity: str

    def __contains__(self, text: object) -> bool:
        return isinstance(text, str) and (text in self.receipts or text in self.activity)


async def _kept(db_session) -> Kept:
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as session:
        receipts = (await session.scalars(select(CommandReceipt.result))).all()
        rows = (await session.execute(select(AgentActivity.summary, AgentActivity.subject, AgentActivity.changes))).all()
    return Kept(repr(receipts), repr([tuple(row) for row in rows]))


async def _edit_step(api_client, job_id: int, step_id: int, text: str) -> None:
    await _write(api_client, "PATCH", f"/pursuits/{job_id}/steps/{step_id}", {
        "if_revision": await _revision(api_client, job_id), "text": text,
    })


async def _steps(api_client, job_id: int) -> list[dict[str, Any]]:
    response = await api_client.get(f"{PREFIX}/pursuits/{job_id}")
    assert response.status_code == 200, response.text
    return response.json()["data"]["steps"]


@pytest.mark.parametrize("named", [("opportunity_id",), ("opportunity_id", "step_id")], ids=["by-id", "by-words"])
async def test_deleting_a_step_takes_its_words_from_the_assistants_records_and_no_other_steps(
    api_client, roles, db_session, named,
):
    acme, globex = roles["acme"], roles["globex"]
    await _add_step(api_client, acme, "Send Sam the private portfolio")
    await _add_step(api_client, acme, "Book the flight")
    await _add_step(api_client, globex, "Ask Globex about the team")
    await _set_notes(api_client, acme, "Recruiter says the budget is tight")
    await _strip_roles(db_session, *named)
    assert "Send Sam the private portfolio" in await _kept(db_session)

    step = next(step for step in await _steps(api_client, acme) if step["text"] == "Send Sam the private portfolio")
    response = await api_client.delete(f"/api/jobs/{acme}/pursuit/steps/{step['id']}")
    assert response.status_code == 200, response.text

    kept = await _kept(db_session)
    assert "Send Sam the private portfolio" not in kept
    # The role's other step and the other role's step keep their rows, and the
    # notes change, which never named the step, keeps its row; the other role
    # keeps its answers too.
    assert "Book the flight" in kept.activity
    assert "Ask Globex about the team" in kept.activity and "Ask Globex about the team" in kept.receipts
    assert "Recruiter says the budget is tight" in kept.activity


async def test_deleting_a_renamed_step_takes_every_wording_it_had_from_rows_that_name_no_step(
    api_client, roles, db_session,
):
    acme = roles["acme"]
    await _add_step(api_client, acme, "Send Sam the private portfolio")
    await _add_step(api_client, acme, "Book the flight")
    step = next(step for step in await _steps(api_client, acme) if step["text"] == "Send Sam the private portfolio")
    await _edit_step(api_client, acme, step["id"], "Send Sam the deck")
    await _edit_step(api_client, acme, step["id"], "Prepare slides")
    await _strip_roles(db_session, "opportunity_id", "step_id")

    response = await api_client.delete(f"/api/jobs/{acme}/pursuit/steps/{step['id']}")
    assert response.status_code == 200, response.text

    kept = await _kept(db_session)
    for wording in ("Send Sam the private portfolio", "Send Sam the deck", "Prepare slides"):
        assert wording not in kept, wording
    assert "Book the flight" in kept.activity


@pytest.mark.parametrize("first", ["step", "round"])
async def test_a_row_a_removal_keeps_is_still_found_by_the_next_removal_on_the_role(
    api_client, roles, db_session, first,
):
    acme = roles["acme"]
    await _set_notes(api_client, acme, "Recruiter says the budget is tight")
    await _add_step(api_client, acme, "Book the flight")
    await _strip_roles(db_session)

    # A removal that keeps the notes' row deletes the receipt it was found by.
    if first == "step":
        [step] = await _steps(api_client, acme)
        removed = await api_client.delete(f"/api/jobs/{acme}/pursuit/steps/{step['id']}")
    else:
        added = await api_client.post(f"/api/jobs/{acme}/pursuit/interviews", json={"label": "Panel"})
        assert added.status_code == 200, added.text
        removed = await api_client.delete(f"/api/jobs/{acme}/pursuit/interviews/{added.json()['interview']['id']}")
    assert removed.status_code == 200, removed.text
    assert "Recruiter says the budget is tight" in (await _kept(db_session)).activity

    cleared = await api_client.put(f"/api/jobs/{acme}/pursuit", json={"notes": None})
    assert cleared.status_code == 200, cleared.text
    assert "Recruiter says the budget is tight" not in await _kept(db_session)


@pytest.mark.parametrize("how", ["deleted", "undone with its move"])
async def test_a_round_gone_takes_what_an_assistant_proposed_for_the_role(api_client, roles, db_session, how):
    acme, globex = roles["acme"], roles["globex"]
    for job, link in ((acme, "https://meet.example.com/acme-secret"), (globex, "https://meet.example.com/globex-room")):
        await _write(api_client, "POST", f"/pursuits/{job}/proposals", {
            "kind": "round_add", "message_id": f"<{job}@mail.example.com>",
            "round": {"label": "Panel", "link": link},
        })
    await _strip_roles(db_session)
    if how == "deleted":
        response = await api_client.post(f"/api/jobs/{acme}/pursuit/interviews", json={"label": "Panel"})
    else:
        response = await api_client.put(
            f"/api/jobs/{acme}/pursuit", json={"stage": "interviewing", "interview": {"label": "Panel"}}
        )
    assert response.status_code == 200, response.text
    assert "acme-secret" in await _kept(db_session)

    if how == "deleted":
        response = await api_client.delete(f"/api/jobs/{acme}/pursuit/interviews/{response.json()['interview']['id']}")
    else:
        response = await api_client.post(f"/api/jobs/{acme}/pursuit/moves/{response.json()['move_id']}/undo")
    assert response.status_code == 200, response.text

    kept = await _kept(db_session)
    assert "acme-secret" not in kept
    assert "globex-room" in kept.receipts


@pytest.mark.parametrize("cleared_with", [
    {"notes": "", "notes_was": "Recruiter says the budget is tight"},
    # A client that does not say what it started from clears them too.
    {"notes": None},
])
async def test_clearing_the_notes_takes_them_from_the_assistants_records_and_a_stage_move_takes_nothing(
    api_client, roles, db_session, cleared_with,
):
    acme, globex = roles["acme"], roles["globex"]
    await _set_notes(api_client, acme, "Recruiter says the budget is tight")
    await _set_notes(api_client, globex, "Globex pays in arrears")
    await _strip_roles(db_session)

    moved = await api_client.put(f"/api/jobs/{acme}/pursuit", json={"stage": "interviewing"})
    assert moved.status_code == 200, moved.text
    kept = await _kept(db_session)
    assert "Recruiter says the budget is tight" in kept.activity, "a change that removes nothing forgets nothing"
    assert "Recruiter says the budget is tight" in kept.receipts, "a change that removes nothing forgets nothing"
    kept_notes = await api_client.put(f"/api/jobs/{acme}/pursuit", json={"notes": "Recruiter says the budget is tight"})
    assert kept_notes.status_code == 200, kept_notes.text
    kept = await _kept(db_session)
    assert "Recruiter says the budget is tight" in kept.activity, "notes written, not cleared, forget nothing"
    assert "Recruiter says the budget is tight" in kept.receipts, "notes written, not cleared, forget nothing"

    cleared = await api_client.put(f"/api/jobs/{acme}/pursuit", json=cleared_with)
    assert cleared.status_code == 200, cleared.text

    kept = await _kept(db_session)
    assert "Recruiter says the budget is tight" not in kept
    assert "Globex pays in arrears" in kept.activity and "Globex pays in arrears" in kept.receipts
