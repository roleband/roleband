"""The person's offers and the private-company valuations they enter.

An offer is a `pursuit_offers` row: one per application, and at most one with
no application, the offer the Stock tab's calculator works on
(docs/decisions/0052-an-offer-belongs-to-its-application.md). The valuations
are one `app_settings` row keyed by company slug, which every offer at that
company reads.

No usage event counts any of it (`api/usage_counter.py` lists the routes as
not counted); besides the offer routes, only the agent operations read it, and
only while the person shares the offer with assistants (decision 0019). Terms
are checked against `OfferTerms` before they are stored and again when they are
read back, so a row from another version of the shape reads as no figures
rather than as wrong ones.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import Job, Pursuit, PursuitOffer
from tracker.notifications.pursuit_due import generate_pursuit_due_notifications
from tracker.platform.locks import advisory_xact_lock, advisory_xact_lock_pair, lock_role_writes
from tracker.settings_store import delete_setting, get_setting_dict, set_setting_dict

VALUATIONS_KEY = "private_valuations"
#: Valuations kept at most: one per private company the person has looked at.
MAX_VALUATIONS = 200
# The valuations are one JSON row edited per company: read, change, write.
VALUATIONS_LOCK_KEY = 91251
#: The two-int lock namespace for the writes to one application's offer, keyed
#: by pursuit id; the calculator's own offer takes key 0.
OFFER_LOCK_NAMESPACE = 91257

#: A figure in the offer's currency, or a count of shares.
OfferFigure = Annotated[float, Field(ge=0, lt=1e13, allow_inf_nan=False)]
VestingPercent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class OfferTerms(BaseModel):
    """An offer's terms, as the calculator asks them. A null figure is blank,
    never zero. Money is in the offer's currency, by the year; the sign-on is
    what the first and the second year pay."""

    model_config = ConfigDict(extra="forbid")

    company: str = Field(max_length=120, pattern=r"^(|[a-z0-9][a-z0-9-]*)$")
    listed: bool
    base: OfferFigure | None
    bonus_pct: Annotated[float, Field(ge=0, le=1000, allow_inf_nan=False)] | None
    vehicle: Literal["rsu", "options"]
    grant_unit: Literal["dollars", "shares"]
    grant: OfferFigure | None
    strike: OfferFigure | None
    price: OfferFigure | None
    vesting: Annotated[list[VestingPercent | None], Field(min_length=1, max_length=4)] | None
    sign_on: Annotated[list[OfferFigure | None], Field(min_length=2, max_length=2)]


def readable_terms(raw: object) -> OfferTerms | None:
    """The stored terms, or None when this shape cannot read them."""
    try:
        return OfferTerms.model_validate(raw)
    except ValidationError:
        return None


# --- the calculator's own offer ------------------------------------------------


async def _calculator_row(session: AsyncSession) -> PursuitOffer | None:
    return await session.scalar(
        select(PursuitOffer).where(PursuitOffer.pursuit_id.is_(None)).execution_options(populate_existing=True)
    )


async def read_offer(session: AsyncSession) -> dict | None:
    """The calculator's offer as the Stock tab keeps it: its inputs, the
    questions answered, what it started from and when it was saved."""
    row = await _calculator_row(session)
    if row is None:
        return None
    return {
        "inputs": row.terms,
        "answered": row.answered,
        "started_from": row.started_from,
        "saved_at": row.updated_at.isoformat(),
    }


async def save_offer(session: AsyncSession, offer: dict, now: datetime) -> dict:
    """Keep the calculator's offer with the time it was saved; the dashboard
    says "Entered by you" with that date. Last writer wins, as it always has."""
    await advisory_xact_lock_pair(session, OFFER_LOCK_NAMESPACE, 0)
    row = await _calculator_row(session)
    if row is None:
        row = PursuitOffer(pursuit_id=None, terms={}, answered=[], created_at=now)
        session.add(row)
    row.terms = offer["inputs"]
    row.answered = offer["answered"]
    row.started_from = offer["started_from"]
    row.updated_at = now
    await session.flush()
    return {**offer, "saved_at": now.isoformat()}


async def clear_offer(session: AsyncSession) -> None:
    await advisory_xact_lock_pair(session, OFFER_LOCK_NAMESPACE, 0)
    row = await _calculator_row(session)
    if row is not None:
        await session.delete(row)
        await session.flush()


# --- an application's offer ------------------------------------------------------


class OfferMoved(Exception):
    """The offer changed after the revision a write started from. Carries the
    offer as it is now (None when there is none), for the writer to read again."""

    def __init__(self, current: PursuitOffer | None, *, expected: int) -> None:
        super().__init__("the offer changed since it was read")
        self.current = current
        self.expected = expected


class OfferHeld(Exception):
    """The application already has an offer, so another cannot be attached."""


class NoCalculatorOffer(LookupError):
    """The Stock tab keeps no offer of its own to attach."""


async def _pursuit_of(session: AsyncSession, job_id: int) -> tuple[Pursuit, Job]:
    found = (
        await session.execute(select(Pursuit, Job).join(Job, Job.id == Pursuit.job_id).where(Pursuit.job_id == job_id))
    ).first()
    if found is None:
        raise LookupError("role is not on the board")
    return found[0], found[1]


async def _offer_on(session: AsyncSession, pursuit_id: int) -> PursuitOffer | None:
    return await session.scalar(
        select(PursuitOffer).where(PursuitOffer.pursuit_id == pursuit_id).execution_options(populate_existing=True)
    )


async def read_application_offer(session: AsyncSession, job_id: int) -> PursuitOffer | None:
    """The application's offer, or None. Raises `LookupError` for a role not
    on the board."""
    pursuit, _ = await _pursuit_of(session, job_id)
    return await _offer_on(session, pursuit.id)


async def _held_offer(session: AsyncSession, job_id: int) -> tuple[Pursuit, Job, PursuitOffer | None]:
    """The application's offer, or None, read under its lock, and under the
    role's: an Undo that takes a role's pursuit away waits for the offer being
    saved on it, and sees it."""
    await lock_role_writes(session, job_id)
    pursuit, job = await _pursuit_of(session, job_id)
    await advisory_xact_lock_pair(session, OFFER_LOCK_NAMESPACE, pursuit.id)
    return pursuit, job, await _offer_on(session, pursuit.id)


async def held_application_offer(session: AsyncSession, job_id: int) -> PursuitOffer | None:
    """The application's offer, or None, read under the lock its writes take,
    so no write lands between this read and one that follows it in the same
    transaction. Raises `LookupError` for a role not on the board."""
    return (await _held_offer(session, job_id))[2]


async def _locked_offer(session: AsyncSession, job_id: int, expected_revision: int) -> tuple[Pursuit, Job, PursuitOffer | None]:
    """The application's offer under its lock, refused with `OfferMoved` when
    its revision is not `expected_revision` (0: no offer yet)."""
    pursuit, job, offer = await _held_offer(session, job_id)
    current = 0 if offer is None else offer.revision
    if current != expected_revision:
        raise OfferMoved(offer, expected=expected_revision)
    return pursuit, job, offer


#: The fields an application's offer write may set.
OfferField = Literal["terms", "currency", "start_date", "expires_at", "notes"]


async def write_application_offer(
    session: AsyncSession, job_id: int, values: dict[str, Any], *, expected_revision: int, now: datetime
) -> PursuitOffer:
    """Record or change an application's offer. `values` holds the fields the
    write sets (`OfferField`); one left out keeps its value. A new offer needs
    its terms. The terms' company is always the role's own, so the offer
    reads that company's valuation. The expiry reminder follows the write."""
    pursuit, job, offer = await _locked_offer(session, job_id, expected_revision)
    if offer is None:
        if "terms" not in values:
            raise ValueError("a new offer needs its terms")
        offer = PursuitOffer(pursuit_id=pursuit.id, terms={}, answered=[], created_at=now)
        session.add(offer)
    for field, value in values.items():
        if field == "terms":
            value = {**OfferTerms.model_validate(value).model_dump(mode="json"), "company": job.company}
        setattr(offer, field, value)
    offer.updated_at = now
    # The application's lock serialises a first offer, so a constraint the
    # flush breaks is a fault, not a write that lost a race.
    await session.flush()
    await generate_pursuit_due_notifications(session)
    return offer


async def remove_application_offer(session: AsyncSession, job_id: int, *, expected_revision: int) -> int:
    """Forget an application's offer, the person's own act; refused when it
    moved since they read it. Answers the id of the offer removed."""
    _, _, offer = await _locked_offer(session, job_id, expected_revision)
    if offer is None:
        raise LookupError("the role has no offer")
    removed = offer.id
    await session.delete(offer)
    await session.flush()
    await generate_pursuit_due_notifications(session)
    return removed


async def attach_calculator_offer(
    session: AsyncSession, job_id: int, *, expected_revision: int, now: datetime
) -> PursuitOffer:
    """Move the calculator's offer onto an application that has none, as the
    application's offer at the role's company. `expected_revision` is the
    calculator offer's revision as the person read it."""
    pursuit, job, held = await _held_offer(session, job_id)
    if held is not None:
        raise OfferHeld("the role already has an offer")
    await advisory_xact_lock_pair(session, OFFER_LOCK_NAMESPACE, 0)
    offer = await _calculator_row(session)
    if offer is None:
        raise NoCalculatorOffer("the Stock tab keeps no offer")
    if offer.revision != expected_revision:
        raise OfferMoved(offer, expected=expected_revision)
    terms = readable_terms(offer.terms)
    offer.pursuit_id = pursuit.id
    if terms is not None:
        offer.terms = {**terms.model_dump(mode="json"), "company": job.company}
    offer.updated_at = now
    await session.flush()
    await generate_pursuit_due_notifications(session)
    return offer


async def every_offer(session: AsyncSession) -> list[tuple[PursuitOffer, Job | None, Pursuit | None]]:
    """Every offer kept, each with its role and application; the calculator's
    has neither. Applications' offers by when they expire, soonest first, then
    by when they were saved; the calculator's last."""
    rows = (
        await session.execute(
            select(PursuitOffer, Job, Pursuit)
            .outerjoin(Pursuit, Pursuit.id == PursuitOffer.pursuit_id)
            .outerjoin(Job, Job.id == Pursuit.job_id)
            .order_by(
                PursuitOffer.pursuit_id.is_(None),
                PursuitOffer.expires_at.asc().nulls_last(),
                PursuitOffer.updated_at.desc(),
                PursuitOffer.id,
            )
        )
    ).all()
    return [(offer, job, pursuit) for offer, job, pursuit in rows]


# --- private-company valuations ---------------------------------------------------


async def read_valuations(session: AsyncSession) -> dict[str, object]:
    return await get_setting_dict(session, VALUATIONS_KEY) or {}


class TooManyValuations(ValueError):
    pass


async def save_valuation(session: AsyncSession, company: str, valuation: dict, now: datetime) -> None:
    """Keep one company's valuation. A company not yet kept is refused once
    `MAX_VALUATIONS` are kept; changing a kept one never is."""
    await advisory_xact_lock(session, VALUATIONS_LOCK_KEY)
    current = await read_valuations(session)
    if company not in current and len(current) >= MAX_VALUATIONS:
        raise TooManyValuations(f"at most {MAX_VALUATIONS} valuations are kept")
    await set_setting_dict(
        session, VALUATIONS_KEY, {**current, company: {**valuation, "saved_at": now.isoformat()}}
    )


async def clear_valuation(session: AsyncSession, company: str) -> None:
    await advisory_xact_lock(session, VALUATIONS_LOCK_KEY)
    current = await read_valuations(session)
    if company not in current:
        return
    rest = {k: v for k, v in current.items() if k != company}
    if rest:
        await set_setting_dict(session, VALUATIONS_KEY, rest)
    else:
        await delete_setting(session, VALUATIONS_KEY)
