"""A company that has gone quiet raises a reminder, once per silence.

An application or interview with no follow-up date would otherwise never prompt
the person, however long it went without news. The silence runs from the last
contact with the company, never from the person's own edits: raising a role's
priority must not take its reminder away. The reminder rings once, again only
after a new contact has gone quiet in turn, and leaves when there is a contact,
a round, a follow-up date or another stage.

Real Postgres.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from tracker.agents.pursuits import PursuitUpdate, StepWrite, add_step, upsert_pursuit
from tracker.db.models import Job, Notification, Pursuit, PursuitComment, PursuitInterview
from tracker.notifications import pursuit_due
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications, quiet_after

pytestmark = pytest.mark.asyncio


NOW = datetime.now(UTC).replace(microsecond=0)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz is not None else NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def _the_day_is_one_utc_day(monkeypatch):
    """A silence is counted in the machine's calendar days, so the zone and the
    moment are pinned: whole days before `NOW` is that many days at any hour,
    clock changes and a midnight during the test included."""
    monkeypatch.setattr(pursuit_due, "local_zone", lambda: UTC)
    monkeypatch.setattr(pursuit_due, "datetime", _Clock)


async def _pursuit(db_session, stage: str, silence: timedelta, *, due: datetime | None = None) -> Pursuit:
    """A pursuit whose only contact, its own creation, is `silence` ago."""
    job = Job(
        company="openai", req_id=f"r-{stage}", dedupe_key=f"openai:r-{stage}", title="Staff PM",
        url="https://careers.example.test/r1", level_band="staff", status="open",
        first_seen=NOW - timedelta(days=60), last_seen=NOW, in_scope=True,
    )
    db_session.add(job)
    await db_session.flush()
    pursuit = Pursuit(job_id=job.id, stage=stage, next_action_due=due, created_at=NOW - silence)
    db_session.add(pursuit)
    await db_session.commit()
    return pursuit


async def _add(db_session, row) -> None:
    db_session.add(row)
    await db_session.commit()


def _comment(pursuit: Pursuit, ago: timedelta) -> PursuitComment:
    return PursuitComment(
        pursuit_id=pursuit.id, actor="user", body="The recruiter wrote back", created_at=NOW - ago
    )


def _round(pursuit: Pursuit, scheduled: timedelta | None, outcome: str | None = None) -> PursuitInterview:
    """A round added a month ago and last edited when it took place."""
    at = None if scheduled is None else NOW + scheduled
    return PursuitInterview(
        pursuit_id=pursuit.id, position=1, label="Panel", scheduled_at=at, outcome=outcome,
        created_at=NOW - timedelta(days=30), updated_at=min(at or NOW - timedelta(days=30), NOW),
    )


async def _quiet(db_session) -> list[Notification]:
    await generate_pursuit_due_notifications(db_session)
    await db_session.commit()
    return list((await db_session.scalars(
        select(Notification).where(Notification.source_type == "quiet")
    )).all())


@pytest.mark.parametrize(("stage", "days"), [("applied", 14), ("interviewing", 7)])
async def test_a_company_goes_quiet_exactly_at_its_stage_threshold(db_session, stage, days):
    pursuit = await _pursuit(db_session, stage, timedelta(days=days - 1))
    assert await _quiet(db_session) == []
    pursuit.created_at -= timedelta(days=1)
    await db_session.commit()
    (row,) = await _quiet(db_session)
    assert (row.category, row.source_id, row.meta["stage"]) == ("pursuit_due", pursuit.id, stage)
    assert row.title == f"No news from OpenAI in {days} days"


async def test_a_silence_is_counted_in_the_persons_calendar_days_as_the_board_counts_it(db_session, monkeypatch):
    """Late on 3 December to just after midnight on the 17th is fourteen days
    on the Board, though under fourteen times 24 hours."""
    zone = ZoneInfo("Europe/Stockholm")
    monkeypatch.setattr(pursuit_due, "local_zone", lambda: zone)
    pursuit = await _pursuit(db_session, "applied", timedelta(0))
    pursuit.created_at = datetime(2026, 12, 3, 23, 0, tzinfo=zone)
    await db_session.commit()

    async def rung(at: datetime) -> list[str]:
        await pursuit_due._reconcile_quiet(db_session, at, None)
        return list(await db_session.scalars(select(Notification.title).where(Notification.source_type == "quiet")))

    assert await rung(datetime(2026, 12, 16, 23, 59, tzinfo=zone)) == []
    assert await rung(datetime(2026, 12, 17, 0, 20, tzinfo=zone)) == ["No news from OpenAI in 14 days"]


@pytest.mark.parametrize("stage", ["saved", "researching", "networking", "offer", "accepted", "rejected"])
async def test_no_company_is_quiet_where_the_next_move_is_the_persons(db_session, stage):
    await _pursuit(db_session, stage, timedelta(days=60))
    assert await _quiet(db_session) == []


async def test_no_stage_goes_quiet_in_under_five_days(monkeypatch):
    monkeypatch.setattr(pursuit_due, "QUIET_AFTER_DAYS", {"applied": 2})
    assert quiet_after("applied") == 5
    assert quiet_after("saved") is None


async def test_the_persons_own_edits_leave_the_reminder_standing(db_session):
    pursuit = await _pursuit(db_session, "applied", timedelta(days=30))
    (first,) = await _quiet(db_session)

    await upsert_pursuit(db_session, pursuit.job_id, PursuitUpdate(priority=5, notes="Sam is the recruiter"), actor="user")
    await add_step(db_session, pursuit.job_id, StepWrite(text="Write to Sam"), actor="user")
    (same,) = await _quiet(db_session)

    assert (same.id, same.title) == (first.id, "No news from OpenAI in 30 days")


async def test_a_quiet_company_rings_once_and_again_only_after_a_new_contact(db_session):
    pursuit = await _pursuit(db_session, "applied", timedelta(days=30))
    (first,) = await _quiet(db_session)
    first_since = first.meta["since"]
    first.read_at = NOW
    await db_session.commit()
    (again,) = await _quiet(db_session)
    assert (again.id, again.read_at is not None) == (first.id, True), "the same silence does not ring twice"

    # A contact, then a new silence: a new reminder, unread.
    await _add(db_session, _comment(pursuit, timedelta(days=15)))
    (renewed,) = await _quiet(db_session)
    assert renewed.read_at is None
    assert renewed.meta["since"] != first_since
    assert renewed.title == "No news from OpenAI in 15 days"


@pytest.mark.parametrize("change", ["contact", "follow_up_date", "stage", "round"])
async def test_a_quiet_reminder_leaves_when_the_silence_ends(db_session, change):
    pursuit = await _pursuit(db_session, "applied", timedelta(days=30))
    assert len(await _quiet(db_session)) == 1
    if change == "contact":
        db_session.add(_comment(pursuit, timedelta(hours=1)))
    elif change == "follow_up_date":
        pursuit.next_action_due = NOW + timedelta(days=3)
    elif change == "round":
        db_session.add(_round(pursuit, timedelta(days=3)))
    else:
        pursuit.stage = "rejected"
    await db_session.commit()
    assert await _quiet(db_session) == []


@pytest.mark.parametrize(
    ("scheduled", "outcome", "days"),
    [
        (timedelta(days=20), None, None),
        # It took place, and the app is asking how it went.
        (timedelta(days=-9), None, None),
        (timedelta(days=-9), "passed", 9),
        # Called off just now: the company was in touch.
        (timedelta(days=5), "cancelled", 0),
        # The company owes a day for it.
        (None, None, 30),
    ],
    ids=["to come", "waiting for its outcome", "passed", "cancelled today", "no day yet"],
)
async def test_a_round_is_no_silence_until_it_is_over(db_session, scheduled, outcome, days):
    pursuit = await _pursuit(db_session, "interviewing", timedelta(days=40))
    await _add(db_session, _round(pursuit, scheduled, outcome))
    rows = await _quiet(db_session)
    assert [row.title for row in rows] == ([f"No news from OpenAI in {days} days"] if days else [])


async def test_a_comment_or_a_round_settles_the_reminder_in_its_own_write(api_client, db_session):
    """The bell lists stored rows, so a reminder left standing until the next
    pass would name a silence the Board no longer shows."""
    pursuit = await _pursuit(db_session, "interviewing", timedelta(days=40))
    assert len(await _quiet(db_session)) == 1
    base = f"/api/jobs/{pursuit.job_id}/pursuit"

    async def rung() -> bool:
        db_session.expire_all()
        return await db_session.scalar(select(Notification.id).where(Notification.source_type == "quiet")) is not None

    async def call(method: str, path: str, **json) -> dict:
        response = await api_client.request(method, base + path, **({"json": json} if json else {}))
        assert response.status_code == 200, response.text
        return response.json()

    comment = (await call("POST", "/comments", body="Sam wrote back"))["comment"]
    assert not await rung()
    await call("DELETE", f"/comments/{comment['id']}")
    assert await rung(), "with the comment gone, the silence is as long as it was"

    ahead = (NOW + timedelta(days=3)).isoformat()
    booked = (await call("POST", "/interviews", label="Panel", scheduled_at=ahead))["interview"]
    assert not await rung()
    await call("DELETE", f"/interviews/{booked['id']}")
    assert await rung()

    # A round nobody has given a day, added long ago: quiet, until it has one.
    await db_session.refresh(pursuit)
    undated = _round(pursuit, None)
    await _add(db_session, undated)
    undated_id = undated.id
    assert len(await _quiet(db_session)) == 1
    await call("PATCH", f"/interviews/{undated_id}", scheduled_at=ahead)
    assert not await rung()


async def test_a_pursuit_with_a_follow_up_date_is_the_follow_up_reminder_s_alone(db_session):
    await _pursuit(db_session, "applied", timedelta(days=30), due=NOW + timedelta(days=2))
    assert await _quiet(db_session) == []
