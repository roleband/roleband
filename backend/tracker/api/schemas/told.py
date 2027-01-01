"""Response shapes of the routes behind "What you told your assistant"."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from tracker.agents.told import WORDS_MAX, storable
from tracker.api.schemas.base import Built
from tracker.api.schemas.text_class import text


class ToldRole(Built):
    """The role an entry came up on, as it was named then."""

    #: Null once the posting is gone.
    job_id: int | None
    title: str | None = Field(json_schema_extra=text("record"))
    company: str | None = Field(json_schema_extra=text("record"))


class ToldEarlier(Built):
    """What the person said before they corrected it."""

    words: str = Field(json_schema_extra=text("record"))
    told_at: datetime


class ToldItem(Built):
    id: int
    words: str = Field(json_schema_extra=text("record"))
    topic: str = Field(json_schema_extra=text("record"))
    told_at: datetime
    #: False for a line kept without its own day: `told_at` is then the latest it can be.
    told_at_exact: bool
    #: Handed to an assistant first, for every role.
    pinned: bool
    #: An assistant was asked to forget it, and none sees it.
    hidden: bool
    made_by: Literal["person", "assistant"] = Field(json_schema_extra=text("code"))
    #: The assistant that kept it; null when that is not known or the person wrote it.
    host: str | None = Field(json_schema_extra=text("code"))
    role: ToldRole | None
    earlier: list[ToldEarlier]


class ToldResponse(Built):
    """`GET /api/told`: everything kept, the newest first, each in its newest words."""

    items: list[ToldItem]


class ToldCorrection(BaseModel):
    """`PUT /api/told/{id}`: the entry in the person's new words."""

    model_config = ConfigDict(extra="forbid")

    words: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=WORDS_MAX), AfterValidator(storable),
    ] = Field(json_schema_extra=text("record"))


class ToldChange(BaseModel):
    """`PATCH /api/told/{id}`: a field left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    pinned: bool | None = None
    hidden: bool | None = None


class ToldDeleted(Built):
    #: Entries deleted, each with its earlier wordings.
    deleted: int
