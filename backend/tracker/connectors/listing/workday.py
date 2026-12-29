"""Generic Workday CXS adapter — one class, many tenants.

Workday's public "candidate experience" (CXS) API is multi-tenant: every company
on Workday exposes the same shape under its own host + site id, so a single
adapter parameterized by (host, site) serves all of them, any Workday company
by config alone.

    POST https://{host}/wday/cxs/{tenant}/{site}/jobs
        body {"appliedFacets": {}, "limit": 20, "offset": N, "searchText": "..."}
        -> {"total": int, "jobPostings": [{title, externalPath, locationsText,
                                            postedOn, bulletFields:[reqId]}]}
    GET  https://{host}/wday/cxs/{tenant}/{site}{externalPath}
        -> {"jobPostingInfo": {jobDescription(html), location, startDate,
                               timeType, jobReqId, externalUrl, ...}}

The list omits the description, so `hydrate()` fetches per kept job (Netflix/Google
pattern). Workday caps `limit` at 20 and has no stable, tenant-portable location
facet (facet ids are opaque GUIDs that drift), so we narrow the same way the
Google adapter does: issue one `searchText` query per configured location term
and let `config.LOCATION_GROUPS` substring-match the exact metros downstream.
Facets served by a capped query can uncover more postings for that same term.

Resolution mirrors Greenhouse/Ashby: a DB-registered company passes its host+site
in `board_token` ("{host}|{site}"); a built-in falls back to `WORKDAY_TENANTS`.
The CXS tenant is the host's first label (`nvidia.wd5.myworkdayjobs.com`), except
on Workday's shared `wd{N}.myworkdaysite.com` hosts, where the host names no
tenant and the token names it: "{host}|{site}|{tenant}".
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import NamedTuple

from tracker.connectors.listing.base import BaseAdapter, BoardProbe, TenantMap, country_manifest
from tracker.connectors.recipes.outcome import loss_is_negligible
from tracker.platform.paging import StopReason, expand_saturated
from tracker.platform.util import clean_location, parse_datetime
from tracker.schema import RawJob, WorkplaceType

logger = logging.getLogger(__name__)

_PAGE = 20
# CXS can repeat postings beyond its result window.
_WINDOW = 2000
_MAX_FACET_DEPTH = 2
_MAX_FACET_VALUES = 16
# Leave the ordinary location reads their full allowance. All refinements on a
# source share one additional request budget, with retries paced separately.
_MAX_FACET_REQUESTS = 125

# Built-in Workday companies: slug -> "{host}|{site}". `tenant` (the CXS path
# segment) is the host's first label. A DB-added company overrides via
# board_token "{host}|{site}" without a code change.
WORKDAY_TENANTS: dict[str, str] = {
    "nvidia": "nvidia.wd5.myworkdayjobs.com|NVIDIAExternalCareerSite",
}
_TENANTS = TenantMap(WORKDAY_TENANTS)

# Location-group slug -> source-side `searchText` terms. Generic place names, not
# tenant-specific; the downstream substring matcher validates the real metro.
# Country display names for the whole planet, then hand-verified overrides.
# Workday's location term is free text per tenant; smoke covers the live half.
WORKDAY_LOCATION_QUERIES: dict[str, list[str]] = {
    **country_manifest(lambda c: c.query_name),
    "silicon_valley": ["Santa Clara", "Sunnyvale", "San Francisco", "San Jose"],
    "united_states": ["United States"],  # broad free-text; validate per tenant in smoke
    "uk": ["United Kingdom", "London"],
    "singapore": ["Singapore"],
}


class WorkdayBoard(NamedTuple):
    """One tenant's board: every Workday URL we build comes from here."""

    host: str
    tenant: str
    site: str

    @property
    def cxs(self) -> str:
        return f"https://{self.host}/wday/cxs/{self.tenant}/{self.site}"

    def posting_url(self, external_path: str) -> str:
        """The human posting page (`jobPostingInfo.externalUrl`'s shape).

        On a shared `myworkdaysite.com` host the site is not at the root:
        `/recruiting/{tenant}/{site}/job/...` (`/{site}/job/...` answers 500
        there).
        """
        if self.host.endswith(".myworkdaysite.com"):
            return f"https://{self.host}/recruiting/{self.tenant}/{self.site}{external_path}"
        return f"https://{self.host}/{self.site}{external_path}"


def parse_board(token: str) -> WorkdayBoard:
    """`host|site`, or `host|site|tenant` when the host does not name the tenant."""
    parts = token.split("|")
    if len(parts) not in (2, 3) or not all(part.strip() for part in parts):
        raise ValueError(
            f"workday board_token must be 'host|site' or 'host|site|tenant', got {token!r}"
        )
    host, site = parts[0].strip(), parts[1].strip()
    tenant = parts[2].strip() if len(parts) == 3 else host.split(".", 1)[0]
    return WorkdayBoard(host, tenant, site)


#: A listing row that COUNTS its places instead of naming them ("2 Locations").
#: No location group can match it, and locations fail closed, so without its
#: page such a row is collected and shown to nobody.
COUNT_ONLY_LOCATION = re.compile(r"\d+ Locations?")


def posting_key(item: dict) -> str:
    """A listing row's requisition id: the bare `bulletFields` entry the
    `externalPath` ends with, else the first bare entry holding a digit, else
    the id after the last "_" in `externalPath`, else the first bare entry,
    else "".

    A bullet is not always the id. A tenant can badge featured postings
    (`["Spotlight Job", "JR0287131"]`); keyed by the badge, every badged row
    would collapse into one and the term would read as short of its total. An
    id never holds whitespace, a badge often does. A ONE-word badge ("Remote",
    "Hybrid", "New") holds no whitespace either: an id holds a digit, a badge
    does not, and the path names the id.
    """
    bullets = item.get("bulletFields")
    bare = [
        text for bullet in (bullets if isinstance(bullets, list) else [])
        if (text := str(bullet).strip() if bullet is not None else "") and not re.search(r"\s", text)
    ]
    path = str(item.get("externalPath") or "")
    path_id = path.rsplit("_", 1)[-1] if path else ""
    for text in bare:
        if path_id and (path_id.startswith(text) or text.startswith(path_id)):
            return text
    for text in bare:
        if any(ch.isdigit() for ch in text):
            return text
    return path_id or (bare[0] if bare else "")


def detail_places(info: dict) -> list[str]:
    """Every place a CXS detail answer names: `location`, then
    `additionalLocations`, cleaned and de-duplicated in that order."""
    places: list[str] = []
    for raw in [info.get("location"), *(info.get("additionalLocations") or [])]:
        place = clean_location(raw) if isinstance(raw, str) else None
        if place and place not in places:
            places.append(place)
    return places


def cxs_jobs_url(token: str) -> str:
    """The CXS jobs route for a token — the one the adapter posts.

    Module-level so `BoardProbe` and `_resolve` cannot describe different
    routes: a probe that checks a route the adapter does not fetch verifies
    nothing.
    """
    return parse_board(token).cxs + "/jobs"


def declared_total(body: str) -> int | None:
    """`total` off a CXS page: the board's own count of its postings."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return _total(data) if isinstance(data, dict) and isinstance(data.get("jobPostings"), list) else None


def _total(data: dict) -> int | None:
    total = data.get("total")
    return total if type(total) is int and total >= 0 else None


class _Page(NamedTuple):
    total: int | None
    postings: list[object]
    facets: object


class _Query(NamedTuple):
    term: str
    facets: tuple[tuple[str, str], ...] = ()


@dataclass
class _QueryRead:
    ids: set[str] = field(default_factory=set)
    short_page: bool = False
    repeated_page: bool = False
    request_failed: bool = False
    missing: int = 0

    def lost_rows(self, total: int | None) -> bool:
        """Whether its pages left out more than a posting or two taken down
        while they were read, which `close_listing` counts and forgives."""
        return self.repeated_page or (self.short_page and not loss_is_negligible(self.missing, total or 0))


def _facet_dimensions(facets: object) -> Iterator[tuple[str, dict[str, int]]]:
    pending = list(facets) if isinstance(facets, list) else []
    while pending:
        facet = pending.pop()
        if not isinstance(facet, dict) or not isinstance(values := facet.get("values"), list):
            continue
        name = facet.get("facetParameter")
        if not isinstance(name, str) or not name or name.casefold() == "distance":
            continue
        counts: dict[str, int] = {}
        for value in values:
            if not isinstance(value, dict):
                continue
            if "facetParameter" in value:
                pending.append(value)
                continue
            key, count = value.get("id"), value.get("count")
            if isinstance(key, str) and key and type(count) is int and count > 0:
                counts[key] = max(counts.get(key, 0), count)
        if len(counts) >= 2:
            yield name, counts


def _refine(query: _Query, facets: object) -> list[_Query]:
    if len(query.facets) >= _MAX_FACET_DEPTH:
        return []
    applied = dict(query.facets)
    choices = [(name, counts) for name, counts in _facet_dimensions(facets) if name not in applied]
    if not choices:
        return []

    def cost(choice: tuple[str, dict[str, int]]) -> tuple[bool, bool, int, int, int, str]:
        name, counts = choice
        largest = max(counts.values())
        # Counts can overlap or omit uncategorized jobs. They rank searches
        # for discovery, but cannot prove how many distinct postings they cover.
        return (sum(counts.values()) < _WINDOW, len(counts) > _MAX_FACET_VALUES,
                largest, len(counts), -sum(counts.values()), name)

    name, counts = min(choices, key=cost)
    # Finish the values likely to fit before spending the budget on a capped one.
    values = sorted(counts, key=lambda value: (counts[value] >= _WINDOW, -counts[value], value))
    return [_Query(query.term, (*query.facets, (name, value))) for value in values[:_MAX_FACET_VALUES]]


def _covers(children: list[_Query], facets: object, total: int, requests_left: int) -> bool:
    """Whether the facet counts say `children` can list a whole search in the
    requests left. Counts can be wrong, so the reader still compares what it got."""
    if not children:
        return False
    name = children[0].facets[-1][0]
    return any(
        len(counts) == len(children)
        and sum(counts.values()) >= total
        and sum(-(-count // _PAGE) for count in counts.values()) <= requests_left
        for found, counts in _facet_dimensions(facets) if found == name
    )


class WorkdayAdapter(BaseAdapter):
    recovered_by_facets = False
    name = "workday"
    posted_date = "published"  # the detail's `startDate`, else `postedOn`
    listing_scope = "windowed"  # refine capped location terms with their own facets
    detail = "per_posting"  # `hydrate` reads each kept posting's text
    text_from_posting = True  # its `detail_payload` rebuilt from the posting url
    location_queries = WORKDAY_LOCATION_QUERIES
    #: `total` sizes each term below the window.
    declares_total = True
    board_probe = BoardProbe(
        jobs_url="https://{token}/wday/cxs/jobs",  # unused: `tenant_url` builds the real one
        tenants=_TENANTS,
        tenant_url=cxs_jobs_url,
        # The route answers 400 to a GET, so the checker
        # asks the way the adapter does, for the smallest page Workday serves.
        method="POST",
        probe_body={"limit": 1, "offset": 0, "searchText": ""},
        read_count=declared_total,
        # One posting was requested, so the count proves the board SERVES roles;
        # `total` is the board's own size, which is why it is still read.
        counts_whole_board=True,
    )

    def _resolve(self) -> WorkdayBoard:
        token = _TENANTS.resolve(self.company, self.board_token)
        if "|" not in token and not self.board_token:
            # No token and no module-map entry: the slug fallback is not a host.
            raise ValueError(f"no Workday host/site configured for '{self.company}'")
        return parse_board(token)

    def pacing_scope(self) -> str:
        try:
            host = self._resolve().host
        except ValueError:
            return super().pacing_scope()
        return f"{self.name}:{host.lower()}"

    async def fetch(self) -> AsyncIterator[RawJob]:
        board = self._resolve()
        jobs_url = board.cxs + "/jobs"
        facet_requests_left = _MAX_FACET_REQUESTS
        failed_reads = 0

        async def read(query: _Query, offset: int) -> _Page | None:
            nonlocal facet_requests_left, failed_reads
            if query.facets:
                if facet_requests_left == 0:
                    return None
                facet_requests_left -= 1
            page = await self._read_listing_page(jobs_url, query, offset)
            failed_reads += page is None
            return page

        async def fetch_term(term: str, seen: set[str]) -> AsyncIterator[RawJob]:
            root = _Query(term)
            parent_ids: set[str] = set()
            facet_ids: set[str] = set()
            read_ids: set[str] = set()
            pending = [root]
            saturated = False
            shortcut: _Page | None = None
            failed_before = failed_reads

            async def rows(query: _Query, first: _Page, result: _QueryRead, *, head_only: bool = False) -> AsyncIterator[RawJob]:
                async for item in self._query_rows(query, first, read, result, head_only=head_only):
                    job = self._to_rawjob(item, board)
                    if job is None or job.req_id in seen:
                        continue
                    seen.add(job.req_id)
                    self.keep_held_places(job)
                    if COUNT_ONLY_LOCATION.fullmatch(str(item.get("locationsText") or "").strip()):
                        await self.place_from_page(job, partial(self._read_places, board=board))
                    yield job
                read_ids.update(result.ids)

            while pending:
                query = pending.pop()
                first = await read(query, 0)
                if first is None:
                    continue
                preferred = []
                if query == root:
                    saturated = first.total is not None and first.total >= _WINDOW
                    if saturated:
                        self.truncated = True
                    elif self.prefer_recovery_facets and not self._discovery and (first.total or 0) > _PAGE:
                        children = _refine(query, first.facets)
                        if _covers(children, first.facets, first.total or 0, facet_requests_left):
                            preferred, shortcut = children, first
                            self.drift.invalidate_listing("reading the listing through its facets", term=term)

                result = _QueryRead()
                async for job in rows(query, first, result, head_only=bool(preferred)):
                    yield job

                children = preferred or [query]
                if not (preferred or self._discovery or result.request_failed) and facet_requests_left:
                    if result.lost_rows(first.total) and not saturated:
                        fallback = _refine(query, first.facets)
                        if fallback:
                            self.drift.invalidate_listing("recovering a short jobs search with facets", term=term)
                            children = fallback
                    else:
                        async def total(_: _Query, declared: int | None = first.total) -> int | None:
                            return declared

                        children = await expand_saturated(
                            [query], declared_total=total, refine=partial(_refine, facets=first.facets),
                            window=_WINDOW,
                        )
                if query == root:
                    parent_ids = result.ids
                elif children == [query]:
                    facet_ids.update(result.ids)
                if children != [query]:
                    pending.extend(reversed(children))
            if shortcut is not None and failed_reads == failed_before and len(read_ids) < (shortcut.total or 0):
                # The facets left out postings the search itself counts. After a
                # failed request the rest waits for the next scan.
                whole = _QueryRead()
                async for job in rows(root, shortcut, whole):
                    yield job
                parent_ids = whole.ids
            if facet_ids:
                self.recovered_by_facets |= bool(facet_ids - parent_ids)
                if parent_ids and not self.prefer_recovery_facets:
                    self._audit_partition(term, parent_ids, facet_ids)

        async for job in self.scan_location_queries(self.planned_location_terms(), fetch_term):
            yield job

    async def _read_listing_page(self, jobs_url: str, query: _Query, offset: int) -> _Page | None:
        body = {
            "appliedFacets": {name: [value] for name, value in query.facets},
            "limit": _PAGE, "offset": offset, "searchText": query.term,
        }
        context = {"term": query.term, "facets": query.facets, "offset": offset}
        response = await self.post(jobs_url, json=body)
        if response.status_code != 200:
            self.drift.invalidate_listing("non-200 jobs search", status=response.status_code, **context)
            return None
        try:
            data = response.json()
        except ValueError:
            # A tenant can redirect the JSON endpoint to a maintenance page.
            self.drift.invalidate_listing("non-JSON jobs response (redirect/maintenance?)", **context)
            return None
        postings = data.get("jobPostings") if isinstance(data, dict) else None
        if not isinstance(postings, list):
            self.drift.invalidate_listing("missing 'jobPostings' array", **context)
            return None
        total = _total(data)
        if offset == 0 and total is not None and len(postings) > total:
            self.drift.invalidate_listing("first jobs page exceeds its total", total=total, **context)
        return _Page(total, postings, data.get("facets"))

    async def _query_rows(
        self,
        query: _Query,
        first: _Page,
        read: Callable[[_Query, int], Awaitable[_Page | None]],
        result: _QueryRead,
        *,
        head_only: bool = False,
    ) -> AsyncIterator[dict]:
        total = first.total
        unkeyed = 0
        page_ids: set[tuple[str, ...]] = set()
        saturated = total is not None and total >= _WINDOW
        read_stopped = False
        context = {"term": query.term, "facets": query.facets}

        async def fetch_page(index: int, stop: Callable[[], None]) -> list[object]:
            nonlocal read_stopped
            offset = index * _PAGE
            page = first if index == 0 else await read(query, offset)
            if page is None:
                read_stopped = True
                result.request_failed = True
                stop()
                return []
            keys = tuple(sorted(posting_key(item) if isinstance(item, dict) else "" for item in page.postings))
            if keys and all(keys):
                if keys in page_ids:
                    read_stopped = True
                    result.repeated_page = True
                    self.drift.invalidate_listing("repeated jobs page", offset=offset, **context)
                    stop()
                    return []
                page_ids.add(keys)
            if total is not None and not saturated and len(page.postings) < min(_PAGE, total - offset):
                result.short_page = True
            if head_only or total is None or offset + _PAGE >= min(total, _WINDOW):
                stop()
            return page.postings

        async for item in self.paged_listing(
            fetch_page,
            max_pages=(_WINDOW + _PAGE - 1) // _PAGE,
            query_key=query.term,
            declared_total=None if saturated else total,
            page_size=_PAGE,
            use_learned_budget=not query.facets and (not saturated or self._discovery),
            term=query.term,
            facets=query.facets,
        ):
            if not isinstance(item, dict):
                unkeyed += 1
                self.drift.drop_record("invalid posting row", **context)
                continue
            if key := posting_key(item):
                result.ids.add(key)
            else:
                unkeyed += 1
            yield item
        result.missing = max(0, (total or 0) - len(result.ids) - unkeyed)
        observation = self.query_observations[-1]
        if query.facets or head_only or saturated or read_stopped or total is None:
            # Only configured terms have stable keys. An inaccessible remainder
            # cannot teach a new pagination bound for them either.
            self.query_observations.pop()
        self.close_listing(
            declared=total, unique=len(result.ids) + unkeyed,
            query_cut=(head_only or saturated or read_stopped or
                       observation.stop_reason in (StopReason.CEILING, StopReason.FRONTIER)),
            term=query.term, facets=query.facets,
        )

    def _audit_partition(self, term: str, parent_ids: set[str], facet_ids: set[str]) -> None:
        # Even every reachable parent row can miss jobs without a facet beyond
        # the window. CXS supplies no independent exact count for that parent.
        if facet_ids:
            logger.info(
                "workday %s: %r facet leaves found %d additional postings and missed %d parent sightings",
                self.company, term, len(facet_ids - parent_ids), len(parent_ids - facet_ids),
            )

    async def _read_places(self, job: RawJob, board: WorkdayBoard) -> list[str] | None:
        """A count-only row's places, from its detail. The answer is kept on
        the payload and `hydrate` reuses it, so a row that turns out in scope
        costs no second request. The query term is no substitute: a row
        returned for "United States" can be placed elsewhere. Only rows the role
        gate admits are read, since a large board's count-only rows would
        overrun its time budget. None: unreadable, and the row stays as it was,
        unplaced."""
        payload = job.detail_payload if isinstance(job.detail_payload, dict) else {}
        info = await self._fetch_info(board, str(payload.get("external_path") or ""), job.req_id)
        if info is None:
            return None
        payload["info"] = info
        return detail_places(info)

    async def _fetch_info(self, board: WorkdayBoard, external_path: str, req_id: str) -> dict | None:
        if not external_path:
            return None
        resp = await self.get(board.cxs + external_path)
        if resp.status_code != 200:
            self.drift.note("non-200 job detail", status=resp.status_code, req=req_id)
            return None
        try:
            info = (resp.json() or {}).get("jobPostingInfo") or {}
        except (ValueError, json.JSONDecodeError):
            self.drift.note("non-JSON job detail (redirect/maintenance?)", req=req_id)
            return None
        return info if isinstance(info, dict) else None

    def _to_rawjob(self, item: dict, board: WorkdayBoard) -> RawJob | None:
        external_path = item.get("externalPath")
        title = item.get("title")
        req_id = posting_key(item)
        if (
            not req_id or not isinstance(title, str) or not title.strip()
            or not isinstance(external_path, str) or not external_path
        ):
            # One unusable row inside a page that otherwise served fine. What we
            # can still say about it depends entirely on whether it named itself.
            if req_id:
                # It did. A tenant can serve `{"bulletFields": ["JR..."]}` for
                # a requisition whose external posting record is broken, and
                # keep serving it for hours — stable across refetches, returned
                # by a direct id search, present run after run. Treating it as
                # loss would suppress closure for the whole board on every one
                # of those runs. We cannot refresh the posting, but
                # we know the req is on the board — which is all closure asks —
                # so the listing is complete and the row keeps whatever we last
                # stored for it. When the source eventually drops the
                # row the listing stops mentioning it and it closes normally.
                self.observe_unusable(
                    req_id,
                    "posting served without title/externalPath",
                    keys=list(item.keys())[:8],
                )
            else:
                # It did not: an anonymous row is a posting we cannot even name,
                # so its absence proves nothing and the loss is real. Countable,
                # though — one bad row is not a broken listing.
                self.drift.drop_record(
                    "posting missing externalPath/title/reqId", keys=list(item.keys())[:8]
                )
            return None

        location = clean_location(item.get("locationsText"))
        locations = [location] if location else []
        workplace = (
            WorkplaceType.REMOTE
            if location and "remote" in location.lower()
            else WorkplaceType.UNKNOWN
        )
        # `externalPath` carries the ephemeral detail path for hydrate(); the human
        # URL matches jobPostingInfo.externalUrl (`WorkdayBoard.posting_url`).
        return RawJob(
            company=self.company,
            req_id=req_id,
            title=title,
            url=board.posting_url(external_path),
            locations=locations,
            description_html=None,
            detail_payload={
                "external_path": external_path,
                "host": board.host,
                "site": board.site,
                "tenant": board.tenant,
            },
            description_complete=False,
            workplace_type=workplace,
            # Workday list dates are relative strings ("Posted Today", "Posted 30+
            # Days Ago") with no absolute date; hydrate() sets posted_at from the
            # precise startDate. Leave it unset here rather than guess a date.
            posted_at=None,
        )

    def payload_from_posting(self, job: RawJob) -> dict | None:
        """The listing's detail address, from the posting's own url.

        Every url we store is `WorkdayBoard.posting_url(external_path)`, so
        what follows this company's board prefix is the external path. Without
        it the description backfill could not refetch a stored posting's
        detail, because a stored posting carries no listing payload. None for a url that is
        not this company's board: a guessed address is no detail request."""
        try:
            board = self._resolve()
        except ValueError:
            return None
        prefix = board.posting_url("")
        if not job.url.startswith(prefix + "/job/"):
            return None
        return {
            "external_path": job.url[len(prefix):],
            "host": board.host,
            "site": board.site,
            "tenant": board.tenant,
        }

    async def hydrate(self, job: RawJob) -> None:
        payload = job.detail_payload if isinstance(job.detail_payload, dict) else {}
        external_path = payload.get("external_path")
        host = payload.get("host")
        site = payload.get("site")
        if not external_path or not host or not site:
            return
        # A payload that names no tenant: its host's label is it.
        tenant = payload.get("tenant") or host.split(".", 1)[0]
        info = payload.get("info")
        if not isinstance(info, dict):
            info = await self._fetch_info(WorkdayBoard(host, tenant, site), external_path, job.req_id)
            if info is None:
                return
        description = info.get("jobDescription")
        if description:
            job.description_html = description
            job.description_complete = True
        # Detail carries a precise date + the canonical location; prefer them.
        posted = parse_datetime(info.get("startDate")) or parse_datetime(info.get("postedOn"))
        if posted is not None:
            job.posted_at = posted
        # Every place the detail names leads, then any listing place it did not
        # repeat; a count ("2 Locations") is never kept beside real places.
        places = detail_places(info)
        if places:
            job.locations = places + [
                loc for loc in job.locations
                if loc not in places and not COUNT_ONLY_LOCATION.fullmatch(loc)
            ]
        # Hand the whole info dict to the detail connector for section parsing.
        job.detail_payload = info
