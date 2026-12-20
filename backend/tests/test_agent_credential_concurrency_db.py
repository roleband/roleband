"""Two registrations from one assistant app at once.

An app holds at most one active and one pending credential
(`uq_agent_credential_live`). `register` decides active or pending from what
the app already holds, and a pending one stands in for an older pending one,
so two registrations that both read before either writes would both choose
the same state, and the second would fail on the index. Each registration
takes the app's lock before it reads, so the second waits for the first and
then reads what it wrote.

Each test holds the first registration's transaction open, starts the second
beside it, waits until Postgres reports it queued, then commits the first.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tracker.agents.credentials import register
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.db.models import AgentCredential

pytestmark = pytest.mark.asyncio

APP = "claude-code"


def _made() -> tuple[str, str]:
    """A credential's id and secret hash, as the command makes them."""
    return secrets.token_hex(16), hashlib.sha256(secrets.token_hex(32).encode()).hexdigest()


async def _race(db_session) -> tuple[str, str, object]:
    """Register two credentials for `APP` at once; answer both ids and the
    second's outcome, an exception kept."""
    workspace = await ensure_workspace_id(db_session)
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    (first_id, first_hash), (second_id, second_hash) = _made(), _made()

    async def second() -> object:
        async with factory() as session:
            state = await register(session, workspace, APP, second_id, second_hash)
            await session.commit()
            return state

    async with factory() as first:
        await register(first, workspace, APP, first_id, first_hash)
        racing = asyncio.create_task(second())
        await until_waiting(db_session.bind, racing)
        queued = not racing.done()
        await first.commit()
    (outcome,) = await asyncio.gather(racing, return_exceptions=True)
    assert queued, "the second registration waits for the app's lock"
    return first_id, second_id, outcome


async def _states(db_session) -> dict[str, str]:
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as session:
        rows = await session.execute(select(AgentCredential.id, AgentCredential.state).where(AgentCredential.app == APP))
        return {credential: state for credential, state in rows}


async def test_two_first_registrations_make_one_active_and_one_pending(db_session):
    first, second, outcome = await _race(db_session)

    assert outcome == "pending", outcome
    assert await _states(db_session) == {first: "active", second: "pending"}


async def test_two_later_registrations_leave_the_newer_pending_and_the_older_revoked(db_session):
    workspace = await ensure_workspace_id(db_session)
    held, held_hash = _made()
    await register(db_session, workspace, APP, held, held_hash)
    await db_session.commit()

    first, second, outcome = await _race(db_session)

    assert outcome == "pending", outcome
    assert await _states(db_session) == {held: "active", first: "revoked", second: "pending"}
