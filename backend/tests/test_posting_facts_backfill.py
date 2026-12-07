"""Repairing the stored facts a tracked-posting check reads.

Amazon recorded no facts and Jibe recorded the ATS client code as the board, so
neither provider's stored postings could be selected by the sweep. A posting at
a company the person still follows is repaired by that company's next listing
read; one at a company they stopped following is read by nothing else, which is
the gap the sweep exists to close, so it is repaired here.

The contracts, each on what a person would get wrong if it broke:

* **A repaired row is asked about**, and an unrepaired one never was.
* **Each row's board comes from that row**, not from the company's current
  board token: a company that moved careers host keeps its old postings
  recorded against the old host, so the sweep leaves them for a listing read
  instead of asking the new host for an id it never issued, which answers 404
  for a posting that is up.
* **A row that does not name a posting gets no facts**, rather than guessed
  ones.
* **A rerun writes nothing**, and a killed run keeps what it saved.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import select

from tests.factories import make_job
from tracker.db.models import Favorite, Job, TrackedCompany
from tracker.schema import AccessSurface, SourceJobFacts
from tracker.workflows import posting_facts_backfill
from tracker.workflows.posting_checks import due_postings
from tracker.workflows.posting_facts_backfill import (
    repair_posting_facts,
    repaired_facts,
    unrepaired_ids,
)


class Killed(RuntimeError):
    pass


@pytest_asyncio.fixture
async def scoped(db_session, scratch_scope):
    """Every `session_scope` the repair opens lands on the scratch database."""
    return db_session

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

#: What Jibe stored: the ATS client code behind the careers site, which is
#: never the careers host the company's board token names.
LEGACY_JIBE = SourceJobFacts(
    provider="jibe",
    access_surface=AccessSurface.UNDOCUMENTED_ENDPOINT,
    tenant_identity="githubinc",
    posting_id="5478",
).as_dict()


def _company(slug: str, adapter: str, token: str | None, **over) -> TrackedCompany:
    row = {
        "slug": slug, "display": slug.title(), "adapter": adapter, "board_token": token,
        "status": "active", "enabled": True,
    }
    row.update(over)
    return TrackedCompany(**row)


def _job(company: str, req_id: str, url: str, facts: dict | None) -> Job:
    return make_job(
        req_id, company=company, dedupe_key=f"{company}:{req_id}", url=url, source_facts=facts,
    )


async def _track(session, company: TrackedCompany, *jobs: Job) -> None:
    session.add(company)
    session.add_all(jobs)
    await session.flush()
    session.add_all([Favorite(job_id=job.id) for job in jobs])
    await session.commit()


# --------------------------------------------------------------------------- #
# What one row's own fields say
# --------------------------------------------------------------------------- #


def test_a_jibe_row_takes_the_host_its_own_url_names():
    job = _job("github", "5478", "https://www.github.careers/jobs/5478", LEGACY_JIBE)
    assert repaired_facts(job)["tenant_identity"] == "www.github.careers"


def test_a_jibe_row_keeps_every_other_fact_the_listing_stated():
    job = _job(
        "github", "5478", "https://www.github.careers/jobs/5478",
        {**LEGACY_JIBE, "requisition_label": "REQ-1", "employment_type_raw": "FULL_TIME"},
    )
    repaired = repaired_facts(job)
    assert repaired["posting_id"] == "5478"
    assert repaired["requisition_label"] == "REQ-1"
    assert repaired["employment_type_raw"] == "FULL_TIME"


def test_a_jibe_row_already_naming_its_host_is_left_alone():
    job = _job(
        "github", "5478", "https://www.github.careers/jobs/5478",
        {**LEGACY_JIBE, "tenant_identity": "www.github.careers"},
    )
    assert repaired_facts(job) is None


@pytest.mark.parametrize(
    "url", ["", "/jobs/5478", "https://localhost/jobs/5478"],
    ids=["none", "relative", "no-dot"],
)
def test_a_jibe_row_whose_url_names_no_host_gets_no_board(url):
    job = _job("github", "5478", url, LEGACY_JIBE)
    assert repaired_facts(job) is None, "a board nobody can read off the row is not invented"


def test_an_amazon_row_takes_the_id_its_url_and_req_id_agree_on():
    job = _job(
        "amazon", "10597382",
        "https://www.amazon.jobs/en/jobs/10597382/marketing-manager", None,
    )
    repaired = repaired_facts(job)
    assert repaired["provider"] == "amazon"
    assert repaired["posting_id"] == "10597382"
    assert repaired["tenant_identity"] == "www.amazon.jobs"


def test_an_amazon_row_keyed_by_the_listings_other_id_gets_no_facts():
    # The listing's `id` is a UUID the site has no route for, while the URL
    # carries the id the route takes: the two name different postings, so
    # asserting either would be a guess, and asking with the UUID answers 404
    # for a posting that is up.
    job = _job(
        "amazon", "46366275-a0e9-49db-87c6-f54a73a86738",
        "https://www.amazon.jobs/en/jobs/10597382/marketing-manager", None,
    )
    assert repaired_facts(job) is None


@pytest.mark.parametrize(
    "url",
    [
        "https://www.amazon.jobs/en/search?base_query=x",
        "https://www.amazon.jobs/en/jobs",
        "https://careers.example.net/en/jobs/10597382/x",
        "",
    ],
    ids=["search", "no-id", "another-host", "none"],
)
def test_an_amazon_row_whose_url_is_not_a_posting_gets_no_facts(url):
    job = _job("amazon", "10597382", url, None)
    assert repaired_facts(job) is None


def test_a_row_of_another_provider_is_never_touched():
    greenhouse = SourceJobFacts(
        provider="greenhouse", access_surface=AccessSurface.PUBLIC_API,
        tenant_identity="figma", posting_id="1001",
    ).as_dict()
    job = _job("figma", "1001", "https://boards.greenhouse.io/figma", greenhouse)
    assert repaired_facts(job) is None


# --------------------------------------------------------------------------- #
# Over the database
# --------------------------------------------------------------------------- #


GH_URL = "https://www.github.careers/jobs/5478"
AZ_URL = "https://www.amazon.jobs/en/jobs/10597382/marketing-manager"


@pytest.mark.asyncio
async def test_a_jibe_posting_is_asked_about_only_once_its_board_is_repaired(scoped):
    await _track(
        scoped, _company("github", "jibe", "www.github.careers"),
        _job("github", "5478", GH_URL, LEGACY_JIBE),
    )

    assert await due_postings(scoped, limit=10, now=NOW) == [], (
        "the recorded board is not the company's, so the sweep leaves it alone"
    )
    assert await repair_posting_facts() == 1

    scoped.expire_all()
    due = await due_postings(scoped, limit=10, now=NOW)
    assert [(d.posting_id, d.provider, d.tenant) for d in due] == [
        ("5478", "jibe", "www.github.careers")
    ]


@pytest.mark.asyncio
async def test_an_amazon_posting_is_asked_about_only_once_its_facts_exist(scoped):
    await _track(
        scoped, _company("amazon", "amazon", None), _job("amazon", "10597382", AZ_URL, None)
    )

    assert await due_postings(scoped, limit=10, now=NOW) == []
    assert await repair_posting_facts() == 1

    scoped.expire_all()
    due = await due_postings(scoped, limit=10, now=NOW)
    assert [(d.posting_id, d.provider) for d in due] == [("10597382", "amazon")]


@pytest.mark.asyncio
async def test_a_company_that_moved_careers_host_keeps_its_postings_old_board(scoped):
    # The repair reads the row, not the company. Taking the board token would
    # make the sweep ask the new host for an id the old one issued, and that
    # 404 would read as the posting having been taken down.
    job = _job("github", "5478", GH_URL, LEGACY_JIBE)
    await _track(scoped, _company("github", "jibe", "careers.github.com"), job)
    job_id = job.id

    assert await repair_posting_facts() == 1

    scoped.expire_all()
    row = await scoped.get(Job, job_id)
    assert row.source_facts["tenant_identity"] == "www.github.careers"
    assert await due_postings(scoped, limit=10, now=NOW) == [], (
        "a posting from a board the company no longer names waits for a listing read"
    )


@pytest.mark.asyncio
async def test_a_posting_at_a_company_no_longer_followed_is_repaired_too(scoped):
    # The case nothing else reaches: unfollowing ends every listing read, so
    # without this the posting's board would stay wrong for ever.
    await _track(
        scoped, _company("github", "jibe", "www.github.careers", enabled=False, status="paused"),
        _job("github", "5478", GH_URL, LEGACY_JIBE),
    )

    assert await repair_posting_facts() == 1
    scoped.expire_all()
    assert len(await due_postings(scoped, limit=10, now=NOW)) == 1


@pytest.mark.asyncio
async def test_a_rerun_finds_nothing_left_to_write(scoped, scratch_scope):
    await _track(
        scoped, _company("github", "jibe", "www.github.careers"),
        _job("github", "5478", GH_URL, LEGACY_JIBE),
        _job("github", "10597382", AZ_URL, None),
    )

    assert await repair_posting_facts() == 2
    scoped.expire_all()
    async with scratch_scope() as session:
        assert await unrepaired_ids(session) == []
    assert await repair_posting_facts() == 0, "a repaired row is selected by neither arm"


@pytest.mark.asyncio
async def test_a_killed_run_keeps_the_batches_it_saved_and_a_rerun_finishes(scoped, monkeypatch):
    jobs = [
        _job("github", str(n), f"https://www.github.careers/jobs/{n}",
             {**LEGACY_JIBE, "posting_id": str(n)})
        for n in range(5)
    ]
    await _track(scoped, _company("github", "jibe", "www.github.careers"), *jobs)
    real = posting_facts_backfill.repaired_facts
    calls = 0

    def dies_in_the_third_batch(job):
        nonlocal calls
        calls += 1
        if calls == 5:
            raise Killed
        return real(job)

    monkeypatch.setattr(posting_facts_backfill, "repaired_facts", dies_in_the_third_batch)
    with pytest.raises(Killed):
        await repair_posting_facts(batch=2)

    scoped.expire_all()
    repaired = [
        row.source_facts["tenant_identity"]
        for row in (await scoped.scalars(select(Job).order_by(Job.id))).all()
    ]
    assert repaired[:4] == ["www.github.careers"] * 4, "the batches before the death are saved"
    assert repaired[4:] == ["githubinc"], "and the batch it died in is not"

    monkeypatch.setattr(posting_facts_backfill, "repaired_facts", real)
    assert await repair_posting_facts(batch=2) == 1, "a rerun writes only what is left"


@pytest.mark.asyncio
async def test_a_row_that_names_no_posting_is_selected_but_left_as_it_was(scoped, scratch_scope):
    # Selected, because its facts are missing and its URL is on amazon.jobs;
    # left alone, because its own two names for the posting disagree.
    job = _job("amazon", "46366275-a0e9-49db-87c6-f54a73a86738", AZ_URL, None)
    await _track(scoped, _company("amazon", "amazon", None), job)
    job_id = job.id

    async with scratch_scope() as session:
        assert await unrepaired_ids(session) == [job_id]
    assert await repair_posting_facts() == 0
    scoped.expire_all()
    assert (await scoped.get(Job, job_id)).source_facts is None
    assert await due_postings(scoped, limit=10, now=NOW) == []
