"""Do any source's postings read flat, with no headings or no lists?

Each scan holds what it read against what the source's postings usually show
(`tracker/workflows/posting_structure.py`) and notes a source whose share of
postings with headings, or with lists, fell under half its usual. That is a
source that began to write them in a way the reader does not know: find one of
its postings, see how it marks a heading, and teach
`tracker/connectors/detail/structure.py` that way of writing, with the case in
`tests/test_posting_structure.py`.

    .venv/bin/python -m scripts.check_posting_structure [--days 30]

Reads the database; writes nothing. Exits 1 when a source was noted.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from tracker.db.models import ScrapeRun
from tracker.db.session import session_scope
from tracker.settings_store import get_setting_dict
from tracker.workflows.posting_structure import LOST_MESSAGE, STATE_KEY


def noted(runs: Iterable[tuple[datetime, Iterable[Mapping]]]) -> dict[tuple[str, str], tuple[datetime, Mapping]]:
    """The newest note per source and sign, from each run's start and drift notes."""
    newest: dict[tuple[str, str], tuple[datetime, Mapping]] = {}
    for started, notes in runs:
        for note in notes or []:
            if not isinstance(note, Mapping) or note.get("message") != LOST_MESSAGE:
                continue
            key = (str(note.get("source")), str(note.get("sign")))
            if key not in newest or started > newest[key][0]:
                newest[key] = (started, note)
    return newest


async def _read(days: int) -> tuple[dict, list[tuple[datetime, list]]]:
    since = datetime.now(UTC) - timedelta(days=days)
    async with session_scope() as session:
        held = await get_setting_dict(session, STATE_KEY) or {}
        rows = await session.execute(
            select(ScrapeRun.started_at, ScrapeRun.drift_alerts).where(ScrapeRun.started_at >= since)
        )
        return held.get("sources") or {}, [(started, notes or []) for started, notes in rows.all()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="how far back to read runs")
    args = ap.parse_args()
    sources, runs = asyncio.run(_read(args.days))
    print(f"{'source':22} {'headings':>9} {'lists':>6}   usual share of postings that show them")
    for source, held in sorted(sources.items()):
        usual = held.get("usual")
        shown = f"{usual['headings']:>9.0%} {usual['lists']:>6.0%}" if usual else f"{'gathering':>16}"
        print(f"{source:22} {shown}")
    flat = noted(runs)
    for (source, sign), (started, note) in sorted(flat.items()):
        print(
            f"! {source}: {sign} in {note['share']:.0%} of {note['postings']} postings, "
            f"usually {note['usual_share']:.0%} (last noted {started:%Y-%m-%d})"
        )
    if not flat:
        print(f"\nno source went flat in {args.days} days")
    return 1 if flat else 0


if __name__ == "__main__":
    raise SystemExit(main())
