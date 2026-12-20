"""The person's offers. `offer.get` reads the Stock tab's own offer and the
private-company valuations they entered, as the Stock tab's offer flow reads
them (`GET /api/profile/offer`). `offer.compare` reads one application's offer
through the comparison the Pipeline reads (`user_profile.offer_compare`), and
`offer.notes.patch` drafts its negotiation notes.

Both come from `tracker.user_profile.offer`, the store that route reads, and
are checked against the same shape on the way out: a stored value this shape
cannot read is left out, as the route leaves it out, never answered as other
figures. The valuations are a list by company slug, paged to the tool tier's
budget; every page carries the offer.

The offer is its own data category, the first each of them declares: when
the person does not share it, the switches refuse the call before it runs. An
application's offer is also the person's pursuit, so the two that address one
need that category too. Its stated band is the posting's and its estimate a
market statistic: either one the person does not share is left out of the
answer, with every figure cited from it.

Every figure the comparison reads carries a ref (`offer:<id>:base`,
`job:<id>:stated:base:high`, `job:<id>:estimate:<source>:total:middle`), a name a
note can cite in square brackets. A note that cites a ref the offer does not
answer now is refused, so drafted notes reason from figures the person can
find on the same offer. The notes are the only thing an assistant writes: the
terms are what the person was offered, and only the person records them
(docs/decisions/0056-an-assistant-drafts-offer-notes.md).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from pydantic.config import JsonDict
from pydantic.experimental.missing_sentinel import MISSING
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, FieldChange, Said
from tracker.agents.operations import cursor
from tracker.agents.operations.descriptor import (
    DataClass,
    EngineEffects,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.operations.search import PAGE_BUDGET_BYTES
from tracker.agents.receipts import RevisionConflict
from tracker.db.models import Job, Pursuit, PursuitOffer
from tracker.user_profile.offer import (
    OfferMoved,
    held_application_offer,
    read_application_offer,
    read_offer,
    read_valuations,
    readable_terms,
    write_application_offer,
)
from tracker.user_profile.offer_compare import (
    EstimatedEvidence,
    Measure,
    OfferFigures,
    StatedEvidence,
    compare_kept_offers,
)

_CODE: JsonDict = {"x-text": "code"}
_IDENTIFIER: JsonDict = {"x-text": "identifier"}
_CONTENT: JsonDict = {"x-text": "content"}
_EVERY_TIER: tuple[ToolTier, ...] = ("small", "standard", "full")

# --- shapes: the offer as `api/schemas/profile.py` keeps it ------------------ #

#: A dollar figure or a count of shares the person entered.
OfferFigure = Annotated[float, Field(ge=0, lt=1e13, allow_inf_nan=False)]
VestingPercent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
OfferStep = Literal["company", "base", "stock", "strike", "price", "valuation", "vesting", "bonus", "sign_on"]


class KeptOfferInputs(Shape):
    """What the person entered. A null figure is blank, never zero."""

    #: A company slug; empty for a company not on the list.
    company: str = Field(max_length=120, pattern=r"^(|[a-z0-9][a-z0-9-]*)$", json_schema_extra=_IDENTIFIER)
    #: Whether a company not on the list is publicly traded.
    listed: bool
    base: OfferFigure | None
    bonus_pct: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)] | None
    vehicle: Literal["rsu", "options"] = Field(json_schema_extra=_CODE)
    grant_unit: Literal["dollars", "shares"] = Field(json_schema_extra=_CODE)
    grant: OfferFigure | None
    strike: OfferFigure | None
    price: OfferFigure | None
    #: The share of the grant vesting in each year.
    vesting: Annotated[list[VestingPercent | None], Field(min_length=1, max_length=4)] | None
    #: The sign-on bonus paid in the first and the second year.
    sign_on: Annotated[list[OfferFigure | None], Field(min_length=2, max_length=2)]


class KeptOfferOrigin(Shape):
    """The typical figures the offer was started from: a company's median
    role, or one role (with its title)."""

    company: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9][a-z0-9-]*$", json_schema_extra=_IDENTIFIER)
    title: str | None = Field(max_length=300, json_schema_extra=_CONTENT)


class KeptOffer(Shape):
    inputs: KeptOfferInputs
    #: The questions the person answered; the others still read the company's
    #: rule or the figures the offer started from.
    answered: list[OfferStep] = Field(max_length=9, json_schema_extra=_CODE)
    started_from: KeptOfferOrigin | None
    saved_at: datetime

    @field_validator("answered")
    @classmethod
    def _once_each(cls, steps: list[str]) -> list[str]:
        return list(dict.fromkeys(steps))


class KeptValuation(Shape):
    """A private company's value at grant and the one the person tests, per
    share or for the whole company."""

    company: str = Field(json_schema_extra=_IDENTIFIER)
    unit: Literal["per_share", "company"] = Field(json_schema_extra=_CODE)
    grant_at: OfferFigure | None
    test_at: OfferFigure | None
    #: Shares outstanding: turns a company valuation into a price per share.
    share_count: OfferFigure | None
    saved_at: datetime


class OfferGetInput(Shape):
    tier: ToolTier = Field(default="small", description="The caller's tool tier, which bounds the page of valuations.")
    cursor: str | None = Field(
        default=None, min_length=1, max_length=512,
        description="The next_cursor of the previous page: the valuations after it, by company slug.",
    )


class OfferRead(Shape):
    #: Null when the person has entered no offer.
    offer: KeptOffer | None
    #: Every valuation kept, on this page or not.
    valuation_count: int = Field(ge=0)
    #: This page's valuations by company slug; `meta.next_cursor` reads on.
    valuations: list[KeptValuation]


OFFER_GET = OperationDescriptor(
    id="offer.get",
    summary="Read the person's own offer and the private-company valuations they entered.",
    input=OfferGetInput,
    result=OfferRead,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_EVERY_TIER,
    data_classes=("offer",),
    examples=({},),
)


# --- one application's offer, against its pay evidence ------------------------ #

#: A citation in a note: a ref in square brackets.
_CITED = re.compile(r"\[((?:offer|job):[^\]\s]+)\]")
_NOTES_MAX = 20_000


class OfferCompareInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity whose application holds the offer.")


class OfferedRole(Shape):
    """The role the offer is for, as its posting names it."""

    title: str = Field(json_schema_extra=_CONTENT)
    company: str = Field(json_schema_extra=_IDENTIFIER)


class CitedFigure(Shape):
    """One figure a note can cite by its ref. An offer's figure is the
    person's, by the year in the offer's currency (the sign-on paid once);
    a stated or estimated one is a point of the range it belongs to."""

    ref: str = Field(json_schema_extra=_IDENTIFIER)
    evidence: Literal["offer", "stated", "estimated"] = Field(json_schema_extra=_CODE)
    #: A stated band of on-target earnings is `on_target`: the offer's base
    #: and bonus are read against it, never its equity.
    figure: Literal["base", "bonus", "equity", "sign_on_year_1", "sign_on_year_2", "total", "on_target"] = Field(
        json_schema_extra=_CODE
    )
    #: The point of a range; null for the offer's own figure.
    point: Literal["low", "middle", "high"] | None = Field(json_schema_extra=_CODE)
    value: float = Field(allow_inf_nan=False)
    currency: str | None = Field(json_schema_extra=_CODE)
    #: What the value is paid per (`year`, `month`, `hour`...); null for a sign-on, paid once.
    period: str | None = Field(json_schema_extra=_CODE)


class OfferWorkbench(Shape):
    """An application's offer and the pay evidence it is read against. The
    stated band and the estimate are kept apart and never combined; each
    says in its `status` why it is not compared when it is not. `role` and
    `stated` are absent while the person does not share postings with
    assistants, and `estimated` while they do not share market statistics;
    in the replay of a notes write, also when they did not when the write
    ran: a replay answers what that write answered, less what is not shared
    now."""

    opportunity_id: int
    role: OfferedRole | MISSING = MISSING
    #: The offer's revision, which `offer.notes.patch` names in `if_revision`.
    revision: int = Field(ge=1)
    currency: str = Field(json_schema_extra=_CODE)
    #: Null when the stored terms cannot be read.
    terms: KeptOfferInputs | None
    start_date: date | None
    expires_at: datetime | None
    notes: str | None = Field(json_schema_extra=_CONTENT)
    saved_at: datetime
    #: The offer by the year; null when its terms cannot be read.
    offer: OfferFigures | None
    stated: StatedEvidence | MISSING = MISSING
    estimated: EstimatedEvidence | MISSING = MISSING
    #: Every figure above that has a value, by its ref.
    figures: list[CitedFigure]


class OfferNotesPatchInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity whose application holds the offer.")
    if_revision: int = Field(
        ge=1, description="The offer's revision as offer.compare read it. An offer that moved since is not changed.",
    )
    notes: str | None = Field(
        max_length=_NOTES_MAX, json_schema_extra=_CONTENT,
        description=(
            "Replaces the offer's negotiation notes; null clears them. Cite a figure by its ref in square "
            "brackets, as offer.compare names it: [offer:4821:base]."
        ),
    )

    @field_validator("notes")
    @classmethod
    def _storable(cls, notes: str | None) -> str | None:
        # Postgres text cannot hold U+0000.
        if notes is not None and "\x00" in notes:
            raise ValueError("notes cannot contain the NUL character")
        return notes


OFFER_COMPARE = OperationDescriptor(
    id="offer.compare",
    summary=(
        "Read an application's offer against the pay the posting states and the pay estimated for the role, "
        "kept apart, with a ref for each figure."
    ),
    input=OfferCompareInput,
    result=OfferWorkbench,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_EVERY_TIER,
    data_classes=("offer", "private_pursuit", "public_posting", "market_statistic"),
    required_classes=2,
    examples=({"opportunity_id": 4821},),
)

OFFER_NOTES_PATCH = OperationDescriptor(
    id="offer.notes.patch",
    summary=(
        "Replace an application's offer notes against the revision read, citing the figures offer.compare "
        "names. The terms stay the person's."
    ),
    input=OfferNotesPatchInput,
    result=OfferWorkbench,
    access="write",
    action_group="tracking_progress",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_EVERY_TIER,
    data_classes=("offer", "private_pursuit", "public_posting", "market_statistic"),
    required_classes=2,
    expects_revision=True,
    examples=(
        {"opportunity_id": 4821, "if_revision": 3,
         "notes": "Ask for base at the posted top [job:4821:stated:base:high]; ours is [offer:4821:base]."},
    ),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (OFFER_GET, OFFER_COMPARE, OFFER_NOTES_PATCH)


# --- the read ---------------------------------------------------------------- #


def kept_offer(raw: dict[str, Any] | None) -> KeptOffer | None:
    """The stored offer, or None when there is none or this shape cannot read it."""
    if raw is None:
        return None
    try:
        return KeptOffer.model_validate(raw)
    except ValidationError:
        return None


def kept_valuations(raw: dict[str, object]) -> list[KeptValuation]:
    """Every stored valuation this shape can read, by company slug."""
    kept = []
    for company in sorted(raw):
        value = raw[company]
        # A stored key named `company` is one the stored shape does not have.
        if not isinstance(value, dict) or "company" in value:
            continue
        try:
            kept.append(KeptValuation.model_validate({**value, "company": company}))
        except ValidationError:
            continue
    return kept


async def offer_read(
    session: AsyncSession, params: OfferGetInput, *, workspace_id: str
) -> tuple[OfferRead, str | None, bool]:
    """The page, its next cursor, and whether the budget ended it early."""
    request = cursor.fingerprint(OFFER_GET.id, workspace_id, {})
    offset = 0 if params.cursor is None else cursor.decode(params.cursor, request=request)[0]
    offer = kept_offer(await read_offer(session))
    valuations = kept_valuations(await read_valuations(session))
    page = OfferRead(offer=offer, valuation_count=len(valuations), valuations=[])
    rest = valuations[offset:]
    page.valuations = rest[:fitting(rest, PAGE_BUDGET_BYTES[params.tier] - size_of(page))]
    end = offset + len(page.valuations)
    next_cursor = cursor.encode(request=request, offset=end) if end < len(valuations) else None
    return page, next_cursor, next_cursor is not None


def size_of(shape: Shape) -> int:
    """UTF-8 bytes of `shape` as the engine's JSON answer spells it."""
    return len(shape.model_dump_json().encode("utf-8"))


def fitting(items: list[Any], budget: int) -> int:
    """How many leading `items` fit `budget` bytes in one JSON list. A page
    always holds the first, so paging never stops before it starts."""
    used = 0
    for taken, item in enumerate(items):
        size = size_of(item) + 1
        if taken and used + size > budget:
            return taken
        used += size
    return len(items)


# --- an application's offer --------------------------------------------------- #


@dataclass(frozen=True)
class Shared:
    """The categories beside the offer this call may answer."""

    postings: bool
    estimates: bool


def shared_of(shares: Callable[[DataClass], bool]) -> Shared:
    """The categories beside the offer and its pursuit a call may answer."""
    return Shared(postings=shares("public_posting"), estimates=shares("market_statistic"))


def shown(result: Any, shared: Shared) -> OfferWorkbench:
    """A notes write's answer under this call's categories: a replay answers
    from its receipt, which kept the whole answer."""
    if not isinstance(result, OfferWorkbench):
        raise TypeError(f"an offer notes write answers OfferWorkbench, not {type(result).__name__}")
    update: dict[str, Any] = {}
    if not shared.postings:
        update |= {"role": MISSING, "stated": MISSING}
    if not shared.estimates:
        update["estimated"] = MISSING
    withheld = {"stated"} if not shared.postings else set()
    withheld |= {"estimated"} if not shared.estimates else set()
    figures = [figure for figure in result.figures if figure.evidence not in withheld]
    return result.model_copy(update={**update, "figures": figures})


def _no_offer(opportunity_id: int) -> OperationError:
    return OperationError(
        "not_found",
        "This opportunity's application has no offer. The person records one in its Offer block.",
        details={"opportunity_id": opportunity_id},
    )


def _measured(ref: str, evidence: Literal["stated", "estimated"], measure: Measure | None,
              currency: str | None, period: str) -> list[CitedFigure]:
    if measure is None:
        return []
    points: tuple[tuple[Literal["low", "middle", "high"], float | None], ...] = (
        ("low", measure.low), ("middle", measure.middle), ("high", measure.high),
    )
    return [
        CitedFigure(ref=f"{ref}:{measure.figure}:{point}", evidence=evidence, figure=measure.figure, point=point,
                    value=value, currency=currency, period=period)
        for point, value in points if value is not None
    ]


def cited_figures(opportunity_id: int, offer: OfferFigures | None, sign_on: list[float | None],
                  stated: StatedEvidence | None, estimated: EstimatedEvidence | None) -> list[CitedFigure]:
    """Every figure with a value, by its ref: the offer's own, then the stated
    band's, then the estimate's. A figure the comparison cannot read is not
    here, never here as zero."""
    figures: list[CitedFigure] = []
    if offer is not None:
        own: list[tuple[Any, float | None]] = [
            ("base", offer.base), ("bonus", offer.bonus), ("equity", offer.equity),
            ("sign_on_year_1", sign_on[0]), ("sign_on_year_2", sign_on[1]), ("total", offer.total),
        ]
        figures += [
            CitedFigure(ref=f"offer:{opportunity_id}:{name}", evidence="offer", figure=name, point=None,
                        value=value, currency=offer.currency, period=None if name.startswith("sign_on") else "year")
            for name, value in own if value is not None
        ]
    if stated is not None and stated.ref is not None and stated.period is not None and _citable(stated):
        figures += _measured(stated.ref, "stated", stated.measure, stated.currency, stated.period)
    if estimated is not None and estimated.ref is not None:
        figures += _measured(estimated.ref, "estimated", estimated.base, estimated.currency, "year")
        figures += _measured(estimated.ref, "estimated", estimated.total, estimated.currency, "year")
    return figures


def _citable(stated: StatedEvidence) -> bool:
    """A stated band's point names its basis and carries its period; a band
    the posting does not say is base or total, or what it is paid per, has
    nothing to cite it as."""
    return stated.measure is not None and stated.basis is not None and stated.period not in (None, "unclear")


async def _application(session: AsyncSession, opportunity_id: int) -> tuple[Pursuit, Job]:
    found = (
        await session.execute(
            select(Pursuit, Job).join(Job, Job.id == Pursuit.job_id).where(Pursuit.job_id == opportunity_id)
        )
    ).first()
    if found is None:
        raise _no_pursuit(opportunity_id)
    return found[0], found[1]


def _no_pursuit(opportunity_id: int) -> OperationError:
    return OperationError(
        "not_found", "There is no pursuit for this opportunity.", details={"opportunity_id": opportunity_id},
    )


async def workbench_of(session: AsyncSession, offer: PursuitOffer, job: Job, shared: Shared) -> OfferWorkbench:
    """The offer through the Pipeline's comparison, with what `shared` does
    not admit left out."""
    [comparison] = await compare_kept_offers(session, [(offer, job)])
    terms = readable_terms(offer.terms)
    kept = None if terms is None else KeptOfferInputs.model_validate(terms.model_dump(mode="json"))
    stated = comparison.stated if shared.postings else None
    if stated is not None and not _citable(stated):
        stated = stated.model_copy(update={"ref": None})
    estimated = comparison.estimated if shared.estimates else None
    sign_on: list[float | None] = list(terms.sign_on) if terms is not None else [None, None]
    parts: dict[str, Any] = {}
    if shared.postings:
        parts |= {"role": OfferedRole(title=job.title, company=job.company), "stated": stated}
    if shared.estimates:
        parts["estimated"] = estimated
    return OfferWorkbench(
        **parts,
        opportunity_id=job.id,
        revision=offer.revision,
        currency=offer.currency,
        terms=kept,
        start_date=offer.start_date,
        expires_at=offer.expires_at,
        notes=offer.notes,
        saved_at=offer.updated_at,
        offer=comparison.offer,
        figures=cited_figures(job.id, comparison.offer, sign_on, stated, estimated),
    )


async def offer_compare(session: AsyncSession, params: OfferCompareInput, shared: Shared) -> OfferWorkbench:
    _, job = await _application(session, params.opportunity_id)
    try:
        offer = await read_application_offer(session, params.opportunity_id)
    except LookupError as gone:
        # The pursuit was removed between the two reads.
        raise _no_pursuit(params.opportunity_id) from gone
    if offer is None:
        raise _no_offer(params.opportunity_id)
    return await workbench_of(session, offer, job, shared)


def uncited(notes: str | None, figures: list[CitedFigure]) -> list[str]:
    """The refs `notes` cites that none of `figures` carries, in order, once each."""
    known = {figure.ref for figure in figures}
    cited = _CITED.findall(notes or "")
    return list(dict.fromkeys(ref for ref in cited if ref not in known))


async def patch_offer_notes(session: AsyncSession, params: OfferNotesPatchInput, shared: Shared) -> OfferWorkbench:
    """Replace the notes against the revision read. The write and the read
    of what it cites share the offer's lock, so a note is checked against
    the figures it lands beside; one that cites a ref they do not carry is
    refused and nothing is written."""
    _, job = await _application(session, params.opportunity_id)
    try:
        offer = await write_application_offer(
            session, params.opportunity_id, {"notes": params.notes},
            expected_revision=params.if_revision, now=datetime.now(UTC),
        )
    except OfferMoved as moved:
        if moved.current is None:
            raise _no_offer(params.opportunity_id) from None
        raise RevisionConflict(expected=moved.expected, current=moved.current.revision) from None
    written = await workbench_of(session, offer, job, shared)
    unknown = uncited(params.notes, written.figures)
    if unknown:
        raise OperationError(
            "invalid_input",
            "The notes cite figures this offer does not answer. Cite only the refs offer.compare names.",
            details={"field": "notes", "reason": "unknown_ref", "refs": unknown},
            next_actions=reread(params.opportunity_id),
        )
    return written


def reread(opportunity_id: int) -> list[NextAction]:
    """What a refused notes write suggests: read the offer again."""
    return [NextAction(operation=OFFER_COMPARE.id, arguments={"opportunity_id": opportunity_id})]


@dataclass(frozen=True)
class OfferNotesActivity:
    """What a notes write lists on the Activity screen: the role, and the
    notes before and after, so the person sees what changed and can put
    their own back. `before` reads the offer under the lock the write then
    takes again."""

    opportunity_id: int

    async def before(self, session: AsyncSession) -> str | None:
        try:
            offer = await held_application_offer(session, self.opportunity_id)
        except LookupError:
            return None
        return None if offer is None else offer.notes

    def entry(self, before: Any, result: BaseModel) -> Changed:
        if not isinstance(result, OfferWorkbench):
            raise TypeError(f"an offer notes write answers OfferWorkbench, not {type(result).__name__}")
        role = result.role if isinstance(result.role, OfferedRole) else None
        # The opportunity is named whatever is shared, so removing the offer
        # finds the rows that list its notes (`activity.forget`).
        facts: dict[str, Any] = {"opportunity_id": result.opportunity_id}
        if role is not None:
            facts |= {"title": role.title, "company": role.company}
        at = f" for {role.title} at {role.company}" if role is not None else ""
        changes = (FieldChange("notes", before, result.notes),) if before != result.notes else ()
        return Changed(Said("offer.noted", f"Drafted the offer notes{at}", facts), changes)
