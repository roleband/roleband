"""A proposal's key is the unique constraint's, and an all-day round keeps
the day its writer names, wherever the person reads it."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import UniqueConstraint

from tracker.agents.proposals import PROPOSAL_KEY, ProposalWrite
from tracker.db.models import PursuitProposal


def test_the_lookup_and_the_constraint_name_the_same_columns() -> None:
    (constraint,) = (
        c for c in PursuitProposal.__table__.constraints
        if isinstance(c, UniqueConstraint) and c.name == "uq_pursuit_proposal_source"
    )
    assert tuple(column.name for column in constraint.columns) == PROPOSAL_KEY


def _stored(kind: str, at: str, *, all_day: bool) -> datetime:
    body = (
        {"round": {"label": "Panel", "scheduled_at": at, "all_day": all_day}} if kind == "round_add"
        else {"interview_id": 7, "date": {"scheduled_at": at, "all_day": all_day}}
    )
    fields = ProposalWrite.model_validate({"kind": kind, "source_ref": "<m@x>", **body}).stored_fields()
    return datetime.fromisoformat(fields["scheduled_at"])


@pytest.mark.parametrize("kind", ["round_add", "round_date"])
@pytest.mark.parametrize(("zone", "sent", "midnight"), [
    # The 10th at midnight UTC, read west of UTC: still the 10th there.
    ("America/Los_Angeles", "2026-12-10T00:00:00Z", datetime(2026, 12, 10, 8, tzinfo=UTC)),
    # The 10th at midnight where the writer runs, read east of UTC.
    ("Asia/Tokyo", "2026-12-10T00:00:00-08:00", datetime(2026, 12, 9, 15, tzinfo=UTC)),
    # Across a clock change: the day after New York leaves summer time.
    ("America/New_York", "2026-11-02T00:00:00Z", datetime(2026, 11, 2, 5, tzinfo=UTC)),
])
def test_an_all_day_round_is_kept_at_its_days_midnight_in_the_persons_zone(
    monkeypatch: pytest.MonkeyPatch, kind: str, zone: str, sent: str, midnight: datetime,
) -> None:
    monkeypatch.setenv("TZ", zone)
    assert _stored(kind, sent, all_day=True) == midnight


def test_a_timed_round_keeps_its_instant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    assert _stored("round_add", "2026-12-10T00:30:00Z", all_day=False) == datetime(2026, 12, 10, 0, 30, tzinfo=UTC)
