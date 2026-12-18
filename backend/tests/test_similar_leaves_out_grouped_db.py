"""More like this leaves out what the posting's own page already shows.

A role the employer lists twice at one place has two postings with the same
text, so the second is the first's nearest neighbour at score 1.0 and would
take a "Same company" slot while the page's place-set block already shows it.
The same holds for a direct twin and a member of the posting's repost lineage.
They are left out before the limit, so the slots go to other roles, and the
cache keeps them: a place set the person splits gives its posting back without
a similarity refresh. Real Postgres and pgvector ranking; the real place-set
rebuild, the real route and the real agent relation.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from tests.place_set_rows import NOW, place_set_job
from tracker.agents.operations.relations import SimilarInput
from tracker.agents.operations.relations import similar as agent_similar
from tracker.api.routers.jobs import similar_jobs
from tracker.company_store import OffBoardSlugs
from tracker.config import get_settings
from tracker.db.models import JobLineage, JobSimilarity, JobTwinLink
from tracker.lineage.place_sets import rebuild_place_sets, review_place_set_member
from tracker.lineage.twins import DETECTOR_VERSION as TWIN_DETECTOR_VERSION
from tracker.semantic.similarity import refresh_similarity

pytestmark = pytest.mark.asyncio

#: A different job at the same employer: its own title and its own text.
OTHER_TEXT = (
    "Lead the rail signalling programme end to end, run the supplier framework "
    "for track renewals and report weekly on possession planning and safety. "
) * 6


def _near(tilt: float) -> list[float]:
    """A unit vector `tilt` away from the role's own (`unit_vector()`, axis 0):
    larger tilts rank lower."""
    vec = [0.0] * get_settings().embedding_dim
    vec[0], vec[1] = 1.0, tilt
    norm = (1 + tilt * tilt) ** 0.5
    return [w / norm for w in vec]


async def _role(session, n: int, title: str, tilt: float):
    job = await place_set_job(session, n, "Leeds", title=title, body=OTHER_TEXT + title)
    job.embedding = _near(tilt)
    return job


async def _twin(session, a, b, *, status: str) -> None:
    lo, hi = sorted((a.id, b.id))
    session.add(JobTwinLink(
        job_a_id=lo, job_b_id=hi, method="title+embedding", score=0.97, title_similarity=0.8,
        confidence="auto", status=status, detector_version=TWIN_DETECTOR_VERSION,
    ))


async def _workspace(session):
    """The posting, the role's other listings, and four other roles at the
    same employer, nearest first: a direct twin, a repost sibling, a twin the
    person rejected, and a plain neighbour."""
    origin = await place_set_job(session, 1, "London")
    relisted = await place_set_job(session, 2, "London")  # the role again, same place
    elsewhere = await place_set_job(session, 3, "Bristol")  # the role in another city
    twin = await _role(session, 4, "Project Director - Rail Analytics", 0.05)
    repost = await _role(session, 5, "Project Director - Controls", 0.1)
    rejected_twin = await _role(session, 6, "Project Director - Rail Delivery", 0.15)
    plain = await _role(session, 7, "Project Director - Rail Signalling", 0.2)
    await _twin(session, origin, twin, status="pending")  # auto + pending: effective
    await _twin(session, origin, rejected_twin, status="rejected")
    lineage = JobLineage(company="aecom", root_job_id=origin.id, size=2, open_members=2,
                         first_seen=NOW, last_seen=NOW)
    session.add(lineage)
    await session.flush()
    origin.lineage_id = repost.lineage_id = lineage.id
    await session.commit()
    summary = await rebuild_place_sets(session)
    await session.commit()
    assert summary["members"] == 3, "the control: the three listings of the role form one set"
    return origin, relisted, elsewhere, twin, repost, rejected_twin, plain


async def _within(session, origin, limit: int) -> list[int]:
    body = await similar_jobs(origin.id, session, OffBoardSlugs(), scope="within", limit=limit)
    return [item["id"] for item in body["items"]]


@pytest.mark.parametrize("cached", [True, False], ids=["cache", "live"])
async def test_the_same_role_and_its_grouped_postings_take_no_slot(db_session, cached):
    origin, relisted, elsewhere, twin, repost, rejected_twin, plain = await _workspace(db_session)
    if cached:
        await refresh_similarity(db_session, full=True)
        await db_session.commit()

    shown = await _within(db_session, origin, limit=2)

    assert shown == [rejected_twin.id, plain.id]
    assert not {relisted.id, elsewhere.id, twin.id, repost.id} & set(await _within(db_session, origin, limit=10))


async def test_the_cache_keeps_the_grouped_postings(db_session):
    """Leaving them out is a read rule: the stored neighbours stay plain, so the
    role's other two listings are still the nearest ones the table holds. They
    are equally near, so either may rank first."""
    origin, relisted, elsewhere, *_ = await _workspace(db_session)
    await refresh_similarity(db_session, full=True)
    await db_session.commit()
    stored = (
        await db_session.scalars(
            select(JobSimilarity.neighbor_job_id)
            .where(JobSimilarity.job_id == origin.id, JobSimilarity.scope == "within")
            .order_by(JobSimilarity.rank)
            .limit(2)
        )
    ).all()
    assert set(stored) == {relisted.id, elsewhere.id}


async def test_a_listing_the_person_calls_a_different_role_comes_back_without_a_refresh(db_session):
    origin, relisted, _elsewhere, _twin, _repost, rejected_twin, _plain = await _workspace(db_session)
    await refresh_similarity(db_session, full=True)
    await db_session.commit()
    assert relisted.id not in await _within(db_session, origin, limit=2)

    await review_place_set_member(db_session, relisted.id, "different")
    await db_session.commit()

    assert await _within(db_session, origin, limit=2) == [relisted.id, rejected_twin.id]


async def test_the_assistant_reads_the_same_list(db_session):
    origin, *_ = await _workspace(db_session)
    roles, _fitted = await agent_similar(db_session, SimilarInput(opportunity_id=origin.id, scope="within", limit=2))
    assert [job_id for job_id, _score in roles.similar] == await _within(db_session, origin, limit=2)
