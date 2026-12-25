"""The made-up person's CVs and cover letters, as files of every kind the app keeps.

One text, several file formats: a document is a list of styled lines, and each
writer below turns it into a real file that Preview, Word or a text editor
opens. The bytes depend only on the text, so the same scenario always attaches
the same file.

The person and every employer in these files are invented. Addresses use the
domains reserved for examples.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from xml.sax.saxutils import escape

PERSON = "Robin Castellan"
EMAIL = "robin.castellan@example.com"

Style = Literal["name", "contact", "heading", "role", "text", "bullet"]
Line = tuple[Style, str]


@dataclass(frozen=True)
class File:
    """A document as the person would pick it in the file dialog."""

    name: str
    content: bytes


# --------------------------------------------------------------------------- #
# What the documents say
# --------------------------------------------------------------------------- #

def cv(headline: str, *, focus: Sequence[str] = (), long: bool = False) -> list[Line]:
    """The person's CV under one headline. `focus` leads the summary, the way a
    CV tailored to a role does; `long` keeps every job, for a second page."""
    lines: list[Line] = [
        ("name", PERSON),
        ("contact", f"{headline}  |  San Francisco, CA  |  {EMAIL}  |  +1 555 0142"),
        ("heading", "Summary"),
        ("text", "Engineer and team lead with eleven years on systems that move money, messages and models. "
                 "I like problems where the hard part is agreeing on what the system should promise, and then "
                 "keeping the promise while it grows."),
        *[("bullet", item) for item in focus],
        ("heading", "Experience"),
        ("role", "Staff Software Engineer, Northwind Ledger  |  2021 to present"),
        ("bullet", "Led nine engineers through the move from a single ledger to regional ledgers, with no "
                   "reconciliation break across 31 daily closes."),
        ("bullet", "Cut the 99th percentile of the posting path from 840 ms to 210 ms by batching fsyncs and "
                   "moving fee lookups out of the transaction."),
        ("bullet", "Wrote the incident review format the company now uses; repeat incidents fell by half in a year."),
        ("role", "Senior Software Engineer, Contoso Courier  |  2017 to 2021"),
        ("bullet", "Owned the event pipeline behind delivery estimates: 4 billion events a day, 12 consumers."),
        ("bullet", "Ran the migration from nightly batch to streaming features, in shadow for six weeks before cutover."),
        ("role", "Software Engineer, Fabrikam Atlas  |  2014 to 2017"),
        ("bullet", "Built the tile renderer and the review tool cartographers used to correct it."),
    ]
    if long:
        lines += [
            ("bullet", "Took over the on-call rota at eight engineers and brought pages per week from 41 to 6."),
            ("role", "Software Engineer, Tailspin Metrics  |  2012 to 2014"),
            ("bullet", "Second engineer. Wrote the ingestion service, the first dashboard and most of the bugs in both."),
            ("bullet", "Interviewed the first twelve engineers and wrote the exercise they were given."),
            ("role", "Research Assistant, University of Example  |  2011 to 2012"),
            ("bullet", "Measured cache behaviour of column stores on spinning disks; two workshop papers."),
            ("heading", "Selected talks and writing"),
            ("bullet", "What a ledger promises, and what it cannot. Example Systems Day, 2024."),
            ("bullet", "Six weeks in shadow: moving a pipeline without anyone noticing. Company blog, 2020."),
            ("bullet", "The rota is a design document. Example SRE meetup, 2019."),
            ("heading", "Open source"),
            ("bullet", "Maintainer of a small write-ahead-log inspector used by three database teams."),
            ("bullet", "Contributor to a property-testing library: shrinking for recursive generators."),
        ]
    lines += [
        ("heading", "Education"),
        ("text", "BSc Computer Science, University of Example, 2012"),
        ("heading", "Skills"),
        ("text", "Python, Go, Rust, PostgreSQL, Kafka, Kubernetes, AWS, Terraform, distributed systems, mentoring"),
    ]
    return lines


def letter(employer: str, title: str, why: str) -> list[Line]:
    """A cover letter: one reason for the employer, one story, one ask."""
    return [
        ("name", PERSON),
        ("contact", EMAIL),
        ("text", f"To the {employer} hiring team,"),
        ("text", f"I am applying for the {title} role. {why}"),
        ("text", "At Northwind Ledger I led the split of one ledger into five regional ones. The code was the "
                 "small part. The work was finding the eleven places where two teams believed different things "
                 "about what a posted entry meant, and settling each before it reached a customer."),
        ("text", "I would bring the same habit here: write down what the system promises, test the promise, and "
                 "keep the people who depend on it close. I would welcome an hour with the team to hear where "
                 "that would help most."),
        ("text", "Kind regards,"),
        ("text", PERSON),
    ]


# --------------------------------------------------------------------------- #
# File formats
# --------------------------------------------------------------------------- #

#: Advance widths of Helvetica's printable ASCII, in thousandths of the font size.
_WIDTHS = dict(zip(
    map(chr, range(32, 127)),
    (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
     556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
     556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
     556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
     500, 500, 500, 334, 260, 334, 584), strict=True))

#: Font, size, space above and left indent of each style, in points.
_LOOK: dict[Style, tuple[str, float, float, float]] = {
    "name": ("F2", 20, 0, 0),
    "contact": ("F1", 9.5, 4, 0),
    "heading": ("F2", 12, 16, 0),
    "role": ("F2", 10.5, 9, 0),
    "text": ("F1", 10.5, 8, 0),
    "bullet": ("F1", 10.5, 4, 14),
}
_PAGE_WIDTH, _PAGE_HEIGHT, _MARGIN = 612, 792, 60


def _wrap(text: str, size: float, width: float) -> list[str]:
    lines, current, used = [], "", 0.0
    for word in text.split(" "):
        needed = sum(_WIDTHS.get(ch, 556) for ch in word) * size / 1000
        gap = _WIDTHS[" "] * size / 1000 if current else 0
        if current and used + gap + needed > width:
            lines.append(current)
            current, used, gap = "", 0.0, 0
        current = f"{current} {word}" if current else word
        used += gap + needed
    return [*lines, current]


def pdf(lines: Sequence[Line]) -> bytes:
    """A US Letter PDF in Helvetica. No lines gives one blank page, the file a
    print dialog makes of an empty document."""
    pages: list[list[str]] = [[]]
    y = float(_PAGE_HEIGHT - _MARGIN)
    for style, text in lines:
        font, size, above, indent = _LOOK[style]
        leading = size * 1.35
        y -= above
        for number, piece in enumerate(_wrap(text, size, _PAGE_WIDTH - 2 * _MARGIN - indent)):
            if y - leading < _MARGIN:
                pages.append([])
                y = float(_PAGE_HEIGHT - _MARGIN)
            y -= leading
            if style == "bullet" and number == 0:
                pages[-1].append(f"BT /F1 {size} Tf {_MARGIN} {y:.1f} Td (\\225) Tj ET")
            shown = piece.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            pages[-1].append(f"BT /{font} {size} Tf {_MARGIN + indent} {y:.1f} Td ({shown}) Tj ET")

    # Objects 1 to 4 are the catalogue, the page tree and the two fonts; each
    # page is then its page object followed by its content.
    kids = " ".join(f"{5 + 2 * n} 0 R" for n in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    for number, page in enumerate(pages):
        content = "\n".join(page).encode("cp1252", "replace")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_WIDTH} {_PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {6 + 2 * number} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    table = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table))
    return out.getvalue()


def _zip(files: dict[str, str], *, stored_first: bool = False) -> bytes:
    """A zip whose bytes depend only on its files: every entry carries the same date."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for index, (name, text) in enumerate(files.items()):
            entry = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_STORED if stored_first and index == 0 else zipfile.ZIP_DEFLATED
            archive.writestr(entry, text)
    return buffer.getvalue()


def docx(lines: Sequence[Line]) -> bytes:
    def paragraph(style: Style, text: str) -> str:
        _, size, above, indent = _LOOK[style]
        bold = "<w:b/>" if _LOOK[style][0] == "F2" else ""
        shown = f"\u2022  {text}" if style == "bullet" else text
        return (
            f'<w:p><w:pPr><w:spacing w:before="{int(above * 20)}"/><w:ind w:left="{int(indent * 20)}"/></w:pPr>'
            f'<w:r><w:rPr>{bold}<w:sz w:val="{int(size * 2)}"/></w:rPr>'
            f'<w:t xml:space="preserve">{escape(shown)}</w:t></w:r></w:p>'
        )

    word = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
    packages = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    return _zip({
        "[Content_Types].xml": (
            f'{head}<Types xmlns="{packages}/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/word/document.xml" ContentType="{word}"/></Types>'
        ),
        "_rels/.rels": (
            f'{head}<Relationships xmlns="{packages}/relationships">'
            f'<Relationship Id="rId1" Type="{office}" Target="word/document.xml"/></Relationships>'
        ),
        "word/document.xml": (
            f'{head}<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(paragraph(style, text) for style, text in lines)
            + "</w:body></w:document>"
        ),
    })


def odt(lines: Sequence[Line]) -> bytes:
    media = "application/vnd.oasis.opendocument.text"
    office = "urn:oasis:names:tc:opendocument:xmlns"
    body = "".join(
        f'<text:h text:outline-level="{1 if style == "name" else 2}">{escape(text)}</text:h>'
        if style in ("name", "heading") else f"<text:p>{escape(text)}</text:p>"
        for style, text in lines
    )
    return _zip({
        # The format's own rule: the media type comes first and is not compressed.
        "mimetype": media,
        "META-INF/manifest.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="{office}:manifest:1.0">'
            f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{media}"/>'
            '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>'
        ),
        "content.xml": (
            f'<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="{office}:office:1.0" '
            f'xmlns:text="{office}:text:1.0" office:version="1.2"><office:body><office:text>{body}'
            "</office:text></office:body></office:document-content>"
        ),
    }, stored_first=True)


def rtf(lines: Sequence[Line]) -> bytes:
    def words(text: str) -> str:
        escaped = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
        return "".join(ch if ord(ch) < 128 else f"\\u{ord(ch)}?" for ch in escaped)

    paragraphs = []
    for style, text in lines:
        font, size, above, _ = _LOOK[style]
        weight = "\\b" if font == "F2" else "\\b0"
        bullet = "\\bullet  " if style == "bullet" else ""
        paragraphs.append(f"\\pard\\sb{int(above * 20)}{weight}\\fs{int(size * 2)} {bullet}{words(text)}\\par")
    return ("{\\rtf1\\ansi{\\fonttbl{\\f0 Helvetica;}}\\f0\n" + "\n".join(paragraphs) + "\n}").encode("ascii")


def markdown(lines: Sequence[Line]) -> bytes:
    marks: dict[Style, str] = {"name": "# ", "heading": "## ", "role": "### ", "bullet": "- "}
    return ("\n\n".join(marks.get(style, "") + text for style, text in lines) + "\n").encode()


def plain(lines: Sequence[Line]) -> bytes:
    return ("\n\n".join(("  * " if style == "bullet" else "") + text for style, text in lines) + "\n").encode()
