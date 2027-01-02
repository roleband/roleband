"""What a scan writes when it has nothing new to say.

Most companies read the same as the day before. Their catalog rows stay as they are, their
stored postings are not even locked, the roles whose text stands keep their search entry, and
their scan records leave out the fields that say nothing happened, without losing any."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, literal_column, select, update

from tests.factories import make_company, make_job
from tests.test_posting_inventory import T0, _rows, _run, _write
from tests.test_role_catalog import _ann, _raw
from tracker.db.models import (
    Job,
    PostingInventory,
    RoleCatalog,
    ScrapeRun,
    ScrapeSourceRun,
    SourceBinding,
)
from tracker.db.queries.runs import committed_per_source
from tracker.db.repo import refresh_search_vectors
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


@pytest.mark.asyncio
async def test_a_board_read_again_leaves_its_unchanged_postings_unlocked(db_session):
    """`xmax` names the last transaction that locked or replaced a row. Postgres
    writes the row's page for a lock as it does for an update, so a count of the
    rows written says nothing here: it is 0 either way."""
    async def versions() -> dict[str, tuple[str, str]]:
        rows = await db_session.execute(select(
            PostingInventory.req_id,
            literal_column("posting_inventory.xmin::text"), literal_column("posting_inventory.xmax::text"),
        ))
        return {req: (xmin, xmax) for req, xmin, xmax in rows}

    run = await _run(db_session)
    await _write(db_session, _rows("same", "unreadable", "retitled"), run_id=run, now=T0)
    await db_session.commit()
    before = await versions()
    assert {xmax for _, xmax in before.values()} == {"0"}

    again = {**_rows("same"), **_rows("retitled", title="Principal Software Engineer")}
    result = await _write(
        db_session, again, run_id=run, now=T0 + timedelta(hours=1),
        seen={*again, *_rows("unreadable")},
    )
    await db_session.commit()

    after = await versions()
    assert (result.rows, result.gone) == (1, 0)
    assert after["retitled"] != before["retitled"], "the changed posting is written in the same read"
    assert (after["same"], after["unreadable"]) == (before["same"], before["unreadable"])


@pytest.mark.asyncio
async def test_a_role_whose_text_stands_keeps_its_search_entry(db_session):
    async def refreshed() -> dict[str, tuple[str, bool]]:
        """Each role's row version after a refresh, and whether a search for "principal" finds it."""
        await refresh_search_vectors(db_session, ids)
        await db_session.commit()
        rows = await db_session.execute(select(
            Job.req_id, literal_column("jobs.xmin::text"),
            Job.search_vector.op("@@")(func.to_tsquery("english", "principal")),
        ))
        return {req: (version, found) for req, version, found in rows}

    text = " ".join(f"Run service number {number} for customers." for number in range(900))
    jobs = [make_job(req, title="Staff Engineer", description_text=text) for req in ("same", "retitled")]
    db_session.add(make_company("google", "Google"))
    db_session.add_all(jobs)
    await db_session.commit()
    ids = [job.id for job in jobs]
    first = await refreshed()
    assert [found for _, found in first.values()] == [False, False]

    assert await refreshed() == first, "a second refresh wrote a row whose text had not moved"

    await db_session.execute(update(Job).where(Job.req_id == "retitled").values(title="Principal Engineer"))
    last = await refreshed()
    assert last["same"] == first["same"]
    assert last["retitled"][1], "the new title is not searchable"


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
