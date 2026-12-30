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
    RINGS_AFTER,
    FailingStep,
    reconcile_failing_steps,
    rings,
)
from tracker.workflows import post_passes
from tracker.workflows.post_passes import FAILING_SINCE, PostPass, _record_derivation, failing_steps

NOW = datetime(2026, 9, 27, 8, 0, tzinfo=UTC)


async def _nothing(ctx) -> None:
    return None


def _table(monkeypatch, *passes: PostPass) -> None:
    monkeypatch.setattr(post_passes, "POST_PASSES", passes)


async def _fail(session, name: str, error: str = "RuntimeError: no index") -> None:
    await _record_derivation(session, name, ok=False, detail={"error": error})


async def _began(session, name: str, ago: timedelta) -> datetime:
    """Move the start of a step's failures into the past."""
    began = datetime.now(UTC) - ago
    await session.execute(update(DerivationState).where(DerivationState.name == name).values(
        detail={"error": "the first one", FAILING_SINCE: began.isoformat()}
    ))
    await session.commit()
    return began


async def _reconcile(session) -> list[Notification]:
    await reconcile_failing_steps(session, await failing_steps(session, get_settings()))
    await session.commit()
    session.expire_all()
    return list(await session.scalars(select(Notification).order_by(Notification.id)))


@pytest.mark.parametrize(("span", "told"), [
    (timedelta(0), False),
    (RINGS_AFTER - timedelta(minutes=1), False),
    (RINGS_AFTER, True),
])
def test_a_step_is_told_once_its_failures_span_days(span, told):
    assert rings(FailingStep("similarity", NOW - span, NOW, "")) is told


@pytest.mark.asyncio
async def test_failures_in_a_row_keep_when_they_began_and_a_success_ends_them(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _fail(db_session, "similarity")
    began = await _began(db_session, "similarity", timedelta(days=4))

    await _fail(db_session, "similarity", "RuntimeError: newest")
    [step] = await failing_steps(db_session, get_settings())
    assert (step.since, step.error) == (began, "RuntimeError: newest")

    await _record_derivation(db_session, "similarity", ok=True, detail={"rows": 3})
    assert await failing_steps(db_session, get_settings()) == []
    assert await db_session.scalar(select(DerivationState.detail)) == {"rows": 3}

    await _fail(db_session, "similarity")
    [step] = await failing_steps(db_session, get_settings())
    assert datetime.now(UTC) - step.since < timedelta(minutes=5), "a new failure, not the old one resumed"


@pytest.mark.asyncio
async def test_one_failure_after_a_computer_was_off_for_days_is_not_told(db_session, monkeypatch):
    """The step last worked ten days ago and has failed once: the days without a
    scan are not days it failed."""
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _record_derivation(db_session, "similarity", ok=True, detail={})
    await db_session.execute(update(DerivationState).values(last_ok_at=datetime.now(UTC) - timedelta(days=10)))
    await _fail(db_session, "similarity")

    assert await _reconcile(db_session) == []


@pytest.mark.asyncio
async def test_a_step_that_never_worked_is_told(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing))
    await _fail(db_session, "similarity")
    await _began(db_session, "similarity", timedelta(days=4))
    await _fail(db_session, "similarity")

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
    for name in ("similarity", "embeddings", "relevance", "removed"):
        await _fail(db_session, name)
        await _began(db_session, name, timedelta(days=4))
        await _fail(db_session, name)
    await _record_derivation(db_session, "lineage", ok=True, detail={})

    [row] = await _reconcile(db_session)
    assert [p["source"] for p in row.meta["diagnostics"]["problems"]] == ["similarity"]


@pytest.mark.asyncio
async def test_several_failing_steps_are_one_row_that_follows_them(db_session, monkeypatch):
    _table(monkeypatch, PostPass("similarity", _nothing), PostPass("lineage", _nothing))
    for name in ("similarity", "lineage"):
        await _fail(db_session, name, f"RuntimeError: {name}")
        await _began(db_session, name, timedelta(days=4))
        await _fail(db_session, name, f"RuntimeError: {name}")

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
    await _fail(db_session, "similarity")
    await _began(db_session, "similarity", timedelta(days=4))
    await _fail(db_session, "similarity")
    await _fail(db_session, "lineage")

    [row] = await _reconcile(db_session)
    assert [p["source"] for p in row.meta["diagnostics"]["problems"]] == ["similarity"]

    await _record_derivation(db_session, "similarity", ok=True, detail={})
    assert await _reconcile(db_session) == [], "lineage still fails, and has not for long"
