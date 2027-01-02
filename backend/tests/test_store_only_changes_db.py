"""What a scan writes when it has nothing new to say.

Most companies read the same as the day before. Their catalog rows stay as they are, and
their scan records leave out the fields that say nothing happened, without losing any."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, literal_column, select

from tests.factories import make_company
from tests.test_role_catalog import _ann, _raw
from tracker.db.models import RoleCatalog, ScrapeRun, ScrapeSourceRun, SourceBinding
from tracker.db.queries.runs import committed_per_source
from tracker.db.source_record import OMITS, stored_record
from tracker.schema import LevelBand
from tracker.scope.catalog_store import persist_company_catalog
from tracker.taxonomy.role_catalog import add_to_catalog
from tracker.workflows.collection_types import empty_stats, failed_collection


def _tallies(**families: int) -> dict:
    tallies: dict = {}
    for family, count in families.items():
        for number in range(count):
            add_to_catalog(
                tallies, _raw(f"{family}-{number}", f"{family} {number}"),
                _ann(LevelBand.STAFF, family=family, domains=["payments"]),
            )
    return tallies


async def _versions(session) -> dict[str, tuple[int, str, int]]:
    """Each stored row's id, the version Postgres gave it, and its count."""
    rows = await session.execute(
        select(RoleCatalog.role_group, RoleCatalog.id, literal_column("role_catalog.xmin::text"), RoleCatalog.count)
        .where(RoleCatalog.company == "acme")
    )
    return {group: (row_id, version, count) for group, row_id, version, count in rows}


async def _store(session, tallies) -> None:
    assert await persist_company_catalog(session, "acme", tallies, complete=True) == "ready"
    await session.commit()


@pytest.mark.asyncio
async def test_a_catalog_read_again_unchanged_writes_no_row(db_session):
    db_session.add(make_company("acme", "Acme"))
    await db_session.commit()
    await _store(db_session, _tallies(software_engineering=3, product_management=2))
    before = await _versions(db_session)
    db_session.expunge_all()

    await _store(db_session, _tallies(software_engineering=3, product_management=2))

    assert len(before) == 2
    assert await _versions(db_session) == before


@pytest.mark.asyncio
async def test_only_the_role_groups_that_changed_are_written(db_session):
    db_session.add(make_company("acme", "Acme"))
    await db_session.commit()
    await _store(db_session, _tallies(software_engineering=3, product_management=2, data_science=1))
    before = await _versions(db_session)
    db_session.expunge_all()

    await _store(db_session, _tallies(software_engineering=3, product_management=5, design=1))

    after = await _versions(db_session)
    assert {group: row[2] for group, row in after.items()} == {
        "software_engineering": 3, "product_management": 5, "design": 1,
    }, "a group the board no longer lists is gone, and a new one is there"
    assert after["software_engineering"] == before["software_engineering"]
    examples = await db_session.scalar(select(RoleCatalog.examples).where(RoleCatalog.role_group == "product_management"))
    assert len(examples) == 5


#: A company's record as a quiet scan builds it, with every field a listing read sets.
def _quiet() -> dict:
    return {
        **empty_stats(), "scanned": 12, "duration_seconds": 1.0, "records_dropped": 0, "listing_invalidated": False,
        "empty_proven": False, "board_missing": False, "queries": [], "requests": 1, "retries": 0,
        "bytes_received": 68485, "retry_after_until": None, "inventory_rows": 0, "inventory_gone": 0,
        "closure_scope": "binding 7 stable/authoritative", "closure_eligible": True, "absence_open": 0,
        "absence_missed": 0, "absence_missing_share": 0.0, "absence_second_miss": 0, "closure_one_miss": 0,
        "drift": [], "list_complete": True, "outcome": "ok",
    }


def _without(record: dict, *keys: str) -> dict:
    return {key: value for key, value in record.items() if key not in keys}


RECORDS = {
    "quiet": _quiet(),
    "busy": {**_quiet(), "kept": 4, "new": 1, "closed": 2, "errors": ["timeout"], "board_missing": True,
             "queries": [{"q": "a"}], "structure": {"read": 4, "headings": 3, "lists": 2}},
    "transport unknown": {**_quiet(), "requests": None, "retries": None, "bytes_received": None},
    "never listed": {**_without(_quiet(), "records_dropped", "listing_invalidated", "empty_proven", "board_missing",
                                "queries", "requests", "retries", "bytes_received", "retry_after_until"),
                     "unattempted": True, "deferred_reason": "offline"},
    "cut from outside": dict(failed_collection("acme", "SourceUnresponsive").stats),
    "other types": {**_quiet(), "suspended_seconds": 0, "kept": False},
}


@pytest.mark.asyncio
async def test_every_record_reads_back_as_the_scan_built_it(db_session):
    """A stopped run reports these records; whole rows stored without the mark still read."""
    run = ScrapeRun(status="running")
    db_session.add(run)
    db_session.add_all([make_company(f"c{number}", name) for number, name in enumerate(RECORDS)])
    db_session.add(make_company("whole", "stored whole"))
    await db_session.flush()
    now = datetime.now(UTC)
    old = _without(_quiet(), "board_missing")
    stored = {f"c{number}": stored_record(record) for number, record in enumerate(RECORDS.values())} | {"whole": old}
    for slug, stats in stored.items():
        binding = SourceBinding(
            company_slug=slug, connector_kind="adapter", connector_id="greenhouse", status="stable",
            closure_capability="authoritative",
        )
        db_session.add(binding)
        await db_session.flush()
        db_session.add(ScrapeSourceRun(
            run_id=run.id, binding_id=binding.id, company_slug=slug, provider_key="greenhouse",
            scan_mode="reconcile", outcome="ok", started_at=now, finished_at=now, stats=stats,
        ))
    await db_session.commit()

    read = await committed_per_source(db_session, run.id)

    expected = {f"c{number}": record for number, record in enumerate(RECORDS.values())} | {"whole": old}
    for slug, record in expected.items():
        assert json.dumps(read[slug], sort_keys=True) == json.dumps(record, sort_keys=True), slug
    assert await db_session.scalar(
        select(func.count()).select_from(ScrapeSourceRun).where(ScrapeSourceRun.stats.has_key(OMITS))  # noqa: W601
    ) == len(RECORDS) - 1, "the record cut before persistence holds too little to shorten"


def test_a_quiet_record_is_stored_at_less_than_half_the_size():
    assert len(json.dumps(stored_record(_quiet()))) < len(json.dumps(_quiet())) / 2
