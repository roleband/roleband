"""Where a tracked role went when its company changed boards.

A company that moves its careers page lists its roles again under new ids. The
old postings are on no board any more, so two complete reads of the new board
close them, though the role may still be up. Two readers need to know better:

- the scan, which keeps only postings inside the person's scope. A role the
  person tracks can lie outside it (they changed their places since), and then
  its new posting would never be stored, nor linked. `load_left_behind` names
  the titles to keep whatever the scope says;
- whatever tells the person a role closed. `moved_to` says where it is now.

Whether a new posting IS the old role is duplicate detection's decision
(`lineage.detect`), never made here. Where it links none, an open posting of
the same title that appeared after the move is only a possibility: `certain`
is False, and the person is told so.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.lineage.normalize import normalize_title, title_key

#: The postings every one of whose boards has retired, with the time the last
#: one did. A posting with no record of its board is left out: nothing says
#: its board moved.
_LEFT_BEHIND = """
    SELECT i.job_id, max(b.retired_at) AS retired_at
      FROM job_source_identities i
      JOIN source_bindings b ON b.id = i.binding_id
     WHERE i.job_id = ANY(:ids)
     GROUP BY i.job_id
    HAVING bool_and(b.status = 'retired' AND b.retired_at IS NOT NULL)
"""


@dataclass(frozen=True)
class MovedTo:
    """The open posting a role continues as on its company's new board."""

    job_id: int
    #: Linked by duplicate detection or by a person. False: the title is all
    #: that says so.
    certain: bool


async def load_left_behind(
    session: AsyncSession, tracked: Collection[int], companies: Collection[str]
) -> dict[str, frozenset[str]]:
    """The titles (`title_key`) of the tracked roles each company left behind
    on a retired board: {company: titles}. A role that had closed before its
    board retired did not move."""
    if not tracked or not companies:
        return {}
    rows = await session.execute(
        text(f"""
            WITH left_behind AS ({_LEFT_BEHIND})
            SELECT j.company, j.title, j.locations
              FROM left_behind o JOIN jobs j ON j.id = o.job_id
             WHERE j.company = ANY(:companies)
               AND (j.status = 'open' OR j.closed_at >= o.retired_at)
        """),
        {"ids": sorted(tracked), "companies": sorted(companies)},
    )
    out: dict[str, set[str]] = {}
    for company, title, locations in rows.all():
        if key := title_key(title, locations or []):
            out.setdefault(company, set()).add(key)
    return {company: frozenset(keys) for company, keys in out.items()}


def _same_title(old: str, old_places: list[str] | None, new: str, new_places: list[str] | None) -> bool:
    # Level words count: `title_key` drops them, and a senior role is not the
    # junior one of the same name.
    title = normalize_title(old, old_places or []).casefold()
    return bool(title) and title == normalize_title(new, new_places or []).casefold()


async def moved_to(session: AsyncSession, job_ids: Collection[int]) -> dict[int, MovedTo]:
    """The open posting each of `job_ids` continues as after its company
    changed boards. A role still on its board, or with nothing like it on the
    new one, is left out. A linked posting comes before a possible one, and
    the latest before an earlier."""
    if not job_ids:
        return {}
    rows = await session.execute(
        text(f"""
            WITH left_behind AS ({_LEFT_BEHIND})
            SELECT j.id, j.title, j.locations, n.id AS new_id, n.title AS new_title,
                   n.locations AS new_locations,
                   coalesce(j.lineage_id = n.lineage_id, false) AS linked,
                   coalesce(l.confidence = 'suspected' AND l.status = 'pending', false) AS suspected,
                   coalesce(l.status = 'rejected', false) AS rejected
              FROM left_behind o
              JOIN jobs j ON j.id = o.job_id
              JOIN jobs n ON n.company = j.company AND n.id <> j.id
                         AND n.status = 'open' AND n.first_seen >= o.retired_at
              LEFT JOIN job_lineage_link l ON l.prior_job_id = j.id AND l.job_id = n.id
             WHERE j.status = 'open' OR j.closed_at >= o.retired_at
             ORDER BY j.id, n.first_seen DESC, n.id DESC
        """),
        {"ids": sorted(job_ids)},
    )
    out: dict[int, MovedTo] = {}
    for row in rows.all():
        best = out.get(row.id)
        if best is not None and (best.certain or not row.linked):
            continue
        if row.linked:
            out[row.id] = MovedTo(row.new_id, certain=True)
        elif not row.rejected and (
            row.suspected or _same_title(row.title, row.locations, row.new_title, row.new_locations)
        ):
            out[row.id] = MovedTo(row.new_id, certain=False)
    return out
