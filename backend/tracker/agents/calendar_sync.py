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
- Each write is recorded on its link before it is sent (`pending`), so the
  calendar reporting it back reads as RoleBand's own write even when the
  answer to it was lost, and anything else the calendar reports is the
  calendar's change. A write carries the version it was based on; a calendar
  that refuses it as stale is read again on the next pass.
- An event delivered again at the version already seen changes nothing.
- With `read_others`, an event RoleBand did not write that names exactly one
  role's company becomes a proposal for a new round
  (`tracker.agents.proposals`). Accepting it links the round to that event,
  which is then followed but never written to.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from urllib.parse import urlsplit

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tracker.agents.proposals import (
    LINK_MAX,
    ProposalWrite,
    ProposedRound,
    local_midnight,
    propose,
    withdraw,
)
from tracker.agents.pursuits import InterviewUpdate, record_round_change, update_interview
from tracker.company_discovery import company_names, merged_names
from tracker.db.models import (
    CalendarAccount,
    CalendarEventLink,
    Job,
    Pursuit,
    PursuitInterview,
    PursuitProposal,
    shown_on_board,
)
from tracker.db.queries.companies import display_names
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications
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
    gives one; `organizer` the organizer's mail address. An all-day event
    starts at its day's midnight in the person's zone, as a round is kept,
    whatever instant the provider gives for the day: every comparison with a
    round then reads one form."""

    event_ref: str
    version: str | None
    uid: str | None = None
    start: datetime | None = None
    all_day: bool = False
    cancelled: bool = False
    title: str = ""
    organizer: str | None = None
    link: str | None = None

    def __post_init__(self) -> None:
        if self.all_day and self.start is not None:
            object.__setattr__(self, "start", local_midnight(self.start))


@dataclass(frozen=True)
class EventWrite:
    """One write RoleBand asks of a calendar. `put` makes the event, or
    replaces the one `event_ref` names; `remove` takes that event away, by
    `event_ref` or else by `uid`. `version` is the event's version the write
    was based on, for a calendar that refuses a write to an event changed
    since. `state` is the round as the write tells it. `link_id` names the
    link the write is recorded on; a new event's write has none until
    `intend` records it."""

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
    version: str | None = None
    link_id: int | None = None


class CalendarConflict(Exception):
    """The calendar refused a write because the event changed since it was
    read: the next pass reads that change first."""


class CalendarPort(Protocol):
    """A calendar the engine reaches itself."""

    async def changes(self, cursor: str | None) -> tuple[list[CalendarEvent], str | None]:
        """The events changed since `cursor`, and the cursor after them."""
        ...

    async def put(self, write: EventWrite) -> tuple[str, str | None]:
        """Writes the event, finding one RoleBand made by its UID; answers its
        ref and its new version. `CalendarConflict` when `write.version` is
        no longer the event's."""
        ...

    async def remove(self, write: EventWrite) -> None:
        """Takes the event away; one already gone is no error.
        `CalendarConflict` when `write.version` is no longer the event's."""
        ...


@dataclass
class TakeIn:
    """What a `take_in` did, for the sync's own record."""

    seen: int = 0
    repeated: int = 0
    dated: int = 0
    cancelled: int = 0
    proposed: int = 0
    withdrawn: int = 0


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


REMOVED: dict[str, object] = {"removed": True}


def _echoes(pending: dict[str, object], event: CalendarEvent) -> bool:
    """Whether the event is what the pending write asked for: its time and
    the title it gave the event."""
    if pending.get("removed"):
        return event.cancelled
    return (
        not event.cancelled
        and _iso(event.start) == pending.get("scheduled_at")
        and event.all_day == pending.get("all_day")
        and event.title == pending.get("title")
        and event.link == pending.get("link")
    )


def _agreed(pending: dict[str, object]) -> dict[str, object]:
    """The round state a pending write carries, without the title it sent."""
    return {key: value for key, value in pending.items() if key != "title"}


async def _job_of(session: AsyncSession, interview: PursuitInterview) -> int:
    job_id = await session.scalar(select(Pursuit.job_id).where(Pursuit.id == interview.pursuit_id))
    if job_id is None:
        raise LookupError("pursuit not found")
    return job_id


async def _link_of(session: AsyncSession, account: CalendarAccount, event: CalendarEvent) -> CalendarEventLink | None:
    """The event's link: by its ref, or by the UID RoleBand gave an event
    whose first write was never answered."""
    link = await session.scalar(
        select(CalendarEventLink).where(
            CalendarEventLink.account_id == account.id, CalendarEventLink.event_ref == event.event_ref
        )
    )
    if link is None and event.uid:
        link = await session.scalar(
            select(CalendarEventLink).where(
                CalendarEventLink.account_id == account.id, CalendarEventLink.uid == event.uid
            )
        )
        if link is not None:
            link.event_ref = event.event_ref
    return link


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
        link = await _link_of(session, account, event)
        if link is None:
            if event.cancelled:
                done.withdrawn += await withdraw(session, "calendar", invite_ref(account, event.event_ref))
            else:
                if names is None:
                    names = await display_names(session)
                made, withdrawn = await _propose_invite(session, account, event, now=now, names=names)
                done.proposed += made
                done.withdrawn += withdrawn
            # The person may have accepted the invite's proposal meanwhile:
            # its round then follows the event, and the event is its change.
            link = await _link_of(session, account, event)
            if link is None:
                continue
        link.seen_at = now
        if link.pending is not None:
            if _echoes(link.pending, event):
                done.repeated += 1
                if link.pending.get("removed"):
                    await session.delete(link)
                else:
                    link.synced = _agreed(link.pending)
                    link.pending = None
                    link.version = event.version
                continue
            # The calendar holds something other than what was sent: its own
            # change stands, and the write is worked out again from it.
            link.pending = None
        if event.version is not None and event.version == link.version:
            done.repeated += 1
            continue
        link.version = event.version
        interview = None if link.interview_id is None else await session.get(PursuitInterview, link.interview_id)
        if interview is None:
            continue
        synced = dict(link.synced)
        if event.cancelled:
            if not synced.get("cancelled"):
                if interview.outcome != "cancelled":
                    await update_interview(
                        session, await _job_of(session, interview), interview.id, InterviewUpdate(outcome="cancelled"),
                        remind=False,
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
                InterviewUpdate(scheduled_at=event.start, all_day=event.all_day), remind=False,
            )
            await record_round_change(session, interview, action="dated", source="calendar")
            done.dated += 1
        link.synced = synced | {"scheduled_at": start, "all_day": event.all_day}
    account.cursor = cursor
    account.last_synced_at = now
    account.last_error = None
    await session.flush()
    if done.cancelled or done.dated:
        await generate_pursuit_due_notifications(session)
    return done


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


def _web_link(link: str | None) -> str | None:
    """The event's meeting link when it is a web address a round can keep; a
    link that does not parse, or is too long to keep, is left out rather than
    holding up the invite."""
    if not link or len(link) > LINK_MAX:
        return None
    try:
        scheme = urlsplit(link).scheme
    except ValueError:
        return None
    return link if scheme in {"http", "https"} else None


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


async def _invited_role(
    session: AsyncSession, account: CalendarAccount, event: CalendarEvent, *, now: datetime, names: dict[str, str],
) -> tuple[int, str] | None:
    """The role an upcoming event invites the person to, and its company's
    name: the one role on the board, in a stage a round can come in, whose
    company the event names. None when reading other events is off, the event
    is past or RoleBand's own, or it names no role or more than one."""
    if not account.read_others or event.start is None or event.start < now or (event.uid or "").endswith("@roleband"):
        return None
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
        if _named(
            row.company, (*(known.get(row.company) or merged_names(row.company)), names.get(row.company, "")),
            title_words, title, domains,
        )
    }
    if len(matches) != 1:
        return None
    job_id = matches.pop()
    company = next(row.company for row in rows if row.id == job_id)
    return job_id, company_namer(names)(company)


async def _propose_invite(
    session: AsyncSession, account: CalendarAccount, event: CalendarEvent, *, now: datetime, names: dict[str, str],
) -> tuple[int, int]:
    """Proposes a round from an event that invites the person to one role,
    and withdraws what the same event proposed before on any other role, or
    on every role once it invites to none. Answers how many proposals it
    made (0 or 1) and how many it withdrew."""
    ref = invite_ref(account, event.event_ref)
    invited = await _invited_role(session, account, event, now=now, names=names)
    withdrawn = await withdraw(session, "calendar", ref, keep_job=None if invited is None else invited[0])
    if invited is None:
        return 0, withdrawn
    job_id, company = invited
    # An untitled invite is named by its company: third-party content, as
    # a title is, rather than a word of RoleBand's own.
    label = event.title.strip()[:120] or company[:120]
    _, made = await propose(
        session, job_id,
        ProposalWrite(
            kind="round_add",
            round=ProposedRound(
                label=label, scheduled_at=event.start, all_day=event.all_day, link=_web_link(event.link)
            ),
            source_ref=ref,
        ),
        actor="calendar", source="calendar",
    )
    return int(made), withdrawn


class InviteFollowed(Exception):
    """The invite a proposal came from already belongs to another round."""

    def __init__(self, source_ref: str) -> None:
        super().__init__("the invite already belongs to another round")
        self.source_ref = source_ref


async def follow_accepted(session: AsyncSession, proposal: PursuitProposal, interview: PursuitInterview) -> None:
    """Links a round added from a calendar invite to that event, so the
    round follows it from then on. RoleBand never writes to that event.
    `InviteFollowed` when the event already belongs to another round: one
    event is one round. Commit-free."""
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
    if kept is not None and kept.interview_id not in (None, interview.id):
        raise InviteFollowed(proposal.source_ref)
    if kept is not None:
        kept.interview_id = interview.id
        kept.synced = round_state(interview)
        await session.flush()
        return
    session.add(
        CalendarEventLink(
            account_id=account.id, interview_id=interview.id, event_ref=event_ref, owned=False, version=None,
            synced=round_state(interview),
        )
    )
    await session.flush()


def _write_for(
    interview: PursuitInterview, job: Job, company: str, link: CalendarEventLink | None
) -> EventWrite:
    assert interview.scheduled_at is not None
    start = interview.scheduled_at
    end = start + (timedelta(days=1) if interview.all_day else ROUND_LENGTH)
    return EventWrite(
        action="put",
        interview_id=interview.id,
        event_ref=None if link is None else link.event_ref,
        uid=interview.calendar_uid if link is None or link.uid is None else link.uid,
        title=f"{interview.label} · {company}",
        description=job.title,
        start=start,
        end=end,
        all_day=interview.all_day,
        link=interview.link,
        state=round_state(interview),
        version=None if link is None else link.version,
        link_id=None if link is None else link.id,
    )


def _removal(link: CalendarEventLink) -> EventWrite:
    return EventWrite(
        action="remove", interview_id=link.interview_id, event_ref=link.event_ref, uid=link.uid,
        version=link.version, link_id=link.id,
    )


async def to_write(session: AsyncSession, account: CalendarAccount, *, now: datetime | None = None) -> list[EventWrite]:
    """The writes that bring the calendar to RoleBand's rounds. Reads only."""
    now = now or datetime.now(UTC)
    links = list(
        (await session.scalars(select(CalendarEventLink).where(CalendarEventLink.account_id == account.id))).all()
    )
    by_round = {link.interview_id: link for link in links if link.interview_id is not None}
    first_writes = and_(
        PursuitInterview.scheduled_at >= now - FIRST_WRITE_FROM,
        or_(PursuitInterview.outcome.is_(None), PursuitInterview.outcome != "cancelled"),
    )
    rows = (
        await session.execute(
            select(PursuitInterview, Job)
            .join(Pursuit, Pursuit.id == PursuitInterview.pursuit_id)
            .join(Job, Job.id == Pursuit.job_id)
            .where(shown_on_board())
            .where(or_(PursuitInterview.id.in_(list(by_round)), first_writes))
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
            if live:
                writes.append(_write_for(interview, job, name(job.company), None))
        elif link.owned:
            if not live:
                writes.append(_removal(link))
            elif round_state(interview) != link.synced or (
                link.pending is not None and _agreed(link.pending) != round_state(interview)
            ):
                # A recorded write the round no longer wants may or may not
                # have reached the calendar; writing what the round wants now
                # takes its place, so a later calendar change that happens to
                # match it is never read as RoleBand's own.
                writes.append(_write_for(interview, job, name(job.company), link))
    for link in links:
        if link.owned and (link.interview_id is None or link.interview_id not in shown):
            writes.append(_removal(link))
    return writes


async def intend(session: AsyncSession, account: CalendarAccount, write: EventWrite) -> EventWrite | None:
    """Records a write on its link before it is sent, and answers it naming
    that link; a new event's link is made here. None when the link went
    since the write was worked out, or another pass made the new event's
    link first. Called with the account locked. Commit-free."""
    pending = REMOVED if write.action == "remove" else {**(write.state or {}), "title": write.title}
    if write.link_id is None:
        # Another pass that planned the same first write may have made its
        # link while this one waited for the account.
        made = await session.scalar(
            select(CalendarEventLink.id).where(
                CalendarEventLink.account_id == account.id,
                or_(CalendarEventLink.interview_id == write.interview_id, CalendarEventLink.uid == write.uid),
            )
        )
        if made is not None:
            return None
        link = CalendarEventLink(
            account_id=account.id, interview_id=write.interview_id, uid=write.uid, owned=True, event_ref=None,
            synced={}, pending=pending,
        )
        session.add(link)
        await session.flush()
        return replace(write, link_id=link.id)
    kept = await session.get(CalendarEventLink, write.link_id)
    if kept is None:
        return None
    kept.pending = pending
    await session.flush()
    return write


async def wrote(
    session: AsyncSession, account: CalendarAccount, write: EventWrite, *, event_ref: str | None,
    version: str | None, now: datetime | None = None,
) -> None:
    """Records the calendar's answer to a write: a put links the round to its
    event at the state it wrote, a removal drops the link. Commit-free."""
    now = now or datetime.now(UTC)
    link = None if write.link_id is None else await session.get(CalendarEventLink, write.link_id)
    if link is None or link.account_id != account.id:
        return
    if write.action == "remove":
        await session.delete(link)
        await session.flush()
        return
    if event_ref is None or write.state is None:
        raise ValueError("a put is recorded with the event it wrote")
    link.event_ref = event_ref
    link.version = version
    link.synced = dict(write.state)
    link.pending = None
    link.seen_at = now
    await session.flush()


async def _connected(session: AsyncSession, account_id: int, *, lock: bool = False) -> CalendarAccount | None:
    # FOR NO KEY UPDATE: it keeps two passes apart, yet lets a round's
    # transaction add a link to the account, whose foreign key takes only a
    # key share. FOR UPDATE would wait on that transaction's role while the
    # pass waits on the role in turn.
    account = await session.get(
        CalendarAccount, account_id, with_for_update={"key_share": True} if lock else None, populate_existing=True
    )
    return account if account is not None and account.state == "connected" else None


async def sync_account(
    sessions: async_sessionmaker[AsyncSession], account_id: int, port: CalendarPort, *, now: datetime | None = None,
) -> TakeIn:
    """One pass for a calendar the engine reaches itself: take in its
    changes, then write RoleBand's. Each step commits on its own, so no
    transaction is held open across a call to the provider, and a pass cut
    short keeps what it finished: the next pass reads from the cursor kept
    and writes what is still not agreed. A pass stops at the first step that
    finds the account no longer connected, and takes nothing in when another
    pass moved the cursor while it read."""
    async with sessions() as session:
        account = await _connected(session, account_id)
        if account is None:
            return TakeIn()
        cursor = account.cursor
    events, after = await port.changes(cursor)
    async with sessions() as session, session.begin():
        account = await _connected(session, account_id, lock=True)
        if account is None or account.cursor != cursor:
            return TakeIn()
        done = await take_in(session, account, events, cursor=after, now=now)
        writes = await to_write(session, account, now=now)
    for planned in writes:
        async with sessions() as session, session.begin():
            account = await _connected(session, account_id, lock=True)
            if account is None:
                break
            write = await intend(session, account, planned)
        if write is None:
            continue
        event_ref: str | None
        version: str | None
        try:
            if write.action == "put":
                event_ref, version = await port.put(write)
            else:
                await port.remove(write)
                event_ref, version = write.event_ref, None
        except CalendarConflict:
            continue
        async with sessions() as session, session.begin():
            account = await _connected(session, account_id)
            if account is None:
                break
            await wrote(session, account, write, event_ref=event_ref, version=version, now=now)
    return done
