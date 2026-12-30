"""When a step that keeps failing is worth a row in the feed, and which steps count.

`test_pipeline_lifecycle.py` proves the whole path through real scans; here are
the cases that must stay silent, on the state rows the steps record.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from tracker.config import get_settings
from tracker.db.models import DerivationState, Notification
from tracker.notifications.failing_steps import (
    RINGS_AFTER_DAYS,
    FailingStep,
    classify_failing_steps,
    reconcile_failing_steps,
    rings,
)
from tracker.platform.util import HEADLINE_LENGTH
from tracker.workflows import post_passes
from tracker.workflows.post_passes import (
    FAILED_DAYS,
    FAILING_SINCE,
    PostPass,
    _record_derivation,
    failing_steps,
    run_scheduled_pass,
)

NOW = datetime(2026, 9, 27, 8, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _days_in_utc(monkeypatch):
    """A day of 24 hours, so moving a run back a day always lands on another."""
    monkeypatch.setattr(post_passes, "local_zone", lambda: UTC)


async def _nothing(ctx) -> None:
    return None


def _table(monkeypatch, *passes: PostPass) -> None:
    monkeypatch.setattr(post_passes, "POST_PASSES", passes)


async def _fail(session, name: str, error: str = "RuntimeError: no index") -> None:
    await _record_derivation(session, name, ok=False, detail={"error": error})


async def _days_pass(session, days: int) -> None:
    """Move every recorded run, and the start of the failures it ends, into the past."""
    ago = timedelta(days=days)
    for state in await session.scalars(select(DerivationState).execution_options(populate_existing=True)):
        state.last_run_at -= ago
        if FAILING_SINCE in state.detail:
            began = datetime.fromisoformat(state.detail[FAILING_SINCE]) - ago
            state.detail = {**state.detail, FAILING_SINCE: began.isoformat()}
    await session.commit()


async def _fail_on_days(session, *names: str, days: int = RINGS_AFTER_DAYS) -> None:
    for day in range(days):
        if day:
            await _days_pass(session, 1)
        for name in names:
            await _fail(session, name, f"RuntimeError: {name}")


async def _reconcile(session) -> list[Notification]:
    await reconcile_failing_steps(session, await failing_steps(session, get_settings()))
    await session.commit()
    session.expire_all()
    return list(await session.scalars(select(Notification).order_by(Notification.id)))


@pytest.mark.parametrize(("days", "told"), [(1, False), (2, False), (3, True), (30, True)])
def test_a_step_is_told_once_it_failed_on_three_days(days, told):
    assert rings(FailingStep("similarity", NOW, days, "")) is told


@pytest.mark.parametrize(("error", "shown"), [
    ("RuntimeError: no index", "RuntimeError: no index"),
    (
        'IntegrityError: duplicate key value violates unique constraint "uq"\n'
        "DETAIL:  Key (note)=(my salary floor) already exists.\n"
        "[SQL: INSERT INTO t (note) VALUES ($1)]\n[parameters: ('my salary floor',)]",
        'IntegrityError: duplicate key value violates unique constraint "uq"',
    ),
    (
        "DataError: invalid input for query argument $3: 'my salary floor' (an integer is required)",
        "DataError: invalid input for query argument $3",
    ),
    ("ValueError: " + "x" * 5000, "ValueError: " + "x" * (HEADLINE_LENGTH - len("ValueError: "))),
    ("", ""),
])
def test_the_details_say_what_went_wrong_without_the_data_it_went_wrong_over(error, shown):
    [problem] = classify_failing_steps([FailingStep("similarity", NOW, 3, error)]).meta["diagnostics"]["problems"]
    assert problem["errors"] == [shown]


@pytest.mark.asyncio
async def test_failures_in_a_row_keep_when_they_began_and_a_success_ends_them(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _fail(db_session, "similarity")
    await _days_pass(db_session, 1)
    [first] = await failing_steps(db_session, get_settings())

    await _fail(db_session, "similarity", "RuntimeError: newest")
    [step] = await failing_steps(db_session, get_settings())
    assert (step.since, step.days, step.error) == (first.since, 2, "RuntimeError: newest")

    await _fail(db_session, "similarity")
    [step] = await failing_steps(db_session, get_settings())
    assert (step.since, step.days) == (first.since, 2), "a second scan the same day is not another day"

    await _record_derivation(db_session, "similarity", ok=True, detail={"rows": 3})
    assert await failing_steps(db_session, get_settings()) == []
    assert await db_session.scalar(select(DerivationState.detail)) == {"rows": 3}

    await _fail(db_session, "similarity")
    [step] = await failing_steps(db_session, get_settings())
    assert datetime.now(UTC) - step.since < timedelta(minutes=5), "a new failure, not the old one resumed"
    assert step.days == 1


@pytest.mark.asyncio
async def test_failures_around_days_the_computer_was_off_are_not_told(db_session, monkeypatch):
    """The step fails in the last scan before a week off and in the first one
    after it: the days without a scan are not days it failed."""
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _record_derivation(db_session, "similarity", ok=True, detail={})
    await db_session.execute(update(DerivationState).values(last_ok_at=datetime.now(UTC) - timedelta(days=10)))
    await _fail(db_session, "similarity")
    assert await _reconcile(db_session) == []

    await _days_pass(db_session, 7)
    await _fail(db_session, "similarity")
    assert await _reconcile(db_session) == []

    await _days_pass(db_session, 1)
    await _fail(db_session, "similarity")
    assert len(await _reconcile(db_session)) == 1, "the third day it failed on"


@pytest.mark.asyncio
async def test_a_step_no_scan_runs_is_not_told(db_session, monkeypatch):
    """The price refresh runs on its own schedule, and not at all once its key is
    removed: its last failure would keep the row for good."""
    async def refused(ctx) -> None:
        raise RuntimeError("the feed answered nonsense")

    _table(monkeypatch, PostPass("prices", refused, scheduled=True))
    for _ in range(RINGS_AFTER_DAYS + 1):
        with pytest.raises(RuntimeError):
            await run_scheduled_pass("prices", db_session, get_settings())
        await _days_pass(db_session, 1)

    assert (await db_session.scalar(select(DerivationState.detail)))[FAILED_DAYS] > RINGS_AFTER_DAYS
    assert await _reconcile(db_session) == []


@pytest.mark.asyncio
async def test_a_step_that_never_worked_is_told(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _fail_on_days(db_session, "similarity")

    assert await db_session.scalar(select(DerivationState.last_ok_at)) is None
    assert [row.category for row in await _reconcile(db_session)] == ["steps_failing"]


@pytest.mark.parametrize("detail", [None, {"error": "RuntimeError: no index"}])
@pytest.mark.asyncio
async def test_a_failure_recorded_without_its_start_is_dated_by_the_next_one(db_session, monkeypatch, detail):
    _table(monkeypatch, PostPass("similarity", _nothing))
    db_session.add(DerivationState(
        name="similarity", last_run_at=NOW - timedelta(days=30), last_status="error", detail=detail,
    ))
    await db_session.commit()
    assert await failing_steps(db_session, get_settings()) == []

    await _fail(db_session, "similarity")
    [step] = await failing_steps(db_session, get_settings())
    assert datetime.now(UTC) - step.since < timedelta(minutes=5)


@pytest.mark.asyncio
async def test_only_a_step_nothing_else_reports_is_told(db_session, monkeypatch):
    """A fatal step fails its scan, which says so; a step turned off is not
    expected to work; a name no longer in the table has nothing behind it."""
    _table(
        monkeypatch,
        PostPass("similarity", _nothing),
        PostPass("embeddings", _nothing, fatal=True),
        PostPass("relevance", _nothing, enabled=lambda _settings: False),
        PostPass("lineage", _nothing),
    )
    await _fail_on_days(db_session, "similarity", "embeddings", "relevance", "removed")
    await _record_derivation(db_session, "lineage", ok=True, detail={})

    [row] = await _reconcile(db_session)
    assert [p["source"] for p in row.meta["diagnostics"]["problems"]] == ["similarity"]


@pytest.mark.asyncio
async def test_several_failing_steps_are_one_row_that_follows_them(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing), PostPass("lineage", _nothing))
    await _fail_on_days(db_session, "similarity", "lineage")

    [both] = await _reconcile(db_session)
    first_id, first_told = both.id, both.created_at
    assert both.body.startswith("2 steps that update it have kept failing")
    assert [(p["source"], p["errors"]) for p in both.meta["diagnostics"]["problems"]] == [
        ("lineage", ["RuntimeError: lineage"]), ("similarity", ["RuntimeError: similarity"]),
    ]

    await _record_derivation(db_session, "lineage", ok=True, detail={})
    [one] = await _reconcile(db_session)
    assert (one.id, one.created_at) == (first_id, first_told), "the same row, not a new one that rings"
    assert one.body.startswith("The step that updates it has kept failing since")
    assert [p["source"] for p in one.meta["diagnostics"]["problems"]] == ["similarity"]

    await _record_derivation(db_session, "similarity", ok=True, detail={})
    assert await _reconcile(db_session) == []


@pytest.mark.asyncio
async def test_a_step_that_only_began_to_fail_neither_joins_the_row_nor_keeps_it(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing), PostPass("lineage", _nothing))
    await _fail_on_days(db_session, "similarity")
    await _fail(db_session, "lineage")

    [row] = await _reconcile(db_session)
    assert [p["source"] for p in row.meta["diagnostics"]["problems"]] == ["similarity"]

    await _record_derivation(db_session, "similarity", ok=True, detail={})
    assert await _reconcile(db_session) == [], "lineage still fails, and has not for long"
