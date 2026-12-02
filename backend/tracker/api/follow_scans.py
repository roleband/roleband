"""The scans a follow asks for once it has committed.

Shared by the Companies screen's routes and an assistant's `companies.follow`,
so a company followed either way is read as soon. Each function commits.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from tracker.api import job_requests, scan_requests
from tracker.company_discovery import company_direction
from tracker.db.models import TrackedCompany
from tracker.workflows.scheduler import queue_followed_reads


async def start_collecting(
    session: AsyncSession, added: Sequence[TrackedCompany], started: Sequence[TrackedCompany],
    agreed: Sequence[TrackedCompany] = (),
) -> list[str]:
    """Everything a follow asks for after its commit: role discovery for the
    rows it created, the read each user-directed company's dialog asked for,
    and the first scan. Returns the companies whose read waits."""
    scrapeable = [row.slug for row in added if row.status == "active" and row.adapter]
    if scrapeable:
        await job_requests.ring_role_discovery(session, scrapeable, max_list=150, requested_by="add_company")
        await session.commit()
    waiting = await queue_directed_reads(session, [*started, *agreed])
    await start_first_scans(session, started or list(agreed))
    return waiting


async def queue_directed_reads(session: AsyncSession, rows: Sequence[TrackedCompany]) -> list[str]:
    """Queue the read the follow dialog's "Follow and scan" asked for, for each
    user-directed company among `rows`; the companies whose read could not be
    queued (their provider is paused or denied) are returned, so the screen can
    say the read waits. Every other company joins the first-scan drain on its
    own. Commits."""
    directed = list(dict.fromkeys(
        row.slug for row in rows
        if row.enabled and row.status == "active" and row.adapter and company_direction(row.slug, row)
    ))
    if not directed:
        return []
    queued = set(await queue_followed_reads(session, directed))
    return [slug for slug in directed if slug not in queued]


async def start_first_scans(session: AsyncSession, followed: Sequence[TrackedCompany]) -> None:
    """Ask for a scan now for companies the user just followed.

    A company never scanned is due at once and joins one drain run;
    without this it waits for the next 600s tick. The dispatcher decides what
    is collectable (a user-directed company joins only through the read its
    dialog queued, `queue_directed_reads`), so this only moves WHEN it looks. A
    request, so it joins one already queued and waits for a scan in flight,
    whose tick or the next picks the companies up. Commits.
    """
    if any(row.status == "active" and row.adapter for row in followed):
        await scan_requests.ring(session, requested_by=scan_requests.FIRST_SCAN)
        await session.commit()
