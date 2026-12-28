"""The outside sources the core must never name, for the scans that look for them.

A scan has to spell what it looks for, and then its own file is a hit. So the
names are assembled from parts (`tracker/platform/vendor_names.py`): this file, and
every test that imports it, reads as clean to the same scans (`tests/test_release_gate.py`,
`tests/test_level_atlas.py`). `planted` builds a sample a scan must catch.
"""

from __future__ import annotations

import re

from tracker.platform.vendor_names import CONTENT, FORUM, IDENTIFIER, PAY_SITE, SUFFIX

__all__ = ["CONTENT", "IDENTIFIER", "PATH", "planted", "vendor_word"]

#: Paths: a tracked file whose name names a vendor.
PATH = re.compile(FORUM + "|" + PAY_SITE + "_?" + SUFFIX, re.I)


def vendor_word(line: str, match: re.Match[str]) -> bool:
    """Whether an identifier hit names the vendor rather than the English word:
    a capitalised name, a quoted value, a possessive, a constant, or the levels
    identifier. The lowercase word in "... to it", "... spot" or "location-..."
    is English; a sentence that opens on the English word is rare enough to list."""
    word = match.group(0)
    if word.lower() != FORUM:
        return True
    before, after = line[: match.start()], line[match.end():]
    quoted = before[-1:] in ("'", '"', "`") and after[:1] in ("'", '"', "`")
    return quoted or after.startswith("'s") or word[0].isupper()


def planted(kind: str) -> str:
    """A sample line each scan must catch."""
    return {
        "content": "read on " + PAY_SITE + "." + SUFFIX,
        "path": "scripts/import_" + FORUM + ".py",
        "identifier": "a " + FORUM.title() + " thread",
        "quoted": 'source="' + FORUM + '"',
        "english": "the scan went " + FORUM + " to it",
    }[kind]
