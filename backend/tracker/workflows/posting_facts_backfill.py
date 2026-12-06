"""Repair the stored facts a tracked-posting check reads, for Amazon and Jibe.

The sweep (`workflows/posting_checks`) selects a posting by what the listing
recorded about it: its provider, the provider's own id for it, and the board it
came from. Two adapters recorded something else until now, so their stored rows
name no posting the sweep can ask about:

- Amazon recorded no facts at all, so no posting of its is ever selected.
- Jibe recorded the ATS client code behind the careers site
  (`workingatbooking`) as the board. A board is compared against the company's
  `board_token`, which is the careers host, so no Jibe posting matched either.

A posting at a company the person still follows would be repaired by that
company's next listing read, because a run's own facts win outright
(`schema.merge_source_facts`). A tracked posting at a company they stopped
following is read by nothing else at all, which is the gap the sweep exists to
close, so those rows are repaired here instead.

**Each row's facts come from that row, never from the company's configuration.**
The stored `url` is the address the listing served, so it names the host the
posting was listed from and the id that host's route takes. A company that has
since moved to another careers host therefore keeps its old postings recorded
against the old host, which is what makes the sweep leave them for a listing
read rather than asking the new host for an id it never issued. Deriving the
board from `board_token` instead would erase exactly that distinction and read
as a posting taken down.

Amazon's id is asserted only where the row's own two names for the posting
agree: the id in the stored URL's path and `req_id`. A row keyed by the
listing's other id (a UUID, which the site has no route for) names a different
one, and gets no facts rather than a guess.

Each batch commits, so a run that dies keeps what it saved, and a rerun selects
only the rows still unrepaired. It runs where `backfill_arrivals` runs, at the
engine's own preparation before any reader starts.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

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
    posting_id = amazon_posting_id(job)
    if posting_id is None:
        return None
    return SourceJobFacts(
        provider="amazon",
        access_surface=AccessSurface.UNDOCUMENTED_ENDPOINT,
        tenant_identity=_AMAZON_HOST,
        posting_id=posting_id,
        compensation=CompensationFacts(state=RetrievalState.NOT_REQUESTED),
        observed_at=datetime.now(UTC),
    ).as_dict()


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
                        # An Amazon posting, which recorded no facts at all.
                        # Read as the absence of a provider rather than as a
                        # null column: a row stored with no facts holds the
                        # JSON value `null`, which `IS NULL` does not match.
                        provider.is_(None)
                        & Job.url.startswith(f"https://{_AMAZON_HOST}/", autoescape=True),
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
