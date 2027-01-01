"""Response shapes of the Top picks routes the dashboard reads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from tracker.agents.operations.picks_scope import ScopeView
from tracker.api.schemas.base import Built
from tracker.api.schemas.scope import LocationKind
from tracker.api.schemas.text_class import text
from tracker.picks.setup import Step
from tracker.picks.verdicts import PassCode
from tracker.settings_store import DAILY_CAP_MAX


class PickReason(Built):
    """One reason of a pick: `opening` then `rest` reads as the sentence."""

    opening: str | None = Field(json_schema_extra=text("record"))
    rest: str = Field(json_schema_extra=text("record"))


class NearMiss(Built):
    job_id: int
    #: The one thing that failed, read as `opening` then `rest`.
    reason: PickReason
    judged_at: datetime


class PassGroup(Built):
    code: PassCode = Field(json_schema_extra=text("code"))
    #: Roles passed for this reason, each once.
    count: int


class RuleCount(Built):
    #: The rule in the person's own words.
    rule: str = Field(json_schema_extra=text("record"))
    count: int


class PassedOverResponse(Built):
    """`GET /api/picks/passed`: what the assistant read in the last seven days
    and did not pick, and what the hard rules ruled out before any reading.
    The picks the person removed are
    `GET /api/jobs?top_picks=true&dismissed_only=true&status=`."""

    passed_this_week: int
    #: Near misses that stand, newest first, without the hidden ones.
    near_misses: list[NearMiss]
    #: Passes by why, the most first.
    passes: list[PassGroup]
    #: The brief's hard rules only reading can check, which a `hard_rule` pass breaks.
    judged_rules: list[str] = Field(json_schema_extra=text("record"))
    #: Roles that arrived this week a checkable rule ruled out, in all and by rule.
    ruled_out: int
    ruled_out_by_rule: list[RuleCount]


class LastCheck(Built):
    """The newest closed run of the routine."""

    host: str | None = Field(json_schema_extra=text("code"))
    finished_at: datetime
    outcome: Literal["finished", "stopped", "abandoned"] = Field(json_schema_extra=text("code"))
    #: Why it stopped, in the assistant's words, when it did not finish.
    note: str | None = Field(json_schema_extra=text("record"))


class PicksSetupStep(Built):
    id: Step = Field(json_schema_extra=text("code"))
    done: bool


class PicksSetup(Built):
    """Where the setup conversation in the person's assistant stands, read
    from what it has saved, as `picks.status` tells the assistant."""

    #: The conversation saved something: a document, a reading of the
    #: background or a brief.
    started: bool
    #: The stage to do now; `done` when none is left.
    next_step: Step = Field(json_schema_extra=text("code"))
    #: Every stage in order, `connect` first and `done` last.
    steps: list[PicksSetupStep]
    #: Stages waiting for the first scan to find roles.
    deferred: list[Step] = Field(json_schema_extra=text("code"))
    #: When an assistant last called a Top picks operation (`picks.*`), as
    #: setup does first; refusals count. Null when none ever has.
    last_call_at: datetime | None


class RunProgress(Built):
    """A run still open: the roles it was handed, how many it has judged, and how many of those
    are picks."""

    read: int
    total: int
    picks: int


class PicksStateResponse(Built):
    """`GET /api/picks/state`: what the rail, the Settings card and Top picks
    read, its onboarding included."""

    state: Literal["never_set_up", "on", "off"] = Field(json_schema_extra=text("code"))
    #: The assistant that runs the checks, and when it runs them, in its own words.
    routine_host: str | None = Field(json_schema_extra=text("code"))
    schedule: str | None = Field(json_schema_extra=text("record"))
    last_check: LastCheck | None
    #: What the person is looking for, in plain words; null while there is no active brief.
    brief_summary: str | None = Field(json_schema_extra=text("record"))
    #: A pick was made since the person last opened Top picks. Never a count.
    unseen_pick: bool
    #: Whether the checks are doing their job: `late` when roles have waited
    #: more than a day and a half with no check finished in that time.
    health: Literal["off", "healthy", "never_ran", "late", "stopped_early"] = Field(json_schema_extra=text("code"))
    #: Roles waiting to be read now.
    waiting: int
    #: Roles read in the last seven days, and those of them not picked.
    read_this_week: int
    passed_this_week: int
    #: What the routine host's own files say of its connection: `connected`,
    #: `outdated` (an older skill), `rule_missing` (it asks before each
    #: command) or `read_only`. Null when no host runs the routine, or the
    #: host is no longer connected.
    routine_host_connection: Literal["connected", "outdated", "rule_missing", "read_only"] | None = Field(
        json_schema_extra=text("code"),
    )
    #: The most roles read in a day, and the most it can be set to.
    daily_limit: int
    daily_limit_max: int
    setup: PicksSetup
    #: The run open now, as it reads; null when no run is open.
    reading: RunProgress | None


class PicksModeInput(BaseModel):
    """What the Settings card changes: either part, or both."""

    state: Literal["on", "off"] | None = None
    daily_limit: int | None = Field(default=None, ge=1, le=DAILY_CAP_MAX)


class PicksRemovedResponse(Built):
    """`DELETE /api/picks/setup`: how much was deleted."""

    briefs: int
    readings: int
    documents: int
    #: Past verdicts whose reasons were cleared.
    verdicts: int
    #: Things the person told their assistants; 0 unless they asked for those too.
    told: int


class PicksScopeKind(Built):
    """A kind of role the scope can hold: a track and every family filed under it."""

    track: str = Field(json_schema_extra=text("code"))
    families: list[str] = Field(json_schema_extra=text("code"))


class PicksScopePlace(Built):
    """A place a change can name."""

    slug: str = Field(json_schema_extra=text("code"))
    display: str = Field(json_schema_extra=text("content"))
    kind: LocationKind = Field(json_schema_extra=text("code"))


class PicksScopeResponse(Built):
    """`GET /api/picks/scope`: where top picks looks, and the values a change
    can name, in the taxonomy's order."""

    scope: ScopeView
    kinds: list[PicksScopeKind]
    #: The taxonomy's places, then the Board's tracked cities and any other the
    #: scope holds.
    places: list[PicksScopePlace]
