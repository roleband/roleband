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


class SetupDraft(Built):
    """The answers saved, as values the scope catalog names; null is not
    answered yet. The pay floor and the companies are not drawn, so only
    whether they are answered is told (`saved`)."""

    track: list[str] | None = Field(json_schema_extra=text("code"))
    level: SetupLevel | None
    places: SetupPlaces | None
    #: Role families; empty keeps every role.
    discipline: list[str] | None = Field(json_schema_extra=text("code"))
    world: SetupWorld | None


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
