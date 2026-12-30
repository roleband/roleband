"""Semantic "similar positions" — precomputed neighbors + on-demand fallback.

`refresh_similarity` fills `job_similarity` with each job's top-K nearest neighbors by
embedding cosine distance (pgvector `<=>`), split into `within` (same company) and
`cross` (other companies) scopes. Runs as the `similarity` post-pass every scrape
(whole-corpus, so capped runs included); the CLI serves manual
rebuilds.

`similar_for_job` serves the API: it reads the precomputed table, falling back to a
live ANN query when the cache cannot answer (so the Drawer never shows a stale "no
matches").

One contract for both paths, applied before the
limit: a neighbour is open, in scope, embedded, and not at a company the reader
hid (`_ELIGIBLE`), and it is not a posting the source's own page already shows
as the same role or a related one (`_APART`). A cached row is valid only while its stored score is still the
cosine of the two CURRENT vectors, so re-embedding either side retires it without
a stamp on the row. The cache answers only when it holds `limit` valid eligible
rows; otherwise the live query does, so a vacancy (a neighbour that closed, left
scope or is hidden) is filled by a current neighbour, never by a stale score.

It keeps the table current at the cost of what changed, not of the corpus: it
recomputes a source only when its answer can have moved, and the result is the
table a full rebuild would write. A full rebuild still runs every `FULL_EVERY`,
for the one change no row records: a closed posting that reopens is a valid
neighbour again. Both compare the vectors in memory (`semantic.nearest`) and
commit in batches, so a run that is cut short keeps what it saved.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.config import get_settings
from tracker.db.ids import among
from tracker.db.models import Job, JobSimilarity
from tracker.db.session import commit_in_batches, session_scope
from tracker.lineage.twins import TWIN_EFFECTIVE_SQL
from tracker.semantic.nearest import VectorTable
from tracker.settings_store import SimilarityMarks, get_similarity_marks, set_similarity_marks

logger = logging.getLogger(__name__)

_SCOPE_OP = {"within": "=", "cross": "<>"}

#: Which neighbour may be offered, for the live query and the cache alike: `n`
#: is the neighbour, `:hidden` the companies the reader hid.
_ELIGIBLE = """
    n.status = 'open'
    AND n.in_scope IS true
    AND n.embedding IS NOT NULL
    AND NOT (n.company = ANY(CAST(:hidden AS text[])))
"""

#: A neighbour the source's page does not already show in one of its decks: a
#: member of its repost lineage, a direct twin, or another posting of its place
#: set. Applied when a list is read, never when the cache is written: the cache
#: keeps the plain nearest neighbours, so a twin the person rejects or a place
#: set they split takes its slot back at once, without a refresh.
_APART = f"""
    (j.lineage_id IS NULL OR n.lineage_id IS DISTINCT FROM j.lineage_id)
    AND NOT EXISTS (
        SELECT 1 FROM job_twin_link
        WHERE job_a_id = LEAST(j.id, n.id) AND job_b_id = GREATEST(j.id, n.id)
          AND {TWIN_EFFECTIVE_SQL}
    )
    AND NOT EXISTS (
        SELECT 1 FROM job_place_set_member pj
        JOIN job_place_set_member pn ON pn.set_id = pj.set_id
        WHERE pj.job_id = j.id AND pn.job_id = n.id
          AND pj.status = 'auto' AND pn.status = 'auto'
    )
"""

#: How far a cached score may sit from the current cosine and still be the
#: same pair of vectors (float rounding only).
_SCORE_TOLERANCE = 1e-6

#: A source: a posting that gets neighbours of its own, open or not.
_SOURCE = "j.in_scope IS true AND j.embedding IS NOT NULL"

#: How long the incremental refresh may run without a full rebuild.
FULL_EVERY = timedelta(days=7)

#: Sources recomputed in one transaction.
_BATCH = 2000

#: Neighbours found in memory beyond the ones kept. Single precision cannot
#: order two that are nearly as near, so the database chooses among these.
_SPARE = 5

#: How far the database's cosine may sit from the one found in memory and the
#: vectors still be the ones that were read. Wider than single precision strays,
#: and too narrow to change who is near.
_MOVED = 1e-4

#: Vectors read from the database at a time.
_READ = 4000

#: Pairs too close to tell in memory that the database compares at a time.
_PAIRS = 50_000


async def _live_neighbors(
    session: AsyncSession,
    job_id: int,
    scopes: list[str],
    limit: int,
    hidden: Sequence[str] = (),
) -> list[tuple[int, float]]:
    """Compare one source with every posting, for the given scopes, merged by score."""
    merged: list[tuple[int, float]] = []
    for scope in scopes:
        op = _SCOPE_OP[scope]
        rows = (
            await session.execute(
                text(
                    f"""
                    SELECT n.id AS nid, 1 - (n.embedding <=> j.embedding) AS score
                    FROM jobs j JOIN jobs n ON n.id <> j.id
                    WHERE j.id = :job_id
                      AND j.embedding IS NOT NULL
                      AND {_ELIGIBLE}
                      AND {_APART}
                      AND n.company {op} j.company
                    ORDER BY n.embedding <=> j.embedding
                    LIMIT :k
                    """
                ),
                {"job_id": job_id, "k": limit, "hidden": list(hidden)},
            )
        ).all()
        merged.extend((r.nid, float(r.score)) for r in rows)
    merged.sort(key=lambda t: t[1], reverse=True)
    return merged[:limit]


async def _cached_neighbors(
    session: AsyncSession, job_id: int, scopes: list[str], limit: int, hidden: Sequence[str]
) -> list[tuple[int, float]] | None:
    """The cache's answer, or None when it cannot give one: fewer than `limit`
    valid eligible rows, or any row whose vectors have moved since."""
    rows = (
        await session.execute(
            text(
                f"""
                SELECT s.neighbor_job_id AS nid, s.score,
                       1 - (n.embedding <=> j.embedding) AS current
                FROM job_similarity s
                JOIN jobs j ON j.id = s.job_id
                JOIN jobs n ON n.id = s.neighbor_job_id
                WHERE s.job_id = :job_id
                  AND s.scope = ANY(CAST(:scopes AS text[]))
                  AND j.embedding IS NOT NULL
                  AND {_ELIGIBLE}
                  AND {_APART}
                ORDER BY s.score DESC
                LIMIT :k
                """
            ),
            {"job_id": job_id, "scopes": scopes, "k": limit, "hidden": list(hidden)},
        )
    ).all()
    if len(rows) < limit or any(abs(r.score - r.current) > _SCORE_TOLERANCE for r in rows):
        return None
    return [(r.nid, float(r.score)) for r in rows]


async def _read_vectors(session: AsyncSession) -> VectorTable:
    """Every source's vector. A posting that goes while this reads keeps an
    empty one, and `_recompute` writes nothing for it."""
    sources = (
        await session.execute(
            text(f"SELECT j.id, j.company, j.status = 'open' AS is_open FROM jobs j WHERE {_SOURCE}")
        )
    ).all()
    ids = [row.id for row in sources]
    size = get_settings().embedding_dim
    vectors = VectorTable([(row.id, row.company, row.is_open) for row in sources], size)
    # pgvector's binary form: a 4-byte header, then big-endian floats.
    form = np.dtype([("header", "V4"), ("vector", ">f4", (size,))])
    for start in range(0, len(ids), _READ):
        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, vector_send(embedding) AS vector FROM jobs
                    WHERE id = ANY(CAST(:ids AS bigint[])) AND embedding IS NOT NULL
                    """
                ),
                {"ids": ids[start:start + _READ]},
            )
        ).all()
        if rows:
            read = np.frombuffer(b"".join(row.vector for row in rows), dtype=form)["vector"]
            vectors.fill([row.id for row in rows], read.astype(np.float32))
    return vectors


async def _recompute(session: AsyncSession, vectors: VectorTable, ids: Collection[int], k: int) -> int:
    """Replace each source's rows with its current neighbours. Returns rows written.

    The database scores and ranks what `vectors` found, and keeps `k`: the cache
    compares a stored score with the database's own cosine (`_SCORE_TOLERANCE`).

    A re-embed can commit while the refresh runs. A source whose vector, or that
    of a neighbour found for it, is no longer the one that was read gets no rows:
    the next refresh takes it for new. Rows chosen for the old vector would carry
    the new one's scores, and nothing would tell that they are wrong."""
    sources, neighbours, cosines = await asyncio.to_thread(vectors.nearest, ids, k + _SPARE)
    await session.execute(delete(JobSimilarity).where(among(JobSimilarity.job_id, ids)))
    written = await session.scalars(
        text(
            f"""
            WITH scored AS (
                SELECT j.id AS job_id, n.id AS neighbor_job_id,
                       CASE WHEN n.company = j.company THEN 'within' ELSE 'cross' END AS scope,
                       1 - (n.embedding <=> j.embedding) AS score, found.cosine
                FROM unnest(
                    CAST(:sources AS bigint[]), CAST(:neighbours AS bigint[]), CAST(:cosines AS float8[])
                ) AS found(job_id, neighbor_id, cosine)
                JOIN jobs j ON j.id = found.job_id
                JOIN jobs n ON n.id = found.neighbor_id
                WHERE {_SOURCE} AND n.status = 'open' AND n.in_scope IS true AND n.embedding IS NOT NULL
            ), ranked AS (
                SELECT *, row_number() OVER (PARTITION BY job_id, scope ORDER BY score DESC, neighbor_job_id) - 1 AS rank,
                       bool_or(abs(score - cosine) > :moved) OVER (PARTITION BY job_id) AS moved
                FROM scored
            )
            INSERT INTO job_similarity (job_id, neighbor_job_id, scope, rank, score)
            SELECT job_id, neighbor_job_id, scope, rank, score FROM ranked WHERE rank < :k AND NOT moved
            RETURNING id
            """
        ),
        {"sources": sources, "neighbours": neighbours, "cosines": cosines, "k": k, "moved": _MOVED},
    )
    return len(written.all())


async def _new_sources(session: AsyncSession) -> set[int]:
    """Sources with no rows at all: just embedded, just in scope, just seen."""
    rows = await session.execute(
        text(
            f"""
            SELECT j.id FROM jobs j
            WHERE {_SOURCE}
              AND NOT EXISTS (SELECT 1 FROM job_similarity s WHERE s.job_id = j.id)
            """
        )
    )
    return {r[0] for r in rows}


async def _invalid_sources(session: AsyncSession) -> set[int]:
    """Sources holding a row that is no longer a valid neighbour: it closed,
    left scope or lost its vector, or either side was re-embedded so the stored
    score is not the cosine any more."""
    rows = await session.execute(
        text(
            """
            SELECT DISTINCT s.job_id FROM job_similarity s
            JOIN jobs j ON j.id = s.job_id
            JOIN jobs n ON n.id = s.neighbor_job_id
            WHERE NOT (n.status = 'open' AND n.in_scope IS true AND n.embedding IS NOT NULL)
               OR abs(s.score - (1 - (n.embedding <=> j.embedding))) > :tol
            """
        ),
        {"tol": _SCORE_TOLERANCE},
    )
    return {r[0] for r in rows}


async def _moved(session: AsyncSession, since: datetime) -> set[int]:
    """Sources whose vector was written after `since`."""
    rows = await session.scalars(
        select(Job.id).where(Job.in_scope.is_(True), Job.embedding.isnot(None), Job.embedded_at > since)
    )
    return set(rows.all())


async def _displaced(
    session: AsyncSession, vectors: VectorTable, arrivals: set[int], stale: set[int], k: int
) -> set[int]:
    """Sources an arrival now belongs among: a valid neighbour that is new or
    moved, nearer to the source than its farthest kept neighbour in that scope,
    or in a scope where the source keeps fewer than `k`. The nearest-neighbour
    relation is not symmetric, so this is read from every source, not from the
    arrival's own list. The `stale` are recomputed anyway, and left out.

    A source that already lists the arrival is left out, so a refresh that was
    cut short does not start its finished sources again. For the same reason an
    arrival exactly as near as the farthest neighbour displaces nothing: the
    source would be recomputed, need not list it, and be found again."""
    if not arrivals:
        return set()
    full: dict[str, dict[int, float]] = {"within": {}, "cross": {}}
    floors = await session.execute(
        text("SELECT job_id, scope, min(score) AS floor FROM job_similarity GROUP BY job_id, scope HAVING count(*) >= :k"),
        {"k": k},
    )
    for row in floors:
        full[row.scope][row.job_id] = row.floor
    listed = await session.execute(
        text("SELECT job_id, neighbor_job_id FROM job_similarity WHERE neighbor_job_id = ANY(CAST(:arrivals AS bigint[]))"),
        {"arrivals": sorted(arrivals)},
    )
    outranked, close = await asyncio.to_thread(
        vectors.displaced, arrivals, within=full["within"], cross=full["cross"],
        listed=[(row.job_id, row.neighbor_job_id) for row in listed], leave_out=stale, tolerance=_SCORE_TOLERANCE,
    )
    for start in range(0, len(close), _PAIRS):
        sources, nearby = close[start:start + _PAIRS].T.tolist()
        nearer = await session.scalars(
            text(
                """
                SELECT DISTINCT j.id
                FROM unnest(CAST(:sources AS bigint[]), CAST(:arrivals AS bigint[])) AS pair(job_id, arrival_id)
                JOIN jobs j ON j.id = pair.job_id
                JOIN jobs n ON n.id = pair.arrival_id
                WHERE 1 - (n.embedding <=> j.embedding) > (
                    SELECT min(s.score) FROM job_similarity s
                    WHERE s.job_id = j.id
                      AND s.scope = CASE WHEN n.company = j.company THEN 'within' ELSE 'cross' END
                )
                """
            ),
            {"sources": sources, "arrivals": nearby},
        )
        outranked.update(nearer.all())
    return outranked


async def refresh_similarity(
    session: AsyncSession, *, k: int = 10, full: bool = False, now: datetime | None = None
) -> int:
    """Bring the neighbour table up to date. Returns rows written.

    A source that left (out of scope, no vector) loses its rows first. Then come
    the sources that an arrival (a source new to the table, or re-embedded since
    the last refresh) now outranks a kept neighbour of, and after them the
    arrivals and every source whose own rows no longer hold. With `full`, an
    empty table, or no full rebuild within `FULL_EVERY`, every other source
    follows.

    Commits in batches on `session`, and each condition above is read from the
    table, so a run that was cut short leaves the next one only the rest. That
    is why the displaced come before the arrivals: an arrival that has rows is
    no longer new, and nothing else tells whom it displaces. A full rebuild
    keeps its place in the marks."""
    now = now or datetime.now(UTC)
    await session.execute(
        text(f"DELETE FROM job_similarity s USING jobs j WHERE j.id = s.job_id AND NOT ({_SOURCE})")
    )
    marks = await get_similarity_marks(session)
    written = 0
    done: set[int] = set()
    vectors: VectorTable | None = None

    async def recompute(ids: Collection[int], what: str, *, rebuilding: SimilarityMarks | None = None) -> None:
        nonlocal written, vectors
        if not ids:
            return
        if vectors is None:
            vectors = await _read_vectors(session)
        held = vectors

        async def work(chunk_session: AsyncSession, chunk: list[int]) -> int:
            rows = await _recompute(chunk_session, held, chunk, k)
            if rebuilding is not None:
                await set_similarity_marks(chunk_session, replace(rebuilding, rebuilt_through=chunk[-1]))
            return rows

        written += await commit_in_batches(
            sorted(ids), work, size=_BATCH, label=what, session=session,
            report=lambda line: logger.info("similarity: %s", line),
        )
        done.update(ids)

    empty = (await session.scalar(select(JobSimilarity.id).limit(1))) is None
    changed = displaced = 0
    if empty or marks.refreshed_at is None:
        marks = SimilarityMarks(refreshed_at=now)
    else:
        arrivals = await _new_sources(session) | await _moved(session, marks.refreshed_at)
        stale = arrivals | await _invalid_sources(session)
        if arrivals:
            vectors = await _read_vectors(session)
            outranked = await _displaced(session, vectors, arrivals, stale, k)
            displaced = len(outranked)
            await recompute(outranked, "displaced jobs")
        changed = len(stale)
        await recompute(stale, "changed jobs")
        marks = replace(marks, refreshed_at=now)
    await set_similarity_marks(session, marks)
    await session.commit()

    if not (full or marks.full_at is None or marks.rebuilding_since or now - marks.full_at >= FULL_EVERY):
        logger.info("similarity refreshed: %d rows over %d changed and %d displaced jobs", written, changed, displaced)
        return written

    if marks.rebuilding_since is None:
        marks = replace(marks, rebuilding_since=now, rebuilt_through=0)
    rest = await session.scalars(
        select(Job.id).where(Job.in_scope.is_(True), Job.embedding.isnot(None), Job.id > marks.rebuilt_through)
    )
    await recompute(set(rest.all()) - done, "jobs of a full rebuild", rebuilding=marks)
    await set_similarity_marks(
        session, replace(marks, full_at=marks.rebuilding_since, rebuilding_since=None, rebuilt_through=0)
    )
    await session.commit()
    logger.info("similarity rebuilt: %d rows over %d jobs", written, len(done))
    return written


async def similar_for_job(
    session: AsyncSession,
    job_id: int,
    scope: str = "cross",
    limit: int = 8,
    hidden: Sequence[str] = (),
) -> list[tuple[int, float]]:
    """Return [(neighbor_job_id, score), ...] for a job: the cache when it can
    answer in full, the live query otherwise. `hidden` companies never take a
    slot."""
    scopes = ["within", "cross"] if scope == "all" else [scope]
    cached = await _cached_neighbors(session, job_id, scopes, limit, hidden)
    if cached is not None:
        return cached
    return await _live_neighbors(session, job_id, scopes, limit, hidden)


async def _run(k: int, full: bool) -> int:
    async with session_scope() as session:
        return await refresh_similarity(session, k=k, full=full)


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the job similarity neighbor table.")
    parser.add_argument("-k", type=int, default=10, help="neighbors per scope per job")
    parser.add_argument("--full", action="store_true", help="recompute every source, not only what changed")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)
    written = asyncio.run(_run(args.k, args.full))
    print({"similarity_rows": written})


if __name__ == "__main__":
    main()
