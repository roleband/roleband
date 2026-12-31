"""When a posting stopped being listed, as far as a later posting can tell.

Two postings of one role are that role listed again only when the earlier one
was gone before the later one appeared; otherwise they were listed side by
side. The lineage detector asks it before it links a pair (`lineage.detect`)
and the place-set rule before it calls a closing a repost
(`place_sets.relisted_in_place`), so a notification and a link agree.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def is_concurrent(job_first_seen: datetime, prior_closed_at: datetime | None) -> bool:
    """The prior was still live when this posting appeared (lifetimes overlapped).

    The candidate gate already guarantees prior.first_seen < job.first_seen, so the
    prior was open at posting time iff it had not yet closed by then.
    """
    return prior_closed_at is None or prior_closed_at >= job_first_seen


def listing_ended(
    job_first_seen: datetime,
    prior_closed_at: datetime | None,
    prior_last_seen: datetime | None,
    gone_before: bool,
) -> datetime | None:
    """When the prior stopped being listed, as far as the posting at
    `job_first_seen` can tell: its `closed_at`, or, for a prior something shows
    was gone before that posting appeared (`gone_before`), the last time it was
    seen. A prior seen after the posting appeared overlaps it either way.

    `closed_at` alone comes too late twice, and would make each pair two live
    listings, a duplicate that waits for a person or a sibling that never
    links, so the role would lose its history:

    - a company that moves its careers page keeps the old board's postings open
      until the new board has been read in full without them
      (`company_store.record_board_move`), though nothing lists them
      (`BOARDS_RETIRED_SQL`);
    - a posting closes on the second complete read that misses it
      (`repo.record_absence`), or on its provider's second answer that it is
      gone (`repo.close_provider_stated`), and an employer can list the role
      again between the two (`MISSED_FIRST_SQL`).
    """
    if gone_before and (prior_closed_at is None or prior_closed_at >= job_first_seen):
        return prior_last_seen
    return prior_closed_at


#: Every board that listed the prior `n` retired before the posting `j`
#: appeared. A prior with no record of its board is judged by `closed_at` alone.
BOARDS_RETIRED_SQL = """(EXISTS (SELECT 1 FROM job_source_identities i WHERE i.job_id = n.id)
    AND NOT EXISTS (
        SELECT 1 FROM job_source_identities i
          JOIN source_bindings b ON b.id = i.binding_id
         WHERE i.job_id = n.id
           AND (b.status <> 'retired' OR b.retired_at IS NULL
                OR b.retired_at > j.first_seen)))"""


#: The prior `n` is closed, and the first of the two misses that closed it came
#: before the posting `j` appeared or in the very run that first listed `j`. A
#: run reads a company once, so a miss inside that run is the same read naming
#: one posting and not the other. The run counts only if it made that first
#: sighting: `first_seen` is an earlier read's when the inventory held the
#: posting before a scan stored it (`db.arrival`), and that read may have listed
#: both.
#:
#: `last_seen` cannot say this: a discovery probe leaves an open posting it sees
#: unstamped, and so does a scan for one outside the person's scope. A miss is
#: counted only by a complete listing. A prior first missed by a later run may
#: have been listed beside `j` until then, so it overlaps; so does one whose
#: closing records no miss.
#:
#: A closing on the provider's word records its first gone answer in place of a
#: miss (`schema.SettledClaim`). That answer is about `n` alone and comes from
#: no scan, so it counts only when it came before `j` appeared.
MISSED_FIRST_SQL = """(n.status = 'closed' AND coalesce((
    SELECT coalesce((e.detail->>'first_gone_at')::timestamptz <= j.first_seen, false)
        OR (e.detail->>'first_missed_at')::timestamptz
           <= greatest(j.first_seen, (SELECT r.finished_at
                                        FROM job_lifecycle_events o
                                        JOIN scrape_runs r ON r.id = o.run_id
                                       WHERE o.job_id = j.id AND o.event_type = 'opened'
                                         AND r.started_at <= j.first_seen
                                       ORDER BY o.id
                                       LIMIT 1))
      FROM job_lifecycle_events e
     WHERE e.job_id = n.id AND e.event_type = 'closed'
     ORDER BY e.id DESC
     LIMIT 1), false))"""


async def gone_pairs(session: AsyncSession, pairs: Collection[tuple[int, int]]) -> set[tuple[int, int]]:
    """Of the (earlier, later) posting ids, the pairs whose earlier posting had
    stopped being listed when the later one appeared."""
    if not pairs:
        return set()
    rows = await session.execute(
        text(
            f"""
            SELECT n.id AS prior_id, j.id AS job_id, j.first_seen, n.closed_at, n.last_seen,
                   {BOARDS_RETIRED_SQL} OR {MISSED_FIRST_SQL} AS gone_before
              FROM unnest(cast(:priors AS integer[]), cast(:laters AS integer[])) AS pair(prior_id, job_id)
              JOIN jobs n ON n.id = pair.prior_id
              JOIN jobs j ON j.id = pair.job_id
            """
        ),
        {"priors": [prior for prior, _ in pairs], "laters": [later for _, later in pairs]},
    )
    return {
        (r.prior_id, r.job_id)
        for r in rows.all()
        if not is_concurrent(r.first_seen, listing_ended(r.first_seen, r.closed_at, r.last_seen, r.gone_before))
    }
