"""Where a job is done, as the database keeps it: what each write stores, the
pass that reads stored postings again, and the migration back. Real Postgres."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.barriers import until_waiting
from tests.factories import make_enriched, make_job
from tracker.config import get_settings
from tracker.db.models import Job, ScrapeRun
from tracker.db.repo import (
    _apply_fields,
    fill_blank_description,
    load_company_jobs,
    refresh_held_reads,
    upsert_job,
)
from tracker.enrich.enricher import annotate, build_enriched
from tracker.enrich.inventory import inventory_row
from tracker.schema import RawJob, WorkplaceType
from tracker.settings_store import get_setting_dict
from tracker.workflows import post_passes
from tracker.workflows.post_passes import PostPassContext

pytestmark = pytest.mark.asyncio

ABOUT = (
    "We are looking for an engineer to join the team that builds our billing platform. You will work with the "
    "product and design teams, and you are the person who owns the service."
)
OFFICE_DAYS = f"{ABOUT}\nYou will be in the office three days a week."
MIGRATION = Path(__file__).parents[1] / "alembic/versions/b7d2e9f4a1c6_listed_workplace.py"


def _said(job: Job) -> tuple[str, str | None]:
    return job.workplace_type, job.listed_workplace_type


async def test_a_scan_stores_the_postings_words_beside_the_sites_field():
    read = make_enriched()  # its careers site says on-site
    read.raw.description_html = f"<p>{OFFICE_DAYS}</p>"
    job = Job(company="acme", req_id="1")
    _apply_fields(job, read)
    assert _said(job) == ("hybrid", "onsite")

    # A later listing brings no text: the words the row holds still decide.
    job.id = 1
    read.raw.description_html, read.raw.description_complete = None, False
    read.raw.workplace_type = WorkplaceType.REMOTE
    _apply_fields(job, read)
    assert _said(job) == ("hybrid", "remote")

    # A text that no longer says it gives the answer back to the site's field.
    read.raw.description_html, read.raw.description_complete = f"<p>{ABOUT}</p>", True
    _apply_fields(job, read)
    assert _said(job) == ("remote", "remote")


async def test_a_held_posting_moved_to_a_remote_place_is_read_again(db_session):
    job = make_job("moved", description_text=ABOUT)
    db_session.add(job)
    await db_session.commit()
    raw = RawJob(company=job.company, req_id=job.req_id, title=job.title, url=job.url,
                 locations=["Remote - London, UK"])

    assert await refresh_held_reads(db_session, {job.dedupe_key: job}, {job.dedupe_key: inventory_row(raw, annotate(raw))}) == [job.id]

    # The listing's field says nothing, so the one the row had is kept beside the answer.
    assert _said(job) == ("remote", "onsite")


async def test_a_text_read_on_open_settles_it_at_once(db_session):
    job = make_job("blank", workplace_type="unknown", description_text=None)
    db_session.add(job)
    await db_session.commit()
    raw = RawJob(company=job.company, req_id=job.req_id, title=job.title, url=job.url)

    assert await fill_blank_description(db_session, job.id, raw, OFFICE_DAYS)

    assert _said(job) == ("hybrid", "unknown")


@pytest.mark.parametrize("write", ["kept", "kept with empty markup", "held out of scope"])
async def test_a_scan_settles_it_from_a_text_stored_while_it_ran(db_session, write):
    """The scan loaded the row blank; a person opened the posting before the scan wrote it."""
    db_session.add_all([make_job("opened", workplace_type="onsite", description_text=None), run := ScrapeRun()])
    await db_session.commit()
    existing = await load_company_jobs(db_session, "google")
    (job,) = existing.values()
    raw = RawJob(company=job.company, req_id=job.req_id, title="Staff Product Manager, Maps", url=job.url,
                 locations=["London, UK"], description_complete=False, workplace_type=WorkplaceType.REMOTE)
    async with async_sessionmaker(db_session.bind, expire_on_commit=False)() as opening:
        assert await fill_blank_description(opening, job.id, raw, OFFICE_DAYS)
        await opening.commit()

    if write == "kept with empty markup":
        raw.description_html, raw.description_complete = "<div> </div>", True
    if write.startswith("kept"):
        await upsert_job(db_session, run, await build_enriched(raw, annotate(raw), None), existing)
    else:
        await refresh_held_reads(db_session, existing, {job.dedupe_key: inventory_row(raw, annotate(raw))})
    await db_session.commit()

    assert await _stored(db_session) == {"opened": ("hybrid", "remote")}


async def _run(session: AsyncSession) -> dict:
    ctx = PostPassContext(session=session, touched_ids=[], per_source={}, settings=get_settings(), max_list=None)
    await post_passes._pass_workplaces_backfill(ctx)
    await session.commit()
    return ctx.results


async def _stored(session: AsyncSession) -> dict[str, tuple[str, str | None]]:
    session.expire_all()
    return {job.req_id: _said(job) for job in (await session.scalars(select(Job))).all()}


async def test_stored_postings_are_read_once_per_reader(db_session, monkeypatch):
    db_session.add_all([
        make_job("words", description_text=OFFICE_DAYS),
        make_job("silent", description_text=ABOUT),
        make_job("closed", description_text=OFFICE_DAYS, status="closed", workplace_type="unknown"),
        make_job("both", description_text=OFFICE_DAYS, locations=["Remote - US"]),
        make_job("no_text", title="Engineer (Remote)"),
    ])
    await db_session.commit()

    assert (await _run(db_session))["workplaces"] == {"read": 5, "changed": 3}
    after = {
        "words": ("hybrid", "onsite"), "silent": ("onsite", None), "closed": ("hybrid", "unknown"),
        "both": ("unclear", "onsite"), "no_text": ("onsite", None),
    }
    assert await _stored(db_session) == after
    assert await _run(db_session) == {}, "the same reader reads nothing"

    # A reader that hears no clue gives every posting its site's field back.
    monkeypatch.setattr(post_passes, "workplace_fingerprint", lambda: "a changed reader")
    monkeypatch.setattr(post_passes.workplace, "workplace_clues", lambda *_: {})
    assert (await _run(db_session))["workplaces"] == {"read": 5, "changed": 3}
    assert {key: said for key, (said, _) in (await _stored(db_session)).items()} == {
        "words": "onsite", "silent": "onsite", "closed": "unknown", "both": "onsite", "no_text": "onsite",
    }


async def test_a_killed_pass_keeps_what_it_saved_and_runs_again(db_session, monkeypatch):
    db_session.add_all([make_job("first", description_text=OFFICE_DAYS), make_job("second", description_text=OFFICE_DAYS)])
    await db_session.commit()
    monkeypatch.setattr(post_passes, "RECLASSIFY_BATCH", 1)
    write, calls = post_passes.set_job_workplaces, 0

    async def dies_on_the_second(session: AsyncSession, changes: list[dict]) -> None:
        nonlocal calls
        calls += 1
        await write(session, changes)
        if calls == 2:
            raise RuntimeError("the run was killed")

    monkeypatch.setattr(post_passes, "set_job_workplaces", dies_on_the_second)
    with pytest.raises(RuntimeError, match="killed"):
        await _run(db_session)
    await db_session.rollback()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, class_=AsyncSession)
    async with factory() as other:
        assert sorted((await _stored(other)).values(), key=str) == [("hybrid", "onsite"), ("onsite", None)]
        assert "workplaces" not in (await get_setting_dict(other, post_passes.JOBS_CLASSIFIED_KEY) or {})

    assert (await _run(db_session))["workplaces"] == {"read": 2, "changed": 1}
    assert set((await _stored(db_session)).values()) == {("hybrid", "onsite")}


async def _migrate(session: AsyncSession, step: str) -> None:
    spec = importlib.util.spec_from_file_location("listed_workplace_migration", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def apply(connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()

    await (await session.connection()).run_sync(apply)
    await session.commit()


async def test_going_back_restores_the_careers_sites_field(db_session):
    db_session.add_all([
        make_job("read", workplace_type="unclear", listed_workplace_type="remote"),
        make_job("unread", workplace_type="hybrid"),
    ])
    await db_session.commit()

    await _migrate(db_session, "downgrade")
    await _migrate(db_session, "upgrade")
    assert await _stored(db_session) == {"read": ("remote", None), "unread": ("hybrid", None)}


async def test_going_back_and_updating_again_reads_the_postings_again(db_session):
    db_session.add(make_job("words", description_text=OFFICE_DAYS))
    await db_session.commit()
    await _run(db_session)

    await _migrate(db_session, "downgrade")
    await _migrate(db_session, "upgrade")
    assert await _stored(db_session) == {"words": ("onsite", None)}

    await _run(db_session)
    assert await _stored(db_session) == {"words": ("hybrid", "onsite")}


async def test_the_pass_waits_for_a_text_being_stored(db_session):
    """A text stored on open while the pass runs is read, never overwritten by
    the answer of the row as it was before."""
    job = make_job("opening", workplace_type="unknown", description_text=None)
    db_session.add(job)
    await db_session.commit()
    job_id = job.id
    raw = RawJob(company=job.company, req_id=job.req_id, title="Engineer", url=job.url)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False, class_=AsyncSession)
    async with factory() as opening:
        assert await fill_blank_description(opening, job_id, raw, OFFICE_DAYS)
        running = asyncio.create_task(_run(db_session))
        await until_waiting(db_session.bind, running)
        assert not running.done(), "the pass reads the row while its text is being stored"
        await opening.commit()
    assert (await running)["workplaces"]["read"] == 1
    assert await _stored(db_session) == {"opening": ("hybrid", "unknown")}


async def test_the_radar_filters_by_unclear_and_remote_leaves_it_out(api_client, db_session):
    db_session.add_all([
        make_job("both", workplace_type="unclear"), make_job("remote", workplace_type="remote"), make_job("onsite"),
    ])
    await db_session.commit()

    async def listed(*values: str) -> set[str]:
        answer = await api_client.get("/api/jobs", params=[("workplace_type", value) for value in values])
        assert answer.status_code == 200, answer.text
        return {job["req_id"] for job in answer.json()["items"]}

    assert await listed("unclear") == {"both"}
    assert await listed("remote") == {"remote"}
    assert await listed("remote", "unclear") == {"remote", "both"}
