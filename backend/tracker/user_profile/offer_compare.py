"""An offer read against the pay measured for its role: the one comparison
every reader of it calls (the Pipeline's, through `GET /api/offers`, and the
assistant's, through `offer.compare`).

Two kinds of evidence, never mixed: what the posting states (its band, as Job
detail reads it) and what the shown source estimates for the role's level,
company and place (`enrich.shown_estimate`, as Job detail and the Stock tab
read it). Each is compared on its own and says why when it cannot be:

- a figure in another currency, or a rate by the hour or the month, is not
  converted: the comparison says so and leaves the offer unplaced;
- a band the posting never called base or total is not read as either;
- a band of total pay the posting calls on-target earnings holds no equity:
  it is read against the offer's base and target bonus, not its total;
- an estimate for a level that is a guess is not the role's level;
- an offer missing the figure a comparison reads is said to be missing, never
  read as zero.

Every reference figure carries `ref`, a stable name for it (`job:<id>:stated`,
`job:<id>:estimate:<source>`), so a note can cite the figure it reasons from.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.config import JsonDict
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.comp_providers.base import stamped_family
from tracker.db.models import Job, PursuitOffer
from tracker.enrich.shown_estimate import shown_estimates, shown_source
from tracker.pay_disclosure import band_stated, disclosure_known, names_on_target_earnings
from tracker.pay_period import effective_period
from tracker.plugins.registry import reader_providers
from tracker.schema import UNPLACED_BASIS_VALUES
from tracker.taxonomy.locations import pay_country
from tracker.user_profile.offer import OfferTerms, read_valuations, readable_terms

OFFER_YEARS = 4
#: The currency of every price a kept valuation holds: the Stock tab's dollars.
VALUATION_CURRENCY = "USD"
_EVEN_VESTING = (25.0, 25.0, 25.0, 25.0)

_CODE: JsonDict = {"x-text": "code"}
_IDENTIFIER: JsonDict = {"x-text": "identifier"}

Position = Literal["below", "within", "above"]
EquityMissing = Literal["price", "strike", "valuation", "share_count"]
StatedStatus = Literal[
    "compared", "no_role", "not_read", "not_stated", "currency_differs", "period_differs", "basis_unclear",
    "offer_figure_missing",
]
EstimatedStatus = Literal[
    "compared", "no_role", "no_estimate", "level_unplaced", "family_borrowed", "currency_differs",
    "offer_figure_missing",
]


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OfferFigures(_Shape):
    """The offer by the year, in its own currency. `equity` is a year of the
    grant on average over the schedule's years, at the grant's value; `total`
    is base, target bonus and that equity, the figure an estimate of total pay
    is read against, and null while any of the three cannot be read. The
    sign-on is a one-off and in no total."""

    currency: str = Field(json_schema_extra=_CODE)
    base: float | None
    bonus: float | None
    equity: float | None
    #: What the equity cannot be valued without; null when it can, or when
    #: the offer has no grant.
    equity_missing: EquityMissing | None = Field(json_schema_extra=_CODE)
    #: Whose vesting schedule the equity follows: the person's, or an even
    #: one assumed for a grant entered without one.
    vesting_from: Literal["you", "assumed"] = Field(json_schema_extra=_CODE)
    #: A private grant follows the valuation the person tests, or the one it
    #: was priced at; null for a listed company.
    valued: Literal["entered", "priced"] | None = Field(json_schema_extra=_CODE)
    sign_on: float | None
    total: float | None


Figure = Literal["base", "total", "on_target"]


class Measure(_Shape):
    """One reference range beside the offer's own figure for it. `middle` is
    the estimate's median, or the middle of a stated band; `difference` is
    the offer's figure less it. Position and difference are null while the
    offer lacks the figure. `figure` names the offer's figure: its base, its
    total, or, for a stated band of on-target earnings, its base and target
    bonus, which hold no equity."""

    figure: Figure = Field(json_schema_extra=_CODE)
    low: float | None
    middle: float | None
    high: float | None
    offer: float | None
    position: Position | None = Field(json_schema_extra=_CODE)
    difference: float | None


class StatedEvidence(_Shape):
    """The band the posting states, and the offer against it."""

    status: StatedStatus = Field(json_schema_extra=_CODE)
    ref: str | None = Field(json_schema_extra=_IDENTIFIER)
    basis: Literal["base", "total"] | None = Field(json_schema_extra=_CODE)
    currency: str | None = Field(json_schema_extra=_CODE)
    period: str | None = Field(json_schema_extra=_CODE)
    checked_at: datetime | None
    measure: Measure | None


class EstimatedEvidence(_Shape):
    """The shown source's estimate for the role's level, company and place,
    and the offer against its base and its total. An estimate read for
    another job family than the role's (`family_borrowed`) keeps its ranges
    and places the offer in neither."""

    status: EstimatedStatus = Field(json_schema_extra=_CODE)
    ref: str | None = Field(json_schema_extra=_IDENTIFIER)
    #: The source answering pay: RoleBand's own, or a plugin's.
    source: str | None = Field(json_schema_extra=_IDENTIFIER)
    provider: str | None = Field(json_schema_extra=_IDENTIFIER)
    provenance: str | None = Field(json_schema_extra=_CODE)
    as_of: date | None
    currency: str | None = Field(json_schema_extra=_CODE)
    level: str | None = Field(json_schema_extra=_CODE)
    #: The country whose pay the estimate reads; null where the posting names
    #: places in several.
    place: str | None = Field(json_schema_extra=_CODE)
    base: Measure | None
    total: Measure | None


class OfferComparison(_Shape):
    #: Null when the stored terms cannot be read.
    offer: OfferFigures | None
    stated: StatedEvidence
    estimated: EstimatedEvidence


# --- the offer's own figures -----------------------------------------------------


def _vesting(terms: OfferTerms) -> tuple[list[float], Literal["you", "assumed"]]:
    if terms.vesting:
        years = [value or 0.0 for value in terms.vesting]
        return years + [0.0] * (OFFER_YEARS - len(years)), "you"
    return list(_EVEN_VESTING), "assumed"


def _vested_share(vesting: list[float]) -> float:
    """The share of the grant the schedule vests. A stated 33/33/33 means
    thirds: a sum a rounding short of 100 vests the whole grant, and no
    schedule vests more than it."""
    total = sum(vesting)
    return 1.0 if total >= 99 else total / 100


def _per_share(price: float, terms: OfferTerms) -> float:
    return max(0.0, price - (terms.strike or 0.0)) if terms.vehicle == "options" else price


def _grant_value(
    terms: OfferTerms, currency: str, valuation: dict | None
) -> tuple[float | None, EquityMissing | None, Literal["entered", "priced"] | None]:
    """The whole grant's value, what it lacks, and which valuation a private
    one followed. As the Stock tab values it at today's price."""
    if not terms.grant:
        return None, None, None
    options = terms.vehicle == "options"
    in_shares = options or terms.grant_unit == "shares"
    if options and terms.strike is None:
        return None, "strike", None
    if terms.listed:
        if not in_shares:
            return terms.grant, None, None
        if terms.price is None:
            return None, "price", None
        return terms.grant * _per_share(terms.price, terms), None, None

    if in_shares and currency != VALUATION_CURRENCY:
        # A kept valuation's prices are dollars; shares in another currency
        # are valued only by a price typed with the offer, in its currency.
        valuation = None
    kept: dict[str, Any] | None = valuation if valuation is not None else (
        {"unit": "per_share", "grant_at": terms.price, "test_at": terms.price, "share_count": None}
        if terms.price is not None else None
    )
    priced = kept.get("grant_at") if kept else None
    tested = kept.get("test_at") if kept and kept.get("test_at") is not None else priced
    # A price typed with the offer is the grant's; only a kept valuation
    # carries one the person tests.
    entered = valuation is not None and valuation.get("test_at") is not None
    valued: Literal["entered", "priced"] | None = (
        "entered" if entered else "priced" if priced is not None else None
    )
    if not in_shares:
        # A tested valuation of 0 values the grant at 0, not at its grant price.
        ratio = tested / priced if priced and tested is not None else 1.0
        value = terms.grant * ratio
        if not math.isfinite(value):
            # A grant price so small that the ratio overflows values nothing.
            return None, "valuation", None
        return value, None, valued
    if kept is None or tested is None:
        # Without a price, shares in dollars at a named company want its
        # valuation; any other grant wants a price per share in its currency.
        wants_valuation = bool(terms.company) and currency == VALUATION_CURRENCY
        return None, "valuation" if wants_valuation else "price", None
    if kept.get("unit") == "per_share":
        pps = tested
    elif kept.get("share_count"):
        pps = tested / kept["share_count"]
    else:
        return None, "share_count", None
    value = terms.grant * _per_share(pps, terms)
    if not math.isfinite(value):
        # A share count so small that the price per share overflows values nothing.
        return None, "share_count", None
    return value, None, valued


def offer_figures(terms: OfferTerms, currency: str, valuation: dict | None) -> OfferFigures:
    """The offer by the year. `valuation` is the kept valuation of the offer's
    company, as `user_profile.offer.read_valuations` holds it."""
    vesting, vesting_from = _vesting(terms)
    grant, missing, valued = _grant_value(terms, currency, valuation)
    # The schedule's years run to the last one that vests anything.
    years = max((i + 1 for i, share in enumerate(vesting) if share), default=OFFER_YEARS)
    equity = None if grant is None else grant * _vested_share(vesting) / years
    base = terms.base
    bonus = None if base is None or terms.bonus_pct is None else base * terms.bonus_pct / 100
    has_grant = bool(terms.grant)
    total = None
    # A total needs every part stated: a blank bonus or grant is not given,
    # while a 0 typed for either is none.
    if base is not None and bonus is not None and terms.grant is not None and (equity is not None or not has_grant):
        total = base + bonus + (equity or 0.0)
    return OfferFigures(
        currency=currency,
        base=base,
        bonus=bonus,
        equity=equity if has_grant else None,
        equity_missing=missing,
        vesting_from=vesting_from,
        valued=valued if not terms.listed else None,
        sign_on=terms.sign_on[0],
        total=total,
    )


# --- the evidence ----------------------------------------------------------------


def _measure(figure: Figure, low: float | None, middle: float | None, high: float | None,
             offer: float | None) -> Measure:
    """`middle` is None for a stated range with one edge: the offer is placed
    only past that edge, and no middle is made up for it."""
    position: Position | None = None
    difference = None
    if offer is not None and middle is not None:
        floor = low if low is not None else middle
        ceiling = high if high is not None else middle
        difference = offer - middle
        if offer < floor:
            position = "below"
        elif offer > ceiling:
            position = "above"
        else:
            position = "within"
    elif offer is not None:
        if low is not None and offer < low:
            position = "below"
        elif high is not None and offer > high:
            position = "above"
    return Measure(figure=figure, low=low, middle=middle, high=high, offer=offer, position=position,
                   difference=difference)


def _names_on_target(job: Job) -> bool:
    """Whether the posting calls its band of total pay on-target earnings, as
    Job detail reads it (`api.comp_packages.role_package`)."""
    bounds = [b for b in (job.disclosed_base_min, job.disclosed_base_max) if b is not None]
    return names_on_target_earnings(job.description_text, bounds)


def _offer_figure(offer: OfferFigures, figure: Figure) -> float | None:
    if figure == "base":
        return offer.base
    if figure == "total":
        return offer.total
    # On-target earnings are base and commission at target: no equity.
    return None if offer.base is None or offer.bonus is None else offer.base + offer.bonus


def _stated(job: Job | None, offer: OfferFigures | None) -> StatedEvidence:
    empty: dict[str, Any] = {"ref": None, "basis": None, "currency": None, "period": None, "checked_at": None,
                             "measure": None}
    if job is None:
        return StatedEvidence(status="no_role", **empty)
    ref = f"job:{job.id}:stated"
    low, high = job.disclosed_base_min, job.disclosed_base_max
    if not disclosure_known(job.structured_at, low, high):
        return StatedEvidence(status="not_read", **{**empty, "ref": ref})
    if not band_stated(low, high):
        return StatedEvidence(status="not_stated", **{**empty, "ref": ref, "checked_at": job.structured_at})
    currency = job.disclosed_currency
    period = effective_period(job.disclosed_pay_period, low, high, currency)
    stated_basis = job.disclosed_pay_basis
    basis: Literal["base", "total"] | None = (
        "base" if stated_basis == "base" else "total" if stated_basis == "total" else None
    )
    middle = (low + high) / 2 if low is not None and high is not None else None
    figure: Figure = "on_target" if basis == "total" and _names_on_target(job) else basis or "base"
    offer_figure = None if offer is None else _offer_figure(offer, figure)
    facts: dict[str, Any] = {"ref": ref, "basis": basis, "currency": currency, "period": period, "checked_at": job.structured_at}
    band = Measure(figure=figure, low=low, middle=middle, high=high, offer=None, position=None, difference=None)
    if offer is None:
        return StatedEvidence(status="offer_figure_missing", **facts, measure=band)
    if currency != offer.currency:
        return StatedEvidence(status="currency_differs", **facts, measure=band)
    if period != "year":
        return StatedEvidence(status="period_differs", **facts, measure=band)
    if basis is None:
        return StatedEvidence(status="basis_unclear", **facts, measure=band)
    if offer_figure is None:
        return StatedEvidence(status="offer_figure_missing", **facts, measure=band)
    return StatedEvidence(status="compared", **facts, measure=_measure(figure, low, middle, high, offer_figure))


def _estimated(job: Job | None, estimate: dict[str, Any] | None, source: str | None,
               offer: OfferFigures | None) -> EstimatedEvidence:
    empty: dict[str, Any] = {
        "ref": None, "source": None, "provider": None, "provenance": None, "as_of": None, "currency": None,
        "level": None, "place": None, "base": None, "total": None,
    }
    if job is None:
        return EstimatedEvidence(status="no_role", **empty)
    where = {"level": job.level_band, "place": pay_country(job.location_groups)}
    estimate = estimate or {}
    has_total = estimate.get("comp_median") is not None
    has_base = estimate.get("comp_base_median") is not None
    if not has_total and not has_base:
        return EstimatedEvidence(status="no_estimate", **{**empty, **where, "source": source})
    facts: dict[str, Any] = {
        **where,
        "ref": f"job:{job.id}:estimate:{source}",
        "source": source,
        "provider": estimate.get("comp_provider"),
        "provenance": estimate.get("comp_provenance"),
        "as_of": estimate.get("comp_as_of"),
        "currency": estimate.get("comp_currency"),
    }
    if job.level_basis in UNPLACED_BASIS_VALUES:
        return EstimatedEvidence(status="level_unplaced", **facts, base=None, total=None)

    def measured(figure: Figure, prefix: str, offer_figure: float | None) -> Measure | None:
        if estimate.get(f"{prefix}median") is None:
            return None
        return _measure(figure, estimate.get(f"{prefix}low"), estimate.get(f"{prefix}median"),
                        estimate.get(f"{prefix}high"), offer_figure)

    # Another family's figure (`cross_family`) is shown as its range and read
    # against nothing: the person's offer is for a different job.
    family = stamped_family(estimate.get("comp_provenance"))
    if family is not None and family != job.family:
        return EstimatedEvidence(status="family_borrowed", **facts, base=measured("base", "comp_base_", None),
                                 total=measured("total", "comp_", None))
    same_currency = offer is not None and facts["currency"] == offer.currency
    base = measured("base", "comp_base_", offer.base if same_currency and offer else None)
    total = measured("total", "comp_", offer.total if same_currency and offer else None)
    if offer is None:
        return EstimatedEvidence(status="offer_figure_missing", **facts, base=base, total=total)
    if not same_currency:
        return EstimatedEvidence(status="currency_differs", **facts, base=base, total=total)
    placed = [m for m in (base, total) if m is not None and m.position is not None]
    return EstimatedEvidence(status="compared" if placed else "offer_figure_missing", **facts, base=base, total=total)


def compare_offer(
    terms: OfferTerms | None,
    currency: str,
    *,
    job: Job | None,
    estimate: dict[str, Any] | None,
    source: str | None,
    valuation: dict | None,
) -> OfferComparison:
    """One offer against its role's stated and estimated pay. `estimate` holds
    `ESTIMATE_FIELDS` of the shown `source` (`enrich.shown_estimate`); `job`
    is None for an offer attached to no application, which has no evidence."""
    figures = None if terms is None else offer_figures(terms, currency, valuation)
    return OfferComparison(
        offer=figures,
        stated=_stated(job, figures),
        estimated=_estimated(job, estimate, source, figures),
    )


async def compare_kept_offers(
    session: AsyncSession, offers: list[tuple[PursuitOffer, Job | None]]
) -> list[OfferComparison]:
    """Each kept offer against its role's evidence, in the order given. One
    read each of the source answering pay, its estimates and the valuations
    serves them all."""
    if not offers:
        return []
    providers = await reader_providers(session)
    source = shown_source(providers)
    valuations = await read_valuations(session)
    estimates = await shown_estimates(session, [job for _, job in offers if job is not None], providers)
    compared = []
    for offer, job in offers:
        terms = readable_terms(offer.terms)
        valuation = valuations.get(terms.company) if terms is not None and terms.company else None
        compared.append(compare_offer(
            terms,
            offer.currency,
            job=job,
            estimate=None if job is None else estimates[job.id],
            source=source,
            valuation=valuation if isinstance(valuation, dict) else None,
        ))
    return compared
