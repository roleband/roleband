"""The offers the person holds: one kept with each application, read against
its role's stated and estimated pay (docs/pay.md, "An application's offer").

The store is `user_profile/offer.py` and the comparison
`user_profile/offer_compare.py`, the one an assistant's read uses. None of
these routes is a usage action (`api/usage_counter.py`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query

from tracker.agents import activity, receipts
from tracker.agents.operations.offer import OFFER_NOTES_PATCH
from tracker.api.deps import SessionDep
from tracker.api.errors import ErrorCode, api_error
from tracker.api.schemas.applications import ApplicationDeleted
from tracker.api.schemas.offers import (
    ApplicationOfferResponse,
    ApplicationOfferUpdate,
    ApplicationOfferWrite,
    OfferAttach,
    OffersResponse,
)
from tracker.db.models import Job, Pursuit, PursuitOffer
from tracker.settings_store import get_enabled_locations
from tracker.taxonomy.locations import canonical_location_slugs, country_code, country_slug
from tracker.user_profile.offer import (
    NoCalculatorOffer,
    OfferHeld,
    OfferMoved,
    attach_calculator_offer,
    every_offer,
    readable_terms,
    remove_application_offer,
    write_application_offer,
)
from tracker.user_profile.offer_compare import compare_kept_offers

router = APIRouter()


def _view(offer: PursuitOffer, job: Job | None, pursuit: Pursuit | None, comparison: Any) -> dict:
    terms = readable_terms(offer.terms)
    return {
        "id": offer.id,
        "revision": offer.revision,
        "role": None if job is None or pursuit is None else {
            "job_id": job.id, "company": job.company, "title": job.title, "stage": pursuit.stage,
        },
        "terms": None if terms is None else terms.model_dump(mode="json"),
        "currency": offer.currency,
        "start_date": offer.start_date,
        "expires_at": offer.expires_at,
        "notes": offer.notes,
        "saved_at": offer.updated_at,
        "comparison": comparison,
    }


async def _one(session, offer_id: int) -> dict:
    for offer, job, pursuit in await every_offer(session):
        if offer.id == offer_id:
            [comparison] = await compare_kept_offers(session, [(offer, job)])
            return _view(offer, job, pursuit, comparison)
    raise LookupError("offer not found")


def _moved(err: OfferMoved) -> Exception:
    return api_error(
        409, ErrorCode.OFFER_MOVED, str(err),
        current=0 if err.current is None else err.current.revision, expected=err.expected,
    )


def _instant(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


def _countries(places: list[str]) -> list[str]:
    countries = (country_slug(code) for code in map(country_code, places) if code)
    return list(dict.fromkeys(slug for slug in countries if slug))


@router.get("/api/offers", response_model=OffersResponse)
async def offers_ep(session: SessionDep) -> dict:
    """Every offer kept, each against its role's stated and estimated pay, and
    the countries of the person's places, which a new offer's currency starts
    from."""
    kept = await every_offer(session)
    compared = await compare_kept_offers(session, [(offer, job) for offer, job, _ in kept])
    places = canonical_location_slugs(await get_enabled_locations(session))
    return {
        "offers": [_view(o, j, p, c) for (o, j, p), c in zip(kept, compared, strict=True)],
        "place_countries": _countries(places),
    }


async def _write(session, job_id: int, values: dict[str, Any], revision: int) -> dict:
    if "expires_at" in values:
        values["expires_at"] = _instant(values["expires_at"])
    try:
        offer = await write_application_offer(
            session, job_id, values, expected_revision=revision, now=datetime.now(UTC)
        )
    except LookupError as err:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, str(err)) from err
    except OfferMoved as err:
        raise _moved(err) from err
    except ValueError as err:
        raise api_error(422, ErrorCode.INVALID_INPUT, str(err)) from err
    # Read under the write's lock: once committed, another window may remove it.
    saved = await _one(session, offer.id)
    await session.commit()
    return {"offer": saved}


@router.put("/api/jobs/{job_id}/pursuit/offer", response_model=ApplicationOfferResponse)
async def write_offer_ep(job_id: int, payload: ApplicationOfferWrite, session: SessionDep) -> dict:
    """Record the application's offer, or replace every term of it. Refused
    (409) when the offer moved since the revision the page read."""
    values = payload.model_dump(exclude={"revision"})
    values["terms"] = payload.terms.model_dump(mode="json")
    return await _write(session, job_id, values, payload.revision)


@router.patch("/api/jobs/{job_id}/pursuit/offer", response_model=ApplicationOfferResponse)
async def update_offer_ep(job_id: int, payload: ApplicationOfferUpdate, session: SessionDep) -> dict:
    """Change some of the offer: its notes, its deadline. A field left out keeps
    its value; the terms and the currency cannot be cleared."""
    values = payload.model_dump(exclude={"revision"}, exclude_unset=True)
    for field in ("terms", "currency"):
        if field in values and values[field] is None:
            raise api_error(422, ErrorCode.INVALID_INPUT, f"{field} cannot be null; leave it out to keep it")
    if payload.terms is not None:
        values["terms"] = payload.terms.model_dump(mode="json")
    return await _write(session, job_id, values, payload.revision)


@router.delete("/api/jobs/{job_id}/pursuit/offer", response_model=ApplicationDeleted)
async def remove_offer_ep(
    job_id: int,
    session: SessionDep,
    revision: Annotated[int, Query(ge=1, description="The offer's revision as it was read.")],
) -> dict:
    try:
        removed = await remove_application_offer(session, job_id, expected_revision=revision)
    except LookupError as err:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, str(err)) from err
    except OfferMoved as err:
        raise _moved(err) from err
    # An assistant's notes write keeps the offer in its receipt and the notes
    # in its Activity row: both go with the offer, the rows first, since a
    # row is also found through its receipt.
    await activity.forget(session, {OFFER_NOTES_PATCH.id}, opportunity_id=job_id)
    await receipts.forget(session, {OFFER_NOTES_PATCH.id}, opportunity_id=job_id)
    await session.commit()
    return {"id": removed, "deleted": True}


@router.post("/api/jobs/{job_id}/pursuit/offer/attach", response_model=ApplicationOfferResponse)
async def attach_offer_ep(job_id: int, payload: OfferAttach, session: SessionDep) -> dict:
    """Make the Stock tab's offer this application's: the offer the person
    worked out in the calculator, for a role that has none yet."""
    try:
        offer = await attach_calculator_offer(
            session, job_id, expected_revision=payload.revision, now=datetime.now(UTC)
        )
    except OfferHeld as err:
        raise api_error(409, ErrorCode.OFFER_HELD, str(err)) from err
    except OfferMoved as err:
        raise _moved(err) from err
    except NoCalculatorOffer as err:
        raise api_error(404, ErrorCode.OFFER_NOT_FOUND, str(err)) from err
    except LookupError as err:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, str(err)) from err
    saved = await _one(session, offer.id)
    await session.commit()
    return {"offer": saved}
