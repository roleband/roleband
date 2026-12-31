"""A database state many tests start from, built once in a test process.

Building a workspace through the real persistence code takes most of a second, and a
file's tests all start from the same one. `built_once` builds it for the first test,
keeps a copy of its rows inside the scratch database, and gives each later test those
rows on its own empty schema. No test sees what another did to them: the copy is read,
never written.
"""

from __future__ import annotations

import copy
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import Base

#: Where the copies are kept. Not `public`: the tables there are the app's.
SCHEMA = "snapshots"
#: A workspace is dated from the moment it is built ("due in two days"), so an old copy is built again.
MAX_AGE = timedelta(minutes=5)
#: The longest name Postgres keeps whole.
_NAME_LIMIT = 63


@dataclass(frozen=True)
class _Snapshot:
    built_at: datetime
    result: Any
    #: The statements that put the rows and the sequences back.
    restore: tuple[str, ...]


_snapshots: dict[str, _Snapshot] = {}


def _still_current(built_at: datetime, now: datetime) -> bool:
    """Young, and built on today's date, in UTC and where the machine is."""
    return (
        now - built_at < MAX_AGE
        and built_at.date() == now.date()
        and built_at.astimezone().date() == now.astimezone().date()
    )


async def built_once[T](session: AsyncSession, name: str, build: Callable[[], Awaitable[T]]) -> T:
    """Leave the database as `build` leaves it, committed, and return what it returned.

    The session's database must be empty, as `db_session` gives it. `name` is the
    workspace's own in the whole suite. `build` may write through other sessions, as an
    API call does. What it does outside the database is not repeated, so a patch or a
    file belongs in the fixture around it. A read without ORDER BY may return the rows in
    another order each time."""
    now = datetime.now(UTC)
    held = _snapshots.get(name)
    if held is not None and _still_current(held.built_at, now):
        for statement in held.restore:
            await session.execute(text(statement))
        await session.commit()
        return copy.deepcopy(held.result)
    result = await build()
    await session.commit()
    restore = await _take(session, name)
    await session.commit()
    # A later test's session starts with nothing loaded; so does this one.
    session.expunge_all()
    _snapshots[name] = _Snapshot(now, copy.deepcopy(result), restore)
    return result


async def _take(session: AsyncSession, name: str) -> tuple[str, ...]:
    """Copy every row the app's tables hold; the statements that put them back."""
    tables = Base.metadata.tables
    held = (await session.execute(text(" UNION ALL ".join(
        f"(SELECT '{table}' FROM public.\"{table}\" LIMIT 1)" for table in tables
    )))).scalars().all()
    await session.execute(text(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}"))
    inserts = []
    for table in held:
        kept = f"{name}__{table}"
        assert len(kept) <= _NAME_LIMIT, f"{kept}: a shorter workspace name is needed"
        await session.execute(text(f'DROP TABLE IF EXISTS {SCHEMA}."{kept}"'))
        await session.execute(text(f'CREATE UNLOGGED TABLE {SCHEMA}."{kept}" AS TABLE public."{table}"'))
        columns = ", ".join(f'"{column.name}"' for column in tables[table].columns if column.computed is None)
        inserts.append(f'INSERT INTO public."{table}" ({columns}) SELECT {columns} FROM {SCHEMA}."{kept}"')
    statements = []
    if inserts:
        # One statement: a foreign key is checked when the whole of it ends, so the
        # tables need no order.
        *first, last = inserts
        steps = ", ".join(f"t{index} AS ({insert})" for index, insert in enumerate(first))
        statements.append(f"WITH {steps} {last}" if first else last)
    moved = (await session.execute(text(
        "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = 'public' AND last_value IS NOT NULL"
    ))).all()
    if moved:
        statements.append("SELECT " + ", ".join(
            f"setval('public.\"{sequence}\"', {value})" for sequence, value in moved
        ))
    return tuple(statements)
