"""Replay a job search in the past, through code that only knows the present.

The app stamps almost everything it writes with the moment it writes it, and
that is right for the app: a stage move, a comment and a scan happened when they
happened. A workspace that shows a two-month search needs those same writes on
other days. Setting the timestamps by hand on every row would mean writing the
rows by hand too, and the point of the workspace is that the app's own code
wrote them.

So a beat of the story runs for real, now, and then every timestamp it left is
moved back to the moment the story says it happened. A timestamp belongs to the
beat when it falls between the beat's start and its end on the wall clock.
Anything the beat wrote about another day (an interview next Tuesday, a deadline
last week) lies outside that window and stays as given.

Only for a database the scenario workspace made: moving recorded time is exactly
what the app's append-only history forbids.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, TextClause, text
from sqlalchemy.ext.asyncio import AsyncEngine

from tracker.db.models import Base


class StoryClock:
    """The story's calendar: day 0 is the day the workspace was built."""

    def __init__(self, engine: AsyncEngine, now: datetime, zone: ZoneInfo) -> None:
        self._engine = engine
        self.now = now
        self.zone = zone
        self.today = now.astimezone(zone).date()

    def on(self, day: float, hour: int = 10, minute: int = 0) -> datetime:
        """A wall-clock moment `day` days from today, in the person's own zone."""
        whole = int(day // 1)
        local = datetime.combine(self.today + timedelta(days=whole), time(hour, minute), self.zone)
        return (local + timedelta(days=day - whole)).astimezone(UTC)

    def end_of(self, day: int) -> datetime:
        """The last minute of a day, which is how the app stores a day with no time."""
        return self.on(day, 23, 59)

    def past(self, day: float, hour: int = 10, minute: int = 0) -> datetime:
        """`on`, held to a moment that has already happened, for a beat dated today."""
        return min(self.on(day, hour, minute), self.now - timedelta(minutes=5))

    @asynccontextmanager
    async def at(self, moment: datetime) -> AsyncIterator[None]:
        """Run a beat, then date everything it stamped at `moment`.

        The beat commits its own work: a Postgres `now()` is the start of its
        transaction, so a transaction opened before the beat would stamp rows
        outside the window.
        """
        started = await self._wall()
        yield
        await self._move(started, await self._wall(), moment)

    async def _wall(self) -> datetime:
        async with self._engine.connect() as connection:
            return (await connection.execute(text("SELECT clock_timestamp()"))).scalar_one()

    async def _move(self, started: datetime, ended: datetime, moment: datetime) -> None:
        # A second of slack each way: Python and Postgres read the same clock but
        # round it differently.
        async with self._engine.begin() as connection:
            by, slack = moment - started, timedelta(seconds=1)
            await connection.execute(_MOVE_EVERY_STAMP, {
                "first": started - slack, "last": ended + slack, "by": by, "yesterday": started - timedelta(days=1),
                "day": moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0),
            })
            await connection.execute(_COUNT_DAYS_OPEN, {"first": started - slack + by, "last": ended + slack + by})


def _move_every_stamp() -> TextClause:
    """One statement over every table with a timestamp, so a beat costs one round trip."""
    inside = "BETWEEN CAST(:first AS timestamptz) AND CAST(:last AS timestamptz)"
    # A daily figure is stamped with the UTC midnight of the day it was written,
    # which is before the beat began, so it takes the story's day instead.
    of_the_day = "> CAST(:yesterday AS timestamptz)"
    steps: list[str] = []
    for table in Base.metadata.tables.values():
        stamps = [column.name for column in table.columns if isinstance(column.type, DateTime)]
        if not stamps:
            continue
        test = {name: of_the_day if name == "metric_date" else inside for name in stamps}
        moved = {name: "CAST(:day AS timestamptz)" if name == "metric_date" else f'"{name}" + CAST(:by AS interval)' for name in stamps}
        # Every stamp is written, moved or not, in plain SQL: no `onupdate` default fires.
        sets = ", ".join(f'"{name}" = CASE WHEN "{name}" {test[name]} THEN {moved[name]} '
                         f'ELSE "{name}" END' for name in stamps)
        found = " OR ".join(f'"{name}" {test[name]}' for name in stamps)
        steps.append(f'"_{len(steps)}" AS (UPDATE "{table.name}" SET {sets} WHERE {found})')
    return text(f"WITH {', '.join(steps)} SELECT 1")


_MOVE_EVERY_STAMP = _move_every_stamp()

#: The one age the app stores and does not work out when asked: a scan counts it
#: from the first day it saw a posting to the scan's own moment. The minute is for
#: a scan that reached the posting sooner than the first one did.
_COUNT_DAYS_OPEN = text("""
    UPDATE jobs SET total_days_open = greatest(0, floor((extract(epoch FROM last_seen - first_seen) + 60) / 86400))
    WHERE last_seen BETWEEN CAST(:first AS timestamptz) AND CAST(:last AS timestamptz)
""")
