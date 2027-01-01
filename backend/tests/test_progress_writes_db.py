"""How often a scan writes its live progress.

The snapshot lists every company the scan has finished and is stored whole, so a
write per company rewrites a value that grows with the scan, thousands of times."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from tests.factories import make_company
from tracker.config import get_settings
from tracker.connectors.recipes.outcome import SourceOutcome
from tracker.db.models import Notification, ScrapeRun, SourceBinding
from tracker.schema import EnrichedJob, LevelBand, LevelConfidence, RawJob
from tracker.workflows import pipeline
from tracker.workflows.collection_types import ScanMode, SourceCollection, empty_stats
from tracker.workflows.progress import RunProgress

pytestmark = pytest.mark.asyncio

COMPANIES = [f"company-{number:02d}" for number in range(24)]


def _role(company: str) -> EnrichedJob:
    return EnrichedJob(
        raw=RawJob(
            company=company, req_id=f"{company}-1", title="Staff Software Engineer",
            url=f"https://careers.example.test/{company}/1", locations=["Remote"],
            description_html="<p>Build things.</p>",
        ),
        level_band=LevelBand.STAFF, level_confidence=LevelConfidence.CONFIRMED,
        family="software_engineering", location_groups=[],
    )


@contextmanager
def progress_writes():
    """Every statement sent to the database that rewrites the carrier's `meta`."""
    seen: list[str] = []

    def record(_connection, _cursor, statement, *_rest):
        if statement.startswith("UPDATE notifications SET meta"):
            seen.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", record)


async def _scan(session, *, until: int = len(COMPANIES), apart: float = 0.0) -> ScrapeRun:
    """A run whose writer finishes the first `until` companies, `apart` seconds after one
    another by the clock it is given, however long the database takes."""
    for slug in COMPANIES:
        session.add(make_company(slug, slug))
    await session.flush()
    for slug in COMPANIES:
        session.add(SourceBinding(
            company_slug=slug, connector_kind="adapter", connector_id="greenhouse",
            status="stable", closure_capability="authoritative",
        ))
    run = ScrapeRun(status="running")
    session.add(run)
    await session.flush()
    session.add(Notification(
        created_at=datetime.now(UTC), priority="low", category="sync_started", title="Scan started", body="",
        run_id=run.id, source_type="run", source_id=run.id, meta={"sync_state": "running"},
    ))
    await session.commit()
    target = {"adapter": "greenhouse", "board_region": None, "enabled": True, "consent": None}
    progress = RunProgress(companies_total=0)
    progress.set_targets(COMPANIES, concurrency_limit=5)
    per_source: dict[str, dict] = {}
    writer = pipeline._RunWriter(
        session, run, {slug: {**target, "board_token": slug} for slug in COMPANIES},
        scan_mode=ScanMode.RECONCILE, max_list=None, progress=progress, touched_ids=[], per_source=per_source,
        outcomes={}, drift_all=[], totals={"seen": 0, "new": 0, "closed": 0}, settings=get_settings(),
        clock=lambda: (progress.companies_recorded - 1) * apart,
    )
    for slug in COMPANIES[:until]:
        row = _role(slug)
        progress.source_started(slug)
        progress.source_collected(slug, 1, SourceOutcome.OK.value, 1)
        writer.row(slug, row)
        writer.collected(slug, SourceCollection(
            slug, [row], {row.raw.dedupe_key()}, {**empty_stats(), "scanned": 1}, [], list_complete=True,
        ))
    writer.close()
    await writer.drain()
    assert not [slug for slug, stats in per_source.items() if "inventory_error" in stats], "a fixture the writer cannot store"
    return run


async def _published(session) -> dict:
    return await session.scalar(
        select(Notification.meta["progress"]).where(Notification.category == "sync_started")
    )


async def test_companies_finishing_together_share_one_write_of_the_progress(db_session):
    with progress_writes() as writes:
        await _scan(db_session, until=len(COMPANIES) - 1)
    assert len(writes) == 1, "each finished company rewrote the whole snapshot"


async def test_progress_is_published_every_ten_seconds_while_companies_keep_finishing(db_session):
    """Three seconds apart, the wait is over at 12 and again at 24. A wait that started
    over with each company would never end."""
    with progress_writes() as writes:
        await _scan(db_session, until=10, apart=3.0)
    assert len(writes) == 3
    assert (await _published(db_session))["companies_recorded"] == 9


async def test_the_last_company_is_published_at_once(db_session):
    """The passes after the last company take minutes, and nothing is left to read."""
    with progress_writes() as writes:
        await _scan(db_session)
    published = await _published(db_session)
    assert len(writes) == 2
    assert (published["companies_recorded"], published["percent"]) == (len(COMPANIES), 100)
    assert {row["slug"] for row in published["companies"]} == set(COMPANIES)
