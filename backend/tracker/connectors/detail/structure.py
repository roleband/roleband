"""What each line of a posting is: a heading, a list item or a paragraph.

One reader for every source. A connector says where a posting's text sits
(`HtmlDetailConnector.markup`) and nothing about how it is written, because the
way an employer writes a heading does not follow the provider that serves it:
one board holds heading tags, bold lines, underlined lines and lines with no
mark at all, often in one posting.

So a line is read by its part in the text. A heading is a short line that
stands out from the lines around it, by a tag, bold, an underline or capitals,
and has something under it. A line with no mark is still a heading when it
stands right above a list, or when it is a phrase other employers mark as one
(`heading_phrases.json`). A list item is what the source put in a list, or a
line typed with a bullet.

The reader never changes a word. The kinds are laid on the lines already held
(`label_sections`), so text, pay, search and comparisons read what they read
without them. Where a source sends plain text with no sign in it, a section
gets no kinds and the screen reads its shape from the words
(`descriptionShape.ts`).
"""

from __future__ import annotations

import html
import json
import re
import unicodedata
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from tracker.schema import JobDescriptionSection, LineKind

#: A longer line is prose, however it is marked: some employers set whole
#: paragraphs in bold or in a heading tag.
HEADING_MAX_CHARS = 90
_HEADING_MAX_WORDS = 14
#: A line with less to show for itself is held to fewer words.
_UNMARKED_MAX_WORDS = 8
_LEAD_IN_MAX_WORDS = 10
#: Words up to which a full stop belongs to a title ("About Acme Inc.").
_TITLE_WITH_STOP_MAX_WORDS = 5
#: Unfinished lines in a row that read as a list in plain text.
_FRAGMENT_RUN = 3
#: A shorter piece of a line is in too many others to say which it came from.
_MIN_PIECE = 12
#: A line at least this long that stops mid-sentence ran out of width.
_FULL_WIDTH = 60
#: Nesting past any page a person wrote; what lies deeper is read as one run.
_MAX_NESTING = 200

_BLOCK_TAGS = frozenset((
    "p", "div", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
    "header", "footer", "blockquote", "table", "tbody", "thead", "tr", "td", "th", "dl", "dt", "dd",
))
_LIST_TAGS = frozenset(("ul", "ol"))
_HEADING_TAGS = frozenset(("h1", "h2", "h3", "h4", "h5", "h6"))
_SKIPPED_TAGS = frozenset(("script", "style", "template", "-comment", "_comment", "!--"))
_HAS_BLOCKS = re.compile(r"<\s*(?:p|div|li|ul|ol|h[1-6]|table|dl|blockquote|section|article)\b", re.IGNORECASE)

_BOLD_STYLE = re.compile(r"font-weight:\s*(?:bold|[6-9]00)", re.IGNORECASE)
# A dash or an asterisk is a bullet only before a space: both also open an
# employer's own word ("*nix experience").
_TYPED_BULLET = re.compile(r"^\s*(?:[•·▪◦●○■‣⁃]|[-–—*](?=\s))")
#: A bullet in a cell or block of its own, whose words are the next line.
_LONE_BULLET = re.compile(r"[•·▪◦●○■‣⁃]")
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
#: What a browser's `trim()` takes off a line, so both sides count the same lines.
_TRIMMED = "\t\n\v\f\r \xa0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff" + "".join(map(chr, range(0x2000, 0x200B)))
_INVISIBLE = re.compile(r"[\s\u200b-\u200f\u2060\ufeff]+")
_WORD = re.compile(r"[^\W\d_]{2}")
_LONG_WORD = re.compile(r"[^\W\d_]{4}")
_MONEY = re.compile(r"[$£€¥]\s?\d|\d[\d,.]*\s?(?:USD|EUR|GBP|CAD|AUD|CHF|SGD)\b")
_FULL_STOP = re.compile(r"(?<!\.)[.!。！]['\"”’)\]]*$")
_SENTENCE_END = re.compile(r"[.!?…。！？]['\"”’)\]]*$")
_SENTENCE_INSIDE = re.compile(r"[.!?]\s")
_RUNS_ON = re.compile(r"[,;]$")
_EDGE_MARKS = re.compile(r"^[^\w]+|[^\w]+$")
_COLONS = (":", "：")

_PHRASES_PATH = Path(__file__).with_name("heading_phrases.json")


def normalize_phrase(text: str) -> str:
    """A line as the phrase list holds it: case, spacing and the marks around it dropped."""
    folded = unicodedata.normalize("NFKC", text).lower().replace("’", "'").replace("‘", "'")
    return " ".join(_EDGE_MARKS.sub("", folded).split())


@cache
def heading_phrases() -> frozenset[str]:
    """Phrases many employers mark as headings (`scripts/learn_heading_phrases.py`)."""
    return frozenset(json.loads(_PHRASES_PATH.read_text(encoding="utf-8"))["phrases"])


def _word_count(text: str) -> int:
    """Words, where a script that puts no space between them counts two
    characters as one."""
    return len(text.split()) + len(_CJK.findall(text)) // 2


def _is_underlined(css: str) -> bool:
    return any("text-decoration" in rule and "underline" in rule for rule in css.lower().split(";"))


def line_key(text: str) -> str:
    """A line with every space and invisible character out, so the source's
    markup and the text made from it name one line the same way."""
    return _INVISIBLE.sub("", text)


@dataclass(frozen=True)
class SourceLine:
    """One line as a browser would draw it, with what its author did to it."""

    text: str
    #: Whether a heading tag, bold or an underline covers all of its words.
    marked: bool = False
    #: Whether all of its words are one link, which stands out as a link does.
    link: bool = False
    list_depth: int = 0
    #: Which list item it is in; lines of one item share it.
    item: int | None = None
    #: Whether only a line break parts it from the line above, so both are one
    #: paragraph. Two breaks in a row part paragraphs, as a new block does.
    broken: bool = False


@dataclass(frozen=True)
class _Style:
    bold: bool = False
    underline: bool = False
    link: bool = False
    heading: bool = False
    list_depth: int = 0
    item: int | None = None


class _LineReader:
    """Walks a parsed posting once and cuts it into lines at every block edge
    and line break."""

    def __init__(self) -> None:
        self.lines: list[SourceLine] = []
        self._run: list[tuple[str, _Style]] = []
        self._items = 0
        self._broken = False

    def read(self, root: Node) -> list[SourceLine]:
        self._walk(root, _Style())
        self._flush(_Style())
        return self.lines

    def _flush(self, at: _Style, *, at_break: bool = False) -> None:
        text = " ".join("".join(piece for piece, _ in self._run).split())
        # Spaces and marks between words carry no style of their own.
        worded = [style for piece, style in self._run if re.search(r"\w", piece)]
        self._run.clear()
        broken, self._broken = self._broken, at_break and bool(line_key(text))
        if not line_key(text):
            return
        self.lines.append(SourceLine(
            text=text,
            marked=at.heading or bool(worded) and (
                all(style.bold for style in worded) or all(style.underline for style in worded)
            ),
            link=bool(worded) and all(style.link for style in worded),
            list_depth=at.list_depth,
            item=at.item,
            broken=broken,
        ))

    def _walk(self, node: Node, style: _Style, nesting: int = 0) -> None:
        if nesting > _MAX_NESTING:
            self._run.append((node.text(deep=True, separator=" "), style))
            return
        child = node.child
        while child is not None:
            tag = child.tag or ""
            if tag == "-text":
                self._run.append((child.text_content or "", style))
            elif tag == "br":
                self._flush(style, at_break=True)
            elif tag not in _SKIPPED_TAGS:
                inner = self._styled(child, tag, style)
                if tag in _BLOCK_TAGS:
                    self._flush(style)
                    self._walk(child, inner, nesting + 1)
                    self._flush(inner)
                else:
                    self._walk(child, inner, nesting + 1)
            child = child.next

    def _styled(self, node: Node, tag: str, style: _Style) -> _Style:
        css = (node.attributes or {}).get("style") or ""
        inner = replace(
            style,
            bold=style.bold or tag in ("b", "strong") or bool(_BOLD_STYLE.search(css)),
            underline=style.underline or tag == "u" or _is_underlined(css),
            link=style.link or tag == "a",
            heading=style.heading or tag in _HEADING_TAGS,
        )
        if tag in _LIST_TAGS:
            return replace(inner, list_depth=style.list_depth + 1)
        if tag == "li":
            self._items += 1
            # A source may send items with no list around them.
            return replace(inner, list_depth=max(1, style.list_depth), item=self._items)
        return inner


def read_lines(markup: str) -> list[SourceLine]:
    """The lines of one source text, HTML or plain."""
    # Some sources send their markup escaped, as `html_to_text` allows for.
    decoded = html.unescape(markup)
    # A line break in the text of a source that uses no block tags is the
    # author's; between block tags it is only how the file is laid out.
    if not _HAS_BLOCKS.search(decoded):
        decoded = decoded.replace("\n", "<br>")
    body = HTMLParser(decoded).body
    return _LineReader().read(body) if body is not None else []


def _in_list(line: SourceLine | None) -> bool:
    return line is not None and (line.item is not None or bool(_TYPED_BULLET.match(line.text)))


def _is_capitals(text: str) -> bool:
    return text.upper() == text and text.lower() != text and "_" not in text


def is_heading(
    line: SourceLine, following: SourceLine | None, known: Callable[[str], bool]
) -> bool:
    """Whether a line outside any list is a heading over what follows it."""
    text = line.text
    words = _word_count(text)
    if (
        following is None
        or line.link
        or len(text) > HEADING_MAX_CHARS
        or words > _HEADING_MAX_WORDS
        or not _WORD.search(text)
        or text.startswith(("#", "http"))
        or _MONEY.search(text)
        or (_FULL_STOP.search(text) and words > _TITLE_WITH_STOP_MAX_WORDS)
    ):
        return False
    if line.marked:
        return True
    lead_in = text.endswith(_COLONS)
    if lead_in and _in_list(following) and words <= _LEAD_IN_MAX_WORDS and not _SENTENCE_INSIDE.search(text):
        return True
    if words > _UNMARKED_MAX_WORDS or _RUNS_ON.search(text):
        return False
    if known(text):
        return True
    title = text.rstrip(":： ")
    if _SENTENCE_END.search(title) or not _LONG_WORD.search(title):
        return False
    if _is_capitals(title) and "," not in title:
        return True
    # "Location: Berlin" states a fact and heads nothing.
    opens_like_a_title = not text[0].islower() and not text.startswith("*") and ": " not in title
    return opens_like_a_title and _in_list(following)


def _is_cut(above: SourceLine, line: SourceLine) -> bool:
    """Whether `line` is the rest of the sentence `above` it: text pasted from a
    page keeps the page's own line ends, in the middle of its sentences."""
    return (
        line.broken and line.text[0].islower() and len(above.text) >= _FULL_WIDTH
        and not above.text.endswith(_COLONS) and not _SENTENCE_END.search(above.text)
    )


def line_kinds(lines: Sequence[SourceLine], known: Callable[[str], bool]) -> list[LineKind]:
    """What each line is, by its own marks and the line under it."""
    kinds: list[LineKind] = []
    seen: set[int] = set()
    for index, line in enumerate(lines):
        above = lines[index - 1] if index else None
        if above is not None and (
            _is_cut(above, line)
            or (line.item is None and _LONE_BULLET.fullmatch(above.text) and not _TYPED_BULLET.match(line.text))
        ):
            kinds.append("wrapped")
        elif line.item is not None:
            if line.item in seen and lines[index - 1].item == line.item:
                kinds.append("continued")
            else:
                kinds.append("subitem" if line.list_depth > 1 else "item")
            seen.add(line.item)
        elif _TYPED_BULLET.match(line.text):
            kinds.append("item")
        else:
            following = lines[index + 1] if index + 1 < len(lines) else None
            in_paragraph = line.broken and bool(kinds) and lines[index - 1].item is None and (
                kinds[-1] in ("paragraph", "continued", "wrapped")
            )
            kinds.append(
                "heading" if is_heading(line, following, known)
                else "continued" if in_paragraph else "paragraph"
            )
    return kinds


def _settled(kinds: list[LineKind]) -> list[LineKind]:
    """The kinds of one section on their own: a section can open inside a list or
    a paragraph whose first lines went to another, and a source can nest a list
    in nothing."""
    out: list[LineKind] = []
    in_list = False
    for kind in kinds:
        if kind == "subitem" and not in_list:
            kind = "item"
        elif kind in ("continued", "wrapped") and (not out or (kind == "continued" and out[-1] == "heading")):
            kind = "paragraph"
        if kind not in ("continued", "wrapped"):
            in_list = kind in ("item", "subitem")
        out.append(kind)
    return out


def _with_fragment_lists(texts: Sequence[str], kinds: list[LineKind]) -> list[LineKind]:
    """Plain text can hold a list with no bullet at all: a run of short lines,
    none of which ends as a sentence does."""
    out: list[LineKind] = []
    run: list[int] = []
    in_list = False

    def settle() -> None:
        if len(run) >= _FRAGMENT_RUN:
            for index in run:
                out[index] = "item"
        run.clear()

    for text, kind in zip(texts, kinds, strict=True):
        if kind != "continued":
            in_list = kind in ("item", "subitem")
        prose = kind in ("paragraph", "continued") and not in_list
        if prose and not (_SENTENCE_END.search(text) or _RUNS_ON.search(text) or text.endswith(_COLONS)):
            run.append(len(out))
            out.append(kind)
            continue
        settle()
        # A line cannot go on from a paragraph that turned out to be a list.
        out.append("paragraph" if prose and out and out[-1] == "item" else kind)
    settle()
    return out


def label_sections(
    sections: Iterable[JobDescriptionSection],
    markup: Sequence[str],
    template_headings: Iterable[str] = (),
) -> list[JobDescriptionSection]:
    """`sections` with the kind of each of their lines, read from `markup`, the
    source's own text for the posting.

    A section's `lines` holds one kind for each non-empty line of its content,
    in order, or nothing when the source gives no sign of its shape. A line a
    connector cut out of another (a pay sentence) takes the kind of the line it
    came from; one a connector wrote itself is a paragraph. A source whose file
    breaks a sentence over several lines leaves those breaks in the content too,
    and every line after the first is `wrapped`.

    `template_headings`: headings one source's own template prints with no mark.
    """
    phrases = heading_phrases() | {normalize_phrase(text) for text in template_headings}

    def known(text: str) -> bool:
        return normalize_phrase(text) in phrases

    has_blocks = any(_HAS_BLOCKS.search(html.unescape(text)) for text in markup)
    read: list[tuple[str, LineKind]] = []
    for text in markup:
        lines = read_lines(text)
        read.extend(zip((line_key(line.text) for line in lines), line_kinds(lines, known), strict=True))
    by_key: dict[str, deque[LineKind]] = {}
    for key, kind in read:
        by_key.setdefault(key, deque()).append(kind)

    def kinds_of(texts: Sequence[str]) -> Iterator[LineKind]:
        above: str | None = None
        for text in texts:
            key = line_key(text)
            held = by_key.get(key)
            if held:
                # One text can stand twice in a posting, a heading once and an
                # item later, so each reading is spent in order and the last stays.
                above = None
                yield held.popleft() if len(held) > 1 else held[0]
                continue
            if above is not None and key in above:
                yield "wrapped"
                continue
            source = next(
                ((whole, kind) for whole, kind in read if key in whole), None
            ) if len(key) >= _MIN_PIECE else None
            above = source[0] if source is not None else None
            if _TYPED_BULLET.match(text):
                yield "item"
            else:
                yield source[1] if source is not None else "paragraph"

    labelled = []
    for section in sections:
        titles = by_key.get(line_key(section.title))
        if titles and len(titles) > 1 and "heading" in titles:
            # The title's own line is read too, and is not in the content: left
            # in, a list item in the same words would take its reading.
            titles.remove("heading")
        texts = [text for line in section.content.split("\n") if (text := line.strip(_TRIMMED))]
        kinds = _settled(list(kinds_of(texts)))
        if not has_blocks:
            if not {"heading", "item"} & set(kinds):
                labelled.append(section)
                continue
            kinds = _with_fragment_lists(texts, kinds)
        labelled.append(replace(section, lines=tuple(kinds)))
    return labelled
