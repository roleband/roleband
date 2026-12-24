"""Learn the phrases employers use as headings, for the ones who mark none.

An employer who marks a heading teaches the reader its words: a phrase that
stands as a heading at many companies is one wherever it stands alone on a
line. This reads the stored postings and adds the phrases that at least
`--min-companies` companies use as a section title or a marked heading to
`tracker/connectors/detail/heading_phrases.json`, which
`connectors/detail/structure.py` consults only for a line with no mark.

A phrase already in the file stays: a database that follows few companies has
not seen most of them. Take one out by hand when it proves wrong.

Two kinds of title are left out. A role's own title opens many postings as a
heading and names nothing under it. A title the connectors write themselves is
not the employer's word, but the same phrase counts where employers use it.

    .venv/bin/python -m scripts.learn_heading_phrases [--min-companies 5]
    .venv/bin/python -m scripts.learn_heading_phrases --apply

Reads the database; writes only the phrase file, and only with `--apply`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path

from sqlalchemy import select

from tracker.connectors.detail import structure
from tracker.db.models import Job
from tracker.db.session import session_scope

PHRASES_PATH = Path(structure.__file__).with_name("heading_phrases.json")
_MIN_CHARS, _MAX_CHARS, _MAX_WORDS = 4, 60, 8


def headings_of(sections: Iterable[Mapping]) -> Iterable[str]:
    """Every heading of one stored posting: its section titles, and the lines
    the reader called headings."""
    for section in sections:
        yield str(section.get("title") or "")
        texts = [line for line in str(section.get("content") or "").split("\n") if line.strip()]
        kinds = section.get("lines") or []
        if len(kinds) == len(texts):
            yield from (text for text, kind in zip(texts, kinds, strict=True) if kind == "heading")


def learn(rows: Iterable[tuple[str, str, Iterable[Mapping]]], min_companies: int) -> list[str]:
    """The phrases that head a part of a posting at `min_companies` companies or
    more, from `(company, posting title, sections)` rows."""
    companies: dict[str, set[str]] = defaultdict(set)
    role_titles: set[str] = set()
    for company, title, sections in rows:
        role_titles.add(structure.normalize_phrase(title))
        for heading in headings_of(sections):
            phrase = structure.normalize_phrase(heading)
            if _MIN_CHARS <= len(phrase) <= _MAX_CHARS and len(phrase.split()) <= _MAX_WORDS:
                companies[phrase].add(company)
    return sorted(
        phrase for phrase, seen in companies.items()
        if len(seen) >= min_companies and phrase not in role_titles
    )


async def _rows() -> list[tuple[str, str, list]]:
    async with session_scope() as session:
        rows = await session.execute(select(Job.company, Job.title, Job.description_sections))
        return [(company, title, sections or []) for company, title, sections in rows.all()]


def add(phrases: Iterable[str], path: Path = PHRASES_PATH) -> None:
    """Add `phrases` to the file, keeping every one it holds."""
    held = json.loads(path.read_text(encoding="utf-8"))["phrases"]
    path.write_text(json.dumps({"phrases": sorted({*held, *phrases})}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-companies", type=int, default=5, help="companies that must use a phrase as a heading")
    ap.add_argument("--apply", action="store_true", help="add the new phrases to the file (default: print them)")
    args = ap.parse_args()
    phrases = learn(asyncio.run(_rows()), args.min_companies)
    new = sorted(set(phrases) - structure.heading_phrases())
    print(f"{len(phrases)} phrases in this database, {len(new)} of them new: {new}")
    if args.apply:
        add(new)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
