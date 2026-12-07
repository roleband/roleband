"""Response shape of the first setup state the dashboard reads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from tracker.api.schemas.base import Built
from tracker.api.schemas.text_class import text


class SetupLevel(Built):
    now: str = Field(json_schema_extra=text("code"))
    aim: str = Field(json_schema_extra=text("code"))


class SetupPlaces(Built):
    include: list[str] = Field(json_schema_extra=text("code"))
    exclude: list[str] = Field(json_schema_extra=text("code"))


class SetupWorld(Built):
    include: list[str] = Field(json_schema_extra=text("code"))
    exclude: list[str] = Field(json_schema_extra=text("code"))


class SetupPay(Built):
    #: Null when the person would rather not say.
    amount: int | None
    currency: str | None = Field(json_schema_extra=text("code"))


class SetupDraft(Built):
    """The answers saved, as values the scope catalog names; null is not
    answered yet. The screen draws the first five; the walk by hand carries
    on from all of them."""

    track: list[str] | None = Field(json_schema_extra=text("code"))
    level: SetupLevel | None
    places: SetupPlaces | None
    #: Role families; empty keeps every role.
    discipline: list[str] | None = Field(json_schema_extra=text("code"))
    world: SetupWorld | None
    pay_floor: SetupPay | None
    #: `well_known`, `listed` or `everything`; the companies the person
    #: named are followed only by the assistant's start.
    company_set: str | None = Field(json_schema_extra=text("code"))


class SetupCall(Built):
    #: The assistant app (`agent_hosts.HOSTS`, or `other`).
    host: str = Field(json_schema_extra=text("code"))
    at: datetime


class SetupStateResponse(Built):
    """Where first setup through an assistant stands (`radar.status` tells the
    assistant the same)."""

    #: `open`, `under_way`, `ready` or `finished`.
    state: Literal["open", "under_way", "ready", "finished"] = Field(json_schema_extra=text("code"))
    #: The seven answers in order, and the ones saved.
    answers: list[str] = Field(json_schema_extra=text("code"))
    saved: list[str] = Field(json_schema_extra=text("code"))
    draft: SetupDraft
    #: The assistant that last called first setup, and when; null when none has.
    last_call: SetupCall | None
    #: The assistants `roleband connect` sets up whose folder is on this
    #: computer. A search that can miss one: the screen never closes a way
    #: in on it.
    assistants_found: list[str] = Field(json_schema_extra=text("code"))
