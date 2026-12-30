"""The words of a CV an assistant put on a role, to check a quote against.

Read only for that check, from the file's bytes, and never kept. A PDF gives
its text a page at a time, so a quote found names its page; a Word file and
plain text are one run of words with no pages. Any other kind, a scan, and a
file that is broken, locked, too long or too slow to read give None: the file
could not be read, which is never an error and never a passed check.
"""

from __future__ import annotations

import asyncio
import io
import logging
import time
import zipfile
from typing import NamedTuple
from xml.parsers import expat

logger = logging.getLogger(__name__)

_PDF = "application/pdf"
_WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
#: A CV is a few pages. A longer file is not one, and is not read.
MAX_PAGES = 20
#: The most the words of a Word file may unpack to: a small archive can hold a huge one.
MAX_XML_BYTES = 8 * 1024 * 1024
#: Longer than any CV takes. The check runs while the assistant waits.
MAX_SECONDS = 10.0


class DocumentText(NamedTuple):
    pages: tuple[str, ...]
    #: False when the kind of file has no pages to name.
    paged: bool


def _pdf(content: bytes, deadline: float) -> DocumentText | None:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    if len(reader.pages) > MAX_PAGES:
        return None
    pages = []
    for page in reader.pages:
        if time.monotonic() > deadline:
            return None
        pages.append(page.extract_text())
    return DocumentText(tuple(pages), paged=True)


def _word(content: bytes) -> DocumentText | None:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        with archive.open("word/document.xml") as body:
            xml = body.read(MAX_XML_BYTES + 1)
    if len(xml) > MAX_XML_BYTES:
        return None
    words: list[str] = []
    inside = False

    def refuse(*_: object) -> None:
        raise ValueError("a Word file declares no document type")

    def start(tag: str, _: object) -> None:
        nonlocal inside
        inside = tag.endswith("}t")

    def end(tag: str) -> None:
        nonlocal inside
        inside = False
        if tag.endswith("}t"):
            # A run ends where its element does, so words of two paragraphs never join.
            words.append(" ")

    def text(data: str) -> None:
        if inside:
            words.append(data)

    parser = expat.ParserCreate(namespace_separator="}")
    # Entities are declared there, and could unpack to far more than the file
    # holds. The parser sees the declaration in every encoding it reads.
    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, text
    parser.Parse(xml, True)
    return DocumentText(("".join(words),), paged=False)


def _read(content: bytes, media_type: str, deadline: float) -> DocumentText | None:
    try:
        if media_type == _PDF:
            text = _pdf(content, deadline)
        elif media_type == _WORD:
            text = _word(content)
        elif media_type.startswith("text/"):
            text = DocumentText((content.decode("utf-8", errors="replace"),), paged=False)
        else:
            return None
    except Exception as error:  # a file's own faults take many shapes, and none may stop the notes
        logger.info("a role's document could not be read: %s", type(error).__name__)
        return None
    # A scan has pages and no words on them.
    return text if text is not None and any(page.strip() for page in text.pages) else None


async def read_text(content: bytes, media_type: str) -> DocumentText | None:
    """The document's words, or None when they could not be read."""
    deadline = time.monotonic() + MAX_SECONDS
    try:
        return await asyncio.wait_for(asyncio.to_thread(_read, content, media_type, deadline), MAX_SECONDS + 1)
    except TimeoutError:
        logger.info("a role's document took too long to read")
        return None
