"""Response contracts for the pipeline's funnel and its week.

`GET /api/applications/funnel` and `GET /api/applications/week` read one
record per application by the rules of decision 0054
(`agents/pipeline_record.py`), so the two never count a move differently.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from tracker.api.schemas.applications import Actor
from tracker.api.schemas.base import Built
from tracker.api.schemas.jobs import PursuitStage
from tracker.api.schemas.text_class import text

EndedStage = Literal["accepted", "declined", "withdrawn", "rejected", "role_closed"]


class FunnelStopped(Built):
    """How many applications ended, by one ending, from this stage."""

    ending: EndedStage
    count: int


class FunnelTime(Built):
    """How long the applications that left a stage spent in it."""

    #: The median, over applications, of each one's finished stays in the
    #: stage added together, in days to one decimal.
    median_days: float
    #: How many applications the median is over.
    measured: int


class FunnelStage(Built):
    stage: PursuitStage
    #: Applications whose record holds a stay at this stage, each once.
    reached: int
    #: Applications at this stage now.
    here_now: int
    #: Null for an ending, and for a stage no application has left yet.
    time_in_stage: FunnelTime | None
    #: For a moving stage, the applications that ended from it, by ending;
    #: empty for an ending.
    stopped: list[FunnelStopped]


class ApplicationFunnelResponse(Built):
    """`GET /api/applications/funnel`: every stage in the board's order, an
    empty one included."""

    #: Every application the board shows; each one reached Considering.
    applications: int
    stages: list[FunnelStage]


class WeekMove(Built):
    job_id: int
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    #: Null when the move is the application joining the board at Considering.
    from_stage: PursuitStage | None
    to_stage: PursuitStage
    at: datetime
    #: Null for the application joining the board at Considering, whether a
    #: star or a pursuit's creation began it: the join names no actor.
    actor: Actor | None


class WeekEntered(Built):
    stage: PursuitStage
    #: Applications that entered the stage in the week, each once.
    count: int


class WeekStill(Built):
    job_id: int
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    stage: PursuitStage
    #: When it entered the stage it is still in.
    since: datetime


class WeekDueStep(Built):
    kind: Literal["step"] = "step"
    job_id: int
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    at: datetime
    step_id: int
    text: str = Field(json_schema_extra=text("content"))
    #: As `ApplicationStep.kind`.
    step_kind: Literal["tailor_cv"] | None
    overdue: bool


class WeekDueInterview(Built):
    kind: Literal["interview"] = "interview"
    job_id: int
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    at: datetime
    interview_id: int
    text: str = Field(json_schema_extra=text("content"))
    all_day: bool


WeekDue = Annotated[WeekDueStep | WeekDueInterview, Field(discriminator="kind")]


class ApplicationWeekResponse(Built):
    """`GET /api/applications/week`: the week from `start` up to `end`."""

    start: datetime
    end: datetime
    #: Every stay that began in the week, newest first.
    moved: list[WeekMove]
    #: Per stage, how many applications entered it in the week: the funnel's
    #: `reached` over the same span. Stages nothing entered are left out.
    entered: list[WeekEntered]
    #: Applications past Considering and not ended whose stage did not change
    #: in the week, longest in their stage first.
    still: list[WeekStill]
    #: Open dated steps due before a week past `end`, overdue ones included,
    #: and the rounds with no outcome coming before then; soonest first.
    #: An application that owes nothing is left out.
    due: list[WeekDue]
