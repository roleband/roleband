"""A role's pursuit events, and the comments beside them in its History, read
in the order they were committed.

Writes to one role are serialised by the role write lock, but a transaction
can begin before another takes and releases that lock. A row stamped with its
transaction's start would then read as older than a row that was committed
before it, so a return would sort before the removal it answers: the stay
closes early and the time away is lost. Real Postgres, two sessions.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tracker.agents import applications, pipeline_record
from tracker.agents.pursuits import (
    CommentWrite,
    PursuitUpdate,
    add_comment,
    ensure_favorite,
    remove_from_pipeline,
    upsert_pursuit,
)
from tracker.db.models import Favorite, Job, Pursuit, PursuitEvent

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 10, 4, tzinfo=UTC)


async def _a_job(db_session) -> Job:
    job = Job(
        company="openai", req_id="r1", dedupe_key="openai:r1", title="Staff PM",
        url="https://careers.example.test/r1", first_seen=NOW, last_seen=NOW, status="open",
        level_band="staff",
    )
    db_session.add(job)
    await db_session.commit()
    return job


async def _applied(db_session, job: Job) -> None:
    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="applied"), actor="user")
    await db_session.commit()


async def _events(db_session) -> list[PursuitEvent]:
    return list((await db_session.scalars(select(PursuitEvent).order_by(PursuitEvent.id))).all())


async def _stays(db_session) -> list[pipeline_record.Stay]:
    (record,) = await pipeline_record.records(db_session)
    return record.stays


async def _removal_lands_inside_a_save(db_session, job: Job) -> None:
    """What `PUT /favorite` does when `DELETE /favorite` commits between its
    read of the job, which begins its transaction, and its save, which takes
    the role's lock."""
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as save, factory() as removal:
        assert await save.get(Job, job.id) is not None
        await remove_from_pipeline(removal, job.id)
        await removal.commit()
        assert await ensure_favorite(save, job.id) is True
        await save.commit()


async def test_a_return_that_began_before_the_removal_still_reads_after_it(db_session):
    job = await _a_job(db_session)
    await _applied(db_session, job)

    await _removal_lands_inside_a_save(db_session, job)

    events = await _events(db_session)
    assert [e.event_type for e in events] == ["created", "removed", "returned"]
    assert [e.created_at for e in events] == sorted(e.created_at for e in events), (
        "a later commit is never stamped before an earlier one"
    )
    removed, returned = events[1], events[2]
    _, applied, back = await _stays(db_session)
    assert (applied.stage, applied.end) == ("applied", removed.created_at), "the stay closes at the removal"
    assert (back.stage, back.start) == ("saved", returned.created_at), "the next one opens at the return"
    assert back.start >= applied.end
    assert back.end is None


async def test_the_history_lists_the_return_above_the_removal_it_answers(db_session):
    job = await _a_job(db_session)
    await _applied(db_session, job)

    await _removal_lands_inside_a_save(db_session, job)

    history = await applications.activity(db_session, job.id)
    assert history is not None
    assert [item["event_type"] for item in history] == ["returned", "removed", "created"]


async def test_the_latest_removal_is_the_one_no_return_has_answered(db_session):
    """Undo reads the role's latest leaving or coming back; an earlier-stamped
    return must not leave an old removal reading as the latest."""
    job = await _a_job(db_session)
    await _applied(db_session, job)
    await _removal_lands_inside_a_save(db_session, job)

    await remove_from_pipeline(db_session, job.id)
    await db_session.commit()
    assert await ensure_favorite(db_session, job.id, restore=True) is True
    await db_session.commit()

    events = await _events(db_session)
    assert [e.event_type for e in events] == ["created", "removed", "returned", "removed", "restored"]
    assert [e.created_at for e in events] == sorted(e.created_at for e in events)


async def test_events_of_one_write_keep_the_order_they_were_written_in(db_session):
    """A pursuit write on a removed role writes the return, then its stage
    move, in one transaction: the move is never stamped before the return."""
    job = await _a_job(db_session)
    await _applied(db_session, job)
    await remove_from_pipeline(db_session, job.id)
    await db_session.commit()

    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()

    events = await _events(db_session)
    assert [e.event_type for e in events] == ["created", "removed", "returned", "updated"]
    returned, moved = events[2], events[3]
    assert returned.created_at <= moved.created_at
    assert [e.created_at for e in events] == sorted(e.created_at for e in events)
    _, _, back, researching = await _stays(db_session)
    assert (back.stage, back.start) == ("saved", returned.created_at)
    assert (researching.stage, researching.start, researching.from_stage) == (
        "researching", moved.created_at, "saved"
    )
    assert back.end == researching.start


async def test_a_write_that_began_before_a_removal_keeps_its_own_events_in_order(db_session):
    """Both rules at once: the removal commits inside a pursuit write that
    returns the role and moves it. The return follows the removal, and the
    move follows the return."""
    job = await _a_job(db_session)
    await _applied(db_session, job)

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as write, factory() as removal:
        assert await write.get(Job, job.id) is not None
        await remove_from_pipeline(removal, job.id)
        await removal.commit()
        await upsert_pursuit(write, job.id, PursuitUpdate(stage="researching"), actor="agent")
        await write.commit()

    events = await _events(db_session)
    assert [e.event_type for e in events] == ["created", "removed", "returned", "updated"]
    assert [e.created_at for e in events] == sorted(e.created_at for e in events)
    pursuit = await db_session.scalar(select(Pursuit))
    assert pursuit is not None and pursuit.stage == "researching"
    stays = await _stays(db_session)
    assert [s.stage for s in stays] == ["saved", "applied", "saved", "researching"]
    assert stays[1].end == events[1].created_at
    assert stays[2].start == events[2].created_at


async def test_events_stamped_out_of_order_before_the_fix_still_read_in_commit_order(db_session):
    """A stored row can carry a stamp that disagrees with its id, a return
    stamped before its removal. The ids hold the order the rows were committed
    in, which is what every read of one role's events follows."""
    job = await _a_job(db_session)
    await _applied(db_session, job)
    await remove_from_pipeline(db_session, job.id)
    await db_session.commit()
    assert await ensure_favorite(db_session, job.id) is True
    await db_session.commit()
    _, removed, returned = await _events(db_session)
    await db_session.execute(
        update(PursuitEvent).where(PursuitEvent.id == returned.id).values(created_at=removed.created_at - timedelta(seconds=5))
    )
    await db_session.commit()

    _, applied, back = await _stays(db_session)
    assert (applied.stage, applied.end) == ("applied", removed.created_at)
    assert (back.stage, back.end) == ("saved", None)

    # The return answers the removal, so a star saved again has nothing to restore.
    await db_session.execute(delete(Favorite).where(Favorite.job_id == job.id))
    await db_session.commit()
    assert await ensure_favorite(db_session, job.id, restore=True) is True
    await db_session.commit()
    assert [e.event_type for e in await _events(db_session)] == ["created", "removed", "returned"]


async def _stamp(db_session, event_id: int, at: datetime) -> None:
    await db_session.execute(update(PursuitEvent).where(PursuitEvent.id == event_id).values(created_at=at))
    await db_session.commit()


async def test_a_stay_stamped_backwards_is_not_measured_in_the_funnel(db_session):
    """Two stage changes committed in order but stamped the other way round give
    the first stay a negative length: it counts for nothing, not for minus hours."""
    job = await _a_job(db_session)
    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="researching"), actor="user")
    await db_session.commit()
    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="applied"), actor="user")
    await db_session.commit()
    researching, applied = [e.id for e in await _events(db_session)]
    await _stamp(db_session, researching, NOW + timedelta(hours=12))
    await _stamp(db_session, applied, NOW + timedelta(hours=9))

    stages = {s["stage"]: s for s in (await pipeline_record.read_funnel(db_session))["stages"]}

    assert stages["researching"]["time_in_stage"] is None
    assert stages["applied"]["here_now"] == 1


async def test_a_stage_entered_again_shows_its_latest_entry_by_id(db_session):
    job = await _a_job(db_session)
    for stage in ("researching", "applied", "researching"):
        await upsert_pursuit(db_session, job.id, PursuitUpdate(stage=stage), actor="user")
        await db_session.commit()
    first, _, again = [e.id for e in await _events(db_session)]
    await _stamp(db_session, first, NOW + timedelta(hours=12))
    await _stamp(db_session, again, NOW + timedelta(hours=9))

    card = await applications.application(db_session, job.id, now=NOW + timedelta(days=1))

    assert card is not None
    reached = {r["stage"]: r["at"] for r in card["stages_reached"]}
    assert reached["researching"] == NOW + timedelta(hours=9)


def _history_lines(history: list[dict] | None) -> list[tuple[str, str]]:
    assert history is not None
    return [(i["kind"], i["body"] if i["kind"] == "comment" else i["event_type"]) for i in history]


async def test_a_first_comment_lists_above_the_creation_it_brought(db_session):
    """A first comment on a saved role writes the pursuit's `created` event,
    then the comment: the History, newest first, leads with the comment."""
    job = await _a_job(db_session)
    assert await ensure_favorite(db_session, job.id) is True
    await db_session.commit()

    await add_comment(db_session, job.id, CommentWrite(body="First thought"), actor="user")
    await db_session.commit()

    assert _history_lines(await applications.activity(db_session, job.id)) == [
        ("comment", "First thought"),
        ("event", "created"),
    ]


async def test_a_comment_that_began_before_a_move_lists_above_it(db_session):
    """A comment's transaction can begin before another write moves the role
    and commits; the comment, written after that commit, lists above it."""
    job = await _a_job(db_session)
    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="saved"), actor="user")
    await db_session.commit()

    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    async with factory() as commenting, factory() as moving:
        assert await commenting.get(Job, job.id) is not None
        await upsert_pursuit(moving, job.id, PursuitUpdate(stage="researching"), actor="agent")
        await moving.commit()
        await add_comment(commenting, job.id, CommentWrite(body="Later thought"), actor="user")
        await commenting.commit()

    assert _history_lines(await applications.activity(db_session, job.id)) == [
        ("comment", "Later thought"),
        ("event", "updated"),
        ("event", "created"),
    ]


async def test_a_notes_session_takes_the_time_of_its_latest_save_by_id(db_session):
    """History lists a notes writing session once, at its last save: the save
    with the highest id, even when its stamp runs behind an earlier one's."""
    job = await _a_job(db_session)
    await upsert_pursuit(db_session, job.id, PursuitUpdate(stage="saved"), actor="user")
    await db_session.commit()
    for text in ("one", "two", "three"):
        await upsert_pursuit(db_session, job.id, PursuitUpdate(notes=text), actor="user")
        await db_session.commit()
    _, first, middle, last = await _events(db_session)
    assert (middle.detail.get("session"), last.detail.get("session")) == (first.id, first.id)
    await _stamp(db_session, middle.id, NOW + timedelta(minutes=10))
    await _stamp(db_session, last.id, NOW + timedelta(minutes=5))

    history = await applications.activity(db_session, job.id)

    assert history is not None
    (entry,) = [i for i in history if i["kind"] == "event" and i["id"] == first.id]
    assert entry["created_at"] == NOW + timedelta(minutes=5)
