"""A run's id list reaches Postgres as one parameter, however long it is.

The Postgres wire protocol refuses a statement with more than 32767 bind
parameters, and an expanded `IN (...)` spends one per id. A run that touches
more postings than that would fail the fatal fingerprint pass, skip every pass
after it, and fail the same way on every later full run. Each pass that reads a
run's (or the whole corpus's) ids is exercised here with more ids than the
limit, on a real database: the error is raised by the driver, never by a mock.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.operations.duplicates import _yours
from tracker.content import content_fingerprint, fingerprint_content
from tracker.db.models import Favorite, Job, JobFeedback, PickBrief, PickRun, PickVerdict, Pursuit
from tracker.intelligence_runtime.disclosed_comp import owed_ids, settle_stored_bands
from tracker.lineage.detect import detect_lineage
from tracker.lineage.twins import detect_twins
from tracker.picks.verdicts import reacted_since, reactions_of, standing_picks_of
from tracker.scope.projection import recompute_saved_scope
from tracker.skills.extract import extract_requirements
from tracker.workflows.post_passes import pending_roles, reclassify_domains, reclassify_places

pytestmark = pytest.mark.asyncio

#: More ids than one statement may carry as separate parameters (32767).
RUN_SIZE = 33_000


async def _seed(session: AsyncSession, count: int) -> list[int]:
    """`count` open postings. A multi-row insert: SQLAlchemy splits it into
    statements under the limit, with the model's own column defaults."""
    await session.execute(insert(Job), [
        {
            "company": "acme", "req_id": str(n), "dedupe_key": f"acme:{n}", "title": f"Engineer {n}",
            "url": f"https://x.test/{n}", "level_band": "senior",
            "description_text": f"Build systems, posting {n}",
        }
        for n in range(count)
    ])
    await session.commit()
    return list(await session.scalars(select(Job.id).order_by(Job.id)))


async def test_fingerprint_pass_takes_more_ids_than_the_parameter_limit(db_session):
    ids = await _seed(db_session, RUN_SIZE)
    assert len(ids) > 32_767

    bumped = await fingerprint_content(db_session, ids)
    await db_session.commit()

    assert bumped == RUN_SIZE, "every posting is new to the fingerprint"
    last = await db_session.get(Job, ids[-1])
    assert last is not None
    assert last.content_hash == content_fingerprint(last.title, last.description_text)
    unstamped = await db_session.scalar(
        select(func.count()).select_from(Job).where(Job.content_hash.is_(None))
    )
    assert unstamped == 0

    # Idempotent at this size too: nothing moved, so nothing is bumped.
    assert await fingerprint_content(db_session, ids) == 0


Read = Callable[[AsyncSession, list[int]], Awaitable[object]]

#: Every other pass that reads a run-sized id list. On an empty table: the
#: driver refuses the statement before any row is read, so no rows are needed.
READS: dict[str, Read] = {
    "skills": lambda s, ids: extract_requirements(s, ids),
    "settle_stored_bands": settle_stored_bands,
    "owed_ids": lambda s, ids: owed_ids(s, ids, "any-version"),
    "lineage": lambda s, ids: detect_lineage(s, ids, dry_run=True),
    "twins": lambda s, ids: detect_twins(s, ids, dry_run=True),
    "domains": reclassify_domains,
    "duplicates_yours": _yours,
    "roles": pending_roles,
    "places": reclassify_places,
    "scope": lambda s, ids: recompute_saved_scope(s, job_ids=ids),
    "reactions": reactions_of,
    "standing_picks": standing_picks_of,
}


@pytest.mark.parametrize("name", sorted(READS))
async def test_pass_reads_take_more_ids_than_the_parameter_limit(db_session, name):
    ids = list(range(1, RUN_SIZE + 1))
    await READS[name](db_session, ids)
    await db_session.rollback()


async def test_duplicates_queue_finds_the_persons_postings_among_more_ids_than_the_limit(db_session):
    """Which postings of a pending pair are the person's own: saved or pursued,
    read for a run-sized list on a real database. A saved posting outside the
    list stays out, and a listed posting neither saved nor pursued is not theirs."""
    ids = await _seed(db_session, RUN_SIZE)
    saved, pursued, outside = ids[-1], ids[-2], ids[0]
    db_session.add_all([Favorite(job_id=saved), Favorite(job_id=outside), Pursuit(job_id=pursued)])
    await db_session.commit()
    asked = ids[1:]
    assert len(asked) > 32_767

    assert await _yours(db_session, asked) == {saved, pursued}



async def test_a_standing_reaction_is_read_among_more_ids_than_the_limit(db_session):
    """What the person did with each posting an assistant judged, asked of a
    run-sized list: a save, a pursuit, and a Not for me that stands over both."""
    ids = await _seed(db_session, RUN_SIZE)
    saved, pursued, refused, outside = ids[-1], ids[-2], ids[-3], ids[0]
    db_session.add_all([
        Favorite(job_id=saved), Favorite(job_id=outside), Favorite(job_id=refused),
        Pursuit(job_id=pursued),
        JobFeedback(job_id=refused, verdict="dismissed", reason="pay", reason_text="too low"),
    ])
    await db_session.commit()
    asked = ids[1:]
    assert len(asked) > 32_767

    reactions = await reactions_of(db_session, asked)

    assert sorted(reactions) == sorted([saved, pursued, refused])
    assert reactions[saved].kind == "saved"
    assert reactions[pursued].kind == "pursued"
    assert (reactions[refused].kind, reactions[refused].reason) == ("not_for_me", "pay")
    assert outside not in reactions, "a saved posting outside the list stays out"


async def test_reactions_to_relay_are_found_among_more_standing_verdicts_than_the_limit(db_session):
    """`reacted_since` holds every standing verdict's posting, then every one of
    them the person reacted to. Both lists are the person's whole history, so
    neither is bounded by the code that builds it."""
    ids = await _seed(db_session, RUN_SIZE)
    since = datetime.now(UTC) - timedelta(days=1)
    # The brief the verdicts were made under: only a Remove deletes it.
    db_session.add(PickBrief(version=1, status="active", body={}, made_by="person"))
    db_session.add(PickRun(id="run_long", brief_version=1))
    await db_session.flush()
    await db_session.execute(insert(PickVerdict), [
        {
            "job_id": job_id, "content_hash": f"h{job_id}", "brief_version": 1, "verdict": "pick",
            "run_id": "run_long",
        }
        for job_id in ids
    ])
    await db_session.execute(insert(Favorite), [{"job_id": job_id} for job_id in ids])
    await db_session.commit()

    reacted = await reacted_since(db_session, since, limit=5)

    assert len(reacted) == 5, "the newest reactions, however many stand"
    assert {item.reaction.kind for item in reacted if item.reaction} == {"saved"}
