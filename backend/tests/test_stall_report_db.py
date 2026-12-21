"""The watchdog's report reads the scratch database's sessions (`pytest_stall_report`).

A test stuck on Postgres shows only the event loop's poll in its own process; the report says
whether a session waits on a lock and which session holds it.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting

pytestmark = pytest.mark.asyncio

LOCK = text("SELECT pg_advisory_lock(424242)")
UNLOCK = text("SELECT pg_advisory_unlock(424242)")


async def _report(request) -> list[str]:
    # The watchdog calls the hook from a thread of its own while the event loop waits.
    reports = await asyncio.to_thread(request.config.hook.pytest_stall_report, item=request.node)
    return [line for report in reports for line in report]


async def test_the_report_names_the_session_waiting_on_a_lock_and_the_one_holding_it(db_session, request):
    factory = async_sessionmaker(db_session.bind)
    async with factory() as holder, factory() as waiter:
        await holder.execute(LOCK)
        holder_pid = await holder.scalar(text("SELECT pg_backend_pid()"))
        waiter_pid = await waiter.scalar(text("SELECT pg_backend_pid()"))

        before = await _report(request)
        assert not any(" Lock:" in line for line in before), before

        queued = asyncio.create_task(waiter.execute(LOCK))
        await until_waiting(db_session.bind, queued, pid=waiter_pid)
        during = await _report(request)
        await holder.execute(UNLOCK)
        await queued
        await waiter.execute(UNLOCK)

    waiting = [line for line in during if line.lstrip().startswith(f"{waiter_pid} ")]
    assert len(waiting) == 1, during
    assert " Lock:advisory " in waiting[0] and f"[{holder_pid}]" in waiting[0], during
    assert "pg_advisory_lock(424242)" in waiting[0], during
    holding = [line for line in during if line.lstrip().startswith(f"{holder_pid} ")]
    assert len(holding) == 1 and " idle in transaction " in holding[0], during
