"""A workspace put back from its copy is the workspace that was built."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text, update

from scripts.seed_synthetic import seed
from tests import snapshots
from tests.conftest import _reset
from tests.snapshots import built_once
from tracker.db.models import Base, Job, Pursuit, ScrapeRun


@pytest.fixture(autouse=True)
def own_copies(monkeypatch):
    """Copies of this test's own, so no run order hands it another's."""
    monkeypatch.setattr(snapshots, "_snapshots", {})


async def _contents(session) -> dict[str, list[str]]:
    """Every row of every table as text, sorted, and the sequences. A table has no order of its own."""
    found = {
        table: sorted((await session.scalars(text(f'SELECT t::text FROM public."{table}" t'))).all())
        for table in Base.metadata.tables
    }
    found["sequences"] = sorted(str(row) for row in await session.execute(text(
        "SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = 'public'"
    )))
    await session.commit()
    return found


async def _next_test(session) -> None:
    """What `db_session` does before each test."""
    await _reset(await session.connection())
    await session.commit()
    session.expunge_all()


@pytest.fixture
def workspace(db_session):
    built = []

    async def build() -> list[int]:
        built.append(1)
        await seed(db_session, 8, seed_value=1, derived=False, agent_tasks=True)
        return list(await db_session.scalars(select(Job.id).order_by(Job.id)))

    return build, built


@pytest.mark.asyncio
async def test_a_later_test_gets_every_row_and_sequence_the_first_one_built(db_session, workspace):
    build, built = workspace
    # Another test's rows leave space behind, which the rows put back fill in their own order.
    await seed(db_session, 12, seed_value=2, derived=False, agent_tasks=True)
    await db_session.commit()
    await _next_test(db_session)
    ids = await built_once(db_session, "demo", build)
    first = await _contents(db_session)
    assert len(first["jobs"]) == len(ids) > 8 and first["pursuits"]

    await _next_test(db_session)
    assert not (await _contents(db_session))["jobs"], "the control: nothing is left to be mistaken for the copy"
    assert await built_once(db_session, "demo", build) == ids

    assert await _contents(db_session) == first
    assert built == [1]


@pytest.mark.asyncio
async def test_what_one_test_changes_the_next_does_not_see(db_session, workspace):
    build, _ = workspace
    ids = await built_once(db_session, "demo", build)
    ids.clear()
    await db_session.execute(update(Job).values(title="Changed"))
    await db_session.execute(update(Pursuit).values(notes="Changed"))
    await db_session.commit()

    await _next_test(db_session)
    assert await built_once(db_session, "demo", build)
    assert await db_session.scalar(select(func.count()).select_from(Job).where(Job.title == "Changed")) == 0
    assert await db_session.scalar(select(func.count()).select_from(Pursuit).where(Pursuit.notes == "Changed")) == 0


@pytest.mark.asyncio
async def test_a_row_added_to_the_copy_takes_the_next_id(db_session, workspace):
    build, _ = workspace
    await built_once(db_session, "demo", build)
    await _next_test(db_session)
    await built_once(db_session, "demo", build)
    newest = await db_session.scalar(select(func.max(ScrapeRun.id)))
    run = ScrapeRun(status="running", scope="targeted")
    db_session.add(run)
    await db_session.flush()
    assert run.id == newest + 1


@pytest.mark.asyncio
async def test_two_workspaces_keep_their_own_copies(db_session, workspace):
    build, _ = workspace

    async def one_run() -> None:
        db_session.add(ScrapeRun(status="ok", scope="full"))

    await built_once(db_session, "demo", build)
    await _next_test(db_session)
    await built_once(db_session, "run", one_run)
    await _next_test(db_session)
    await built_once(db_session, "run", one_run)
    assert await db_session.scalar(select(func.count()).select_from(Job)) == 0
    assert list(await db_session.scalars(select(ScrapeRun.scope))) == ["full"]


@pytest.mark.asyncio
async def test_an_old_copy_is_built_again(db_session, workspace, monkeypatch):
    build, built = workspace
    await built_once(db_session, "demo", build)
    await _next_test(db_session)
    monkeypatch.setattr(snapshots, "MAX_AGE", timedelta(0))
    await built_once(db_session, "demo", build)
    assert built == [1, 1]
    assert await db_session.scalar(select(func.count()).select_from(Job)) > 8


def test_a_copy_does_not_outlive_its_day():
    midnight = datetime(2026, 5, 5, tzinfo=UTC)
    assert not snapshots._still_current(midnight - timedelta(seconds=1), midnight)
    noon = midnight.astimezone().replace(hour=12, minute=0)
    if noon.astimezone(UTC).hour not in (0, 23):
        assert snapshots._still_current(noon.astimezone(UTC), noon.astimezone(UTC) + timedelta(seconds=1))
