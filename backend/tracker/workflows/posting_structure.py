"""Notice when a source's postings stop showing their headings or lists.

The reader (`connectors/detail/structure.py`) knows the ways employers mark a
heading or a list today. A source that starts to write them another way raises
no error: its postings only go flat, one by one, on every company it serves. So
each scan counts, over the postings it read, how many held a heading and how
many a list (`count_structure`), and after the scan those counts are held
against what the source's postings usually show.

A source is judged once `WINDOW` postings have gathered, over as many scans as
that takes, and one company adds at most `PER_COMPANY` of them a scan: a large
board that writes plain prose says nothing about its provider. A source whose
share of postings with headings, or with lists, falls under half its usual is
noted in the watch's own state, and `scripts/check_posting_structure.py`
reports it. Never among the run's drift notes: those tell a person that a
company could not be read, and these postings were read in full. The usual
share follows slowly, so a real change in who posts there stops being news.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import TrackedCompany
from tracker.schema import JobDescriptionSection
from tracker.settings_store import get_setting_dict, set_setting_dict
from tracker.workflows.collection_types import SourceStats, StructureCount

logger = logging.getLogger(__name__)

STATE_KEY = "posting_structure"
#: Notes kept, newest last.
_NOTES_KEPT = 50

#: A shorter posting may well have neither a heading nor a list.
MIN_LINES = 10
PER_COMPANY = 10
WINDOW = 50
#: A sign few of a source's postings ever show cannot be lost.
MIN_USUAL = 0.4
LOST_BELOW = 0.5
_KEEP = 0.8

_SIGNS = ("headings", "lists")


class SourceState(TypedDict):
    """What one source's postings show, as shares, and what has gathered since
    it was last judged."""

    usual: dict[str, float] | None
    read: float
    headings: float
    lists: float


def count_structure(stats: SourceStats, sections: Iterable[JobDescriptionSection]) -> None:
    """Add one posting a scan read to `stats`."""
    sections = list(sections)
    lines = [line for section in sections for line in section.content.split("\n") if line.strip()]
    if len(lines) < MIN_LINES:
        return
    kinds = {kind for section in sections for kind in section.lines}
    count = stats["structure"]
    count["read"] += 1
    # A section past the first is one only where the source marked its heading.
    count["headings"] += "heading" in kinds or len(sections) > 1
    count["lists"] += "item" in kinds


def judge(
    state: Mapping[str, SourceState], counts: Iterable[tuple[str, StructureCount]]
) -> tuple[dict[str, SourceState], list[dict]]:
    """The state after a scan, and a note for each sign a source has lost.

    `counts` is one `(source, count)` per company read."""
    after: dict[str, SourceState] = {source: {**held} for source, held in state.items()}
    for source, count in counts:
        if not count["read"]:
            continue
        held = after.setdefault(source, {"usual": None, "read": 0, "headings": 0, "lists": 0})
        share = min(1.0, PER_COMPANY / count["read"])
        held["read"] += count["read"] * share
        held["headings"] += count["headings"] * share
        held["lists"] += count["lists"] * share

    lost: list[dict] = []
    for source, held in sorted(after.items()):
        # Shares of ten rarely add up exactly.
        if round(held["read"], 6) < WINDOW:
            continue
        now = {"headings": held["headings"] / held["read"], "lists": held["lists"] / held["read"]}
        usual = held["usual"] or now
        lost.extend(
            {
                "source": source, "sign": sign,
                "usual_share": round(usual[sign], 2), "share": round(now[sign], 2),
                "postings": round(held["read"]),
            }
            for sign in _SIGNS
            if usual[sign] >= MIN_USUAL and now[sign] < usual[sign] * LOST_BELOW
        )
        after[source] = {
            "usual": {sign: round(_KEEP * usual[sign] + (1 - _KEEP) * now[sign], 4) for sign in _SIGNS},
            "read": 0, "headings": 0, "lists": 0,
        }
    return after, lost


async def watch_structure(session: AsyncSession, per_source: Mapping[str, SourceStats]) -> list[dict]:
    """Judge the sources a scan read, keep their state, and return the notes.
    Commits nothing."""
    counted = {
        company: count for company, stats in per_source.items()
        if (count := stats.get("structure")) and count["read"]
    }
    if not counted:
        return []
    rows = await session.execute(
        select(TrackedCompany.slug, TrackedCompany.adapter).where(TrackedCompany.slug.in_(counted))
    )
    counts = [(adapter, counted[slug]) for slug, adapter in rows.all() if adapter]
    held = await get_setting_dict(session, STATE_KEY) or {}
    after, lost = judge(held.get("sources") or {}, counts)
    now = datetime.now(UTC).isoformat()
    notes = [*(held.get("notes") or []), *({**note, "noted_at": now} for note in lost)]
    await set_setting_dict(session, STATE_KEY, {"sources": after, "notes": notes[-_NOTES_KEPT:]})
    for note in lost:
        logger.warning("structure[%s]: postings lost their usual %s: %s", note["source"], note["sign"], note)
    return lost
