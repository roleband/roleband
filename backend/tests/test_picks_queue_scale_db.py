"""The Top picks queue and its arrivals are counted in one pass over the postings, whatever the statistics say.

The count runs whenever the routine's standing is read. Written as a comparison
of postings with postings, it is left to the planner to notice that few share a
duplicate stack or have a verdict, and where the planner expects a single
candidate it pairs every open posting with every other: right, and quadratic.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text

from tests.factories import make_company, make_job
from tracker.db.models import JobLineage, JobPlaceSet, JobPlaceSetMember, PickRun, PickVerdict
from tracker.picks import queue
from tracker.picks import scope as picks_scope
from tracker.picks.brief import BriefBody
from tracker.platform.database_presets import SMALL

NOW = datetime(2026, 6, 1, 12, tzinfo=UTC)
#: Pairs of a role and its repost: the feed admits both, and the repost stands in.
STACKS = 600
ALONE = 1200
#: Roles listed at two places each: the feed shows each once.
PLACED = 500
#: Of the postings alone, and of the stacks through their older posting.
JUDGED_ALONE, JUDGED_STACKS = 900, 100
POSTINGS = ALONE + 2 * STACKS + 2 * PLACED
TABLES = "jobs, job_lineage, job_place_set, job_place_set_member, job_feedback, favorites, pursuits, pick_verdict"


async def _seed(db_session) -> None:
    def job(req_id: str, **over: Any):
        return make_job(req_id, content_hash=f"h-{req_id}", first_seen=NOW - timedelta(days=2), **over)

    alone = [job(f"alone-{i}") for i in range(ALONE)]
    first = [job(f"first-{i}") for i in range(STACKS)]
    db_session.add_all([make_company("google", "Google"), *alone, *first])
    await db_session.flush()
    lineages = [JobLineage(company="google", root_job_id=one.id, size=2, first_seen=NOW, last_seen=NOW) for one in first]
    db_session.add_all(lineages)
    await db_session.flush()
    for one, lineage in zip(first, lineages, strict=True):
        one.lineage_id, one.lineage_seq, one.lineage_role = lineage.id, 1, "original"
    db_session.add_all(
        job(f"again-{i}", lineage_id=lineage.id, lineage_seq=2, lineage_role="repost")
        for i, lineage in enumerate(lineages)
    )
    sets = [
        JobPlaceSet(company="google", title=f"role {i}", text_hash=f"{i:032d}", size=2, places=[], rule_version="t1")
        for i in range(PLACED)
    ]
    placed = [[job(f"placed-{i}-{place}") for place in ("a", "b")] for i in range(PLACED)]
    db_session.add_all([*sets, *(one for pair in placed for one in pair)])
    await db_session.flush()
    db_session.add_all(
        JobPlaceSetMember(job_id=one.id, set_id=place_set.id, status="auto")
        for place_set, pair in zip(sets, placed, strict=True) for one in pair
    )
    db_session.add(PickRun(id="run", host="claude-code", brief_version=1, started_at=NOW, model="m"))
    await db_session.flush()
    db_session.add_all(
        PickVerdict(job_id=one.id, content_hash=one.content_hash, brief_version=1, verdict="near_miss", run_id="run")
        for one in [*alone[:JUDGED_ALONE], *first[:JUDGED_STACKS]]
    )
    await db_session.commit()


def _rows_handled(node: dict) -> float:
    """Rows a whole `EXPLAIN (ANALYZE)` run looked at: each node's, returned or
    dropped, on every loop. A join's dropped pairs count, so rows held in memory
    and compared again for each posting are not mistaken for one read."""
    dropped = sum(value for name, value in node.items() if name.startswith("Rows Removed by"))
    return (node["Actual Rows"] + dropped) * node["Actual Loops"] + sum(map(_rows_handled, node.get("Plans", [])))


def test_a_pair_a_join_drops_counts_as_a_row_handled():
    held = {"Node Type": "Materialize", "Actual Rows": 100, "Actual Loops": 100}
    join = {"Node Type": "Nested Loop", "Actual Rows": 1, "Rows Removed by Join Filter": 9999, "Actual Loops": 1}
    assert _rows_handled({**join, "Plans": [held]}) == 20_000


async def _take_statistics(db_session, tables: str = TABLES) -> None:
    await db_session.execute(text(f"ANALYZE {tables}"))
    await db_session.commit()


async def _count_as_empty(db_session) -> None:
    """Emptied by DELETE, the tables keep their pages: from then on the planner
    takes each for a row or so, whatever it comes to hold."""
    await _seed(db_session)
    await db_session.execute(text("UPDATE jobs SET lineage_id = NULL"))
    for table in [*reversed(TABLES.split(", ")), "pick_run", "tracked_company"]:
        await db_session.execute(text(f"DELETE FROM {table}"))
    await _take_statistics(db_session)
    db_session.expunge_all()


async def _handled_per_posting(db_session, read: Awaitable[Any]) -> tuple[Any, float]:
    """What `read` answers, and the rows its last statement handles for each posting."""
    # The planner setting the app starts its database with, for this transaction.
    await db_session.execute(text(f"SET LOCAL random_page_cost = {SMALL.settings['random_page_cost']}"))
    sent: list[tuple[str, Any]] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        sent.append((statement, parameters))

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        answer = await read
    finally:
        event.remove(engine, "before_cursor_execute", record)
    statement, parameters = sent[-1]
    connection = await db_session.connection()
    plan = await connection.exec_driver_sql(f"EXPLAIN (ANALYZE, FORMAT JSON) {statement}", parameters)
    return answer, _rows_handled(plan.scalar_one()[0]["Plan"]) / POSTINGS


#: The rows a read may handle for each posting: it passes through a few steps of
#: the plan. The room is for a plan that reads by bitmap, which Postgres may choose
#: once it has analysed some of the tables by itself: it also counts the index
#: entries of the rows `_count_as_empty` deleted. Every posting against every other
#: is POSTINGS, and even the stacks alone are hundreds.
A_FEW_STEPS = 40


@pytest.mark.asyncio
@pytest.mark.parametrize("statistics", ["counted_empty", "fresh", "before_the_verdicts"])
async def test_the_queue_is_counted_in_one_pass_whatever_the_statistics_say(db_session, scratch_scope, statistics):
    if statistics == "counted_empty":
        await _count_as_empty(db_session)
    await _seed(db_session)
    if statistics == "fresh":
        await _take_statistics(db_session)
    if statistics == "before_the_verdicts":  # the postings are counted, what was judged is not yet
        await _take_statistics(db_session, "jobs, job_place_set_member")

    own = replace(await picks_scope.board_scope(db_session), source="copied_from_board")
    filters = await queue.feed_filters(db_session, own)
    stmt = queue.candidates(filters, trial=False, active_version=1, now=NOW)
    counted, handled = await _handled_per_posting(db_session, queue.counts(db_session, stmt, BriefBody()))

    assert counted.waiting == ALONE - JUDGED_ALONE + STACKS - JUDGED_STACKS + PLACED
    assert handled <= A_FEW_STEPS


@pytest.mark.asyncio
@pytest.mark.parametrize("read", ["volume", "kept_since", "ruled_out_since"])
async def test_arrivals_are_counted_in_one_pass_when_the_tables_were_counted_empty(db_session, scratch_scope, read):
    await _count_as_empty(db_session)
    await _seed(db_session)
    # Every posting is at staff level, so the rule rules out each arrival: a repost is none.
    body = BriefBody.model_validate({"rules": [
        {"id": "r1", "text": "Principal or above", "check": {"form": "min_level", "level": "principal"}},
    ]})
    arrived, since = ALONE + STACKS + PLACED, NOW - timedelta(days=7)
    reads: dict[str, tuple[Callable[[], Awaitable[Any]], Callable[[Any], int], int]] = {
        "volume": (lambda: queue.volume(db_session, BriefBody(), now=NOW), lambda got: got.busiest_day, arrived),
        "kept_since": (lambda: queue.kept_since(db_session, BriefBody(), since), int, arrived),
        "ruled_out_since": (lambda: queue.ruled_out_since(db_session, body, since), lambda got: got.total, arrived),
    }
    ask, figure, expected = reads[read]

    answer, handled = await _handled_per_posting(db_session, ask())

    assert figure(answer) == expected
    assert handled <= A_FEW_STEPS
