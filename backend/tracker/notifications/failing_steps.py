"""A step after the scans that has kept failing for days.

A step that fails does not fail its scan (`workflows/post_passes.py`): the scan
reads and saves its roles, and what the step works out from them (similar roles,
levels, places) stays as it was. One failure is usually gone by the next scan,
so nothing rings for it, and what is merely out of date is only logged
(`workflows/watchdog.py`). A step that has failed on `RINGS_AFTER_DAYS` separate
days is not going to mend by itself, and this is the one place the person hears
of it.

- **In the feed only.** Nothing here asks for a desktop banner: there is nothing
  to do about it at once.
- **One row, whatever the number of steps.** Which steps, and their errors, are
  in the row's details. An error is cut to its message (`_message`): the details
  are made to be copied into a report.
- **Not for a step whose failure fails its scan.** Each such scan already says
  so (`notif-scan-derivation-failed`).
- **Not for a step no scan runs.** This row changes only when a scan ends.

Reconciled, not appended, like `coverage.py`: each scan rewrites the row to match
what fails now, without ringing again, and deletes it once no step has failed
for that long.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import Notification
from tracker.notifications import say as S
from tracker.notifications.channels import deliver
from tracker.notifications.events import ClassifiedNotif, _said
from tracker.platform.local_zone import local_zone

SOURCE_TYPE = "steps"
#: The row's key: there is at most one.
SOURCE_ID = 0
CATEGORY = "steps_failing"

#: On how many separate days a step fails, with no success between, before the
#: person hears of it: three daily full scans, as
#: `Settings.coverage_stale_after_days` waits for a company.
RINGS_AFTER_DAYS = 3

#: The longest error a row's details carry.
ERROR_LENGTH = 300
#: The value asyncpg quotes when it refuses one, after the argument's number.
_ARGUMENT_VALUE = re.compile(r"(query argument \$\d+): .*")


@dataclass(frozen=True)
class FailingStep:
    """A step whose newest run failed, and the failures it ends."""

    name: str
    #: When the first of the failures in a row was recorded.
    since: datetime
    #: On how many separate days it failed since: a day with no scan is not one.
    days: int
    error: str


def rings(step: FailingStep) -> bool:
    return step.days >= RINGS_AFTER_DAYS


def _message(error: str) -> str:
    """The error without the data it was raised over. A database error's first line
    says what went wrong; the lines after it hold the statement and its values,
    which can be the person's own."""
    first = error.partition("\n")[0].strip()
    return _ARGUMENT_VALUE.sub(r"\1", first)[:ERROR_LENGTH]


def classify_failing_steps(steps: Sequence[FailingStep]) -> ClassifiedNotif:
    since = min(step.since for step in steps).astimezone(local_zone()).date()
    return ClassifiedNotif(
        priority="normal",
        category=CATEGORY,
        meta={
            "diagnostics": {
                "problems": [
                    {"source": step.name, "name": step.name, "reason": None, "errors": [_message(step.error)], "drift": []}
                    for step in steps
                ],
            },
            "say": _said(
                S.say("notif-steps-failing"),
                S.say("notif-steps-failing-since", count=len(steps), day=S.day(since)),
                S.say("notif-steps-failing-saved"),
            ),
        },
    )


async def reconcile_failing_steps(
    session: AsyncSession, steps: Sequence[FailingStep], *, now: datetime | None = None,
) -> int:
    """Write, refresh or delete the row to match `steps`, every step whose newest
    run failed. Returns rows written (0 or 1). Nothing commits here: the caller's
    transaction does."""
    ringing = sorted((step for step in steps if rings(step)), key=lambda step: step.name)
    if not ringing:
        await session.execute(
            delete(Notification).where(Notification.source_type == SOURCE_TYPE, Notification.category == CATEGORY)
        )
        return 0
    classified = classify_failing_steps(ringing)
    await deliver(
        session,
        {
            "created_at": now or datetime.now(UTC),
            "priority": classified.priority,
            "category": classified.category,
            "title": classified.title,
            "body": classified.body,
            "job_id": None,
            "run_id": None,
            "source_type": SOURCE_TYPE,
            "source_id": SOURCE_ID,
            "meta": classified.meta or {},
        },
        refresh=("title", "body", "meta", "priority"),
    )
    return 1
