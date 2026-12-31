"""Atlassian: its own careers page, from the data the page ships.

    GET https://www.atlassian.com/company/careers/all-jobs
    GET https://www.atlassian.com/company/careers/details/{id}

The page carries its composition (`extract.composition`). Its `careersGallery`
component holds every open posting at once: id, title, category and places. The
page pages and filters that list in the browser, so one response is the whole
board; the HTML renders only some of it.

Atlassian's iCIMS sitemaps (regional hosts) list only part of the board, so
they are not read. The gallery's own apply address is an iCIMS page; the
posting is linked at its page on `www.atlassian.com`, which carries the full
text and whichever way to apply is in force.

**An empty gallery is a failed read**, never an empty board: the page states no
total, so nothing separates a board that lists nothing from a list that did not
load.

**Detail.** The posting page's `bodyContent` components are the posting's text,
as rich text and with no name on any of them. The first two are the company and
the role. The pay paragraph and the pay ranges follow where a posting has them,
each opening with Atlassian's own standing words, which is how `posting_fields`
tells them from the qualifications and whatever else is left. A posting may
state its ranges inside another block, with a ranges block of "$0 - $0" or none
at all; the statement is then moved out of that block, so the pay is read.
`connectors/detail/atlassian.py` reads the named fields.

`www.atlassian.com/robots.txt` has no rule matching either route for
`User-agent: *` (allowed by absence; the `atlassian-bot` group's
`/company/careers/detail/*` is not ours and not this route), so it is not
walled.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime
from urllib.parse import quote

from tracker.connectors.extract.composition import (
    components,
    page_composition,
    parameter,
    rich_text,
    rich_text_html,
)
from tracker.connectors.listing.base import BaseAdapter, BoardProbe, TenantMap
from tracker.connectors.sdk import Capabilities, FetchRequest
from tracker.platform.util import clean_location
from tracker.schema import (
    AccessSurface,
    CompensationFacts,
    EmploymentType,
    RawJob,
    RetrievalState,
    SourceJobFacts,
    SourceLocation,
    WorkplaceType,
)

CAREERS_URL = "https://www.atlassian.com/company/careers/all-jobs"
POSTING_URL = "https://www.atlassian.com/company/careers/details/{id}"
_TENANTS = TenantMap({})
#: Description sections in the order the careers page renders them.
_SECTIONS = ("overview", "responsibilities", "qualifications", "compensation", "payRanges")
#: How the pay-range block opens: "In The United States, we have three
#: geographic pay zones. For this role, our current base pay ranges for new
#: hires in each zone are:", "In Canada, for this role, our current base pay
#: range for new hires is:".
_PAY_RANGES = re.compile(r"\s*In\b.{0,200}?\bbase pay ranges?\b.{0,20}?\bnew hires\b", re.S)
#: One line of a pay statement: "Zone A: $54/hr - $61/hr", "Canada: CA$94,500 -
#: CA$123,375". A pay zone's line is one wherever it stands; any other label's
#: only under the sentence above.
_RANGE = r"\s*:\D{0,8}\d[\d,.]*\D{0,8}?[-–—]\D{0,8}\d"
_ZONE_LINE = re.compile(r"\s*Zone [A-Z]" + _RANGE)
_PAY_LINE = re.compile(r"[^:.\d]{1,40}?" + _RANGE)
#: How the pay paragraph opens, under its own heading or none.
_PAY_PROSE = re.compile(r"\s*(?:Compensation\s*)?At Atlassian, we strive to design equitable")
_REMOTE = "remote"


def parse_location(raw: str) -> tuple[SourceLocation | None, bool]:
    """One `"City - Country - address"` entry -> (place, remote-eligible).

    The forms: `San Francisco - United States -  San
    Francisco, California 94104 United States` (an office), `Remote - UK -
    Remote` (remote within a country), `Remote - Remote` (remote, no place),
    `Mountain View - United States or Remote - ...` (an office OR remote),
    `Canada -     Canada` (a country only). The third part is a typed street
    address and is never the label: a label is a PLACE.
    """
    parts = [p.strip() for p in raw.split(" - ")]
    parts = [p for p in parts if p]
    if not parts:
        return None, False
    remote = False
    city = parts[0]
    country = parts[1] if len(parts) > 1 else None
    if country and country.lower().endswith(" or remote"):
        country, remote = country[: -len(" or remote")].strip(), True
    if city.lower() == _REMOTE:
        remote = True
        if country is None or country.lower() == _REMOTE:
            return None, True
        label = clean_location(country)
        return (SourceLocation(label=label, country=country) if label else None), True
    if country is None or country.lower() == _REMOTE:
        label = clean_location(city)
        return (SourceLocation(label=label, country=city) if label else None), remote or country is not None
    if city == country:
        label = clean_location(country)
        return (SourceLocation(label=label, country=country) if label else None), remote
    label = clean_location(f"{city}, {country}")
    return (SourceLocation(label=label, country=country, locality=city) if label else None), remote


def gallery_rows(page: str) -> list | None:
    """The rows of the page's job gallery, or None if it carries no gallery."""
    for gallery in components(page_composition(page), "careersGallery"):
        rows = parameter(gallery, "data")
        if isinstance(rows, list):
            return rows
    return None


def count_postings(page: str) -> int | None:
    """Listed postings in the careers page (the probe's count)."""
    rows = gallery_rows(page)
    return len(rows) if rows is not None else None


def _states_amount(words: str) -> bool:
    """Whether a pay statement holds a figure: "$0 - $0" is a blank form."""
    return re.search(r"[1-9]", words) is not None


def _split_pay(body: Mapping) -> tuple[dict, dict] | None:
    """`body` without the pay statement written inside it, and that statement;
    None where it holds none."""
    content = body.get("content")
    pay: list[object] = []
    rest: list[object] = []
    under_sentence = False
    for node in content if isinstance(content, list) else []:
        words = rich_text(node)
        if _PAY_RANGES.match(words):
            under_sentence = True
            pay.append(node)
        elif _ZONE_LINE.match(words) or (under_sentence and _PAY_LINE.match(words)):
            pay.append(node)
        else:
            under_sentence = under_sentence and not words.strip()
            rest.append(node)
    if not _states_amount("".join(map(rich_text, pay))):
        return None
    return {**body, "content": rest}, {**body, "content": pay}


def posting_fields(page: str) -> dict[str, str]:
    """A posting page's text by field, as HTML; empty where it carries none.

    The pay paragraph also opens some postings' qualifications, whose block is
    the last. So a block that opens with it is the pay paragraph only when
    another block follows."""
    blocks = [
        body for block in components(page_composition(page), "bodyContent")
        if isinstance(body := parameter(block, "body"), Mapping) and rich_text(body).strip()
    ]
    fields: dict[str, list[Mapping]] = {}
    lead = ["overview", "responsibilities"]
    for i, body in enumerate(blocks):
        words = rich_text(body)
        if _PAY_RANGES.match(words):
            name = "payRanges"
        elif lead:
            name = lead.pop(0)
        elif "compensation" not in fields and i < len(blocks) - 1 and _PAY_PROSE.match(words):
            name = "compensation"
        else:
            name = "qualifications"
        fields.setdefault(name, []).append(body)
    # A blank form beside a real statement says nothing. Where every ranges
    # block is blank, or there is none, the statements are inside the others.
    stated = [body for body in fields.get("payRanges", []) if _states_amount(rich_text(body))]
    if not stated:
        for bodies in fields.values():
            for k, body in enumerate(bodies):
                if (split := _split_pay(body)) is not None:
                    bodies[k], pay = split
                    stated.append(pay)
    if stated:
        fields["payRanges"] = stated
    html = {name: "".join(map(rich_text_html, bodies)) for name, bodies in fields.items()}
    return {name: text for name, text in html.items() if text}


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


class AtlassianAdapter(BaseAdapter):
    name = "atlassian"
    posted_date = "none"  # neither page states a date
    detail = "per_posting"  # `hydrate` reads each kept posting's text
    text_from_posting = True  # from its req_id alone
    #: The page states no total; the one response is the listing.
    declares_total = False
    board_probe = BoardProbe(
        jobs_url=CAREERS_URL,
        tenants=_TENANTS,
        # One company, one fixed route: the token names nothing, so the route
        # is built without it (the composite-token hook). The listing
        # states no tenant name, so identity is reported `unstated`.
        tenant_url=lambda _token: CAREERS_URL,
        read_count=count_postings,
    )
    required_capabilities = Capabilities(stream=False, post=False, impersonate=False, render=False)

    async def fetch(self) -> AsyncIterator[RawJob]:
        resp = await self.context.fetch(FetchRequest(url=CAREERS_URL, source_key=self.company))
        if resp.status != 200:
            self.drift.invalidate_listing("careers page failed", status=resp.status)
            return
        rows = gallery_rows(resp.text())
        if rows is None:
            self.drift.invalidate_listing("careers page carries no job gallery")
            return
        self.drift.require(len(rows) > 0, "empty job list")

        seen: dict[str, Mapping] = {}
        for entry in rows:
            row = entry.get("fields") if isinstance(entry, Mapping) else None
            if not isinstance(row, Mapping):
                self.drift.drop_record("gallery entry is not a posting")
                continue
            req_id, title = _text(row.get("id")), _text(row.get("title"))
            if not req_id or not title:
                self.drift.drop_record("listing missing id/title", keys=list(row)[:8])
                continue
            if req_id in seen:
                # A repeat that DIFFERS is worth knowing about; neither is a loss.
                if seen[req_id] != row:
                    self.drift.note("listing repeats an id with different content", req=req_id)
                continue
            seen[req_id] = row
            yield self._job(req_id, title, row)

    def _job(self, req_id: str, title: str, row: Mapping) -> RawJob:
        places: list[SourceLocation] = []
        remote_entries = 0
        raw_locations = row.get("locations")
        if not isinstance(raw_locations, list):
            raw_locations = []
        for raw in raw_locations:
            place, remote = parse_location(str(raw))
            remote_entries += remote
            if place is not None and all(place.label != known.label for known in places):
                places.append(SourceLocation(
                    label=place.label, country=place.country, locality=place.locality,
                    is_primary=not places,
                ))
        kind = _text(row.get("type")) or None
        return RawJob(
            company=self.company,
            req_id=req_id,
            title=title,
            url=POSTING_URL.format(id=quote(req_id, safe="")),
            locations=[p.label for p in places],
            department=_text(row.get("category")) or None,
            description_complete=False,
            # The posting lists "Remote" as one of its locations: the employer
            # says it can be done remotely. Otherwise this payload says nothing
            # about onsite vs hybrid, so it stays unknown.
            workplace_type=WorkplaceType.REMOTE if remote_entries else WorkplaceType.UNKNOWN,
            source_facts=SourceJobFacts(
                provider=self.name,
                access_surface=AccessSurface.HTML,
                tenant_identity="atlassian",
                posting_id=req_id,
                employment_type_raw=kind,
                employment_type_normalized=(
                    EmploymentType.FULL_TIME if (kind or "").lower().replace("-", " ") == "full time"
                    else EmploymentType.UNKNOWN
                ),
                locations=places,
                # Pay arrives as prose on the posting page; the detail parser
                # reads the band from there, so nothing is asserted here.
                compensation=CompensationFacts(state=RetrievalState.NOT_REQUESTED),
                observed_at=datetime.now(UTC),
            ),
        )

    async def hydrate(self, job: RawJob) -> None:
        # By id, never by `job.url`: a stored posting may hold an address on
        # another host.
        url = POSTING_URL.format(id=quote(job.req_id, safe=""))
        resp = await self.context.fetch(FetchRequest(url=url, source_key=self.company))
        if resp.status != 200:
            self.drift.note("posting page failed", req=job.req_id, status=resp.status)
            return
        fields = posting_fields(resp.text())
        if not fields:
            self.drift.note("posting page carries no text", req=job.req_id)
            return
        job.description_html = "".join(fields[name] for name in _SECTIONS if name in fields)
        job.description_complete = True
        # `detail/atlassian.py` builds sections from the fields and reads the
        # band from `payRanges` alone.
        job.detail_payload = fields
