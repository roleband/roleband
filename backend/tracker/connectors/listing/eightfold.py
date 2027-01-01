"""Eightfold AI careers sites — every tenant, on either of Eightfold's two APIs.

A tenant is `"{host}|{domain}"`, or `"{host}|{domain}|pcsx"` for a tenant on
Eightfold's newer careers product. The two are different APIs, not
two spellings of one, and a tenant answers exactly one of them:

    v2   GET https://{host}/api/apply/v2/jobs?domain={domain}&start=N&num=10
         -> {"count", "positions": [...]}   detail: /api/apply/v2/jobs/{id}
    pcsx GET https://{host}/api/pcsx/search?domain={domain}&start=N
         -> {"data": {"count", "positions": [...]}}
         detail: /api/pcsx/position_details?position_id={id}&domain={domain}

A PCSX tenant answers the v2 route with 403 "Not authorized for PCSX". The
dialect is stated
in the token rather than detected, so a run never spends a failing request
finding out, and a tenant that moves between products shows up as a 403 — a
source change — instead of a silent fallback. Tenant hosts serve the same
robots template, allowing both `/api/apply` and `/api/pcsx`.

Both APIs cap a page at 10 and paginate by `start` until `start >= count`. The
list omits descriptions; `hydrate()` fetches them per job for keepers.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from tracker.connectors.extract.payload import text_of
from tracker.connectors.listing.base import BaseAdapter, BoardProbe, TenantMap
from tracker.connectors.sdk import FetchRequest
from tracker.platform.util import clean_location, parse_datetime
from tracker.schema import (
    AccessSurface,
    CheckEvidence,
    CheckRequest,
    CompensationFacts,
    PostingAnswer,
    PostingLiveness,
    RawJob,
    RetrievalState,
    SourceJobFacts,
    SourceLocation,
    WorkplaceType,
)

#: Built-in Eightfold companies: slug -> tenant token. A DB-added company
#: overrides it through `board_token` without a code change.
EIGHTFOLD_TENANTS: dict[str, str] = {
    "netflix": "explore.jobs.netflix.net|netflix.com",
    "nvidia": "jobs.nvidia.com|nvidia.com|pcsx",
}
_TENANTS = TenantMap(EIGHTFOLD_TENANTS)

#: Tenants (by domain) whose postings are keyed by the employer's requisition
#: id, not by Eightfold's position id. NVIDIA's site is a front for its Workday
#: board and serves that board's ids ("JR2031207"), which its stored postings
#: carry: under the position id each would close and be listed again as new,
#: and a person's saved roles would stay on the closed ones.
_KEYED_BY_REQUISITION = frozenset({"nvidia.com"})
_POSITION_IN_URL = re.compile(r"/careers/job/(\d+)")

_PAGE = 10  # server cap on both APIs
# The hard ceiling the learned per-binding bound can grow into, so it sits well
# above the largest tenant rather than at it.
_MAX_PAGES = 400
# Sort order per pass, keyed by "is PCSX". The first pass is the listing; the
# rest recover what it hid. Offset paging over an order with ties is not a
# partition, and each order ties differently: on PCSX, relevance can
# consistently drop one posting while listing another twice, and timestamp
# drops a varying few per run, while the union of one pass of each reaches the
# declared count. So a recovery pass changes the order rather than repeating
# it. v2 is known to page completely on relevance, so it repeats that.
_SWEEP_ORDERS: dict[bool, tuple[str, ...]] = {
    True: ("relevance", "timestamp", "relevance"),
    False: ("relevance", "relevance", "relevance"),
}

_WORKPLACE_MAP = {
    "onsite": WorkplaceType.ONSITE,
    "remote": WorkplaceType.REMOTE,
    # Remote within the places listed ("US, CA, Remote"), beside an office or not.
    "remote_local": WorkplaceType.REMOTE,
    "hybrid": WorkplaceType.HYBRID,
}


def _requisition(pos: dict) -> object:
    """The employer's own label for a position, as either API spells it."""
    return (
        pos.get("ats_job_id") or pos.get("atsJobId")
        or pos.get("display_job_id") or pos.get("displayJobId")
    )


def is_position(resp: object, posting_id: str) -> bool:
    """Is this detail answer the position we asked about?

    Shared with the tenants that run this template under their own name
    (`listing/microsoft.py`). PCSX wraps the position in `data`, v2 serves it
    bare, and both carry `id` as a JSON number while `posting_id` holds it as
    text. A proxy's 200, or a board answering some other position, must not
    read as this one still being there. A body that cannot be decoded is one
    posting's bad answer: raising would lose the answers already gathered in
    the batch and the asks after it.
    """
    try:
        payload = resp.json()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - any undecodable body is the same answer
        return False
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        payload = payload["data"]
    return isinstance(payload, dict) and str(payload.get("id") or "") == posting_id


@dataclass(frozen=True)
class EightfoldTenant:
    host: str
    domain: str
    pcsx: bool

    @property
    def keyed_by_requisition(self) -> bool:
        return self.domain in _KEYED_BY_REQUISITION

    @property
    def list_url(self) -> str:
        if self.pcsx:
            return f"https://{self.host}/api/pcsx/search"
        return f"https://{self.host}/api/apply/v2/jobs"


def parse_tenant(token: str) -> EightfoldTenant:
    """`host|domain` or `host|domain|pcsx`; anything else is a configuration error."""
    parts = token.split("|")
    if len(parts) not in (2, 3) or not all(parts[:2]):
        raise ValueError(
            f"eightfold board_token must be 'host|domain' or 'host|domain|pcsx', got {token!r}"
        )
    if len(parts) == 3 and parts[2] != "pcsx":
        raise ValueError(f"unknown eightfold API {parts[2]!r} in {token!r}")
    return EightfoldTenant(host=parts[0], domain=parts[1], pcsx=len(parts) == 3)


def probe_url(tenant: EightfoldTenant) -> str:
    """The first listing page — the route `fetch()` requests first."""
    return f"{tenant.list_url}?domain={tenant.domain}&start=0"


class EightfoldAdapter(BaseAdapter):
    name = "eightfold"
    #: `t_create`, or PCSX `postedTs` then `creationTs`; never `t_update`,
    #: which moves on every edit.
    posted_date = "created"
    detail = "per_posting"  # `hydrate` reads each kept posting's text
    text_from_posting = True  # from its url or req_id alone
    #: `count` sizes the board and drives the paging stop itself, so a run
    #: without it cannot even terminate correctly.
    declares_total = True
    # The token checker reads this. `counts_whole_board=False`: one page is ten
    # postings, so the probe proves presence, not size.
    board_probe = BoardProbe(
        jobs_url="https://{host}/api/{apply/v2/jobs|pcsx/search}?domain={domain}&start=0",
        tenants=_TENANTS,
        counts_whole_board=False,
        tenant_url=lambda token: probe_url(parse_tenant(token)),
    )

    @property
    def tenant(self) -> EightfoldTenant:
        token = _TENANTS.resolve(self.company, self.board_token)
        if token == self.company and "|" not in token:
            # No token and no module-map entry: the slug fallback is not a host.
            raise ValueError(f"no Eightfold host/domain configured for '{self.company}'")
        return parse_tenant(token)

    async def fetch(self) -> AsyncIterator[RawJob]:
        tenant = self.tenant
        total: int | None = None
        orders = _SWEEP_ORDERS[tenant.pcsx]
        sweep_order = [orders[0]]  # the pass in progress; `page` reads it per request
        ran_out = False

        async def page(index: int, stop: Callable[[], None]) -> list[dict]:
            nonlocal total, ran_out
            start = index * _PAGE
            params: dict = {"domain": tenant.domain, "start": start, "sort_by": sweep_order[0]}
            if not tenant.pcsx:
                params["num"] = _PAGE
            resp = await self.get(tenant.list_url, params=params)
            if resp.status_code != 200:
                self.drift.invalidate_listing(
                    "non-200 job list", status=resp.status_code, start=start
                )
                stop()
                return []
            body = resp.json()
            data = body.get("data") if tenant.pcsx else body
            if not isinstance(data, dict):
                self.drift.invalidate_listing("missing 'data' envelope", start=start)
                stop()
                return []
            if total is None:
                total = data.get("count")
                self.drift.require(isinstance(total, int), "missing 'count' in response")
            positions = data.get("positions")
            if not isinstance(positions, list):
                self.drift.invalidate_listing("missing 'positions' array", start=start)
                stop()
                return []
            if not positions:
                # The board ran out before its count: it shrank during the walk,
                # so the count overstates it. The shortfall is a known number of
                # rows, which `close_listing` records as lost: a few on a large
                # board read as a moving board, most of it as a broken one.
                ran_out = isinstance(total, int) and start < total
                stop()
                return []
            if total is not None and start + _PAGE >= total:
                stop()
            return positions

        # Counted by position, as the board counts them, whatever the key: two
        # positions of one requisition are one posting and no short listing.
        seen: set[str] = set()
        keys: set[str] = set()

        async def sweep(query_key: str | None) -> AsyncIterator[RawJob]:
            async for pos in self.paged_listing(
                page,
                max_pages=_MAX_PAGES,
                declared_total=lambda: total,
                page_size=_PAGE,
                query_key=query_key,
            ):
                job = self._to_rawjob(pos, tenant)
                if job is None:
                    continue
                position = str(pos.get("id") or job.req_id)
                again = position in seen
                seen.add(position)
                if job.req_id not in keys:
                    keys.add(job.req_id)
                    yield job
                elif not again:
                    # The first is already handed on, so what only this one
                    # says (a place) is not on the posting.
                    self.drift.note("requisition listed under two positions", req=job.req_id)

        async for job in sweep(None):
            yield job

        # Offset paging over an order with ties is not a partition: a row that
        # moves between two requests is read twice, and the row it displaced is
        # read never. The declared count exposes that — fewer UNIQUE postings
        # than it states means some exist that we did not see — so re-page for
        # the unseen, then refuse to call a short listing complete. A listing
        # claimed complete while short would close live postings.
        for attempt, order in enumerate(orders[1:], start=1):
            # A board that ran out cannot reach its count in any order: another
            # pass would walk it all again for rows that no longer exist.
            if ran_out or not self._short(total, seen):
                break
            sweep_order[0] = order
            async for job in sweep(f"recovery-{attempt}"):
                yield job
        if not seen and total == 0 and self.drift.listing_complete:
            # The tenant stated a count of 0 and served `positions` empty; an
            # unknown domain answers 404.
            self.drift.board_empty("count 0 and an empty positions array")
        if self.drift.listing_complete:
            # Guarded, not because the rule differs, but because a listing
            # already broken upstream has been reported once (`_short` reads the
            # same flag before deciding a recovery sweep is worth it).
            self.close_listing(
                declared=total, unique=len(seen),
                field="the declared count", sweeps=len(orders),
            )

    def _short(self, total: int | None, seen: set[str]) -> bool:
        """Short of the declared count, on a listing otherwise read in full.

        Only then is re-paging worth it: a truncated or already-broken listing
        is non-authoritative anyway, and has no count left to reach.
        """
        return (
            isinstance(total, int)
            and len(seen) < total
            and self.drift.listing_complete
            and not self.truncated
        )

    def _to_rawjob(self, pos: dict, tenant: EightfoldTenant) -> RawJob | None:
        requisition = _requisition(pos)
        # A tenant keyed by requisition has no other key: a row without one is
        # a lost record, never a posting under an id of the wrong kind.
        req_id = str((requisition if tenant.keyed_by_requisition else pos.get("id") or requisition) or "")
        title = pos.get("name") or pos.get("posting_name")
        if not req_id or not title:
            # One unusable row, not a broken listing — see `drop_record`.
            self.drift.drop_record(
                "position missing id/title", keys=list(pos.keys())[:8]
            )
            return None

        locations = []
        for loc in pos.get("locations") or ([pos["location"]] if pos.get("location") else []):
            name = clean_location(loc)
            if name and name not in locations:
                locations.append(name)

        workplace = _WORKPLACE_MAP.get(
            str(pos.get("work_location_option") or pos.get("workLocationOption") or "").lower(),
            WorkplaceType.UNKNOWN,
        )
        url = pos.get("canonicalPositionUrl") or pos.get("positionUrl")
        if isinstance(url, str) and url.startswith("/"):
            url = f"https://{tenant.host}{url}"
        # The careers page is addressed by position, whatever the row is keyed by.
        page_id = pos.get("id") or req_id

        return RawJob(
            company=self.company,
            req_id=req_id,
            title=title,
            url=url or f"https://{tenant.host}/careers/job/{page_id}",
            locations=locations,
            department=pos.get("department"),
            team=pos.get("business_unit"),
            description_html=None,  # filled by hydrate()
            description_complete=False,
            workplace_type=workplace,
            # Never `t_update`: it moves on every edit, so as the
            # posting date it would re-date the posting at each one and reset
            # the listing age. The creation time is the posting's own start.
            posted_at=parse_datetime(
                pos.get("t_create") or pos.get("postedTs") or pos.get("creationTs")
            ),
            source_facts=self._facts(pos, tenant, locations) if pos.get("id") else None,
        )

    def _facts(
        self, pos: dict, tenant: EightfoldTenant, locations: list[str]
    ) -> SourceJobFacts:
        """What the tenant's API states about the posting, beside our identity.

        `id` is the position and the only id the detail route takes, which is
        why a row served without one carries no facts at all: `req_id` falls
        back to the employer's requisition label, and asking the detail route
        for that would answer 404 for a posting still up.

        `ats_job_id` is the employer's own label, the same value the row's
        `display_job_id` carries, so neither is a second job to key on and
        `source_job_id` stays unset.
        """
        return SourceJobFacts(
            provider=self.name,
            access_surface=AccessSurface.UNDOCUMENTED_ENDPOINT,
            # The tenant token as the company holds it, so the sweep's own
            # check that a posting's board is still its company's board
            # compares like with like.
            tenant_identity=_TENANTS.resolve(self.company, self.board_token),
            posting_id=str(pos["id"]),
            requisition_label=text_of(_requisition(pos)),
            first_published_at=parse_datetime(
                pos.get("t_create") or pos.get("postedTs") or pos.get("creationTs")
            ),
            # When the requisition was made, which PCSX states beside the date
            # it is posted under now. An employer can move that one on every
            # posting at once; this one stays. It is no publication date.
            source_created_at=parse_datetime(pos.get("creationTs")),
            locations=[SourceLocation(label=name, is_primary=i == 0)
                       for i, name in enumerate(locations)],
            # Pay, where the tenant states it, is inside the description HTML
            # the detail route serves, and the listing does not call it. Not
            # asking is its own answer and must not read as the employer
            # disclosing nothing.
            compensation=CompensationFacts(state=RetrievalState.NOT_REQUESTED),
            observed_at=datetime.now(UTC),
        )

    def _detail_url(self, tenant: EightfoldTenant, posting_id: str) -> str:
        if tenant.pcsx:
            return (f"https://{tenant.host}/api/pcsx/position_details"
                    f"?position_id={posting_id}&domain={tenant.domain}&hl=en")
        return f"{tenant.list_url}/{posting_id}?domain={tenant.domain}"

    async def check_postings(self, postings: Sequence[CheckRequest]) -> dict[int, PostingAnswer]:
        """Ask the tenant's detail route about each posting, one paced request each.

        Both routes answer 404 for a position id the tenant does not serve,
        while the posting's own page answers 200 for any address at all,
        because it is a single-page app that renders before it knows whether
        the posting exists. So the route is the only one of the two that can
        say a posting is gone, and only its status is read. For a tenant keyed
        by requisition a position's 404 is followed by a search for the job.
        """
        tenant = self.tenant

        async def ask(posting: CheckRequest) -> PostingAnswer:
            resp = await self.context.fetch(FetchRequest(
                url=self._detail_url(tenant, posting.posting_id), source_key=self.company
            ))
            at = datetime.now(UTC)
            if resp.status in (404, 410):
                if tenant.keyed_by_requisition and posting.requisition:
                    # The row is the requisition, so a position taken down is
                    # not the job taken down while the board lists another.
                    listed = await self._positions_of(posting.requisition, tenant)
                    if listed is None:
                        return PostingAnswer.unknown(at)
                    if listed:
                        return PostingAnswer(
                            liveness=PostingLiveness.LISTED,
                            evidence=CheckEvidence.LISTED_IN_FEED,
                            observed_at=at,
                        )
                return PostingAnswer(
                    liveness=PostingLiveness.GONE, evidence=CheckEvidence.API_GONE, observed_at=at
                )
            if resp.status == 200 and is_position(resp, posting.posting_id):
                return PostingAnswer(
                    liveness=PostingLiveness.LISTED,
                    evidence=CheckEvidence.API_SERVED,
                    observed_at=at,
                )
            # A 429, a 5xx, an undecodable body or some other position's:
            # about us or about the route, never about the employer.
            return PostingAnswer.unknown(at)

        return await self.check_one_by_one(postings, ask)

    @staticmethod
    def _position_id(job: RawJob, tenant: EightfoldTenant) -> str | None:
        """The id the detail route takes, from the listing's facts or from the
        address of a stored posting, which carries none. None where that address
        is on the board the company used before."""
        if not tenant.keyed_by_requisition:
            return job.req_id
        if job.source_facts is not None and job.source_facts.posting_id:
            return job.source_facts.posting_id
        found = _POSITION_IN_URL.search(job.url)
        return found.group(1) if found else None

    async def _positions_of(self, requisition: str, tenant: EightfoldTenant) -> list[str] | None:
        """The positions the board lists under `requisition`, by its own search;
        None when it gave no readable answer, or none among the rows of its
        first page while it counts more. The search is loose and ranks other
        requisitions too, so only a row naming exactly this one counts."""
        resp = await self.get(
            tenant.list_url, params={"domain": tenant.domain, "query": requisition, "start": 0}
        )
        if resp.status_code != 200:
            return None
        try:
            body = resp.json()
        except ValueError:
            return None
        data = body.get("data") if tenant.pcsx and isinstance(body, dict) else body
        if not isinstance(data, dict) or not isinstance(positions := data.get("positions"), list):
            return None
        found = [
            str(pos["id"]) for pos in positions
            if isinstance(pos, dict) and pos.get("id") and str(_requisition(pos)) == requisition
        ]
        count = data.get("count")
        whole = isinstance(count, int) and count <= len(positions)
        return found if found or whole else None

    async def _read_detail(self, position_id: str, tenant: EightfoldTenant) -> httpx.Response:
        if tenant.pcsx:
            return await self.get(
                f"https://{tenant.host}/api/pcsx/position_details",
                params={"position_id": position_id, "domain": tenant.domain, "hl": "en"},
            )
        return await self.get(f"{tenant.list_url}/{position_id}", params={"domain": tenant.domain})

    async def hydrate(self, job: RawJob) -> None:
        tenant = self.tenant
        # A scan rewrites the address of the postings it keeps only, so one
        # outside the person's scope holds its old one for as long as it is up:
        # an address on the board used before, or a position since replaced.
        position_id = self._position_id(job, tenant)
        resp = await self._read_detail(position_id, tenant) if position_id is not None else None
        if tenant.keyed_by_requisition and (resp is None or resp.status_code in (404, 410)):
            others = [p for p in await self._positions_of(job.req_id, tenant) or [] if p != position_id]
            if others:
                resp = await self._read_detail(others[0], tenant)
        if resp is None:
            self.drift.note("no position under this requisition", req=job.req_id)
            return
        if resp.status_code != 200:
            self.drift.note("non-200 job detail", status=resp.status_code, req=job.req_id)
            return
        detail = resp.json()
        if tenant.pcsx:
            detail = detail.get("data") if isinstance(detail, dict) else None
            desc = detail.get("jobDescription") if isinstance(detail, dict) else None
        else:
            desc = detail.get("job_description")
        if isinstance(desc, str) and desc.strip():
            job.description_html = desc
            job.detail_payload = detail
            job.description_complete = True
        else:
            self.drift.note("detail missing job description", req=job.req_id)
