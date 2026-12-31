"""A role a company lists again after moving its careers page continues its
history, over real Postgres.

After a move the old board's postings stay open until the new board has been
read in full without them (`company_store.record_board_move`), so a role the
new board lists appears while its old posting is still open. Judged by
`closed_at` alone that is two live listings at once, a duplicate, which never
links on its own: the role's age and history would wait for a person. What
the detector must see instead is that nothing has listed the old posting
since its board retired, so the new one is a repost.

Each negative control is a plausible over-reach, and each holds one guard of
the rule: the old posting still read by the live board, a new posting that
appeared before the old board retired, an old posting the new board read too,
an old posting seen after the new one appeared, and one with no record of the
board that listed it are all left as they were judged before.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from tests.factories import make_job
from tracker.company_store import record_board_move
from tracker.config import get_settings
from tracker.db.models import Job, JobLineageLink, SourceBinding, TrackedCompany
from tracker.db.repo import record_source_identity
from tracker.lineage import detect
from tracker.lineage.listing_time import gone_pairs

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
MOVED_AT = NOW - timedelta(days=5)
TITLE = "Staff Product Manager, Notebooks"


def _vector() -> list[float]:
    return [1.0] + [0.0] * (get_settings().embedding_dim - 1)


async def _company(db_session) -> SourceBinding:
    db_session.add(TrackedCompany(
        slug="hex", display="Hex", adapter="workable", board_token="hex", status="active",
        enabled=True, visible=True, source="directory-set", role_catalog_status="done",
    ))
    await db_session.flush()
    old = SourceBinding(company_slug="hex", connector_kind="adapter", connector_id="workable",
                        status="stable", closure_capability="authoritative",
                        created_at=NOW - timedelta(days=90))
    db_session.add(old)
    await db_session.flush()
    return old


async def _posting(db_session, key: str, binding: SourceBinding | None, *, first_seen: datetime,
                   last_seen: datetime) -> Job:
    job = make_job(key, company="hex", title=TITLE, embedding=_vector(), embedded_at=first_seen,
                   first_seen=first_seen, last_seen=last_seen)
    db_session.add(job)
    await db_session.flush()
    if binding is not None:
        await record_source_identity(db_session, binding_id=binding.id, job_id=job.id,
                                     source_key=job.dedupe_key, now=last_seen)
    return job


async def _move(db_session) -> SourceBinding:
    assert await record_board_move(db_session, "hex", adapter="ashby", board_token="hex", now=MOVED_AT)
    return await db_session.scalar(
        select(SourceBinding).where(SourceBinding.company_slug == "hex", SourceBinding.status != "retired")
    )


async def _link(db_session, old: Job, new: Job) -> JobLineageLink:
    await db_session.commit()
    await detect.detect_lineage(db_session, [old.id, new.id])
    await detect.rebuild_lineage_projection(db_session)
    await db_session.commit()
    links = (await db_session.scalars(select(JobLineageLink))).all()
    assert [(link.job_id, link.prior_job_id) for link in links] == [(new.id, old.id)]
    return links[0]


async def _role(db_session, job: Job) -> str | None:
    return await db_session.scalar(
        select(Job.lineage_role).where(Job.id == job.id).execution_options(populate_existing=True)
    )


async def test_a_role_listed_again_after_a_move_continues_its_history(db_session):
    old_board = await _company(db_session)
    old = await _posting(db_session, "wk-1", old_board,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=2))
    new_board = await _move(db_session)
    new = await _posting(db_session, "as-1", new_board,
                         first_seen=MOVED_AT + timedelta(days=1), last_seen=NOW)
    assert old.status == "open" and old.closed_at is None, "the move closes nothing yet"

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("repost", "auto")
    assert link.gap_days == 3, "gone since it was last listed, not since it first appeared"
    assert await _role(db_session, new) == "repost"


@pytest.mark.parametrize(("appeared", "gone"), [(1, True), (-1, False)])
async def test_a_posting_left_on_a_retired_board_was_gone_before_the_new_one(db_session, appeared, gone):
    """What a closing's notification asks of the pair (`listing_time.gone_pairs`),
    with the old posting closed days after the move and no miss on record. A
    posting that appeared before the old board retired was listed beside it."""
    old_board = await _company(db_session)
    old = await _posting(db_session, "wk-1", old_board,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=2))
    new_board = await _move(db_session)
    new = await _posting(db_session, "as-1", new_board,
                         first_seen=MOVED_AT + timedelta(days=appeared), last_seen=NOW)
    old.status, old.closed_at = "closed", NOW
    await db_session.flush()

    assert await gone_pairs(db_session, [(old.id, new.id)]) == ({(old.id, new.id)} if gone else set())


async def test_a_posting_the_live_board_still_lists_is_a_duplicate(db_session):
    board = await _company(db_session)
    old = await _posting(db_session, "wk-1", board, first_seen=NOW - timedelta(days=40), last_seen=NOW)
    new = await _posting(db_session, "wk-2", board, first_seen=NOW - timedelta(days=2), last_seen=NOW)

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("duplicate", "suspected")


async def test_a_posting_listed_before_the_move_is_a_duplicate(db_session):
    old_board = await _company(db_session)
    # Unseen since before the new posting appeared, but its board retired
    # after: when the new one appeared, the old one was still listed.
    old = await _posting(db_session, "wk-1", old_board,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=4))
    new = await _posting(db_session, "wk-2", old_board,
                         first_seen=MOVED_AT - timedelta(days=3), last_seen=MOVED_AT - timedelta(days=2))
    await _move(db_session)

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("duplicate", "suspected")


async def test_an_old_posting_the_new_board_also_lists_is_a_duplicate(db_session):
    old_board = await _company(db_session)
    old = await _posting(db_session, "wk-1", old_board,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=2))
    new_board = await _move(db_session)
    # The live new board read the old posting too, before the new one
    # appeared: it is that board's listing, not one a retired board left.
    read_on_new_board = MOVED_AT + timedelta(hours=12)
    await record_source_identity(db_session, binding_id=new_board.id, job_id=old.id,
                                 source_key=old.dedupe_key, now=read_on_new_board)
    old.last_seen = read_on_new_board
    new = await _posting(db_session, "as-1", new_board,
                         first_seen=MOVED_AT + timedelta(days=1), last_seen=NOW)

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("duplicate", "suspected")


async def test_a_posting_with_no_record_of_its_board_is_judged_as_before(db_session):
    await _company(db_session)
    old = await _posting(db_session, "wk-1", None,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=2))
    new_board = await _move(db_session)
    new = await _posting(db_session, "as-1", new_board,
                         first_seen=MOVED_AT + timedelta(days=1), last_seen=NOW)

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("duplicate", "suspected")


async def test_an_old_posting_seen_after_the_new_one_appeared_is_a_duplicate(db_session):
    old_board = await _company(db_session)
    old = await _posting(db_session, "wk-1", old_board,
                         first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT - timedelta(days=2))
    new_board = await _move(db_session)
    new = await _posting(db_session, "as-1", new_board,
                         first_seen=MOVED_AT + timedelta(days=1), last_seen=NOW)
    # A read that records no board saw the old posting after the new one appeared.
    old.last_seen = NOW

    link = await _link(db_session, old, new)

    assert (link.relation, link.confidence) == ("duplicate", "suspected")
