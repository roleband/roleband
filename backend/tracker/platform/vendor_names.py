"""The outside pay sources RoleBand never names, for the checks that look for them.

A check has to spell what it looks for, and then its own file is a hit. So the
names are assembled from parts here, and this file reads as clean to the scans of
the source tree.

Pure: imports no other tracker module.
"""

from __future__ import annotations

import re

PAY_SITE = "levels"
SUFFIX = "fyi"
FORUM = "bl" + "ind"

#: Content: a vendor's name or domain anywhere in text,
#: including the spelling a regular expression escapes it to.
CONTENT = re.compile("|".join((
    PAY_SITE + r"\\*\." + SUFFIX,
    PAY_SITE + SUFFIX,
    "team" + FORUM,
    FORUM + "_20",
)), re.I)

#: Identifiers: the vendor's name as a word or an identifier part.
IDENTIFIER = re.compile(r"\b" + FORUM + r"\b|\b" + FORUM.upper() + r"_\w*|" + PAY_SITE + r"[-_]" + SUFFIX, re.I)

#: Other outside pay sources a dataset must not name either.
OTHERS = ("glass" + "door", "fish" + "bowl")

#: Any of them, in a dataset file: there the word is never the English one.
IN_DATA = re.compile("|".join((CONTENT.pattern, IDENTIFIER.pattern, *OTHERS)), re.I)
