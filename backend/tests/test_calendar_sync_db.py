"""Interview rounds follow the person's calendar (`tracker.agents.calendar_sync`),
against a stand-in calendar on real Postgres.

The stand-in keeps events as a provider does: each change gives the event a
new version and moves the calendar's change cursor, an event written twice
with one UID is one event, and a removed event is reported back as
cancelled. The rules under test: the calendar leads for a linked event and
wins when both sides changed; RoleBand writes each dated, live round once
and removes what it no longer has; a repeated delivery changes nothing; an
invite naming one role's company is only a proposal.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tracker.agents.calendar_sync import CalendarEvent, EventWrite, sync_account, take_in
from tracker.db.models import CalendarAccount, CalendarEventLink, Job, PursuitEvent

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

    def _keep(self, event: CalendarEvent) -> CalendarEvent:
        tick = next(self.clock)
        event = replace(event, version=f"v{tick}")
        self.events[event.event_ref] = Kept(event, tick)
        return event

    async def changes(self, cursor: str | None) -> tuple[list[CalendarEvent], str | None]:
        since = int(cursor or 0)
        changed = sorted((k for k in self.events.values() if k.changed_at > since), key=lambda k: k.changed_at)
        last = max((k.changed_at for k in self.events.values()), default=since)
        return [k.event for k in changed], str(last)

    async def put(self, write: EventWrite) -> tuple[str, str | None]:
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

    async def remove(self, event_ref: str) -> None:
        self.removed.append(event_ref)
        if event_ref in self.events:
            self._keep(replace(self.events[event_ref].event, cancelled=True))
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

    def invite(self, ref: str, title: str, start: datetime, organizer: str) -> None:
        self._keep(CalendarEvent(
            event_ref=ref, version=None, uid=f"{ref}@mail.example.test", start=start, title=title, organizer=organizer,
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

    calendar.move(calendar.by_uid(screen["calendar_uid"]).event_ref, moved)
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert datetime.fromisoformat(rounds["Screen"]["scheduled_at"]) == moved
    assert (rounds["Screen"]["position"], rounds["Screen"]["calendar_uid"]) == (1, screen["calendar_uid"])
    assert await _stage(api_client, acme) == "interviewing"
    assert await _told(api_client, acme) == [("calendar", "dated", "Screen")]
    # Following the calendar is not a change RoleBand writes back.
    puts = len(calendar.puts)
    await _sync(db_session, account, calendar)
    assert len(calendar.puts) == puts


async def test_a_round_cancelled_in_the_calendar_is_cancelled_in_roleband(api_client, db_session, acme, account):
    await _interviewing(api_client, acme)
    screen = await _round(api_client, acme, "Screen", NOW + timedelta(days=2))
    calendar = StandInCalendar()
    await _sync(db_session, account, calendar)

    calendar.cancel(calendar.by_uid(screen["calendar_uid"]).event_ref)
    await _sync(db_session, account, calendar)

    rounds = await _rounds(api_client, acme)
    assert rounds["Screen"]["outcome"] == "cancelled" and rounds["Screen"]["position"] == 1
    assert await _stage(api_client, acme) == "interviewing"
    assert await _told(api_client, acme) == [("calendar", "cancelled", "Screen")]
    # Delivered again, the cancellation is told once.
    await _sync(db_session, account, calendar)
    assert await _told(api_client, acme) == [("calendar", "cancelled", "Screen")]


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

    assert len(calendar.live()) == 1
    assert await db_session.scalar(select(func.count()).select_from(CalendarEventLink)) == 1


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
    # A past invite, and a word that only contains the name.
    calendar.invite("inv-2", "Acme debrief", NOW - timedelta(days=1), "recruiting@acme.example")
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
