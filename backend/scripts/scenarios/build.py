"""Build the workspace: open the boards, then play the scans and the search in order.

The same function builds the throwaway database a person clicks through and the
scratch one the test suite checks, so both hold the same scenarios.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from scripts.scenarios import boards
from scripts.scenarios.assistant import Assistant
from scripts.scenarios.clock import StoryClock
from scripts.scenarios.person import Beat, Person, Story
from scripts.scenarios.search import beats, beats_around
from tracker.config import Settings
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications
from tracker.platform.local_zone import local_zone


@dataclass(frozen=True)
class Workspace:
    """What a build leaves behind for a check or a link to use."""

    person: Person
    clock: StoryClock
    sessions: boards.Sessions


async def build(
    api: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, *, now: datetime | None = None,
    zone: ZoneInfo | None = None, say: Callable[[str], None] = lambda _: None,
) -> Workspace:
    """Fill an empty, migrated database. Commits as it goes: a build that stops
    half way is thrown away and started again, never resumed."""
    clock = StoryClock(engine, now or datetime.now(UTC), zone or local_zone())
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    person = Person(api, sessions, clock)
    assistant = Assistant(person)

    say("opening the boards")
    async with sessions() as session:
        await boards.open_boards(session, clock)

    book = [*beats(clock), *beats_around(clock, assistant)]
    Story(book).on(-1, 22, person.catches_up, -5)
    waiting = sorted(book, key=lambda beat: (beat.day, beat.hour, beat.minute, beat.order))

    async def between(day: int, following: int) -> None:
        say(f"day {day}")
        while waiting and waiting[0].day < following:
            await _play(waiting.pop(0), person, clock)

    await boards.scan_every_day(sessions, settings, clock, between=between)
    async with sessions() as session:
        # What is overdue and quiet is judged against today, once the history is in place.
        await generate_pursuit_due_notifications(session)
        await session.commit()
    return Workspace(person, clock, sessions)


async def _play(beat: Beat, person: Person, clock: StoryClock) -> None:
    async with clock.at(clock.past(beat.day, beat.hour, beat.minute)):
        # A role's beat is one of `Person`'s own methods, a surrounding one is bound already.
        bound = getattr(beat.act, "__self__", None)
        await (beat.act(*beat.args, **beat.kwargs) if bound else beat.act(person, *beat.args, **beat.kwargs))
