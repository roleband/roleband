"""Bring the place sets up to date at the cost of what changed.

Forming a company's sets compares its postings' texts pair by pair, and most
scans change few companies. Everything the rule reads of one company is
therefore kept as one md5 beside the sets it gave, and only a company whose
md5 moved is formed again. The result is the table `rebuild_place_sets` writes
for every company.
"""

from __future__ import annotations

import hashlib
import logging
from collections import Counter
from functools import cache
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.config import get_settings
from tracker.db.session import commit_in_batches
from tracker.lineage.lock import LINEAGE_LOCK_KEY
from tracker.lineage.place_sets import (
    DECIDED_PAIRS_SQL,
    primary_place_sql,
    rebuild_place_sets,
    withdraw_proposals,
)
from tracker.platform.locks import advisory_xact_lock
from tracker.platform.source_fingerprint import source_fingerprint
from tracker.settings_store import get_setting_dict, set_setting_dict

logger = logging.getLogger(__name__)

#: `{"rule": ..., "companies": {company: md5}}`: the rule and the inputs each
#: company's stored sets were formed from.
PLACE_SETS_READ_KEY = "place_sets_read"

#: Companies formed in one transaction.
_BATCH = 20

_TRACKER = Path(__file__).resolve().parents[1]

#: The code that decides a set: an edit to any of it forms every company again.
_RULE_SOURCES = (
    "lineage/place_sets.py", "lineage/place_text.py", "lineage/explained_text.py",
    "lineage/content_diff.py", "lineage/normalize.py", "platform/util.py", "taxonomy",
)

#: Every column `place_sets` reads of a posting. A closed posting counts too:
#: its passages say what is the company's boilerplate.
_POSTINGS_SQL = f"""
    SELECT company, md5(string_agg(one, '' ORDER BY id)) AS postings
      FROM (SELECT j.id, j.company, md5(ROW(
                       j.id, j.status = 'open', j.title, j.locations, j.location_cities, j.family, j.level_band,
                       extract(epoch FROM j.first_seen), extract(epoch FROM j.first_posted_at),
                       j.source_facts->>'requisition_label', j.source_facts->>'source_job_id',
                       {primary_place_sql("j")},
                       md5(j.description_text), jsonb_hash_extended(j.description_sections, 0)
                   )::text) AS one
              FROM jobs j WHERE j.description_text IS NOT NULL) read
     GROUP BY company
"""

#: What a person decided, by the company it is about: a verdict on a pair, and
#: a posting called "Different roles".
_DECISIONS_SQL = f"""
    SELECT j.company, string_agg(d.said, ',' ORDER BY d.said) AS decisions
      FROM (SELECT a AS job_id, 'pair ' || a || ' ' || b AS said FROM ({DECIDED_PAIRS_SQL}) pairs
            UNION ALL
            SELECT job_id, 'out ' || job_id FROM job_place_set_member WHERE status = 'rejected') d
      JOIN jobs j ON j.id = d.job_id
     GROUP BY j.company
"""


@cache
def _sources() -> str:
    return source_fingerprint(_RULE_SOURCES, _TRACKER)


def _rule() -> str:
    return f"{_sources()} {get_settings().place_set_min_text_chars}"


async def _inputs(session: AsyncSession) -> dict[str, str]:
    """What the rule reads of each company now, as one md5."""
    decisions = {r.company: r.decisions for r in (await session.execute(text(_DECISIONS_SQL))).all()}
    return {
        r.company: hashlib.md5(f"{r.postings} {decisions.get(r.company, '')}".encode()).hexdigest()
        for r in (await session.execute(text(_POSTINGS_SQL))).all()
    }


async def refresh_place_sets(session: AsyncSession) -> dict:
    """Form the sets of each company whose inputs moved since its sets were
    formed, or of every company when the rule did.

    Commits in batches on `session`, each with the md5s it was formed from, so
    a run that was cut short leaves the next one only the rest. The md5s are
    read first: a posting or a verdict that changes after that leaves its
    company to the next run."""
    rule = _rule()
    now = await _inputs(session)
    stored = await get_setting_dict(session, PLACE_SETS_READ_KEY) or {}
    formed: dict[str, str] = stored.get("companies") or {}
    if stored.get("rule") != rule:
        # Every company that holds a set, one with no posting left included.
        formed = dict.fromkeys((await session.scalars(text("SELECT DISTINCT company FROM job_place_set"))).all(), "")
    changed = sorted(company for company in now.keys() | formed.keys() if now.get(company) != formed.get(company))
    total: Counter[str] = Counter()

    async def form(batch_session: AsyncSession, companies: list[str]) -> int:
        summary = await rebuild_place_sets(batch_session, companies=set(companies), commit=False)
        total.update({name: count for name, count in summary.items() if isinstance(count, int)})
        for company in companies:
            formed.pop(company, None)
            if company in now:
                formed[company] = now[company]
        await set_setting_dict(batch_session, PLACE_SETS_READ_KEY, {"rule": rule, "companies": dict(formed)})
        return len(companies)

    await commit_in_batches(
        changed, form, size=_BATCH, label="companies", session=session,
        report=lambda line: logger.info("place sets: %s", line),
    )
    if not changed:
        # A proposal can appear between two members of a set nothing changed.
        await advisory_xact_lock(session, LINEAGE_LOCK_KEY)
        total.update(await withdraw_proposals(session))
        await session.commit()
    logger.info("place sets: %d of %d companies changed", len(changed), len(now))
    return {"companies": len(now), "changed": len(changed), **total}
