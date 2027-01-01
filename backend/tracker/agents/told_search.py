"""One search over everything in the person's own words: what they told their
assistants, and what they wrote on their roles and in their brief.

Each find says where it stands, who wrote it and when. Only the person's words
can carry a claim about them. The notes of a role and the trade-offs of the brief
can hold an assistant's text too, so a find from there is `either`.

An entry that was corrected is found by its old wording as well, and answered in
its new one. Nothing here writes.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, get_args

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import told
from tracker.agents.word_match import Text, scores
from tracker.db.models import (
    Job,
    JobFeedback,
    Pursuit,
    PursuitComment,
    PursuitCvNotes,
    PursuitInterview,
)
from tracker.picks import brief

Source = Literal["told", "role_notes", "comment", "interview_notes", "dismissal", "brief"]
By = Literal["person", "assistant", "either"]
SOURCES: tuple[Source, ...] = get_args(Source)

#: The most of a longer text one find answers: the part that fits the words best.
PASSAGE = 600
_BREAK = re.compile(r"(?<=[.!?。！？])\s+|\n+")
#: Where a sentence too long for one part may be cut: at a space, or after a sign
#: of a script that puts none between its words.
_GAP = re.compile(r"\s|(?<=[。！？；，、])")


@dataclass(frozen=True)
class Find:
    ref: str
    source: Source
    by: By
    words: str
    at: datetime
    topic: str = ""
    asked: str = ""
    at_exact: bool = True
    pinned: bool = False
    job_id: int | None = None
    title: str | None = None
    company: str | None = None
    #: True when the text it stands in says more.
    cut: bool = False
    #: The wordings this one replaced, newest first.
    earlier: tuple[str, ...] = ()
    #: What it is found by beside its words.
    also: str = field(default="", repr=False)


def passages(text: str) -> list[str]:
    """A text in parts of `PASSAGE` characters or fewer, cut where a sentence or a
    line ends, and never inside a word that fits one part."""
    parts: list[str] = []
    for piece in _BREAK.split(text):
        for chunk in _cut(piece.strip()):
            if parts and len(parts[-1]) + 1 + len(chunk) <= PASSAGE:
                parts[-1] = f"{parts[-1]} {chunk}"
            elif chunk:
                parts.append(chunk)
    return parts


def _cut(piece: str) -> list[str]:
    chunks = []
    while len(piece) > PASSAGE:
        gaps = [gap.start() for gap in _GAP.finditer(piece, 1, PASSAGE + 1) if gap.start() <= PASSAGE]
        at = gaps[-1] if gaps else PASSAGE
        chunks.append(piece[:at].rstrip())
        piece = piece[at:].lstrip()
    return [*chunks, piece]


async def _told(session: AsyncSession, jobs: Collection[int] | None) -> list[Find]:
    leading, behind = await told.shelf(session)
    finds = []
    for entry in leading:
        earlier = tuple(older.words for older in behind.get(entry.id, ()))
        finds.append(Find(
            f"told:{entry.id}", "told", "person", entry.words, entry.told_at, entry.topic, entry.asked or "",
            entry.told_at_exact, entry.pinned, entry.job_id, entry.role_title, entry.role_company,
            earlier=earlier, also=" ".join(earlier),
        ))
    return [find for find in finds if jobs is None or find.job_id in jobs]


async def _written(session: AsyncSession, source: Source, jobs: Collection[int] | None) -> list[Find]:
    """What stands in a text field on a role, each text in its passages."""
    role = (Job.id, Job.title, Job.company)
    stated: Any
    if source == "role_notes":
        stated = select(Pursuit.id, Pursuit.notes, Pursuit.updated_at, *role).join(Job, Job.id == Pursuit.job_id).where(
            Pursuit.notes.is_not(None))
    elif source == "comment":
        stated = select(PursuitComment.id, PursuitComment.body, PursuitComment.created_at, *role, PursuitComment.actor).join(
            Pursuit, Pursuit.id == PursuitComment.pursuit_id).join(Job, Job.id == Pursuit.job_id)
    elif source == "interview_notes":
        stated = select(PursuitInterview.id, PursuitInterview.notes, PursuitInterview.updated_at, *role, PursuitInterview.label).join(
            Pursuit, Pursuit.id == PursuitInterview.pursuit_id).join(Job, Job.id == Pursuit.job_id).where(
            PursuitInterview.notes.is_not(None))
    else:
        stated = select(JobFeedback.id, JobFeedback.reason_text, JobFeedback.created_at, *role).join(
            Job, Job.id == JobFeedback.job_id).where(JobFeedback.reason_text.is_not(None))
    finds = []
    for row in await session.execute(stated if jobs is None else stated.where(Job.id.in_(jobs))):
        own_id, text, at, job_id, title, company, *more = row
        by: By = "person"
        if source == "role_notes":
            by = "either"
        elif source == "comment" and more[0] != "user":
            by = "assistant"
        parts = passages(text)
        finds += [
            Find(f"{source}:{own_id}", source, by, part, at, more[0] if source == "interview_notes" else "",
                 # Any change to the role or the round moves the day its notes carry.
                 at_exact=source in ("comment", "dismissal"), job_id=job_id, title=title, company=company, cut=len(parts) > 1)
            for part in parts
        ]
    return finds


async def _brief(session: AsyncSession) -> list[Find]:
    row = await brief.active(session)
    if row is None:
        return []
    body = brief.body_of(row)
    lines: list[tuple[str, By]] = [(rule.text, "person") for rule in body.rules or ()]
    lines += [(pull.text, "assistant" if pull.source in ("inferred", "reaction") else "person") for pull in body.pulls or ()]
    # A check may add a trade-off from what the person did with its picks, and nothing in it says so.
    lines += [(tradeoff.text, "either") for tradeoff in body.tradeoffs or ()]
    if body.direction is not None and body.direction.note:
        lines.append((body.direction.note, "person"))
    # A change to one line writes the whole brief again, so a line may be older than its day.
    return [Find("brief", "brief", by, line, row.created_at, at_exact=False) for line, by in lines]


async def cv_note_lines(session: AsyncSession) -> list[tuple[int, str]]:
    """The lines of an assistant's notes on each CV, with their role. They may
    repeat what the person said, and are no source of it."""
    rows = await session.execute(
        select(PursuitCvNotes, Pursuit.job_id).join(Pursuit, Pursuit.id == PursuitCvNotes.pursuit_id)
    )
    return [
        (job_id, line)
        for notes, job_id in rows
        for line in (
            *(text for asked in notes.open_questions for text in (asked["question"], asked["why"])),
            *(point["note"] for point in notes.points),
        )
        if line
    ]


async def gather(
    session: AsyncSession, *, sources: Collection[Source] = SOURCES, jobs: Collection[int] | None = None,
    since: datetime | None = None,
) -> list[Find]:
    """Every find of `sources`; with `jobs`, those on these postings."""
    finds: list[Find] = []
    for source in SOURCES:
        if source not in sources or (source == "brief" and jobs is not None):
            continue
        if source == "told":
            finds += await _told(session, jobs)
        elif source == "brief":
            finds += await _brief(session)
        else:
            finds += await _written(session, source, jobs)
    return [find for find in finds if since is None or find.at >= since]


def ranked(finds: Sequence[Find], wordings: Sequence[str]) -> list[Find]:
    """The finds that fit one of the wordings, the best first; with none, every
    one, pinned first and then the newest. A text answers once, by the passage
    that fits best."""
    fits = scores(wordings, [Text(f"{find.topic} {find.asked}", f"{find.words} {find.also}") for find in finds])
    order = sorted(
        (at for at in range(len(finds)) if fits[at] or not wordings),
        key=lambda at: (-fits[at], not finds[at].pinned, -finds[at].at.timestamp(), at),
    )
    answered: set[str] = set()
    best = []
    for at in order:
        find = finds[at]
        # Each line of the brief is a find of its own.
        if find.source != "brief" and find.ref in answered:
            continue
        answered.add(find.ref)
        best.append(find)
    return best
