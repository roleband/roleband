"""Repair the stored facts a tracked-posting check reads.

The sweep (`workflows/posting_checks`) selects a posting by what the listing
recorded about it: its provider, the provider's own id for it, and the board it
came from. A row whose facts name none of that is never asked about:

- Jibe rows recorded the ATS client code behind the careers site
  (`workingatbooking`) as the board. A board is compared against the company's
  `board_token`, which is the careers host, so no such posting matched.
- Amazon, Microsoft, Apple and Google rows can carry no facts at all.

A listing read writes a row's facts, because a run's own facts win outright
(`schema.merge_source_facts`), but only for the rows it serves in scope. A
tracked posting that no listing read serves any more is never written again: at
a company the person stopped following, in a place the listing is no longer
asked for (Microsoft, Apple and Google list one query per place the person tracks), or
outside the person's scope, where a read is held and not written. That is the
posting the sweep exists for, so those rows are repaired here instead.

**Each row's facts come from that row, never from the company's configuration.**
The stored `url` is the address the listing served, so it names the host the
posting was listed from and the id that host's route takes. A company that has
since moved to another careers host therefore keeps its old postings recorded
against the old host, which is what makes the sweep leave them for a listing
read rather than asking the new host for an id it never issued. Deriving the
board from `board_token` instead would erase exactly that distinction and read
as a posting taken down. Eightfold is left out for that reason: its board is
the API host and domain, which a posting's own address does not name (a
tenant's postings link to another host of the employer's).

An id is asserted only where the row's own two names for the posting agree:
the id in the stored URL's path and `req_id`. A row keyed by something else (a
listing's other id, which the site has no route for) names a different one,
and gets no facts rather than a guess.

Each batch commits, so a run that dies keeps what it saved, and a rerun selects
only the rows still unrepaired. It runs where `backfill_arrivals` runs, at the
engine's own preparation before any reader starts. A repair writes only facts,
never a posting's status.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.company_catalog import FAMILY_CONNECTORS
from tracker.db.models import Job
from tracker.db.session import commit_in_batches, session_scope
from tracker.schema import (
    AccessSurface,
    CompensationFacts,
    RetrievalState,
    SourceJobFacts,
)

BATCH = 500

#: The host amazon.jobs serves every posting from, and the path its posting
#: route takes. The locale is whatever the listing's own link carried.
_AMAZON_HOST = "www.amazon.jobs"
_AMAZON_PATH = re.compile(r"^/[a-z-]+/jobs/(?P<id>[^/]+)(?:/.*)?$")

#: Microsoft's careers host and its posting page, whose last segment is the
#: position id `position_details` takes; the facts' board is the PCSX domain,
#: the same for every posting.
_MICROSOFT_HOST = "apply.careers.microsoft.com"
_MICROSOFT_PATH = re.compile(r"^/careers/job/(?P<id>[^/]+)/?$")
_MICROSOFT_TENANT = "microsoft.com"

#: Apple's one board, and its posting page, which carries the `positionId` the
#: detail route takes. A row's `req_id` is the per-location requisition, which
#: names the position as one of its hyphenated parts (`200679653-2114`).
_APPLE_HOST = "jobs.apple.com"
_APPLE_PATH = re.compile(r"^/[a-z-]+/details/(?P<id>[^/]+)(?:/.*)?$")

#: Google's one careers site, and its posting page: the id, then a slug.
_GOOGLE_HOST = "www.google.com"
_GOOGLE_PATH = re.compile(r"^/about/careers/applications/jobs/results/(?P<id>\d+)(?:-[^/]*)?$")


def _host_of(url: str | None) -> str | None:
    """The host a stored URL names, or None where it names none. A careers host
    is a name with labels; a value without a dot is not one, which is how a
    Jibe row still carrying a client code is told from a repaired one."""
    host = urlsplit(url or "").hostname
    return host if host and "." in host else None


def jibe_board(job: Job) -> str | None:
    """The careers host this Jibe posting was listed from, read off its own
    stored URL, or None where the row names none."""
    return _host_of(job.url)


def amazon_posting_id(job: Job) -> str | None:
    """The id amazon.jobs' posting route takes for this row, where the row's
    URL and its `req_id` name the same posting, else None."""
    parts = urlsplit(job.url or "")
    if parts.hostname != _AMAZON_HOST:
        return None
    found = _AMAZON_PATH.match(parts.path)
    if found is None or found.group("id") != (job.req_id or ""):
        return None
    return job.req_id


def microsoft_posting_id(job: Job) -> str | None:
    """The position id Microsoft's detail route takes for this row, where the
    row's URL and its `req_id` name the same position, else None."""
    parts = urlsplit(job.url or "")
    if parts.hostname != _MICROSOFT_HOST:
        return None
    found = _MICROSOFT_PATH.match(parts.path)
    if found is None or found.group("id") != (job.req_id or ""):
        return None
    return job.req_id


def apple_posting_id(job: Job) -> str | None:
    """The `positionId` Apple's detail route takes for this row, where the
    row's `req_id` names that position too, else None."""
    parts = urlsplit(job.url or "")
    if parts.hostname != _APPLE_HOST:
        return None
    found = _APPLE_PATH.match(parts.path)
    if found is None:
        return None
    position = found.group("id")
    return position if position in (job.req_id or "").split("-") else None


def google_posting_id(job: Job) -> str | None:
    """The id Google's posting page takes for this row, where the row's URL and
    its `req_id` name the same posting, else None."""
    parts = urlsplit(job.url or "")
    if parts.hostname != _GOOGLE_HOST:
        return None
    found = _GOOGLE_PATH.match(parts.path)
    if found is None or found.group("id") != (job.req_id or ""):
        return None
    return job.req_id


def _google_board(job: Job) -> str:
    """The board a Google posting was listed under: the company filter of a
    family member (`google-deepmind`), which the row's own company names, or the
    site itself. The posting's address is the same either way."""
    member = FAMILY_CONNECTORS.get(job.company, {})
    return member.get("board_token") or _GOOGLE_HOST


def _missing_facts(job: Job) -> SourceJobFacts | None:
    """The facts a row with none should carry, read off its own fields, or
    None where they do not name a posting. Each mirrors what that provider's
    listing read records (`connectors/listing/<provider>._facts`): the
    identity the sweep reads, and a pay group nothing has asked for."""
    host = urlsplit(job.url or "").hostname
    if host == _AMAZON_HOST:
        provider, tenant, posting_id = "amazon", _AMAZON_HOST, amazon_posting_id(job)
    elif host == _MICROSOFT_HOST:
        provider, tenant, posting_id = "microsoft", _MICROSOFT_TENANT, microsoft_posting_id(job)
    elif host == _APPLE_HOST:
        provider, tenant, posting_id = "apple", _APPLE_HOST, apple_posting_id(job)
    elif host == _GOOGLE_HOST:
        provider, tenant, posting_id = "google", _google_board(job), google_posting_id(job)
    else:
        return None
    if posting_id is None:
        return None
    return SourceJobFacts(
        provider=provider,
        access_surface=(
            AccessSurface.HTML if provider == "google" else AccessSurface.UNDOCUMENTED_ENDPOINT
        ),
        tenant_identity=tenant,
        posting_id=posting_id,
        compensation=CompensationFacts(state=RetrievalState.NOT_REQUESTED),
        observed_at=datetime.now(UTC),
    )


def repaired_facts(job: Job) -> dict | None:
    """The facts this row should carry, or None to leave it exactly as it is.

    None covers both "already right" and "the row does not say enough": a row
    whose own fields do not name a posting the sweep could ask about keeps no
    facts rather than guessed ones.
    """
    stored = job.source_facts if isinstance(job.source_facts, dict) else None
    if stored is not None:
        if stored.get("provider") != "jibe":
            return None
        host = jibe_board(job)
        if host is None or stored.get("tenant_identity") == host:
            return None
        # One field of a statement the listing made; every other fact on the
        # row is that statement and is kept as it stands.
        return {**stored, "tenant_identity": host}
    facts = _missing_facts(job)
    return None if facts is None else facts.as_dict()


async def unrepaired_ids(session: AsyncSession) -> list[int]:
    """The rows whose facts name no posting the sweep can ask about.

    Selective on purpose: once repaired, a row matches neither arm, so this is
    also how a rerun resumes and how a prepared database answers in one query.
    """
    provider = Job.source_facts["provider"].astext
    board = Job.source_facts["tenant_identity"].astext
    return list(
        (
            await session.scalars(
                select(Job.id)
                .where(
                    or_(
                        # A Jibe row recorded against something that is not a
                        # careers host: the client code it used to store.
                        (provider == "jibe") & (board.is_(None) | board.notlike("%.%")),
                        # A posting of a provider whose rows can carry no
                        # facts at all. Read as the absence of a provider
                        # rather than as a null column: a row stored with no
                        # facts can hold the JSON value `null`, which `IS NULL`
                        # does not match.
                        provider.is_(None)
                        & or_(
                            *(
                                Job.url.startswith(f"https://{host}/", autoescape=True)
                                for host in (_AMAZON_HOST, _MICROSOFT_HOST, _APPLE_HOST, _GOOGLE_HOST)
                            )
                        ),
                    )
                )
                .order_by(Job.id)
            )
        ).all()
    )


async def repair_posting_facts(*, batch: int = BATCH) -> int:
    """Repair every unrepaired row; returns how many rows were written."""
    async with session_scope() as session:
        ids = await unrepaired_ids(session)
    if not ids:
        return 0

    async def repair(session: AsyncSession, chunk: list[int]) -> int:
        rows = (await session.scalars(select(Job).where(Job.id.in_(chunk)))).all()
        written = 0
        for job in rows:
            facts = repaired_facts(job)
            if facts is not None:
                job.source_facts = facts
                written += 1
        return written

    return await commit_in_batches(ids, repair, size=batch, label="postings")
