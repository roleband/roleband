"""The estimate a screen shows for a role: the source answering pay, or ours.

Job detail, the Stock tab and an offer's comparison read a role's estimate
here, so the three never show two sources' figures for one role.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import Job, JobCompEstimate
from tracker.enrich.enricher import ESTIMATE_FIELDS
from tracker.plugins.registry import PAY_LEVELS, Providers
from tracker.schema import OUR_ESTIMATE_SOURCE


def shown_source(providers: Providers) -> str:
    """The source whose figures a screen shows: the plugin answering pay, or ours."""
    return providers.source_for(PAY_LEVELS) or OUR_ESTIMATE_SOURCE


def stored_estimate(job: Job) -> dict[str, Any]:
    """The estimate copied onto the job: what a job no re-estimate has reached shows."""
    return {name: getattr(job, name) for name in ESTIMATE_FIELDS}


async def shown_estimates(session: AsyncSession, jobs: list[Job], providers: Providers) -> dict[int, dict[str, Any]]:
    """`ESTIMATE_FIELDS` of the shown source for each job, by job id, in one
    read; a job no re-estimate has written that source's row for gets its
    stored copy."""
    if not jobs:
        return {}
    rows = (
        await session.scalars(
            select(JobCompEstimate).where(
                JobCompEstimate.job_id.in_({job.id for job in jobs}),
                JobCompEstimate.source == shown_source(providers),
            )
        )
    ).all()
    found = {row.job_id: {name: getattr(row, name) for name in ESTIMATE_FIELDS} for row in rows}
    return {job.id: found.get(job.id) or stored_estimate(job) for job in jobs}
