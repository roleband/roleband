"""What the per-posting asks know that the listing reads do not, per provider.

The sweep (`workflows/posting_checks`) asks each tracked posting's own provider
whether it still has it, and records the answer without touching the posting.
This reads that record against the roster's own verdict, which is the
measurement a closing path has to justify itself against:

  gone, still open     the provider says the posting is not there and the
                       roster still has the row open. The hours since the
                       first such answer is what a settled claim would save.
  gone, since closed   the roster caught up after the answer. The hours it took
                       is the lag the asks would remove. A row the roster closed
                       BEFORE the first gone answer is counted apart: the asks
                       would have saved nothing there.
  gone, unreachable    the row's company is not on the scan roster (not
                       followed, or paused), so no listing read will ever close
                       it. These are the postings only this pass can speak for.

Run:  .venv/bin/python -m scripts.check_posting_checks

Reads the database and sends no request.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import UTC, datetime
from statistics import median

from sqlalchemy import select

from tracker.db.models import Job, PostingCheck, TrackedCompany
from tracker.db.session import session_scope


def _hours(since: datetime | None, until: datetime) -> float | None:
    return None if since is None else round((until - since).total_seconds() / 3600, 1)


async def main() -> int:
    now = datetime.now(UTC)
    async with session_scope() as session:
        rows = (
            await session.execute(
                select(
                    PostingCheck.provider,
                    PostingCheck.liveness,
                    PostingCheck.gone_streak,
                    PostingCheck.gone_since,
                    Job.status,
                    Job.closed_at,
                    TrackedCompany.enabled,
                    TrackedCompany.status,
                )
                .join(Job, Job.id == PostingCheck.job_id)
                .outerjoin(TrackedCompany, TrackedCompany.slug == Job.company)
            )
        ).all()

    per_provider: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    waiting: list[tuple[str, float]] = []
    lags: list[tuple[str, float]] = []
    for provider, liveness, streak, gone_since, status, closed_at, enabled, company_status in rows:
        counts = per_provider[provider]
        counts["rows"] += 1
        counts[liveness] += 1
        if liveness != "gone":
            continue
        counts["streak_settled" if streak > 1 else "streak_single"] += 1
        on_roster = bool(enabled) and company_status == "active"
        if status == "open":
            counts["roster_behind"] += 1
            if not on_roster:
                counts["unreachable_by_roster"] += 1
            hours = _hours(gone_since, now)
            if hours is not None:
                waiting.append((provider, hours))
        elif closed_at is not None and gone_since is not None:
            # The order of the two instants, not the rounded hours between
            # them: a closing a minute before the answer rounds to -0.0, which
            # is not negative.
            if closed_at < gone_since:
                counts["closed_before_the_answer"] += 1
            else:
                lags.append((provider, _hours(gone_since, closed_at) or 0.0))

    if not rows:
        print("no posting has been asked about yet")
        return 0
    for provider in sorted(per_provider):
        counts = per_provider[provider]
        print(
            f"{provider}: {counts['rows']} asked, "
            f"{counts['listed']} listed, {counts['gone']} gone "
            f"({counts['streak_settled']} of them twice or more), "
            f"{counts['unknown']} unanswered; "
            f"{counts['roster_behind']} gone while the roster has them open, "
            f"{counts['unreachable_by_roster']} of those at a company no listing reads"
        )
        if counts["closed_before_the_answer"]:
            print(
                f"  {counts['closed_before_the_answer']} were closed by the roster "
                "before the first gone answer: the asks would have saved nothing there"
            )
    for name, values in (("still open", waiting), ("closed later", lags)):
        if values:
            hours = sorted(value for _, value in values)
            print(
                f"hours since the first gone answer, {name}: "
                f"median {median(hours)}, worst {hours[-1]}, over {len(hours)} postings"
            )
    return 0


if __name__ == "__main__":  # pragma: no cover - entry point
    raise SystemExit(asyncio.run(main()))
