"""The neighbour table is refreshed at the cost of what changed.

A full rebuild recomputes every posting's neighbours on every run, which on a
real corpus is hours of queries for a table that barely moves. The refresh
recomputes only the sources whose answer can have changed, and the contract is
that it lands on exactly the table a full rebuild writes. Real Postgres and
pgvector ranking.
"""

from __future__ import annotations

import math
from datetime import timedelta

import numpy as np
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.factories import T0, make_job
from tracker.config import get_settings
from tracker.db.models import Job, JobSimilarity
from tracker.semantic import similarity
from tracker.semantic.similarity import FULL_EVERY, refresh_similarity

pytestmark = pytest.mark.asyncio

K = 2


def _at(degrees: float) -> list[float]:
    """A unit vector at an angle in the first plane: cosine falls with the angle
    between two postings, so the nearest neighbours are the nearest angles."""
    vec = [0.0] * get_settings().embedding_dim
    vec[0], vec[1] = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return vec


def _posting(key: str, company: str, degrees: float, **over) -> Job:
    over.setdefault("embedded_at", T0)
    return make_job(key, company=company, dedupe_key=f"{company}:{key}", embedding=_at(degrees), **over)


async def _table(db_session) -> set[tuple[int, str, int, int]]:
    rows = (await db_session.execute(select(JobSimilarity))).scalars().all()
    return {(r.job_id, r.scope, r.rank, r.neighbor_job_id) for r in rows}


async def _refresh(db_session, *, at, full=False) -> int:
    written = await refresh_similarity(db_session, k=K, full=full, now=at)
    await db_session.commit()
    return written


async def _corpus(db_session) -> dict[str, Job]:
    # Distinct angles everywhere, so no two distances tie.
    jobs = {
        "a1": _posting("a1", "apple", 0), "a2": _posting("a2", "apple", 7), "a3": _posting("a3", "apple", 19),
        "g1": _posting("g1", "google", 3), "g2": _posting("g2", "google", 11), "g3": _posting("g3", "google", 31),
        "m1": _posting("m1", "meta", 5), "m2": _posting("m2", "meta", 23), "m3": _posting("m3", "meta", 61),
    }
    db_session.add_all(jobs.values())
    await db_session.commit()
    await _refresh(db_session, at=T0 + timedelta(minutes=1))
    return jobs


async def test_a_refresh_after_real_changes_is_the_table_a_full_rebuild_writes(db_session):
    jobs = await _corpus(db_session)
    later = T0 + timedelta(hours=1)
    # A new posting, one that closed, one re-embedded, one that left scope.
    db_session.add(_posting("n1", "openai", 9, embedded_at=later))
    await db_session.execute(update(Job).where(Job.id == jobs["g2"].id).values(status="closed"))
    await db_session.execute(
        update(Job).where(Job.id == jobs["m2"].id).values(embedding=_at(2), embedded_at=later)
    )
    await db_session.execute(update(Job).where(Job.id == jobs["a3"].id).values(in_scope=False))
    await db_session.commit()

    await _refresh(db_session, at=later + timedelta(minutes=1))
    refreshed = await _table(db_session)
    await _refresh(db_session, at=later + timedelta(minutes=2), full=True)
    assert refreshed == await _table(db_session)


def _spy(monkeypatch, *, stop_after: int | None = None) -> list[int]:
    """The sources a refresh recomputes, in order, and its work cut off once
    `stop_after` batches are saved."""
    asked: list[int] = []
    batches = 0
    real = similarity._recompute

    async def recompute(session, vectors, ids, k):
        nonlocal batches
        if batches == stop_after:
            raise RuntimeError("cut off")
        batches += 1
        asked.extend(ids)
        return await real(session, vectors, ids, k)

    monkeypatch.setattr(similarity, "_recompute", recompute)
    return asked


async def _cut_off(db_session, monkeypatch, *, after: int, at) -> list[int]:
    """A refresh that saves one source at a time and dies after `after` of them."""
    with monkeypatch.context() as patch:
        patch.setattr(similarity, "_BATCH", 1)
        asked = _spy(patch, stop_after=after)
        with pytest.raises(RuntimeError, match="cut off"):
            await refresh_similarity(db_session, k=K, now=at)
        await db_session.rollback()
    return asked


async def test_nothing_changed_means_nothing_is_recomputed(db_session, monkeypatch):
    await _corpus(db_session)
    before = {r.id for r in (await db_session.execute(select(JobSimilarity))).scalars()}
    asked = _spy(monkeypatch)
    assert await _refresh(db_session, at=T0 + timedelta(hours=1)) == 0
    assert asked == []
    assert {r.id for r in (await db_session.execute(select(JobSimilarity))).scalars()} == before


async def test_an_arrival_joins_a_source_it_does_not_list_itself(db_session):
    """Nearest neighbours are not symmetric. A lone posting far from a tight
    group keeps two of the group; a new posting at the group's edge is nearer
    to it than its second, yet the lone one is not among the newcomer's own
    two. Reading displacement from the newcomer's list would miss it."""
    group = [_posting(f"c{i}", f"co{i}", angle) for i, angle in enumerate((0, 2, 4, 6))]
    lone = _posting("lone", "solo", 60)
    db_session.add_all([*group, lone])
    await db_session.commit()
    await _refresh(db_session, at=T0 + timedelta(minutes=1))

    later = T0 + timedelta(hours=1)
    edge = _posting("edge", "newco", 10, embedded_at=later)
    db_session.add(edge)
    await db_session.commit()
    await _refresh(db_session, at=later + timedelta(minutes=1))

    lone_cross = (await db_session.execute(
        select(JobSimilarity.neighbor_job_id).where(JobSimilarity.job_id == lone.id, JobSimilarity.scope == "cross")
        .order_by(JobSimilarity.rank)
    )).scalars().all()
    edge_cross = (await db_session.execute(
        select(JobSimilarity.neighbor_job_id).where(JobSimilarity.job_id == edge.id, JobSimilarity.scope == "cross")
    )).scalars().all()
    assert lone.id not in edge_cross, "the fixture must be asymmetric to prove anything"
    assert lone_cross[0] == edge.id


async def test_a_full_rebuild_still_runs_once_the_last_is_old_enough(db_session, monkeypatch):
    await _corpus(db_session)
    asked = _spy(monkeypatch)
    await _refresh(db_session, at=T0 + FULL_EVERY - timedelta(minutes=1))
    assert asked == []
    await _refresh(db_session, at=T0 + FULL_EVERY + timedelta(minutes=2))
    assert len(asked) == len(set(asked)) == 9, "every source, as the reopened posting no row records needs"


async def test_a_posting_re_embedded_next_to_a_source_joins_its_neighbours(db_session):
    """The only change is one posting's new text: its vector moves next to a
    source that did not list it and has no other reason to be recomputed."""
    jobs = await _corpus(db_session)
    a1_cross = select(JobSimilarity.neighbor_job_id).where(
        JobSimilarity.job_id == jobs["a1"].id, JobSimilarity.scope == "cross"
    ).order_by(JobSimilarity.rank)
    assert jobs["m3"].id not in (await db_session.execute(a1_cross)).scalars().all()

    later = T0 + timedelta(hours=1)
    await db_session.execute(
        update(Job).where(Job.id == jobs["m3"].id).values(embedding=_at(1), embedded_at=later)
    )
    await db_session.commit()
    await _refresh(db_session, at=later + timedelta(minutes=1))
    assert (await db_session.execute(a1_cross)).scalars().all()[0] == jobs["m3"].id
    refreshed = await _table(db_session)
    await _refresh(db_session, at=later + timedelta(minutes=2), full=True)
    assert refreshed == await _table(db_session)


async def test_a_reopened_posting_is_a_neighbour_again_after_a_full_rebuild(db_session):
    jobs = await _corpus(db_session)
    await db_session.execute(update(Job).where(Job.id == jobs["g1"].id).values(status="closed"))
    await db_session.commit()
    await _refresh(db_session, at=T0 + timedelta(hours=1))
    await db_session.execute(update(Job).where(Job.id == jobs["g1"].id).values(status="open"))
    await db_session.commit()
    nearest = select(JobSimilarity.neighbor_job_id).where(
        JobSimilarity.job_id == jobs["a1"].id, JobSimilarity.scope == "cross", JobSimilarity.rank == 0
    )
    await _refresh(db_session, at=T0 + timedelta(hours=2))
    assert await db_session.scalar(nearest) == jobs["m1"].id
    await _refresh(db_session, at=T0 + FULL_EVERY + timedelta(hours=1))
    assert await db_session.scalar(nearest) == jobs["g1"].id


@pytest.mark.parametrize("saved", range(8))
async def test_a_refresh_cut_off_anywhere_is_finished_by_the_next(db_session, monkeypatch, saved):
    """The posting that enters scope is the hard one: it was embedded long ago,
    so once it has rows of its own nothing but the sources it displaces still
    shows that it arrived."""
    late = _posting("late", "netflix", 4, in_scope=False)
    db_session.add(late)
    moved = (await _corpus(db_session))["m2"].id
    later = T0 + timedelta(hours=1)
    await db_session.execute(update(Job).where(Job.id == late.id).values(in_scope=True))
    await db_session.execute(
        update(Job).where(Job.id == moved).values(embedding=_at(2), embedded_at=later)
    )
    await db_session.commit()

    first = await _cut_off(db_session, monkeypatch, after=saved, at=later + timedelta(minutes=1))
    assert len(first) == saved
    with monkeypatch.context() as patch:
        second = _spy(patch)
        await _refresh(db_session, at=later + timedelta(minutes=2))
    # The re-embedded posting is read again until a refresh completes.
    assert not set(first) & set(second) - {moved}

    refreshed = await _table(db_session)
    await _refresh(db_session, at=later + timedelta(minutes=3), full=True)
    assert refreshed == await _table(db_session)


async def test_a_full_rebuild_cut_off_goes_on_from_the_last_source_it_saved(db_session, monkeypatch):
    every = sorted(job.id for job in (await _corpus(db_session)).values())
    due = T0 + FULL_EVERY + timedelta(hours=1)
    first = await _cut_off(db_session, monkeypatch, after=4, at=due)
    # No refresh is needed for the rest to be owed: the next run is not itself due.
    asked = _spy(monkeypatch)
    await _refresh(db_session, at=due + timedelta(minutes=10))
    assert first + asked == every
    asked.clear()
    await _refresh(db_session, at=due + timedelta(minutes=20))
    assert asked == []


async def test_a_first_build_cut_off_is_finished_by_the_next(db_session, monkeypatch):
    jobs = [_posting(f"p{i}", f"co{i % 3}", i * i) for i in range(7)]
    db_session.add_all(jobs)
    await db_session.commit()
    every = sorted(job.id for job in jobs)
    first = await _cut_off(db_session, monkeypatch, after=3, at=T0 + timedelta(minutes=1))
    with monkeypatch.context() as patch:
        second = _spy(patch)
        await _refresh(db_session, at=T0 + timedelta(minutes=2))
    assert sorted(first + second) == every
    built = await _table(db_session)
    await _refresh(db_session, at=T0 + timedelta(minutes=3), full=True)
    assert built == await _table(db_session)


async def test_a_stored_score_is_the_database_s_own(db_session, monkeypatch):
    """The vectors are compared in single precision and at any length. A score
    kept from that comparison would read as a vector that moved, and every
    refresh would start the table again."""
    rng = np.random.default_rng(7)
    size = get_settings().embedding_dim
    db_session.add_all([
        make_job(f"r{i}", company=f"co{i % 4}", dedupe_key=f"r{i}", embedded_at=T0,
                 embedding=(rng.normal(size=size) * (i + 1)).tolist())
        for i in range(24)
    ])
    await db_session.commit()
    await _refresh(db_session, at=T0 + timedelta(minutes=1))
    pairs = await db_session.execute(text(
        "SELECT s.score, 1 - (n.embedding <=> j.embedding) AS current FROM job_similarity s"
        " JOIN jobs j ON j.id = s.job_id JOIN jobs n ON n.id = s.neighbor_job_id"
    ))
    assert all(row.score == row.current for row in pairs)
    asked = _spy(monkeypatch)
    await _refresh(db_session, at=T0 + timedelta(minutes=2))
    assert asked == []


def _beside(offset: float) -> list[float]:
    vec = [0.0] * get_settings().embedding_dim
    vec[0], vec[1] = 1.0, offset
    return vec


@pytest.mark.parametrize("offsets", [(0.0001, 0.0003, 0.0004), (0.0004, 0.0003, 0.0001)])
async def test_the_nearer_of_two_almost_equal_postings_is_kept(db_session, offsets):
    """Single precision scores all of these 1: only the database tells them apart."""
    source = _posting("source", "solo", 0)
    near = {offset: make_job(f"n{offset}", company="other", dedupe_key=f"n{offset}", embedded_at=T0,
                             embedding=_beside(offset)) for offset in offsets}
    db_session.add_all([source, *near.values()])
    await db_session.commit()
    await refresh_similarity(db_session, k=1, now=T0 + timedelta(minutes=1))
    kept = select(JobSimilarity.neighbor_job_id).where(JobSimilarity.job_id == source.id)
    assert (await db_session.scalars(kept)).all() == [near[0.0001].id]


async def test_an_arrival_nearer_by_a_hair_takes_the_place(db_session):
    source, listed = _posting("source", "solo", 0), _posting("listed", "one", 0.10)
    db_session.add_all([source, listed])
    await db_session.commit()
    await refresh_similarity(db_session, k=1, now=T0 + timedelta(minutes=1))
    later = T0 + timedelta(hours=1)
    arrival = _posting("arrival", "two", 0.08, embedded_at=later)
    db_session.add(arrival)
    await db_session.commit()
    await refresh_similarity(db_session, k=1, now=later + timedelta(minutes=1))
    kept = select(JobSimilarity.neighbor_job_id).where(JobSimilarity.job_id == source.id)
    assert (await db_session.scalars(kept)).all() == [arrival.id]


async def test_an_arrival_that_only_ties_starts_nobody_again(db_session, monkeypatch):
    """One text listed many times: every copy is as near as the ones already
    kept. A source recomputed for a tie need not list the arrival, so a refresh
    cut off there would start the same sources again on every run."""
    db_session.add_all([_posting(f"copy{i}", f"co{i % 2}", 30) for i in range(12)])
    await db_session.commit()
    await refresh_similarity(db_session, k=1, now=T0 + timedelta(minutes=1))
    later = T0 + timedelta(hours=1)
    arrival = _posting("arrival", "co0", 30, embedded_at=later)
    db_session.add(arrival)
    await db_session.commit()
    asked = _spy(monkeypatch)
    await refresh_similarity(db_session, k=1, now=later + timedelta(minutes=1))
    assert asked == [arrival.id]


@pytest.mark.parametrize("moved", ["a1", "g1"])
async def test_a_posting_re_embedded_while_a_refresh_runs_is_put_right_by_the_next(db_session, monkeypatch, moved):
    """The vectors are read once and the scores come later. `embedded_at` is when
    the other transaction began, so by its date the new vector is already read."""
    job_id = (await _corpus(db_session))[moved].id
    other_session = async_sessionmaker(db_session.bind, expire_on_commit=False)
    read = similarity._read_vectors

    async def read_then_moved(session):
        vectors = await read(session)
        async with other_session() as other:
            await other.execute(
                update(Job).where(Job.id == job_id).values(embedding=_at(58), embedded_at=T0 + timedelta(minutes=59))
            )
            await other.commit()
        return vectors

    with monkeypatch.context() as patch:
        patch.setattr(similarity, "_read_vectors", read_then_moved)
        await _refresh(db_session, at=T0 + timedelta(hours=1), full=True)
    assert job_id not in {source for source, *_rest in await _table(db_session)}

    await _refresh(db_session, at=T0 + timedelta(hours=2))
    refreshed = await _table(db_session)
    await _refresh(db_session, at=T0 + timedelta(hours=3), full=True)
    assert refreshed == await _table(db_session)


async def test_no_neighbours_asked_for_writes_none(db_session):
    db_session.add_all([_posting("a", "one", 0), _posting("b", "two", 5)])
    await db_session.commit()
    assert await refresh_similarity(db_session, k=0, now=T0) == 0
    assert await _table(db_session) == set()
