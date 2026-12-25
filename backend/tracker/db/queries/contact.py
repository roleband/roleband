"""When the person and the company last had anything to do with each other over
an application, and whether a round of it is already set.

The Board, its Gone quiet filter and the quiet reminder all count a company's
silence from `last_contact`, so they never disagree about a role. Only what
passes between the two sides counts. What the person does on their own (a
priority, their notes, a next step planned) says nothing about the company, so
it never restarts the count; `last_activity_at` is the clock that moves with it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Subquery, exists, func, select, union_all

from tracker.db.models import (
    Pursuit,
    PursuitComment,
    PursuitEvent,
    PursuitInterview,
    PursuitStep,
    PursuitSubmission,
    stage_changes,
)


def last_contact(now: datetime) -> Subquery:
    """Each pursuit's latest contact, as `pursuit_id` and `at`: a move to a
    stage, an application sent, a comment, a step ticked done, and for a round
    its being added, its taking place and its outcome. Every pursuit has one,
    its own creation at the least."""
    contacts = union_all(
        select(Pursuit.id.label("pursuit_id"), Pursuit.created_at.label("at")),
        select(PursuitEvent.pursuit_id, PursuitEvent.created_at).where(stage_changes()),
        select(PursuitSubmission.pursuit_id, PursuitSubmission.sent_at),
        select(PursuitComment.pursuit_id, PursuitComment.created_at),
        # A step the engine adds is the person's own preparation.
        select(PursuitStep.pursuit_id, PursuitStep.done_at).where(
            PursuitStep.done_at.is_not(None), PursuitStep.kind.is_(None)
        ),
        select(PursuitInterview.pursuit_id, PursuitInterview.created_at),
        select(PursuitInterview.pursuit_id, PursuitInterview.scheduled_at).where(
            PursuitInterview.scheduled_at <= now, PursuitInterview.outcome.is_distinct_from("cancelled")
        ),
        # No column dates the outcome itself; a round is rarely edited after it.
        select(PursuitInterview.pursuit_id, PursuitInterview.updated_at).where(
            PursuitInterview.outcome.is_not(None)
        ),
    ).subquery()
    return (
        select(contacts.c.pursuit_id, func.max(contacts.c.at).label("at"))
        .group_by(contacts.c.pursuit_id)
        .subquery()
    )


def round_is_set() -> Any:
    """The pursuit has a dated round with no outcome: one to come, or one that
    took place and waits for the person to say how it went. Neither is a
    silence of the company's."""
    return exists().where(
        PursuitInterview.pursuit_id == Pursuit.id,
        PursuitInterview.scheduled_at.is_not(None),
        PursuitInterview.outcome.is_(None),
    )
