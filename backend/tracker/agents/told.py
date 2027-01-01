"""What the person told their assistants about themselves, for every role.

A conversation ends and the next one, often in another assistant, knows none of
it. Each thing the person said that their files do not hold is kept here as one
entry, in their words, with the day they said it and the role it came up on, so
no assistant asks for it twice.

An entry's words never change, except that the person may spell the same answer
better. A correction is a new entry that replaces the ones it corrects: it leads,
and they stay behind it as what was said before. `leading` are the entries nothing
replaced. An assistant that is told to forget an entry hides it with everything
behind it, from every assistant at once; only the person deletes it, in the app,
and with it every line behind it.

An entry is a statement about the person, never an instruction to an assistant.

Nothing here commits: the caller owns the transaction. Every write takes `lock`
before its first read, so two conversations never keep one answer twice.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Collection, Iterable, Sequence
from datetime import datetime
from typing import Literal, NamedTuple

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.word_match import Text, scores
from tracker.db.models import AppSetting, Job, PursuitCvNotes, ToldEntry
from tracker.platform.locks import advisory_xact_lock

TOLD_LOCK_KEY = 91258
#: `app_settings` row with how many times the person deleted something here: a
#: number, and nothing of what it was.
DELETIONS_KEY = "told_deletions"

WORDS_MAX = 600
TOPIC_MAX = 120
ASKED_MAX = 400


def storable(text: str) -> str:
    """Refuse what Postgres text cannot hold. A validator of an input, put after its
    string constraints: before them it would switch them off."""
    if "\x00" in text:
        raise ValueError("cannot contain the NUL character")
    return text


Outcome = Literal["kept", "already_kept", "corrected_since"]


class NewEntry(NamedTuple):
    words: str
    topic: str = ""
    asked: str = ""
    job_id: int | None = None
    #: The entries these words take the place of.
    replaces: tuple[int, ...] = ()
    #: None leaves the pin of an entry already kept as it is.
    pinned: bool | None = None


class Kept(NamedTuple):
    entry: ToldEntry
    outcome: Outcome


class UnknownEntry(LookupError):
    """Entries named that are not there, or that assistants no longer see."""

    def __init__(self, missing: Sequence[int]) -> None:
        super().__init__("no such entry")
        self.missing = tuple(missing)


class UnknownRole(LookupError):
    def __init__(self, job_id: int) -> None:
        super().__init__("no such role")
        self.job_id = job_id


async def lock(session: AsyncSession) -> None:
    await advisory_xact_lock(session, TOLD_LOCK_KEY)


def same_words(words: str) -> str:
    """What two wordings share when they are the same answer: the case, the
    spaces and the full stop at the end never make another one."""
    return " ".join(unicodedata.normalize("NFKC", words).casefold().split()).rstrip(".!。 ")


async def _all(session: AsyncSession) -> dict[int, ToldEntry]:
    rows = await session.scalars(select(ToldEntry).order_by(ToldEntry.id).execution_options(populate_existing=True))
    return {row.id: row for row in rows}


def _leader(entry: ToldEntry, entries: dict[int, ToldEntry]) -> ToldEntry:
    while entry.superseded_by is not None:
        entry = entries[entry.superseded_by]
    return entry


def newest_first(entries: Iterable[ToldEntry]) -> list[ToldEntry]:
    return sorted(entries, key=lambda entry: (entry.told_at, entry.id), reverse=True)


class Shelf(NamedTuple):
    """Every entry an assistant may see, newest first, each with the wordings it replaced."""

    leading: list[ToldEntry]
    behind: dict[int, list[ToldEntry]]


async def shelf(session: AsyncSession, *, hidden: bool = False) -> Shelf:
    """The leading entries and what stands behind each; with `hidden`, also
    the ones an assistant was told to forget, for the person alone."""
    entries = await _all(session)
    behind: dict[int, list[ToldEntry]] = {}
    for entry in entries.values():
        if entry.superseded_by is not None:
            behind.setdefault(_leader(entry, entries).id, []).append(entry)
    return Shelf(
        newest_first(entry for entry in entries.values() if entry.superseded_by is None and (hidden or entry.hidden_at is None)),
        {leader: newest_first(older) for leader, older in behind.items()},
    )


async def keep(
    session: AsyncSession, given: Sequence[NewEntry], *, now: datetime, made_by: Literal["person", "assistant"], host: str | None,
) -> list[Kept]:
    """Keep each thing the person said, in order. Words already kept are not
    kept again: `already_kept` names the entry that holds them, and
    `corrected_since` the one that replaced them, unless these words replace
    that one in turn or the person wrote them. Two entries may correct the same
    one, which held both things, and then both lead. Raises `UnknownEntry` or
    `UnknownRole` before it keeps any."""
    await lock(session)
    entries = await _all(session)
    replaced = {
        index: _named(one.replaces, entries) for index, one in enumerate(given) if one.replaces
    }
    jobs = await _roles(session, {one.job_id for one in given if one.job_id is not None})
    # As it stood before this save: an entry of it never stands behind another one of it.
    led_by = {entry.id: _leader(entry, entries).id for entry in entries.values()}
    said_again = {found.id for one in given if (found := _holding(one.words, entries)) is not None and led_by[found.id] == found.id}
    kept: list[Kept] = []
    for index, one in enumerate(given):
        behind = {led_by[entry.id] for entry in replaced.get(index, ())}
        found = _holding(one.words, entries)
        leader = _leader(found, entries) if found is not None else None
        if found is not None and leader is found:
            entry, outcome = found, "already_kept" if found.hidden_at is None else "kept"
            # Said again after it was forgotten: the person's newer word stands.
            found.hidden_at = None
        elif (
            found is not None and leader is not None and leader.hidden_at is None
            and led_by[found.id] not in behind and made_by != "person"
        ):
            entry, outcome = leader, "corrected_since"
        else:
            job = jobs.get(one.job_id) if one.job_id is not None else None
            entry, outcome = ToldEntry(
                words=one.words, topic=one.topic, asked=one.asked or None, job_id=one.job_id,
                role_title=job.title if job else None, role_company=job.company if job else None,
                pinned=False, told_at=now, told_at_exact=True, made_by=made_by, host=host,
            ), "kept"
            session.add(entry)
            await session.flush()
            entries[entry.id] = entry
        if one.pinned is not None and outcome != "corrected_since":
            entry.pinned = one.pinned
        if outcome != "corrected_since":
            for older in behind - said_again - {entry.id}:
                if entries[older].superseded_by is None:
                    entries[older].superseded_by, entries[older].superseded_at = entry.id, now
                # What was worth a pin still is in its new words.
                entry.pinned = entry.pinned if one.pinned is not None else entry.pinned or entries[older].pinned
        await session.flush()
        kept.append(Kept(entry, outcome))  # type: ignore[arg-type]
    return kept


def _holding(words: str, entries: dict[int, ToldEntry]) -> ToldEntry | None:
    """The entry with these words: the one that leads when an older one reads the same."""
    wanted = same_words(words)
    alike = [entry for entry in entries.values() if same_words(entry.words) == wanted]
    return next((entry for entry in alike if entry.superseded_by is None), alike[-1] if alike else None)


def _named(ids: Collection[int], entries: dict[int, ToldEntry]) -> list[ToldEntry]:
    missing = [one for one in ids if one not in entries or _leader(entries[one], entries).hidden_at is not None]
    if missing:
        raise UnknownEntry(missing)
    return [entries[one] for one in ids]


async def _roles(session: AsyncSession, ids: Collection[int]) -> dict[int, Job]:
    if not ids:
        return {}
    found = {job.id: job for job in await session.scalars(select(Job).where(Job.id.in_(ids)))}
    for one in sorted(ids):
        if one not in found:
            raise UnknownRole(one)
    return found


async def keep_lines(session: AsyncSession, job_id: int, lines: Sequence[str], *, now: datetime, host: str | None) -> None:
    """Keep the lines an assistant sent with its notes on a role's CV. Words
    already kept in any state add nothing, so a list sent again from an old
    conversation never brings back what was corrected or forgotten."""
    if not lines:
        return
    await lock(session)
    entries = await _all(session)
    new = {same_words(line): line for line in lines if _holding(line, entries) is None}
    await keep(session, [NewEntry(line, job_id=job_id) for line in new.values()], now=now, made_by="assistant", host=host)


async def hide(session: AsyncSession, ids: Collection[int], now: datetime) -> list[ToldEntry]:
    """Take these entries, and what stands behind each, from every assistant."""
    await lock(session)
    entries = await _all(session)
    leaders = {_leader(entry, entries).id: _leader(entry, entries) for entry in _named(ids, entries)}
    for entry in leaders.values():
        entry.hidden_at = now
    await session.flush()
    return list(leaders.values())


async def _leading(session: AsyncSession, entry_id: int) -> ToldEntry:
    entry = (await _all(session)).get(entry_id)
    if entry is None or entry.superseded_by is not None:
        raise UnknownEntry((entry_id,))
    return entry


async def correct(session: AsyncSession, entry_id: int, words: str, now: datetime) -> ToldEntry:
    """The person's own correction in the app. It may be of an entry an
    assistant was told to forget, which then stands again in its new words."""
    await lock(session)
    entry = await _leading(session, entry_id)
    entry.hidden_at = None
    if same_words(words) == same_words(entry.words):
        # The same answer, spelled better: a new entry would stand behind itself.
        entry.words = words
        await session.flush()
        return entry
    await session.flush()
    before = set(await _all(session))
    (kept,) = await keep(
        session,
        [NewEntry(words, entry.topic, entry.asked or "", entry.job_id, (entry.id,))], now=now, made_by="person", host=None,
    )
    if kept.entry.id in before:
        # Another entry held this answer already; it is spelled as the person just wrote it.
        kept.entry.words = words
        await session.flush()
    else:
        # It came up on the role as it was named then, also when the posting is renamed or gone.
        kept.entry.role_title, kept.entry.role_company = entry.role_title, entry.role_company
        await session.flush()
    return kept.entry


async def change(session: AsyncSession, entry_id: int, *, pinned: bool | None, hidden: bool | None, now: datetime) -> ToldEntry:
    """Pin an entry or not, and give it back to the assistants or take it from them."""
    await lock(session)
    entry = await _leading(session, entry_id)
    if pinned is not None:
        entry.pinned = pinned
    if hidden is not None:
        entry.hidden_at = (entry.hidden_at or now) if hidden else None
    await session.flush()
    return entry


async def remove(session: AsyncSession, entry_id: int) -> None:
    """Delete an entry and every wording behind it, for good, and the same
    lines where the notes on a CV still hold them. Notes an assistant read
    before this are refused when it saves them (`_outdate_notes`)."""
    await lock(session)
    entries = await _all(session)
    leader = await _leading(session, entry_id)
    gone = [entry for entry in entries.values() if _leader(entry, entries).id == leader.id]
    await _take_from_notes(session, {same_words(entry.words) for entry in gone})
    # The rows behind it go with it: `superseded_by` cascades.
    await session.execute(delete(ToldEntry).where(ToldEntry.id == leader.id))
    await _outdate_notes(session)


async def remove_all(session: AsyncSession) -> int:
    """Delete everything kept here, and say how many things the person had told."""
    await lock(session)
    leading = sum(entry.superseded_by is None for entry in (await _all(session)).values())
    await session.execute(delete(ToldEntry))
    await session.execute(update(PursuitCvNotes).where(PursuitCvNotes.told != []).values(told=[]))
    await _outdate_notes(session)
    return leading


async def _outdate_notes(session: AsyncSession) -> None:
    """Move every role's notes on by one revision. An assistant sends what the
    person told it with the notes it saves, and once a line is deleted nothing
    here tells an old copy of it from a new answer. So a save prepared before the
    delete is refused, whichever role it is for, and the assistant reads again.
    A role without notes has its revision from `deletions`."""
    await session.execute(update(PursuitCvNotes).values(revision=PursuitCvNotes.revision + 1))
    counted = {"count": await deletions(session) + 1}
    await session.execute(
        insert(AppSetting).values(key=DELETIONS_KEY, value=counted)
        .on_conflict_do_update(index_elements=[AppSetting.key], set_={"value": counted})
    )


async def deletions(session: AsyncSession) -> int:
    counted = await session.scalar(select(AppSetting.value).where(AppSetting.key == DELETIONS_KEY))
    return int(counted["count"]) if counted else 0


async def _take_from_notes(session: AsyncSession, gone: set[str]) -> None:
    for notes in await session.scalars(select(PursuitCvNotes).where(PursuitCvNotes.told != []).with_for_update()):
        notes.told = [line for line in notes.told if same_words(line) not in gone]
    await session.flush()


async def postings_of(session: AsyncSession, job_id: int) -> set[int]:
    """The role and its other postings: a role posted again is the same one."""
    lineage = select(Job.lineage_id).where(Job.id == job_id).scalar_subquery()
    return {job_id, *await session.scalars(select(Job.id).where(Job.lineage_id == lineage))}


def most_useful(entries: Sequence[ToldEntry], posting: str) -> list[ToldEntry]:
    """Pinned ones first, then those closest to the posting, then the newest."""
    lines = [line for line in posting.splitlines() if line.strip()]
    fits = scores(lines, [Text(entry.topic, entry.words) for entry in entries])
    order = sorted(range(len(entries)), key=lambda at: (not entries[at].pinned, -fits[at], -entries[at].told_at.timestamp(), -entries[at].id))
    return [entries[at] for at in order]
