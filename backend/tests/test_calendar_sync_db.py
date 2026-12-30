"""Interview rounds follow the person's calendar (`tracker.agents.calendar_sync`),
against a stand-in calendar on real Postgres.

The stand-in keeps events as a provider does: each change gives the event a
new version and moves the calendar's change cursor, an event written twice
with one UID is one event, a write based on an older version of an event
is refused, and a removed event is reported back as cancelled. The rules under test: the calendar leads for a linked event and
wins when both sides changed; RoleBand writes each dated, live round once
and removes what it no longer has; a repeated delivery changes nothing; an
invite naming one role's company is only a proposal.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tracker.agents import calendar_sync
from tracker.agents.calendar_sync import (
    CalendarConflict,
    CalendarEvent,
    EventWrite,
    _connected,
    intend,
    invite_ref,
    sync_account,
    take_in,
    to_write,
)
from tracker.agents.proposals import ProposalWrite, ProposedRound, propose
from tracker.agents.pursuits import lock_role_writes
from tracker.db.models import (
    CalendarAccount,
    CalendarEventLink,
    Job,
    Notification,
    Pursuit,
    PursuitEvent,
    PursuitInterview,
    PursuitProposal,
)
from tracker.notifications.pursuit_due import (
    PURSUIT_DUE_LOCK_KEY,
    generate_pursuit_due_notifications,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

NOW = datetime.now(UTC).replace(microsecond=0, second=0)


def _iso(at: datetime) -> str:
    return at.isoformat().replace("+00:00", "Z")


@dataclass
class Kept:
    event: CalendarEvent
    changed_at: int


class StandInCalendar:
    """One calendar as a provider keeps it."""

    def __init__(self) -> None:
        self.events: dict[str, Kept] = {}
        self.clock = itertools.count(1)
        self.puts: list[EventWrite] = []
        self.removed: list[str] = []
        self.lose_answers = False
        self.lose_removals = False
        # What happens in the calendar while a pass runs: after it read the
        # changes, or just before a write reaches the event.
        self.after_changes: Callable[[], Awaitable[None]] | None = None
        self.before_put: Callable[[], None] | None = None

    def _keep(self, event: CalendarEvent) -> CalendarEvent:
        tick = next(self.clock)
        event = replace(event, version=f"v{tick}")
        self.events[event.event_ref] = Kept(event, tick)
        return event

    async def changes(self, cursor: str | None) -> tuple[list[CalendarEvent], str | None]:
        since = int(cursor or 0)
        changed = sorted((k for k in self.events.values() if k.changed_at > since), key=lambda k: k.changed_at)
        last = max((k.changed_at for k in self.events.values()), default=since)
        read = [k.event for k in changed], str(last)
        if self.after_changes is not None:
            hook, self.after_changes = self.after_changes, None
            await hook()
        return read

    async def put(self, write: EventWrite) -> tuple[str, str | None]:
        if self.before_put is not None:
            hook, self.before_put = self.before_put, None
            hook()
        kept = self.events.get(write.event_ref or "")
        if kept is not None and write.version is not None and kept.event.version != write.version:
            raise CalendarConflict(write.event_ref)
        self.puts.append(write)
        ref = write.event_ref or next(
            (r for r, k in self.events.items() if k.event.uid == write.uid), f"evt-{len(self.events) + 1}"
        )
        event = self._keep(CalendarEvent(
            event_ref=ref, version=None, uid=write.uid, start=write.start, all_day=write.all_day,
            title=write.title, link=write.link,
        ))
        if self.lose_answers:
            raise ConnectionError("the answer was lost")
        return ref, event.version

    async def remove(self, write: EventWrite) -> None:
        event_ref = write.event_ref or next(
            (r for r, k in self.events.items() if k.event.uid == write.uid), None
        )
        kept = self.events.get(event_ref or "")
        if kept is not None and not kept.event.cancelled and write.version is not None \
                and kept.event.version != write.version:
            raise CalendarConflict(event_ref)
        self.removed.append(event_ref or "")
        if kept is not None:
            self._keep(replace(kept.event, cancelled=True))
        if self.lose_removals:
            raise ConnectionError("the answer was lost")

    # What the person or a recruiter does in the calendar.
    def move(self, ref: str, start: datetime, *, all_day: bool = False) -> None:
        self._keep(replace(self.events[ref].event, start=start, all_day=all_day))

    def cancel(self, ref: str) -> None:
        self._keep(replace(self.events[ref].event, cancelled=True))

    def touch(self, ref: str) -> None:
        """A change that is not the time: a new guest, a new description."""
        self._keep(self.events[ref].event)

    def invite(
        self, ref: str, title: str, start: datetime, organizer: str, link: str | None = None, *, all_day: bool = False,
    ) -> None:
        self._keep(CalendarEvent(
            event_ref=ref, version=None, uid=f"{ref}@mail.example.test", start=start, title=title, organizer=organizer,
            link=link, all_day=all_day,
        ))

    def live(self) -> dict[str, CalendarEvent]:
        return {r: k.event for r, k in self.events.items() if not k.event.cancelled}

    def by_uid(self, uid: str) -> CalendarEvent:
        return next(k.event for k in self.events.values() if k.event.uid == uid)


@pytest_asyncio.fixture
async def acme(db_session) -> int:
    job = Job(
        company="acme", req_id="r1", dedupe_key="acme:r1", title="Staff PM",
        url="https://careers.example.test/r1", status="open", level_band="staff",
        first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
    )
    db_session.add(job)
    await db_session.commit()
    return job.id


@pytest_asyncio.fixture
async def account(db_session) -> int:
    row = CalendarAccount(provider="google", account="person@example.test", calendar_ref="primary", calendar_name="Main")
    db_session.add(row)
    await db_session.commit()
    return row.id


def _sessions(db_session) -> async_sessionmaker:
    return async_sessionmaker(db_session.bind, expire_on_commit=False)


async def _round(api_client, job_id: int, label: str, at: datetime | None, **fields) -> dict:
    body = {"label": label, **({"scheduled_at": _iso(at)} if at else {}), **fields}
    response = await api_client.post(f"/api/jobs/{job_id}/pursuit/interviews", json=body)
    assert response.status_code == 200, response.text
    return response.json()["interview"]


async def _rounds(api_client, job_id: int) -> dict[str, dict]:
    response = await api_client.get(f"/api/applications/{job_id}")
    assert response.status_code == 200, response.text
    return {r["label"]: r for r in response.json()["interviews"]}


async def _stage(api_client, job_id: int) -> str:
    return (await api_client.get(f"/api/applications/{job_id}")).json()["application"]["stage"]


async def _told(api_client, job_id: int) -> list[tuple[str, str, str]]:
    items = (await api_client.get(f"/api/applications/{job_id}/activity")).json()["items"]
    return [
        (i["source"], i["interview"]["action"], i["interview"]["label"])
        for i in items if i["kind"] == "event" and i.get("interview")
    ]


async def _interviewing(api_client, job_id: int) -> None:
    response = await api_client.put(f"/api/jobs/{job_id}/pursuit", json={"stage": "interviewing"})
    assert response.status_code == 200, response.text


async def _sync(db_session, account: int, calendar: StandInCalendar) -> None:
    await sync_account(_sessions(db_session), account, calendar)


async def test_each_dated_live_round_is_written_once_by_its_uid(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2), link="https://meet.example.test/x")
    await _round(api_client, acme, "Technical", None)
    await _round(api_client, acme, "Final", NOW + timedelta(days=9), all_day=True)
    await _round(api_client, acme, "Long ago", NOW - timedelta(days=10))
    calendar = StandInCalendar()

    await _sync(db_session, account, calendar)

    live = calendar.live()
    assert sorted(e.title for e in live.values()) == ["Final · Acme", "Screen · Acme"]
    written = calendar.by_uid(screen["calendar_uid"])
    assert written.start == NOW + timedelta(days=2) and written.link == "https://meet.example.test/x"
    assert next(w for w in calendar.puts if w.title.startswith("Final")).all_day is True

    # A second pass reads its own writes back and writes nothing.
    puts = len(calendar.puts)
    await _sync(db_session, account, calendar)
    await _sync(db_session, account, calendar)
    assert len(calendar.puts) == puts and calendar.removed == []
    assert await _told(api_client, acme) == []


async def test_a_round_moved_in_the_calendar_moves_in_roleband_and_keeps_its_place(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    await _round(api_client, acme, "Final", NOW + timedelta(days=9))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    moved = NOW + timedelta(days=4, hours=2)
    puts = len(calendar.puts)

    calendar.move(calendar.by_uid(screen["calendar_uid"]).event_ref, moved)
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == moved
    assert (rounds["Screen"]["position"], rounds["Screen"]["calendar_uid"]) == (1, screen["calendar_uid"])
    assert await _stage(api_client, acme) == "interviewing"
    assert await _told(api_client, acme) == [("calendar", "dated", "Screen")]
    # Following the calendar is not a change RoleBand writes back.
    assert len(calendar.puts) == puts
    await _sync(db_session, account, calendar)
    assert len(calendar.puts) == puts


async def test_a_round_cancelled_in_the_calendar_is_cancelled_in_roleband(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)

    ref = calendar.by_uid(screen["calendar_uid"]).event_ref
    calendar.cancel(ref)
    cancellation = calendar.events[ref].event

    # Delivered twice before the pass writes anything, it is taken in once.
    async with _sessions(db_session)() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        first = await take_in(session, row, [cancellation], cursor=row.cursor)
        again = await take_in(session, row, [cancellation], cursor=row.cursor)
    assert (first.cancelled, again.cancelled, again.repeated) == (1, 0, 1)

    rounds = await _rounds(api_client, acme)
    assert rounds["Screen"]["outcome"] == "cancelled" and rounds["Screen"]["position"] == 1
    assert await _stage(api_client, acme) == "interviewing"
    assert await _told(api_client, acme) == [("calendar", "cancelled", "Screen")]
    # The passes after it deliver it again, and remove the event: still told once.
    await _sync(db_session, account, calendar)
    await _sync(db_session, account, calendar)
    assert await _told(api_client, acme) == [("calendar", "cancelled", "Screen")]


async def test_a_round_the_calendar_changed_takes_its_companys_quiet_reminder_with_it(api_client, db_session, acme, account):
    """The pass reconciles the reminders once, after the last role it wrote:
    their lock lasts to the end of the transaction, and holding it while the
    next role's is taken deadlocks with a person's write to that role."""
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    # Passed two weeks ago, and not a word since.
    long_ago = NOW - timedelta(days=14)
    await db_session.execute(update(PursuitInterview).values(
        scheduled_at=long_ago, outcome="passed", created_at=long_ago, updated_at=long_ago,
    ))
    await db_session.execute(update(PursuitEvent).values(created_at=long_ago))
    await db_session.execute(update(Pursuit).values(created_at=long_ago))
    await generate_pursuit_due_notifications(db_session)
    await db_session.commit()
    quiet = select(func.count()).select_from(Notification).where(Notification.source_type == "quiet")
    assert await db_session.scalar(quiet) == 1

    calendar.cancel(calendar.by_uid(screen["calendar_uid"]).event_ref)
    await _sync(db_session, account, calendar)

    await db_session.commit()
    assert await db_session.scalar(quiet) == 0


async def test_a_pass_over_two_roles_never_waits_for_one_while_it_holds_the_reminders(
    api_client, db_session, acme, account
):
    """The reminders' lock lasts to the end of the pass's transaction. Taken
    before the second role's, it would deadlock with the person's own write to
    that role, which holds the role and waits for the reminders."""
    second = Job(
        company="acme", req_id="r2", dedupe_key="acme:r2", title="Principal PM",
        url="https://careers.example.test/r2", status="open", level_band="staff",
        first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
    )
    db_session.add(second)
    await db_session.commit()
    second_id = second.id
    calendar = StandInCalendar()
    for at, job_id in enumerate((acme, second_id)):
        await _interviewing(api_client, job_id)
        await _round(api_client, job_id, f"Round {at}", NOW + timedelta(days=2 + at))
    await _sync(db_session, account, calendar)
    for ref, event in list(calendar.live().items()):
        calendar.move(ref, event.start + timedelta(hours=1))

    async with _sessions(db_session)() as person, person.begin():
        await lock_role_writes(person, second_id)
        passing = asyncio.create_task(_sync(db_session, account, calendar))
        # The pass has written the first role once it waits for the second.
        async with _sessions(db_session)() as watch:
            for _ in range(200):
                if await watch.scalar(text(
                    "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                    "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
                )):
                    break
                await asyncio.sleep(0.02)
            else:
                raise AssertionError("the pass never waited for the second role")
        assert await person.scalar(
            text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": PURSUIT_DUE_LOCK_KEY}
        ), "the pass holds the reminders"
    await asyncio.wait_for(passing, 10)


async def test_an_event_delivered_again_changes_nothing(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    ref = calendar.by_uid(screen["calendar_uid"]).event_ref
    calendar.move(ref, NOW + timedelta(days=3))
    await _sync(db_session, account, calendar)
    delivered = calendar.events[ref].event

    # The person then moves the round in RoleBand, and the same version of
    # the event arrives again: it is not taken for a new move.
    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}", json={"scheduled_at": _iso(NOW + timedelta(days=6))}
    )
    async with _sessions(db_session)() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        done = await take_in(session, row, [delivered, delivered], cursor=row.cursor)

    assert done.repeated == 2 and done.dated == 0
    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=6)
    assert await _told(api_client, acme) == [("calendar", "dated", "Screen")]


async def test_a_change_made_only_in_roleband_reaches_the_calendar(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    ref = calendar.by_uid(screen["calendar_uid"]).event_ref
    calendar.touch(ref)  # a new guest: the time is unchanged

    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}",
        json={"scheduled_at": _iso(NOW + timedelta(days=5)), "label": "Recruiter screen"},
    )
    await _sync(db_session, account, calendar)

    event = calendar.events[ref].event
    assert event.start == NOW + timedelta(days=5) and event.title == "Recruiter screen · Acme"
    assert len(calendar.live()) == 1
    assert await _told(api_client, acme) == []


async def test_when_both_sides_moved_the_calendar_wins(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    ref = calendar.by_uid(screen["calendar_uid"]).event_ref

    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}", json={"scheduled_at": _iso(NOW + timedelta(days=6))}
    )
    calendar.move(ref, NOW + timedelta(days=3))
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=3)
    assert calendar.events[ref].event.start == NOW + timedelta(days=3)
    assert await _told(api_client, acme) == [("calendar", "dated", "Screen")]


async def test_a_round_removed_undated_or_cancelled_in_roleband_leaves_the_calendar(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    final = await _round(api_client, acme, "Final", NOW + timedelta(days=9))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    assert len(calendar.live()) == 3

    await api_client.delete(f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}")
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"scheduled_at": None})
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{final['id']}", json={"outcome": "cancelled"})
    await _sync(db_session, account, calendar)

    assert calendar.live() == {}
    links = await db_session.scalar(select(func.count()).select_from(CalendarEventLink))
    assert links == 0
    # The removals come back as cancelled events and change nothing.
    await _sync(db_session, account, calendar)
    assert await _told(api_client, acme) == []
    assert (await _rounds(api_client, acme))["Technical"]["outcome"] is None


async def test_a_write_whose_answer_was_lost_is_found_by_its_uid_not_written_twice(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    calendar.lose_answers = True
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    calendar.lose_answers = False

    await _sync(db_session, account, calendar)
    await _sync(db_session, account, calendar)

    assert len(calendar.live()) == 1 and len(calendar.puts) == 1
    assert await db_session.scalar(select(func.count()).select_from(CalendarEventLink)) == 1
    assert await _told(api_client, acme) == []


async def test_a_lost_write_then_a_new_date_in_roleband_keeps_the_new_date(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    calendar.lose_answers = True
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    calendar.lose_answers = False

    # The calendar has the event RoleBand wrote; the person moves the round
    # before the next pass hears of it.
    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}", json={"scheduled_at": _iso(NOW + timedelta(days=3))}
    )
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=3)
    assert calendar.by_uid(screen["calendar_uid"]).start == NOW + timedelta(days=3)
    assert len(calendar.live()) == 1
    assert await _told(api_client, acme) == []


async def test_a_lost_write_for_a_round_removed_since_still_leaves_the_calendar(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    calendar.lose_answers = True
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    calendar.lose_answers = False

    await api_client.delete(f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}")
    await _sync(db_session, account, calendar)
    await _sync(db_session, account, calendar)

    assert calendar.live() == {}
    assert await db_session.scalar(select(func.count()).select_from(CalendarEventLink)) == 0


async def test_a_calendar_change_made_while_a_write_waits_is_not_overwritten(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    ref = calendar.by_uid(screen["calendar_uid"]).event_ref

    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{screen['id']}", json={"scheduled_at": _iso(NOW + timedelta(days=6))}
    )
    # The recruiter moves the event after the pass read the calendar and
    # before RoleBand's write reaches it.
    calendar.before_put = lambda: calendar.move(ref, NOW + timedelta(days=3))
    await _sync(db_session, account, calendar)
    assert calendar.events[ref].event.start == NOW + timedelta(days=3)

    await _sync(db_session, account, calendar)

    assert calendar.events[ref].event.start == NOW + timedelta(days=3)
    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=3)
    assert await _told(api_client, acme) == [("calendar", "dated", "Screen")]


async def test_a_pass_stops_once_the_account_is_disconnected(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme interview", NOW + timedelta(days=5), "recruiting@acme.example")

    async def disconnect() -> None:
        async with _sessions(db_session)() as session, session.begin():
            (await session.get(CalendarAccount, account)).state = "paused"

    calendar.after_changes = disconnect
    await _sync(db_session, account, calendar)

    assert calendar.puts == []
    assert (await api_client.get(f"/api/applications/{acme}")).json()["proposals"] == []
    async with _sessions(db_session)() as session:
        assert (await session.get(CalendarAccount, account)).cursor is None


async def test_a_pass_that_another_pass_overtook_takes_nothing_in(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    ref = calendar.by_uid(screen["calendar_uid"]).event_ref
    calendar.move(ref, NOW + timedelta(days=3))

    async def overtake() -> None:
        # A second pass runs to the end while the first waits on the calendar,
        # then the event moves again: the first pass's read is now stale.
        await _sync(db_session, account, calendar)
        calendar.move(ref, NOW + timedelta(days=4))

    calendar.after_changes = overtake
    done = await sync_account(_sessions(db_session), account, calendar)

    assert done.seen == 0
    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=3)
    await _sync(db_session, account, calendar)
    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == NOW + timedelta(days=4)


async def test_an_invite_naming_one_roles_company_is_a_proposal_the_round_then_follows(
    api_client, db_session, acme, account,
):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme <> Sam: onsite loop", NOW + timedelta(days=5), "recruiting@acme.example")
    calendar.invite("inv-2", "Dentist", NOW + timedelta(days=5), "front-desk@clinic.example")

    await _sync(db_session, account, calendar)

    detail = (await api_client.get(f"/api/applications/{acme}")).json()
    assert detail["interviews"] == []
    [proposal] = detail["proposals"]
    assert (proposal["kind"], proposal["source"], proposal["actor"]) == ("round_add", "calendar", "calendar")
    assert proposal["fields"]["label"] == "Acme <> Sam: onsite loop"

    response = await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/accept")
    assert response.status_code == 200, response.text
    await _sync(db_session, account, calendar)
    # The invite is the round's event: RoleBand writes no event of its own.
    assert calendar.puts == []

    calendar.move("inv-1", NOW + timedelta(days=6))
    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{response.json()['interview']['id']}", json={"label": "Onsite"}
    )
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Onsite"]["scheduled_at"]) == NOW + timedelta(days=6)
    assert calendar.puts == [] and calendar.events["inv-1"].event.title == "Acme <> Sam: onsite loop"
    assert await _told(api_client, acme) == [("calendar", "dated", "Onsite"), ("calendar", "added", "Acme <> Sam: onsite loop")]


async def test_an_all_day_invite_read_again_leaves_its_round_on_its_day(
    api_client, db_session, acme, account, monkeypatch,
):
    # The provider gives the day as UTC midnight, and the person is west of UTC.
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    await _interviewing(api_client, acme)
    day = (NOW + timedelta(days=5)).date()
    calendar = StandInCalendar()
    calendar.invite(
        "inv-1", "Acme <> Sam: onsite", datetime.combine(day, time(), tzinfo=UTC), "recruiting@acme.example",
        all_day=True,
    )
    await _sync(db_session, account, calendar)
    [proposal] = (await api_client.get(f"/api/applications/{acme}")).json()["proposals"]
    accepted = await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/accept")
    assert accepted.status_code == 200, accepted.text
    await _sync(db_session, account, calendar)

    calendar.touch("inv-1")
    await _sync(db_session, account, calendar)

    onsite = (await _rounds(api_client, acme))["Acme <> Sam: onsite"]
    assert onsite["all_day"] is True
    assert datetime.fromisoformat(onsite["scheduled_at"]).astimezone(ZoneInfo("America/Los_Angeles")).date() == day
    assert await _told(api_client, acme) == [("calendar", "added", "Acme <> Sam: onsite")]


async def test_a_dismissed_invite_leaves_the_pipeline_and_is_not_raised_again(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Interview", NOW + timedelta(days=5), "talent@acme.example")
    await _sync(db_session, account, calendar)
    [proposal] = (await api_client.get(f"/api/applications/{acme}")).json()["proposals"]
    events_before = await db_session.scalar(select(func.count()).select_from(PursuitEvent))

    await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/dismiss")
    calendar.move("inv-1", NOW + timedelta(days=7))
    await _sync(db_session, account, calendar)

    detail = (await api_client.get(f"/api/applications/{acme}")).json()
    assert detail["proposals"] == [] and detail["interviews"] == []
    assert detail["application"]["stage"] == "interviewing"
    assert await db_session.scalar(select(func.count()).select_from(PursuitEvent)) == events_before


@pytest.mark.parametrize(
    ("title", "organizer"),
    [
        ("Acme interview", "recruiting@acme.example"),
        ("Acme interview", None),
        ("Interview", "jobs@careers.acme.example"),
    ],
    ids=["title-and-domain", "title-only", "domain-only"],
)
async def test_an_invite_is_matched_by_the_company_in_its_title_or_its_organizers_domain(
    api_client, db_session, acme, account, title, organizer,
):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", title, NOW + timedelta(days=5), organizer or "someone@mail.example")
    if organizer is None:
        calendar.events["inv-1"].event = replace(calendar.events["inv-1"].event, organizer=None)

    await _sync(db_session, account, calendar)

    assert len((await api_client.get(f"/api/applications/{acme}")).json()["proposals"]) == 1


async def test_an_invite_proposes_nothing_when_it_is_unclear_or_reading_is_off(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    other = Job(
        company="acme", req_id="r2", dedupe_key="acme:r2", title="Group PM",
        url="https://careers.example.test/r2", status="open", level_band="staff",
        first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
    )
    db_session.add(other)
    await db_session.commit()
    await _interviewing(api_client, other.id)
    calendar = StandInCalendar()
    # Two Acme roles: the invite does not say which.
    calendar.invite("inv-1", "Acme interview", NOW + timedelta(days=5), "recruiting@acme.example")
    # A word that only contains the name.
    calendar.invite("inv-3", "Acmeville parade", NOW + timedelta(days=5), "town@mail.example")

    await _sync(db_session, account, calendar)

    for job_id in (acme, other.id):
        assert (await api_client.get(f"/api/applications/{job_id}")).json()["proposals"] == []

    await api_client.put(f"/api/jobs/{other.id}/pursuit", json={"stage": "withdrawn"})
    async with _sessions(db_session)() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        row.read_others = False
    calendar.touch("inv-1")
    await _sync(db_session, account, calendar)

    assert (await api_client.get(f"/api/applications/{acme}")).json()["proposals"] == []


async def test_a_removal_whose_answer_was_lost_does_not_cancel_the_round(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"scheduled_at": None})
    calendar.lose_removals = True
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    calendar.lose_removals = False

    await _sync(db_session, account, calendar)
    await _sync(db_session, account, calendar)

    assert (await _rounds(api_client, acme))["Technical"]["outcome"] is None
    assert await _told(api_client, acme) == []
    assert calendar.live() == {}
    assert await db_session.scalar(select(func.count()).select_from(CalendarEventLink)) == 0


async def test_a_lost_removal_then_a_new_date_is_not_a_cancellation(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"scheduled_at": None})
    calendar.lose_removals = True
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    calendar.lose_removals = False

    # The round gets a day again before the next pass hears of the removal.
    await api_client.patch(
        f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"scheduled_at": _iso(NOW + timedelta(days=8))}
    )
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert rounds["Technical"]["outcome"] is None
    assert datetime.fromisoformat(rounds["Technical"]["scheduled_at"]) == NOW + timedelta(days=8)
    assert await _told(api_client, acme) == []
    assert [e.start for e in calendar.live().values()] == [NOW + timedelta(days=8)]


async def test_a_past_invite_proposes_nothing_even_for_one_role(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme debrief", NOW - timedelta(days=1), "recruiting@acme.example")
    calendar.invite("inv-2", "Acme onsite", NOW + timedelta(days=5), "recruiting@acme.example")

    await _sync(db_session, account, calendar)

    [proposal] = (await api_client.get(f"/api/applications/{acme}")).json()["proposals"]
    assert proposal["fields"]["label"] == "Acme onsite"


async def test_an_invite_moved_or_cancelled_before_an_answer_updates_or_withdraws_its_proposal(
    api_client, db_session, acme, account,
):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme onsite", NOW + timedelta(days=5), "recruiting@acme.example",
                    link="https://[not a link")
    await _sync(db_session, account, calendar)
    [proposal] = (await api_client.get(f"/api/applications/{acme}")).json()["proposals"]
    # A meeting link that does not parse is left out; the invite still counts.
    assert proposal["fields"]["link"] is None

    calendar.move("inv-1", NOW + timedelta(days=6))
    await _sync(db_session, account, calendar)
    [moved] = (await api_client.get(f"/api/applications/{acme}")).json()["proposals"]
    assert moved["id"] == proposal["id"]
    assert datetime.fromisoformat(moved["fields"]["scheduled_at"]) == NOW + timedelta(days=6)

    calendar.cancel("inv-1")
    await _sync(db_session, account, calendar)

    assert (await api_client.get(f"/api/applications/{acme}")).json()["proposals"] == []
    status = await db_session.scalar(
        select(PursuitProposal.status).where(PursuitProposal.id == proposal["id"]).execution_options(
            populate_existing=True
        )
    )
    assert status == "withdrawn"
    answer = await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/accept")
    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "proposal-answered"
    assert (await _rounds(api_client, acme)) == {}


async def _beta(db_session, api_client) -> int:
    job = Job(
        company="globex", req_id="g1", dedupe_key="globex:g1", title="Head of Product",
        url="https://careers.example.test/g1", status="open", level_band="staff",
        first_seen=NOW - timedelta(days=5), last_seen=NOW, in_scope=True,
    )
    db_session.add(job)
    await db_session.commit()
    await _interviewing(api_client, job.id)
    return job.id


async def _proposals(api_client, job_id: int) -> list[dict]:
    return (await api_client.get(f"/api/applications/{job_id}")).json()["proposals"]


async def test_a_removal_the_calendar_overtook_leaves_the_round_to_follow_the_calendar(
    api_client, db_session, acme, account,
):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    [ref] = calendar.events
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"scheduled_at": None})
    # The recruiter moves the event just before RoleBand's removal reaches it.
    real_remove = calendar.remove

    async def moved_first(write: EventWrite) -> None:
        calendar.move(ref, NOW + timedelta(days=6))
        calendar.remove = real_remove  # type: ignore[method-assign]
        await real_remove(write)

    calendar.remove = moved_first  # type: ignore[method-assign]
    await _sync(db_session, account, calendar)
    assert calendar.removed == []

    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Technical"]["scheduled_at"]) == NOW + timedelta(days=6)
    assert [e.start for e in calendar.live().values()] == [NOW + timedelta(days=6)]
    assert await _told(api_client, acme) == [("calendar", "dated", "Technical")]


async def test_a_refused_write_is_not_taken_as_written_from_its_date_alone(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    [ref] = calendar.events
    await api_client.patch(f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}", json={"label": "Onsite"})
    # A change in the calendar that is not the time, just before the put.
    calendar.before_put = lambda: calendar.touch(ref)
    await _sync(db_session, account, calendar)
    assert calendar.events[ref].event.title == "Technical · Acme"

    await _sync(db_session, account, calendar)

    assert calendar.events[ref].event.title == "Onsite · Acme"


async def test_an_invite_moved_into_the_past_withdraws_its_proposal(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme onsite", NOW + timedelta(days=5), "recruiting@acme.example")
    await _sync(db_session, account, calendar)
    [proposal] = await _proposals(api_client, acme)

    calendar.move("inv-1", NOW - timedelta(days=1))
    await _sync(db_session, account, calendar)

    assert await _proposals(api_client, acme) == []
    answer = await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/accept")
    assert answer.status_code == 409
    assert await _rounds(api_client, acme) == {}


async def test_an_invite_that_now_names_another_role_moves_its_proposal_there(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    beta = await _beta(db_session, api_client)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme onsite", NOW + timedelta(days=5), "scheduler@mail.example")
    await _sync(db_session, account, calendar)
    assert len(await _proposals(api_client, acme)) == 1

    calendar.events["inv-1"].event = replace(calendar.events["inv-1"].event, title="Globex onsite")
    calendar.touch("inv-1")
    await _sync(db_session, account, calendar)

    assert await _proposals(api_client, acme) == []
    [moved] = await _proposals(api_client, beta)
    assert moved["fields"]["label"] == "Globex onsite"


async def test_an_untitled_invite_is_named_by_its_company(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "", NOW + timedelta(days=5), "recruiting@acme.example")

    await _sync(db_session, account, calendar)

    [proposal] = await _proposals(api_client, acme)
    assert proposal["fields"]["label"] == "Acme"


async def test_an_invite_with_a_long_link_or_id_is_still_proposed(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    short = "https://meet.example.test/abc"
    calendar.invite("inv-1", "Acme screen", NOW + timedelta(days=5), "recruiting@acme.example",
                    link="https://meet.example.test/" + "x" * 2_100)
    calendar.invite("e" * 512, "Acme onsite", NOW + timedelta(days=6), "recruiting@acme.example", link=short)

    await _sync(db_session, account, calendar)

    links = {p["fields"]["label"]: p["fields"]["link"] for p in await _proposals(api_client, acme)}
    assert links == {"Acme screen": None, "Acme onsite": short}


async def test_two_passes_that_planned_the_same_first_write_make_one_event(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    sessions = _sessions(db_session)
    async with sessions() as session:
        row = await session.get(CalendarAccount, account)
        first = await to_write(session, row)
        second = await to_write(session, row)

    async with sessions() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        assert await intend(session, row, first[0]) is not None
    async with sessions() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        assert await intend(session, row, second[0]) is None

    assert await db_session.scalar(select(func.count()).select_from(CalendarEventLink)) == 1


async def test_a_pass_holding_the_account_lets_an_accepted_invite_link_to_it(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    sessions = _sessions(db_session)
    async with sessions() as holder, holder.begin():
        assert await _connected(holder, account, lock=True) is not None
        async with sessions() as other, other.begin():
            await other.execute(text("set local lock_timeout = '2s'"))
            # The link's foreign key to the locked account takes a key share.
            other.add(CalendarEventLink(
                account_id=account, interview_id=tech["id"], event_ref="inv-9", owned=False, synced={},
            ))
            await other.flush()


async def test_an_invite_another_round_follows_is_withdrawn_when_accepted_again(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    beta = await _beta(db_session, api_client)
    async with _sessions(db_session)() as session, session.begin():
        row = await session.get(CalendarAccount, account)
        ref = invite_ref(row, "inv-1")
        for job_id, label in ((acme, "Acme onsite"), (beta, "Globex onsite")):
            await propose(
                session, job_id,
                ProposalWrite(kind="round_add", round=ProposedRound(label=label, scheduled_at=NOW + timedelta(days=5)),
                              source_ref=ref),
                actor="calendar", source="calendar",
            )
    [first] = await _proposals(api_client, acme)
    [second] = await _proposals(api_client, beta)
    assert (await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{first['id']}/accept")).status_code == 200

    answer = await api_client.post(f"/api/jobs/{beta}/pursuit/proposals/{second['id']}/accept")

    assert answer.status_code == 409 and answer.json()["detail"]["code"] == "proposal-answered"
    assert await _rounds(api_client, beta) == {}
    assert await _proposals(api_client, beta) == []
    assert list(await _rounds(api_client, acme)) == ["Acme onsite"]


async def test_an_invite_cancelled_while_its_proposal_is_accepted_cancels_the_round(
    api_client, db_session, acme, account, monkeypatch,
):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme onsite", NOW + timedelta(days=5), "recruiting@acme.example")
    await _sync(db_session, account, calendar)
    [proposal] = await _proposals(api_client, acme)
    calendar.cancel("inv-1")
    # The person accepts after the pass found the invite unlinked, before it
    # withdraws the proposal.
    real_withdraw = calendar_sync.withdraw

    async def accepted_first(session, source, source_ref, **kept):
        response = await api_client.post(f"/api/jobs/{acme}/pursuit/proposals/{proposal['id']}/accept")
        assert response.status_code == 200, response.text
        return await real_withdraw(session, source, source_ref, **kept)

    monkeypatch.setattr(calendar_sync, "withdraw", accepted_first)
    await _sync(db_session, account, calendar)

    assert (await _rounds(api_client, acme))["Acme onsite"]["outcome"] == "cancelled"


async def test_a_proposal_that_moved_since_it_was_shown_is_not_accepted(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", "Acme onsite", NOW + timedelta(days=5), "recruiting@acme.example")
    await _sync(db_session, account, calendar)
    [shown] = await _proposals(api_client, acme)
    calendar.move("inv-1", NOW + timedelta(days=6))
    await _sync(db_session, account, calendar)
    url = f"/api/jobs/{acme}/pursuit/proposals/{shown['id']}/accept"

    stale = await api_client.post(url, json={"fields": shown["fields"]})

    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "proposal-changed"
    assert await _rounds(api_client, acme) == {}
    [now_shown] = await _proposals(api_client, acme)
    fresh = await api_client.post(url, json={"fields": now_shown["fields"]})
    assert fresh.status_code == 200, fresh.text
    assert datetime.fromisoformat(fresh.json()["interview"]["scheduled_at"]) == NOW + timedelta(days=6)


async def test_a_write_left_unsent_is_never_mistaken_for_a_later_calendar_move(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    tech = await _round(api_client, acme, "Technical", NOW + timedelta(days=4))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)
    [ref] = calendar.events
    url = f"/api/jobs/{acme}/pursuit/interviews/{tech['id']}"
    await api_client.patch(url, json={"scheduled_at": _iso(NOW + timedelta(days=6))})

    def cut_off() -> None:
        raise ConnectionError("the write never left")

    calendar.before_put = cut_off
    with pytest.raises(ConnectionError):
        await _sync(db_session, account, calendar)
    # The round goes back to the day both sides agreed on.
    await api_client.patch(url, json={"scheduled_at": _iso(NOW + timedelta(days=4))})
    await _sync(db_session, account, calendar)
    # Later the recruiter moves the event to the day the unsent write held.
    calendar.move(ref, NOW + timedelta(days=6))

    await _sync(db_session, account, calendar)

    assert datetime.fromisoformat((await _rounds(api_client, acme))["Technical"]["scheduled_at"]) == NOW + timedelta(days=6)
    assert calendar.events[ref].event.start == NOW + timedelta(days=6)


@pytest.mark.parametrize(
    ("title", "organizer"),
    [("SpaceX AI interview", "someone@mail.example"), ("Onsite", "jobs@spacexsi.com"), ("xAI interview", None)],
    ids=["an-old-name", "the-names-domain", "its-slug"],
)
async def test_an_invite_still_finds_an_application_kept_at_a_merged_company(
    api_client, db_session, acme, account, title, organizer,
):
    """The names moved to the company that lists the roles; the application
    stays where it was made."""
    job = await db_session.get(Job, acme)
    job.company = "xai"
    await db_session.commit()
    await _interviewing(api_client, acme)
    calendar = StandInCalendar()
    calendar.invite("inv-1", title, NOW + timedelta(days=5), organizer or "someone@mail.example")

    await _sync(db_session, account, calendar)

    assert len(await _proposals(api_client, acme)) == 1
