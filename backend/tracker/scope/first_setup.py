"""First setup through the person's assistant: the draft it saves as it goes.

A new install is set up by hand (Profile's walk in setup mode) or in a chat
with the person's assistant. The chat saves each answer the moment it is
given, into one draft, so a closed chat loses nothing and any assistant, in
any chat, carries on from where the last one stopped. The app reads the same
draft to show the answers landing, and the walk by hand opens on the first
step it leaves unanswered.

Seven answers, in the order the radar narrows: the career track, the level,
the places, the discipline, the world, the pay floor and the companies. An
answer is saved once its field holds a value; "any" is a value, so a person
who wants every discipline has answered. The draft also keeps what the person
said in passing that belongs to a later Top picks step, in their own words,
so Top picks uses it there instead of asking again.

The draft never touches the Board. `radar.start` writes the Board from it
once, on the person's yes, and only while the Board has no saved filters:
`board_configured` is that test, and it is the app's own test for an install
that is still in setup (`GET /api/profile`'s `scope_configured`), so the
assistant's way in closes exactly when the hand-made one does.

`lock` serialises the draft and that test with every Board save: a patch reads,
merges and writes the draft under it, and a start checks the Board and writes
it under it, so two chats never lose each other's answers and never both start.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.platform.locks import advisory_xact_lock
from tracker.settings_store import get_setting_dict, scope_configured, set_setting_dict

FIRST_SETUP_KEY = "first_setup"
#: Held by every first setup write and every Board save, to the end of its transaction.
FIRST_SETUP_LOCK_KEY = 91255

Answer = Literal["track", "level", "places", "discipline", "world", "pay_floor", "companies"]
#: The seven answers, in the order the radar narrows and the walk asks.
ANSWERS: tuple[Answer, ...] = ("track", "level", "places", "discipline", "world", "pay_floor", "companies")
#: The answers drawn as the funnel's five levels; the other two are not drawn.
FUNNEL: tuple[Answer, ...] = ("track", "level", "places", "discipline", "world")
#: The answers a Board needs before it can be written: as in the walk, the
#: three that decide what reaches the radar.
DECIDING: tuple[Answer, ...] = ("track", "level", "places")

CompanySet = Literal["well_known", "listed", "everything"]
#: Top picks setup steps a remark can belong to (`tracker.picks.setup.STEPS`).
SaidAbout = Literal["background", "situation", "bar", "rules", "tradeoffs", "targets"]

#: The most remarks the draft keeps, and the longest one.
SAID_MAX = 20
SAID_CHARS = 500

_Slug = Annotated[str, Field(min_length=1, max_length=120)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Level(_Part):
    #: The level band the person holds now and the one they aim for: the
    #: walk's stage pair, whose span is the Board's levels.
    now: _Slug
    aim: _Slug


class Places(_Part):
    include: list[_Slug] = Field(min_length=1, max_length=200)
    #: Places inside an included one that the person does not want.
    exclude: list[_Slug] = Field(default_factory=list, max_length=200)
    #: Remote, hybrid or on-site, as said; null when nothing was said. The
    #: Board does not filter on it: Top picks reads it.
    work_modes: list[_Slug] | None = None


class World(_Part):
    include: list[_Slug] = Field(default_factory=list, max_length=60)
    exclude: list[_Slug] = Field(default_factory=list, max_length=60)


class PayFloor(_Part):
    #: Null when the person would rather not say: the answer is given, and
    #: no floor is written.
    amount: int | None = Field(default=None, gt=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class Companies(_Part):
    set: CompanySet = "well_known"
    #: Companies the person named, as slugs.
    named: list[_Slug] = Field(default_factory=list, max_length=50)


class Said(_Part):
    about: SaidAbout
    text: str = Field(min_length=1, max_length=SAID_CHARS)


class Draft(BaseModel):
    """The answers saved so far. A field left null is not answered yet."""

    model_config = ConfigDict(extra="ignore")

    track: list[_Slug] | None = None
    level: Level | None = None
    places: Places | None = None
    #: Role families. Each chosen track keeps the ones it files, and every
    #: role when it files none of them; empty keeps every role.
    discipline: list[_Slug] | None = Field(default=None, max_length=80)
    world: World | None = None
    pay_floor: PayFloor | None = None
    companies: Companies | None = None
    said: list[Said] = Field(default_factory=list, max_length=SAID_MAX)
    updated_at: datetime | None = None
    #: When `radar.start` wrote the Board from this draft.
    started_at: datetime | None = None

    def saved(self) -> tuple[Answer, ...]:
        """The answers given, in `ANSWERS` order."""
        return tuple(answer for answer in ANSWERS if getattr(self, answer) is not None)

    def unanswered(self) -> tuple[Answer, ...]:
        return tuple(answer for answer in ANSWERS if getattr(self, answer) is None)

    def revision(self) -> str:
        """A digest of the seven answers: the same answers, the same revision.
        A start names the revision the person approved, so a draft changed
        since is never started unseen."""
        answers = {answer: self.model_dump(mode="json")[answer] for answer in ANSWERS}
        return hashlib.sha256(json.dumps(answers, sort_keys=True).encode()).hexdigest()[:16]


async def lock(session: AsyncSession) -> None:
    """Take first setup's lock until the transaction ends."""
    await advisory_xact_lock(session, FIRST_SETUP_LOCK_KEY)


async def read(session: AsyncSession) -> Draft:
    """The draft as stored; an empty one when there is none, or when what is
    stored no longer reads as one."""
    stored = await get_setting_dict(session, FIRST_SETUP_KEY)
    if stored is None:
        return Draft()
    try:
        return Draft.model_validate(stored)
    except ValidationError:
        return Draft()


async def write(session: AsyncSession, draft: Draft, now: datetime | None = None) -> Draft:
    """Store `draft` whole, stamped now. Commits nothing."""
    stamped = draft.model_copy(update={"updated_at": now or datetime.now(UTC)})
    await set_setting_dict(session, FIRST_SETUP_KEY, stamped.model_dump(mode="json"))
    return stamped


async def forget_remarks(session: AsyncSession) -> None:
    """Drop what the person said in passing for Top picks. The answers stay:
    they are how the Board is set."""
    await lock(session)
    draft = await read(session)
    if draft.said:
        await set_setting_dict(session, FIRST_SETUP_KEY, draft.model_copy(update={"said": []}).model_dump(mode="json"))


async def board_configured(session: AsyncSession) -> bool:
    """The Board has saved filters: first setup is over, by hand or by chat."""
    return await scope_configured(session)
