"""Which short texts fit a few words, in any language, without an index.

A text matches on whole words folded to one case without accents, on the same
word with another ending, and on pairs of characters where a script puts no
spaces between words. A number matches however its thousands are marked, and
C++, C# and .NET are words of their own, so none of them is the letter C or the
word net. Thousands marked with a space may be two numbers side by side, so they
match as the one number and as each part. A word counts for more the fewer texts
hold it, and twice in a text's heading.

Postgres text search does none of this across the languages a person mixes: it
reads one language at a time, drops the signs that tell C++ from C, and takes a
Chinese sentence as one word. It knows no synonyms either, so a caller gives
several wordings and the best one counts.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Sequence
from typing import NamedTuple

_UNSPACED = r"\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
_TOKEN = re.compile(
    rf"\.net(?![a-z])|[a-z]\+\+|[a-z]#|\d{{1,3}}(?:[ '\u2019]\d{{3}})+(?:[.,]\d+)?(?![\d.,]*\d)"
    rf"|\d(?:[\d.,]*\d)?|[{_UNSPACED}]+|[^\W\d_{_UNSPACED}]+"
)
_THOUSANDS = re.compile(r"[.,](?=\d{3}(?:\D|$))")
#: Two words are one with another ending when they share this many letters or
#: more, and this much of the longer one.
_STEM_LETTERS, _STEM_SHARE = 4, 0.6
#: What another ending counts for, where the same word counts for 1.
_ENDING = 0.8
_HEADING = 2.0
#: A text scoring under this share of the best one only brushes the words.
_FLOOR = 0.25
#: The words a question is built from. Kept to what an assistant asks with in
#: English, German and Spanish; they say nothing of what is asked about.
_ASKING = frozenset(
    "a about an and any are as at be been by did do does for from had has have how if in into is it its many me much "
    "my of on or our that the their them they this to was we were what when where which who why will with you your "
    "aber auf aus bei das dein deine dem den der des die du ein eine einen einer es fur haben hast hat ich im ist mein "
    "meine mit oder sie sind und viele viel von war waren was welche welcher wer wie wir wo zu zum zur "
    "al como con cual cuando cuanto cuantos cuantas de del donde el en era es esta fue ha han has hay la las lo los mi "
    "mis para por que se son su sus tu tus un una y yo".split()
)


class Text(NamedTuple):
    heading: str
    body: str


def fold(text: str) -> str:
    """One case, no accents, and compatibility forms as the plain letters."""
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    return unicodedata.normalize("NFC", "".join(char for char in decomposed if not unicodedata.combining(char)))


def words_of(text: str) -> list[str]:
    """The words a text is matched on, in order."""
    found: list[str] = []
    for token in _TOKEN.findall(fold(text)):
        if re.match(rf"[{_UNSPACED}]", token):
            found += [token[at:at + 2] for at in range(max(1, len(token) - 1))]
        elif token[0].isdigit():
            found.append(_THOUSANDS.sub("", re.sub(r"[ '\u2019]", "", token)))
            if " " in token:
                found += token.split()
        elif token not in _ASKING:
            found.append(token)
    return found


def _alike(one: str, other: str) -> float:
    if one == other:
        return 1.0
    if not (one.isalpha() and other.isalpha()):
        return 0.0
    shared = 0
    for left, right in zip(one, other, strict=False):
        if left != right:
            break
        shared += 1
    return _ENDING if shared >= _STEM_LETTERS and shared >= _STEM_SHARE * max(len(one), len(other)) else 0.0


def scores(wordings: Sequence[str], texts: Sequence[Text]) -> list[float]:
    """How well each text fits the wording it fits best; 0 when it fits none."""
    held: dict[str, dict[int, float]] = defaultdict(dict)
    for at, text in enumerate(texts):
        for word in words_of(text.body):
            held[word][at] = 1.0
        for word in words_of(text.heading):
            held[word][at] = _HEADING
    # Only words with the same first letters can be one with another ending.
    endings: dict[str, list[str]] = defaultdict(list)
    for word in held:
        endings[word[:_STEM_LETTERS]].append(word)
    best = [0.0] * len(texts)
    for wording in wordings:
        total: dict[int, float] = defaultdict(float)
        for asked in set(words_of(wording)):
            fits: dict[int, float] = {}
            for word in endings.get(asked[:_STEM_LETTERS], ()):
                likeness = _alike(asked, word)
                if likeness:
                    for at, weight in held[word].items():
                        fits[at] = max(fits.get(at, 0.0), likeness * weight)
            rarity = math.log(1 + len(texts) / (1 + len(fits)))
            for at, fit in fits.items():
                total[at] += rarity * fit
        for at, score in total.items():
            best[at] = max(best[at], score)
    floor = _FLOOR * max(best, default=0.0)
    return [score if score >= floor else 0.0 for score in best]
