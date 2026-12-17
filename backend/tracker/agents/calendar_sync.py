"""Interview rounds follow the person's own calendars, and RoleBand writes its
rounds into them.

A provider (the Mac's Calendar through the Mac app, Google, Microsoft) is
only a transport. It reports the events that changed since its cursor
(`take_in`), asks which writes RoleBand wants (`to_write`), and reports
each write it made (`wrote`); `sync_account` runs one pass for a provider
the engine reaches itself. The rules live here, the same for every provider:

- The calendar leads. For an event linked to a round, a moved time re-dates
  the round, and a cancelled or deleted event cancels it. When both sides
  changed since they last agreed, the calendar's change stands, because the
  pass takes in before it writes. Neither moves the role's stage, and each is
  told in the role's History with the source `calendar`.
- RoleBand writes each dated round of a role on the board that is not
  cancelled, one event per round, with the round's `calendar_uid` as the
  event's UID, so a write repeated after a lost answer finds its own event
  instead of making a second. A round first written is one from a day ago
  on; a past round never reaches the calendar for the first time. A round
  cancelled, undated or removed in RoleBand has its event removed.
- An event delivered again at the version already seen changes nothing.
- With `read_others`, an event RoleBand did not write that names exactly one
  role's company becomes a proposal for a new round
  (`tracker.agents.proposals`). Accepting it links the round to that event,
  which is then followed but never written to.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tracker.agents.applications import shown_on_board
from tracker.agents.proposals import ProposalWrite, ProposedRound, propose
from tracker.agents.pursuits import InterviewUpdate, record_round_change, update_interview
from tracker.company_discovery import company_names
from tracker.db.models import (
    CalendarAccount,
    CalendarEventLink,
    Job,
    Pursuit,
    PursuitInterview,
    PursuitProposal,
)
from tracker.db.queries.companies import display_names
from tracker.notifications.render import company_namer

#: How long an event RoleBand writes lasts: a round has a start and no end.
ROUND_LENGTH = timedelta(hours=1)

#: How far back a round may be and still be written for the first time.
FIRST_WRITE_FROM = timedelta(days=1)

#: The stages in which an invite can be a round of the role.
INVITED_STAGES = frozenset({"researching", "networking", "applied", "interviewing", "offer"})

#: The shortest company name an invite is matched on; a shorter one names too
#: many unrelated events.
NAME_MIN = 3


@dataclass(frozen=True)
class CalendarEvent:
    """One event as a calendar reports it. `cancelled` is an event cancelled
    or deleted in the calendar; `uid` is its iCalendar UID where the provider
    gives one; `organizer` the organizer's mail address."""

    event_ref: str
    version: str | None
    uid: str | None = None
    start: datetime | None = None
    all_day: bool = False
    cancelled: bool = False
    title: str = ""
    organizer: str | None = None
    link: str | None = None


@dataclass(frozen=True)
class EventWrite:
    """One write RoleBand asks of a calendar. `put` makes the event, or
    replaces the one `event_ref` names; `remove` takes that event away.
    `state` is the round as the write tells it, which `wrote` records as what
    both sides agree on."""

    action: Literal["put", "remove"]
    interview_id: int | None
    event_ref: str | None
    uid: str | None = None
    title: str = ""
    description: str = ""
    start: datetime | None = None
    end: datetime | None = None
    all_day: bool = False
    link: str | None = None
    state: dict[str, object] | None = None


class CalendarPort(Protocol):
    """A calendar the engine reaches itself."""

    async def changes(self, cursor: str | None) -> tuple[list[CalendarEvent], str | None]:
        """The events changed since `cursor`, and the cursor after them."""
        ...

    async def put(self, write: EventWrite) -> tuple[str, str | None]:
        """Writes the event; answers its ref and its new version."""
        ...

    async def remove(self, event_ref: str) -> None:
        """Takes the event away; one already gone is no error."""
        ...


@dataclass
class TakeIn:
    """What a `take_in` did, for the sync's own record."""

    seen: int = 0
    repeated: int = 0
    dated: int = 0
    cancelled: int = 0
    proposed: int = 0


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat()


def round_state(interview: PursuitInterview) -> dict[str, object]:
    """The round as a link records what both sides agree on."""
    return {
        "label": interview.label,
        "scheduled_at": _iso(interview.scheduled_at),
        "all_day": interview.all_day,
        "format": interview.format,
        "link": interview.link,
        "cancelled": interview.outcome == "cancelled",
    }


async def _job_of(session: AsyncSession, interview: PursuitInterview) -> int:
    job_id = await session.scalar(select(Pursuit.job_id).where(Pursuit.id == interview.pursuit_id))
    if job_id is None:
        raise LookupError("pursuit not found")
    return job_id


async def take_in(
    session: AsyncSession, account: CalendarAccount, events: Sequence[CalendarEvent], *, cursor: str | None,
    now: datetime | None = None,
) -> TakeIn:
    """Applies what the calendar reports, then keeps `cursor` as how far it
    was read. Commit-free: the caller owns the transaction."""
    now = now or datetime.now(UTC)
    done = TakeIn()
    names: dict[str, str] | None = None
    for event in events:
        done.seen += 1
        link = await session.scalar(
            select(CalendarEventLink).where(
                CalendarEventLink.account_id == account.id, CalendarEventLink.event_ref == event.event_ref
            )
        )
        if link is None and event.uid and not event.cancelled:
            link = await _found_own(session, account, event)
        if link is None:
            if account.read_others and not event.cancelled:
                if names is None:
                    names = await display_names(session)
                done.proposed += await _propose_invite(session, account, event, now=now, names=names)
            continue
        if event.version is not None and event.version == link.version:
            link.seen_at = now
            done.repeated += 1
            continue
        link.version = event.version
        link.seen_at = now
        interview = None if link.interview_id is None else await session.get(PursuitInterview, link.interview_id)
        if interview is None:
            continue
        synced = dict(link.synced)
        if event.cancelled:
            # An undated round's event goes because RoleBand removed it, not
            # because the round was called off.
            if not synced.get("cancelled") and interview.scheduled_at is not None:
                if interview.outcome != "cancelled":
                    await update_interview(
                        session, await _job_of(session, interview), interview.id, InterviewUpdate(outcome="cancelled")
                    )
                    await record_round_change(session, interview, action="cancelled", source="calendar")
                    done.cancelled += 1
                link.synced = synced | {"cancelled": True}
            continue
        start = _iso(event.start)
        if start is None or (start, event.all_day) == (synced.get("scheduled_at"), synced.get("all_day")):
            continue
        if (_iso(interview.scheduled_at), interview.all_day) != (start, event.all_day):
            await update_interview(
                session, await _job_of(session, interview), interview.id,
                InterviewUpdate(scheduled_at=event.start, all_day=event.all_day),
            )
            await record_round_change(session, interview, action="dated", source="calendar")
            done.dated += 1
        link.synced = synced | {"scheduled_at": start, "all_day": event.all_day}
    account.cursor = cursor
    account.last_synced_at = now
    account.last_error = None
    await session.flush()
    return done


async def _found_own(session: AsyncSession, account: CalendarAccount, event: CalendarEvent) -> CalendarEventLink | None:
    """The link for an event RoleBand wrote whose write was never recorded
    (the answer to it was lost): its UID names the round. Never for a
    cancelled event: that is RoleBand's own removal coming back."""
    interview = await session.scalar(select(PursuitInterview).where(PursuitInterview.calendar_uid == event.uid))
    if interview is None:
        return None
    link = await session.scalar(
        select(CalendarEventLink).where(
            CalendarEventLink.account_id == account.id, CalendarEventLink.interview_id == interview.id
        )
    )
    if link is None:
        link = CalendarEventLink(
            account_id=account.id, interview_id=interview.id, event_ref=event.event_ref, owned=True,
            version=None, synced=round_state(interview),
        )
        session.add(link)
    else:
        link.event_ref = event.event_ref
    await session.flush()
    return link


def invite_ref(account: CalendarAccount, event_ref: str) -> str:
    """A proposal's `source_ref` for an event: the event within its account."""
    return f"{account.id}/{event_ref}"


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+(?:[.&'-][a-z0-9]+)*", text.lower()))


def _domain_labels(address: str | None) -> set[str]:
    """The labels of a mail address's domain, without its last one:
    `jobs@careers.acme.com` gives `careers` and `acme`."""
    if not address or "@" not in address:
        return set()
    host = address.rsplit("@", 1)[1].lower().strip(".")
    return set(host.split(".")[:-1])


def _named(company: str, names: tuple[str, ...], title_words: set[str], title: str, domains: set[str]) -> bool:
    for name in (company, *names):
        name = name.lower().strip()
        if len(name) < NAME_MIN:
            continue
        squeezed = re.sub(r"[^a-z0-9]", "", name)
        if squeezed in domains:
            return True
        if " " in name:
            if re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", title):
                return True
        elif name in title_words:
            return True
    return False


async def _propose_invite(
    session: AsyncSession, account: CalendarAccount, event: CalendarEvent, *, now: datetime, names: dict[str, str],
) -> int:
    """Proposes a round from an event that names exactly one role's company,
    for a role on the board in a stage a round can come in. Answers how many
    proposals it made: 0 or 1."""
    if event.start is None or event.start < now or (event.uid or "").endswith("@roleband"):
        return 0
    rows = (
        await session.execute(
            select(Job.id, Job.company)
            .join(Pursuit, Pursuit.job_id == Job.id)
            .where(Pursuit.stage.in_(INVITED_STAGES), shown_on_board())
        )
    ).all()
    title = event.title.lower()
    title_words = _words(event.title)
    domains = _domain_labels(event.organizer)
    known = company_names()
    matches = {
        row.id for row in rows
        if _named(row.company, (*known.get(row.company, ()), names.get(row.company, "")), title_words, title, domains)
    }
    if len(matches) != 1:
        return 0
    job_id = matches.pop()
    label = event.title.strip()[:120] or "Interview"
    link = event.link if event.link and urlsplit(event.link).scheme in {"http", "https"} else None
    _, made = await propose(
        session, job_id,
        ProposalWrite(
            kind="round_add",
            round=ProposedRound(label=label, scheduled_at=event.start, all_day=event.all_day, link=link),
            source_ref=invite_ref(account, event.event_ref),
        ),
        actor="calendar", source="calendar",
    )
    return int(made)


async def follow_accepted(session: AsyncSession, proposal: PursuitProposal, interview: PursuitInterview) -> None:
    """Links a round added from a calendar invite to that event, so the
    round follows it from then on. RoleBand never writes to that event."""
    if proposal.source != "calendar" or proposal.kind != "round_add":
        return
    account_id, _, event_ref = proposal.source_ref.partition("/")
    if not account_id.isdigit() or not event_ref:
        return
    account = await session.get(CalendarAccount, int(account_id))
    if account is None:
        return
    kept = await session.scalar(
        select(CalendarEventLink).where(
            CalendarEventLink.account_id == account.id, CalendarEventLink.event_ref == event_ref
        )
    )
    if kept is not None:
        return
    session.add(
        CalendarEventLink(
            account_id=account.id, interview_id=interview.id, event_ref=event_ref, owned=False, version=None,
            synced=round_state(interview),
        )
    )
    await session.flush()


def _write_for(interview: PursuitInterview, job: Job, company: str, event_ref: str | None) -> EventWrite:
    assert interview.scheduled_at is not None
    start = interview.scheduled_at
    end = start + (timedelta(days=1) if interview.all_day else ROUND_LENGTH)
    return EventWrite(
        action="put",
        interview_id=interview.id,
        event_ref=event_ref,
        uid=interview.calendar_uid,
        title=f"{interview.label} · {company}",
        description=job.title,
        start=start,
        end=end,
        all_day=interview.all_day,
        link=interview.link,
        state=round_state(interview),
    )


async def to_write(session: AsyncSession, account: CalendarAccount, *, now: datetime | None = None) -> list[EventWrite]:
    """The writes that bring the calendar to RoleBand's rounds. Reads only."""
    now = now or datetime.now(UTC)
    links = list(
        (await session.scalars(select(CalendarEventLink).where(CalendarEventLink.account_id == account.id))).all()
    )
    by_round = {link.interview_id: link for link in links if link.interview_id is not None}
    rows = (
        await session.execute(
            select(PursuitInterview, Job)
            .join(Pursuit, Pursuit.id == PursuitInterview.pursuit_id)
            .join(Job, Job.id == Pursuit.job_id)
            .where(shown_on_board())
            .where(or_(PursuitInterview.id.in_(list(by_round)), PursuitInterview.scheduled_at.is_not(None)))
            .order_by(PursuitInterview.id)
        )
    ).all()
    name = company_namer(await display_names(session))
    writes: list[EventWrite] = []
    shown: set[int] = set()
    for interview, job in rows:
        shown.add(interview.id)
        link = by_round.get(interview.id)
        live = interview.scheduled_at is not None and interview.outcome != "cancelled"
        if link is None:
            if live and interview.scheduled_at is not None and interview.scheduled_at >= now - FIRST_WRITE_FROM:
                writes.append(_write_for(interview, job, name(job.company), None))
        elif link.owned:
            if not live:
                writes.append(EventWrite(action="remove", interview_id=interview.id, event_ref=link.event_ref))
            elif round_state(interview) != link.synced:
                writes.append(_write_for(interview, job, name(job.company), link.event_ref))
    for link in links:
        if link.owned and (link.interview_id is None or link.interview_id not in shown):
            writes.append(EventWrite(action="remove", interview_id=link.interview_id, event_ref=link.event_ref))
    return writes


async def wrote(
    session: AsyncSession, account: CalendarAccount, write: EventWrite, *, event_ref: str | None,
    version: str | None, now: datetime | None = None,
) -> None:
    """Records a write the calendar made: a put links the round to its event
    at the state it wrote, a removal drops the link. Commit-free."""
    now = now or datetime.now(UTC)
    if write.action == "remove":
        link = await session.scalar(
            select(CalendarEventLink).where(
                CalendarEventLink.account_id == account.id, CalendarEventLink.event_ref == write.event_ref
            )
        )
        if link is not None:
            await session.delete(link)
            await session.flush()
        return
    if event_ref is None or write.state is None:
        raise ValueError("a put is recorded with the event it wrote")
    link = await session.scalar(
        select(CalendarEventLink).where(
            CalendarEventLink.account_id == account.id,
            or_(CalendarEventLink.event_ref == event_ref, CalendarEventLink.interview_id == write.interview_id),
        )
    )
    if link is None:
        link = CalendarEventLink(account_id=account.id, interview_id=write.interview_id, owned=True)
        session.add(link)
    link.event_ref = event_ref
    link.version = version
    link.synced = dict(write.state)
    link.seen_at = now
    await session.flush()


async def sync_account(
    sessions: async_sessionmaker[AsyncSession], account_id: int, port: CalendarPort, *, now: datetime | None = None,
) -> TakeIn:
    """One pass for a calendar the engine reaches itself: take in its
    changes, then write RoleBand's. Each step commits on its own, so no
    transaction is held open across a call to the provider, and a pass cut
    short keeps what it finished: the next pass reads from the cursor kept
    and writes what is still not agreed."""
    async with sessions() as session:
        account = await session.get(CalendarAccount, account_id)
        if account is None or account.state != "connected":
            return TakeIn()
        cursor = account.cursor
    events, after = await port.changes(cursor)
    async with sessions() as session, session.begin():
        account = await session.get(CalendarAccount, account_id)
        if account is None:
            return TakeIn()
        done = await take_in(session, account, events, cursor=after, now=now)
        writes = await to_write(session, account, now=now)
    for write in writes:
        if write.action == "put":
            event_ref, version = await port.put(write)
        else:
            assert write.event_ref is not None
            await port.remove(write.event_ref)
            event_ref, version = write.event_ref, None
        async with sessions() as session, session.begin():
            account = await session.get(CalendarAccount, account_id)
            if account is None:
                break
            await wrote(session, account, write, event_ref=event_ref, version=version, now=now)
    return done
