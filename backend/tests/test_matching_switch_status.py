"""The shell learns that a matching-model job runs from `/api/status`.

Settings is where a model switch is watched; everywhere else, the status poll
the shell already makes says one is running. It must cost that poll no corpus
count and take no lock: a probe that acquired the re-embed lock, even for an
instant, could make a starting embedder's own attempt fail.

The lock itself is the embedder's for as long as it runs, and costs the rest of
the database nothing.

Real Postgres.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.barriers import lock_holders
from tests.ops_contract_seed import pin_ops_environment
from tracker.config import get_settings
from tracker.platform.locks import advisory_lock_held, advisory_unlock, try_advisory_lock
from tracker.semantic import backfill, matching, provision

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

KEY = get_settings().reembed_lock_key


def _other(db_session) -> AsyncSession:
    return async_sessionmaker(db_session.bind, expire_on_commit=False)()


async def test_the_probe_sees_a_lock_held_elsewhere_and_takes_nothing(db_session):
    async with _other(db_session) as holder, _other(db_session) as embedder:
        assert not await advisory_lock_held(db_session, KEY)
        assert await try_advisory_lock(holder, KEY)
        try:
            assert await advisory_lock_held(db_session, KEY)
            assert not await advisory_lock_held(db_session, KEY + 1), "another key is another lock"
        finally:
            await advisory_unlock(holder, KEY)
        assert not await advisory_lock_held(db_session, KEY)
        # Probing left the lock free for whoever starts next.
        assert await try_advisory_lock(embedder, KEY)
        await advisory_unlock(embedder, KEY)


async def test_an_embedder_keeps_its_lock_to_its_end_and_holds_back_no_vacuum(db_session, scratch_scope, monkeypatch):
    """The lock outlives every commit the work makes, on a connection with no
    transaction open: one left open keeps each row version the work replaces.
    A lock taken on a session that then commits fails here too: the connection
    goes back to the pool, and the unlock at the end runs on another."""
    held: list[tuple[str, str | None]] = []

    async def work(**_choices):
        for _ in range(2):
            async with scratch_scope() as session:
                await session.execute(text("SELECT 1"))
        held.extend(await lock_holders(db_session.bind, KEY))
        raise RuntimeError("the weights never arrived")

    monkeypatch.setattr(backfill, "_run_locked", work)
    with pytest.raises(RuntimeError, match="weights never arrived"):
        await backfill.run(open_only=False, refresh=False)

    assert held == [("idle", None)]
    assert not await advisory_lock_held(db_session, KEY), "the embedder is gone, its lock is not"


async def test_an_embedder_cancelled_as_its_session_closes_leaves_no_lock(db_session, scratch_scope, monkeypatch):
    """Closing a session awaits, so a cancel can land there. A lock whose release
    starts only after that is left held, and every later embedder is refused."""
    @asynccontextmanager
    async def cancelled_as_it_closes():
        async with scratch_scope() as session:
            yield session
        raise asyncio.CancelledError

    monkeypatch.setattr(backfill, "session_scope", cancelled_as_it_closes)
    monkeypatch.setattr(backfill, "_run_locked", AsyncMock(return_value={}))
    # Kept to the end: the error's traceback holds the frame, and with it the
    # connection, which would otherwise be collected and take its lock along.
    with pytest.raises(asyncio.CancelledError) as cancelled:
        await backfill.run(open_only=False, refresh=False)
    assert not await advisory_lock_held(db_session, KEY), "the embedder is gone, its lock is not"
    del cancelled


async def test_a_second_embedder_is_refused_by_the_lock_not_by_a_pid_file(db_session, scratch_scope, monkeypatch):
    """`_job_running` only validates a PID the API itself recorded, so a
    hand-run `python -m tracker.semantic.backfill` (the command the module
    documents) is invisible to it, and the API would start a second embedder
    over the same rows while reporting "not re-embedding". The guard is the
    advisory lock the backfill holds, which every embedder takes."""
    worked: list[dict] = []

    async def work(**choices):
        worked.append(choices)
        return {}

    monkeypatch.setattr(backfill, "_run_locked", work)
    async with _other(db_session) as holder:
        assert await try_advisory_lock(holder, KEY)
        try:
            with pytest.raises(backfill.AlreadyEmbedding):
                await backfill.run(open_only=False, refresh=True)
            assert await backfill.is_running(db_session)
        finally:
            await advisory_unlock(holder, KEY)
    assert worked == []

    assert not await backfill.is_running(db_session)
    await backfill.run(open_only=False, refresh=True)
    assert len(worked) == 1


def _weights(monkeypatch, status: str) -> None:
    monkeypatch.setattr(provision, "resolve_tier", lambda: "int8")
    monkeypatch.setattr(provision, "provision_state", lambda _spec, tier: provision.ProvisionState(status, tier, 1, 2))


@pytest.mark.parametrize(("weights", "pid", "locked", "phase"), [
    ("downloading", False, False, "downloading"),
    ("ready", True, False, "converting"),
    ("ready", False, True, "converting"),
    ("ready", False, False, "none"),
    ("missing", False, False, "none"),
])
async def test_the_phase_is_read_from_the_weights_and_the_lock(db_session, monkeypatch, weights, pid, locked, phase):
    _weights(monkeypatch, weights)
    async with _other(db_session) as holder:
        if locked:
            assert await try_advisory_lock(holder, KEY)
        try:
            assert await matching.running_phase(db_session, requested=pid) == phase
        finally:
            if locked:
                await advisory_unlock(holder, KEY)


async def test_status_says_a_model_job_is_running(api_client, db_session, monkeypatch, tmp_path):
    pin_ops_environment(monkeypatch, tmp_path)
    _weights(monkeypatch, "downloading")
    body = (await api_client.get("/api/status")).json()
    assert body["matching_switch"] == "downloading"

    _weights(monkeypatch, "ready")
    async with _other(db_session) as holder:
        assert await try_advisory_lock(holder, KEY)
        try:
            assert (await api_client.get("/api/status")).json()["matching_switch"] == "converting"
        finally:
            await advisory_unlock(holder, KEY)
    assert (await api_client.get("/api/status")).json()["matching_switch"] == "none"
