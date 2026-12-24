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

from tracker.db.session import session_scope
from tracker.settings_store import get_setting_dict
from tracker.workflows.posting_structure import STATE_KEY


def newest_notes(notes: Iterable[Mapping], since: datetime) -> dict[tuple[str, str], Mapping]:
    """The newest note per source and sign, of those written after `since`."""
    recent = [note for note in notes if datetime.fromisoformat(note["noted_at"]) >= since]
    return {(note["source"], note["sign"]): note for note in sorted(recent, key=lambda note: note["noted_at"])}


async def _read() -> dict:
    async with session_scope() as session:
        return await get_setting_dict(session, STATE_KEY) or {}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="how far back to report notes")
    args = ap.parse_args()
    held = asyncio.run(_read())
    print(f"{'source':22} {'headings':>9} {'lists':>6}   usual share of postings that show them")
    for source, state in sorted((held.get("sources") or {}).items()):
        usual = state.get("usual")
        shown = f"{usual['headings']:>9.0%} {usual['lists']:>6.0%}" if usual else f"{'gathering':>16}"
        print(f"{source:22} {shown}")
    flat = newest_notes(held.get("notes") or [], datetime.now(UTC) - timedelta(days=args.days))
    for (source, sign), note in sorted(flat.items()):
        print(
            f"! {source}: {sign} in {note['share']:.0%} of {note['postings']} postings, "
            f"usually {note['usual_share']:.0%} (last noted {note['noted_at'][:10]})"
        )
    if not flat:
        print(f"\nno source went flat in {args.days} days")
    return 1 if flat else 0


if __name__ == "__main__":
    raise SystemExit(main())
