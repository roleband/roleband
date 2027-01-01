"""What the person told their assistants about themselves (`tracker.agents.told`).

`told.list` reads it, with everything else they wrote in their own words;
`told.save` keeps what they just said, or corrects what they said before;
`told.forget` takes an entry from every assistant, and the person deletes it in
the app.

It is the person's own account of themselves, and some of it is on their roles,
so a read needs their background and their pursuits shared, and leaves out the
role an entry came up on while postings are not. A save and a forget answer no
word of it: a receipt and an Activity row outlive the entry.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator
from pydantic.experimental.missing_sentinel import MISSING
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import told, told_search
from tracker.agents.activity import Changed, Said
from tracker.agents.operations import cursor as cursors
from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    EVERY_TIER,
    IDENTIFIER,
    EngineEffects,
    OperationDescriptor,
    Shape,
    model_size,
)
from tracker.agents.operations.envelope import OperationError
from tracker.agents.operations.offer import fitting
from tracker.agents.told import ASKED_MAX, TOPIC_MAX, WORDS_MAX, NewEntry
from tracker.agents.told_search import By, Find, Source
from tracker.agents.word_match import words_of
from tracker.db.models import Job, ToldEntry

DEFAULT_LIMIT, MAX_LIMIT = 20, 50
#: The most bytes of entries in one answer, and in what the notes on a CV hand over.
PAGE_BYTES = HANDED_BYTES = 8_000
#: The most bytes of older wordings one entry answers with, so that an entry
#: corrected many times still fits its page.
EARLIER_BYTES = 3_000
#: How many other places a forget names.
ELSEWHERE_MAX = 8

Ref = Annotated[str, StringConstraints(pattern=r"^told:[1-9][0-9]{0,8}$"), Field(json_schema_extra=IDENTIFIER)]
Wording = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), Field(json_schema_extra=CONTENT)]


class CameUpOn(Shape):
    """The role an entry came up on, or the one the text is about."""

    #: Null once the posting is gone.
    opportunity_id: int | None
    #: Absent while the person does not share postings.
    title: str | None | MISSING = Field(default=MISSING, json_schema_extra=CONTENT)
    company: str | None | MISSING = Field(default=MISSING, json_schema_extra=IDENTIFIER)


class ToldBefore(Shape):
    ref: str = Field(json_schema_extra=IDENTIFIER)
    words: str = Field(json_schema_extra=CONTENT)
    topic: str = Field(json_schema_extra=CONTENT)
    told_at: datetime
    #: False for a line kept without its own day: `told_at` is then the latest it can be.
    told_at_exact: bool
    #: True for what matters to nearly every role.
    pinned: bool
    role: CameUpOn | None


class FoundWords(Shape):
    #: `told:12` can be corrected and forgotten; another source changes in the app.
    ref: str = Field(json_schema_extra=IDENTIFIER)
    source: Source = Field(json_schema_extra=CODE)
    #: Whose words they are. `either` is a text an assistant may have written too:
    #: a role's notes, or a trade-off in the brief.
    by: By = Field(json_schema_extra=CODE)
    words: str = Field(json_schema_extra=CONTENT)
    #: True when the text says more than this part of it.
    cut: bool
    topic: str = Field(json_schema_extra=CONTENT)
    asked: str = Field(json_schema_extra=CONTENT)
    at: datetime
    #: False where only the day of the last change is known: the words may be older.
    at_exact: bool
    pinned: bool
    role: CameUpOn | None
    #: What they said before they corrected it, newest first. No longer true.
    earlier: list[str] = Field(json_schema_extra=CONTENT)
    #: How many still older wordings `earlier` leaves out. The app shows them all.
    earlier_left_out: int = Field(ge=0)


class ToldListInput(Shape):
    words: list[Wording] = Field(
        default_factory=list, max_length=5,
        description=(
            "What to look for, in a few words. Repeat it for other wordings and other questions: an answer that fits any "
            "one of them is found. Leave it out to read everything: the pinned entries first, then the newest."
        ),
    )
    source: list[Source] = Field(
        default_factory=list, max_length=len(told_search.SOURCES),
        description="Only what stands here: told is what they said to an assistant. Repeat for several; all of them by default.",
    )
    opportunity_id: int | None = Field(default=None, ge=1, description="Only what came up on this opportunity.")
    since: date | None = Field(default=None, description="Only what is from this day or later.")
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Entries on one page.")
    cursor: str | None = Field(
        default=None, min_length=1, max_length=128, description="The next_cursor of the previous page, read with the same words.",
    )


class ToldList(Shape):
    #: Every entry that fits, on this page and the next ones.
    total: int = Field(ge=0)
    items: list[FoundWords]


class SaidNow(Shape):
    words: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        min_length=1, max_length=WORDS_MAX, json_schema_extra=CONTENT,
        description=(
            "What they said about themselves, in their words, so that it makes sense alone: name the employer or the "
            "project it is about."
        ),
    )
    topic: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        min_length=1, max_length=TOPIC_MAX, json_schema_extra=CONTENT,
        description="A few words to find it by, in English and in their language.",
    )
    asked: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        default="", max_length=ASKED_MAX, json_schema_extra=CONTENT, description="The question it answers.",
    )
    opportunity_id: int | None = Field(default=None, ge=1, description="The opportunity it came up on.")
    replaces: list[Ref] = Field(
        default_factory=list, max_length=20, description="The ref of each earlier entry these words correct.",
    )
    pinned: bool | None = Field(
        default=None, description="True for what matters to nearly every role, which is then handed over first.",
    )

    _storable = field_validator("words", "topic", "asked")(told.storable)


class ToldSaveInput(Shape):
    entries: list[SaidNow] = Field(min_length=1, max_length=20, description="One entry for each thing they said.")


class SavedEntry(Shape):
    ref: str = Field(json_schema_extra=IDENTIFIER)
    #: `already_kept`: the same words were there. `corrected_since`: they were
    #: there and the person corrected them, and `ref` is the correction; these
    #: words are kept only when they name it in `replaces`.
    outcome: told.Outcome = Field(json_schema_extra=CODE)


class ToldSaved(Shape):
    #: One for each entry, in the order given.
    entries: list[SavedEntry]


class ToldForgetInput(Shape):
    refs: list[Ref] = Field(min_length=1, max_length=20, description="The ref of each entry to forget, as told.list gave it.")


class Elsewhere(Shape):
    """Another place that still says something like it. `told:15` can be forgotten too; the person changes the others."""

    ref: str = Field(json_schema_extra=IDENTIFIER)
    source: Literal[Source, "cv_notes"] = Field(json_schema_extra=CODE)
    opportunity_id: int | None


class ToldForgotten(Shape):
    refs: list[str] = Field(json_schema_extra=IDENTIFIER)
    still_in: list[Elsewhere]


TOLD_LIST = OperationDescriptor(
    id="told.list",
    summary=(
        "Find what the person said about themselves, on any role: what they told an assistant, their notes, comments, "
        "interview notes and dismissals, and their brief. A corrected entry is answered in its newest words."
    ),
    input=ToldListInput,
    result=ToldList,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate", "public_posting"),
    required_classes=2,
    examples=({"words": ["team size", "people managed"]}, {"source": ["told"]}),
)

TOLD_SAVE = OperationDescriptor(
    id="told.save",
    summary=(
        "Keep what the person just told you about themselves and their files do not hold, for every role and every "
        "assistant. Only what they said: never a guess, and nothing from a posting. To correct an entry, name it in "
        "`replaces`. The outcome `corrected_since` kept nothing: they had corrected these words."
    ),
    input=ToldSaveInput,
    result=ToldSaved,
    access="write",
    action_group="keeping_findings",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    examples=(
        {"entries": [{"words": "I led twelve engineers at Harrowgate Systems.", "topic": "team size, people management",
                      "asked": "How big was the team you led?", "opportunity_id": 4821}]},
    ),
)

TOLD_FORGET = OperationDescriptor(
    id="told.forget",
    summary=(
        "Take entries away from every assistant, when the person asks you to forget them. They stay in the app, where "
        "only the person deletes them for good. `still_in` names other places that say something like it."
    ),
    input=ToldForgetInput,
    result=ToldForgotten,
    access="write",
    action_group="keeping_findings",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    examples=({"refs": ["told:12"]},),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (TOLD_LIST, TOLD_SAVE, TOLD_FORGET)


def _role(job_id: int | None, title: str | None, company: str | None, *, postings: bool) -> CameUpOn | None:
    if job_id is None and title is None:
        return None
    return CameUpOn(opportunity_id=job_id, title=title, company=company) if postings else CameUpOn(opportunity_id=job_id)


def _before(entry: ToldEntry, *, postings: bool) -> ToldBefore:
    return ToldBefore(
        ref=f"told:{entry.id}", words=entry.words, topic=entry.topic, told_at=entry.told_at, told_at_exact=entry.told_at_exact,
        pinned=entry.pinned, role=_role(entry.job_id, entry.role_title, entry.role_company, postings=postings),
    )


async def handed_over(session: AsyncSession, job: Job, *, postings: bool) -> tuple[list[str], list[ToldBefore], int]:
    """What the person said for this role, in the order they said it; what they
    said elsewhere, the most useful for it first, in `HANDED_BYTES`; and how
    many entries that leaves out."""
    leading, _ = await told.shelf(session)
    own = await told.postings_of(session, job.id)
    here = [entry.words for entry in reversed(leading) if entry.job_id in own]
    elsewhere = [entry for entry in leading if entry.job_id not in own]
    posting = "\n".join(filter(None, (job.title, job.description_text)))
    before = [_before(entry, postings=postings) for entry in told.most_useful(elsewhere, posting)]
    taken = fitting(before, HANDED_BYTES)
    return here, before[:taken], len(before) - taken


def _newest(wordings: Sequence[str], room: int) -> list[str]:
    """The newest wordings that `room` bytes of a JSON list hold."""
    used, taken = 0, []
    for words in wordings:
        used += len(json.dumps(words, ensure_ascii=False).encode()) + 1
        if used > room:
            break
        taken.append(words)
    return taken


def _found(find: Find, *, postings: bool) -> FoundWords:
    entry = FoundWords(
        ref=find.ref, source=find.source, by=find.by, words=find.words, cut=find.cut, topic=find.topic, asked=find.asked,
        at=find.at, at_exact=find.at_exact, pinned=find.pinned, role=_role(find.job_id, find.title, find.company, postings=postings),
        earlier=[], earlier_left_out=len(find.earlier),
    )
    entry.earlier = _newest(find.earlier, min(EARLIER_BYTES, PAGE_BYTES - model_size(entry)))
    entry.earlier_left_out -= len(entry.earlier)
    return entry


async def found(
    session: AsyncSession, params: ToldListInput, *, workspace_id: str, postings: bool,
) -> tuple[ToldList, str | None, bool]:
    """The page, its next cursor, and whether the answer's size ended it early."""
    request = cursors.fingerprint(
        TOLD_LIST.id, workspace_id, params.model_dump(mode="json", exclude={"cursor", "limit"})
    )
    start = cursors.decode(params.cursor, request=request)[0] if params.cursor else 0
    jobs = await told.postings_of(session, params.opportunity_id) if params.opportunity_id is not None else None
    finds = await told_search.gather(
        session, sources=params.source or told_search.SOURCES, jobs=jobs,
        since=datetime.combine(params.since, time(), UTC) if params.since else None,
    )
    best = told_search.ranked(finds, params.words)
    page = [_found(find, postings=postings) for find in best[start:start + params.limit]]
    taken = fitting(page, PAGE_BYTES)
    after = start + taken
    return (
        ToldList(total=len(best), items=page[:taken]),
        cursors.encode(request=request, offset=after) if after < len(best) else None,
        taken < len(page),
    )


def _ids(refs: Sequence[str]) -> tuple[int, ...]:
    return tuple(int(ref.partition(":")[2]) for ref in refs)


def _unknown(refused: told.UnknownEntry, field: str) -> OperationError:
    return OperationError(
        "not_found", "There is no such entry. Read told.list again and take the ref from there.",
        details={"field": field, "refs": [f"told:{one}" for one in refused.missing]},
    )


async def save(session: AsyncSession, params: ToldSaveInput, *, host: str) -> ToldSaved:
    try:
        kept = await told.keep(
            session,
            [
                NewEntry(one.words, one.topic, one.asked, one.opportunity_id, _ids(one.replaces), one.pinned)
                for one in params.entries
            ],
            now=datetime.now(UTC), made_by="assistant", host=host,
        )
    except told.UnknownEntry as refused:
        raise _unknown(refused, "replaces") from None
    except told.UnknownRole as refused:
        raise OperationError(
            "not_found", "There is no such opportunity.", details={"field": "opportunity_id", "opportunity_id": refused.job_id},
        ) from None
    return ToldSaved(entries=[SavedEntry(ref=f"told:{entry.id}", outcome=outcome) for entry, outcome in kept])


async def forget(session: AsyncSession, params: ToldForgetInput) -> ToldForgotten:
    try:
        gone = await told.hide(session, _ids(params.refs), datetime.now(UTC))
    except told.UnknownEntry as refused:
        raise _unknown(refused, "refs") from None
    return ToldForgotten(refs=[f"told:{entry.id}" for entry in gone], still_in=await _elsewhere(session, gone))


async def _elsewhere(session: AsyncSession, gone: Sequence[ToldEntry]) -> list[Elsewhere]:
    """Where else the person's texts hold most of an entry's words; the entries gone are hidden from this read."""
    finds = await told_search.gather(session)
    wanted = [set(words_of(entry.words)) for entry in gone]
    places = [(Elsewhere(ref=find.ref, source=find.source, opportunity_id=find.job_id), find.words) for find in finds]
    places += [
        (Elsewhere(ref=f"cv_notes:{job_id}", source="cv_notes", opportunity_id=job_id), line)
        for job_id, line in await told_search.cv_note_lines(session)
    ]
    named: dict[str, Elsewhere] = {}
    for place, text in places:
        held = set(words_of(text))
        if any(words and len(words & held) * 2 > len(words) for words in wanted):
            named.setdefault(place.ref, place)
    return list(named.values())[:ELSEWHERE_MAX]


@dataclass(frozen=True)
class ToldActivity:
    """What a save or a forget lists on the Activity screen: how many entries, never a word of one."""

    topic: Literal["told.kept", "told.forgotten"]

    async def before(self, session: AsyncSession) -> None:
        return None

    def entry(self, before: Any, result: BaseModel) -> Changed:
        if isinstance(result, ToldSaved):
            count = sum(one.outcome == "kept" for one in result.entries)
            english = f"Kept {count} thing{'' if count == 1 else 's'} you told it"
        else:
            count = len(result.refs) if isinstance(result, ToldForgotten) else 0
            english = f"Forgot {count} thing{'' if count == 1 else 's'} you told it"
        return Changed(Said(self.topic, english, {"count": count}))
