"""`db_session` starts every test where truncating every table would.

The reset skips tables a test never wrote and empties small ones without
TRUNCATE, so these hold it to the full TRUNCATE's result: empty tables,
restarted sequences, and no row a still-open session commits afterwards.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from tests.barriers import until_waiting
from tests.conftest import _TRUNCATE_FROM_BYTES, _owned_sequences, _reset, _with_referrers
from tracker.db.models import AppSetting, Base, ScrapeRun

pytestmark = pytest.mark.asyncio


async def _left_behind(conn) -> dict[str, object]:
    counts = (await conn.execute(text(" UNION ALL ".join(
        f"SELECT '{name}', count(*) FROM \"{name}\"" for name in Base.metadata.tables
    )))).all()
    moved = (await conn.execute(text(" UNION ALL ".join(
        f"SELECT '{name}', last_value FROM \"{name}\" WHERE is_called OR last_value <> {start}"
        for name, start in _owned_sequences.items()
    )))).all()
    return {**{name: count for name, count in counts if count}, **dict(moved)}


async def test_a_reset_leaves_every_table_empty_and_every_owned_sequence_restarted(db_session):
    assert "scrape_runs_id_seq" in _owned_sequences, "the sequences come from the real schema"
    db_session.add_all([AppSetting(key="planted", value={"n": 1}), ScrapeRun(status="running"), ScrapeRun(status="ok")])
    await db_session.commit()
    first = sorted((await db_session.scalars(text("SELECT id FROM scrape_runs"))).all())
    await db_session.execute(text("DELETE FROM scrape_runs WHERE id = :id"), {"id": first[-1]})
    # A sequence moved with no row left behind, and one set back without being called.
    sequences = [name for name in _owned_sequences if name != "scrape_runs_id_seq"]
    await db_session.execute(text(f"SELECT setval('\"{sequences[0]}\"', 41)"))
    await db_session.execute(text(f"SELECT setval('\"{sequences[1]}\"', 50, false)"))
    # A foreign key with no ON DELETE action: deleting the run before its delivery, one statement each, is refused.
    await db_session.execute(text("INSERT INTO pick_run (id, brief_version) VALUES ('run-1', 1)"))
    await db_session.execute(text("INSERT INTO pick_delivery (run_id, job_id, local_day) VALUES ('run-1', 7, '2026-01-02')"))
    await db_session.commit()

    async with db_session.bind.begin() as conn:
        assert set(await _left_behind(conn)) >= {
            "app_settings", "scrape_runs", "pick_run", "pick_delivery", "scrape_runs_id_seq", *sequences[:2],
        }
        files = await _relfilenodes(conn)
        await _reset(conn)
    async with db_session.bind.connect() as conn:
        assert await _left_behind(conn) == {}
        after = await _relfilenodes(conn)
    assert after["company_fact"] == files["company_fact"], "a table nobody wrote is left alone, so this checked the narrow reset"
    assert after["scrape_runs"] == files["scrape_runs"], "a small table is emptied in place, without new files"

    db_session.add(ScrapeRun(status="running"))
    await db_session.commit()
    assert (await db_session.scalars(text("SELECT id FROM scrape_runs"))).all() == [1]


async def test_a_table_past_the_limit_is_truncated_and_gives_its_space_back(db_session):
    # Enough rows, and their index, to pass the limit; DELETE would leave them all as dead space.
    await db_session.execute(text(
        "INSERT INTO app_settings (key, value) SELECT 'setting-' || n, '{}'::jsonb FROM generate_series(1, 20000) AS n"
    ))
    db_session.add(ScrapeRun(status="running"))
    await db_session.commit()

    async with db_session.bind.begin() as conn:
        assert await _size(conn, "app_settings") > _TRUNCATE_FROM_BYTES
        files = await _relfilenodes(conn)
        await _reset(conn)
    async with db_session.bind.connect() as conn:
        assert await _left_behind(conn) == {}
        assert await _size(conn, "app_settings") <= _TRUNCATE_FROM_BYTES
        after = await _relfilenodes(conn)
    assert after["app_settings"] != files["app_settings"]
    assert after["scrape_runs"] == files["scrape_runs"], "only the large table took new files"

    db_session.add(ScrapeRun(status="running"))
    await db_session.commit()
    assert (await db_session.scalars(text("SELECT id FROM scrape_runs"))).all() == [1]


async def test_a_table_being_emptied_takes_every_table_that_refers_to_it():
    # A writer can add a referring row after the probe found the referring table empty; the
    # DELETE has to take that table too or its foreign key refuses the statement.
    assert _with_referrers(["pick_run"], exclude=set()) == ["pick_run", "pick_delivery", "pick_verdict"]
    # At any depth: a skill's evidence refers to the skill, which refers to the job.
    closure = _with_referrers(["jobs"], exclude=set())
    assert {"job_skills", "job_skill_evidence", "pursuits", "pursuit_events"} <= set(closure)
    # A table already being truncated is left to TRUNCATE ... CASCADE.
    assert "job_skills" not in _with_referrers(["jobs"], exclude={"job_skills"})


async def test_a_reset_waits_for_a_session_that_has_not_committed_yet(db_session):
    """A row still uncommitted when the reset reads is invisible to it; the reset
    must not let that row survive into the next test."""
    engine = db_session.bind
    async with engine.connect() as writer, engine.connect() as resetter:
        await writer.execute(text("INSERT INTO app_settings (key, value) VALUES ('late', '{}'::jsonb)"))
        pid = (await resetter.execute(text("SELECT pg_backend_pid()"))).scalar()
        await resetter.commit()
        reset = asyncio.create_task(_reset_and_commit(resetter))
        await until_waiting(engine, reset, pid=pid)
        assert not reset.done(), "the reset waits on the writer's lock instead of reading past it"
        await writer.commit()
        # A bound, not a budget: the claims are that the reset waited and then left nothing. Truncating every table
        # and committing it can take longer than ten seconds on a runner loaded by the whole suite.
        await asyncio.wait_for(reset, 60)
    async with engine.connect() as conn:
        assert await _left_behind(conn) == {}


async def _relfilenodes(conn) -> dict[str, int]:
    rows = await conn.execute(text(
        "SELECT relname, relfilenode FROM pg_class WHERE relname IN ('company_fact', 'scrape_runs', 'app_settings')"
    ))
    return dict(rows.all())


async def _size(conn, table: str) -> int:
    return (await conn.execute(text("SELECT pg_total_relation_size(CAST(:t AS regclass))"), {"t": table})).scalar()


async def _reset_and_commit(conn) -> None:
    async with conn.begin():
        await _reset(conn)
