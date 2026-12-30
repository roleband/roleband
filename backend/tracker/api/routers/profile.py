"""The user-profile surface: inferred suggestions, the pay floor, the person's
own offer, and pursuits.

The pursuit routes declare their responses in `api/schemas/profile.py`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from tracker.agents import forgetting
from tracker.agents.pursuits import (
    DraftHeld,
    MovedSince,
    NotesMoved,
    PursuitStage,
    PursuitUpdate,
    StepNeedsWords,
    list_pursuits,
    public_pursuit,
    undo_move,
    write_pursuit,
)
from tracker.api.deps import SessionDep
from tracker.api.errors import ErrorCode, api_error
from tracker.api.schemas.profile import (
    OfferDraft,
    OfferResponse,
    PayFloorResponse,
    PursuitListResponse,
    PursuitUndoResponse,
    PursuitWrite,
    PursuitWriteResponse,
    StoredOffer,
    StoredValuation,
    ValuationDraft,
)
from tracker.api.schemas.profile_suggestions import (
    ProfileSuggestionAcceptResponse,
    ProfileSuggestionDismissResponse,
    ProfileSuggestionListResponse,
)
from tracker.api.scope_saves import begin_scope_save, finish_scope_save
from tracker.db.models import ProfileSuggestion
from tracker.scope import first_setup as first_setup_store
from tracker.settings_store import (
    PAY_FLOOR_MAX,
    clear_pay_floor,
    get_enabled_domains,
    get_excluded_domains,
    get_pay_floor,
    names_interests,
    set_enabled_domains,
    set_excluded_domains,
    set_pay_floor,
)
from tracker.taxonomy.domains import all_slugs as all_domain_slugs
from tracker.user_profile.offer import (
    TooManyValuations,
    clear_offer,
    clear_valuation,
    read_offer,
    read_valuations,
    save_offer,
    save_valuation,
)

router = APIRouter()

# --- suggestions -------------------------------------------------------------

def _serialize_suggestion(row: ProfileSuggestion) -> dict:
    world = str(row.payload.get("world", ""))
    return {
        "id": row.id,
        "kind": row.kind,
        "world": world,
        "basis": row.basis,
        "status": row.status,
        "created_at": row.created_at,
    }


@router.get("/api/profile/suggestions", response_model=ProfileSuggestionListResponse)
async def list_profile_suggestions(session: SessionDep) -> dict:
    """Pending inferred adjustments. The inference pass
    proposes; only the two verdict endpoints below resolve."""
    rows = (
        await session.scalars(
            select(ProfileSuggestion)
            .where(ProfileSuggestion.status == "pending")
            .order_by(ProfileSuggestion.created_at.asc(), ProfileSuggestion.id.asc())
        )
    ).all()
    return {"suggestions": [_serialize_suggestion(row) for row in rows]}


async def _resolve_suggestion(
    session: SessionDep, suggestion_id: int, status: str
) -> ProfileSuggestion:
    row = await session.get(ProfileSuggestion, suggestion_id)
    if row is None:
        raise api_error(404, ErrorCode.SUGGESTION_NOT_FOUND, "unknown suggestion")
    if row.status != "pending":
        raise api_error(409, ErrorCode.SUGGESTION_DECIDED, f"already {row.status}")
    row.status = status
    row.resolved_at = datetime.now(UTC)
    return row


@router.post(
    "/api/profile/suggestions/{suggestion_id}/accept",
    response_model=ProfileSuggestionAcceptResponse,
)
async def accept_profile_suggestion(suggestion_id: int, session: SessionDep) -> dict:
    """The ONLY path from an inferred suggestion to a scope effect: an explicit
    human accept. Writes through the same stores a manual worlds edit uses, so
    every downstream consumer (scope gate, facets, relevance advisory) is
    untouched machinery."""
    await begin_scope_save(session)
    row = await _resolve_suggestion(session, suggestion_id, "accepted")
    world = str(row.payload.get("world", ""))
    enabled = set(await get_enabled_domains(session))
    excluded = await get_excluded_domains(session)
    if row.kind == "world_off":
        next_enabled = enabled - {world}
        if not next_enabled:
            # set_enabled_domains rewrites empty to ALL (fail-open) — accepting
            # here would silently invert the user's intent. Refuse instead.
            raise api_error(409, ErrorCode.LAST_WORLD, "cannot exclude the last tracked world")
        # Written as the walk would write it: among interests,
        # dropping one ends the interest in it; with none, it is
        # "not interested in", the veto.
        if not names_interests(enabled, excluded):
            excluded = excluded | {world}
            await set_excluded_domains(session, sorted(excluded))
    else:
        next_enabled = enabled | {world}
        # Turning a world on must also lift a "not interested in" veto on it,
        # or the accept would change nothing on the radar.
        if world in excluded:
            excluded = excluded - {world}
            await set_excluded_domains(session, sorted(excluded))
    saved_domains = await set_enabled_domains(session, sorted(next_enabled), excluded=excluded)
    saved = await finish_scope_save(session)
    return {
        "suggestion": _serialize_suggestion(row),
        "enabled_domain_groups": saved_domains,
        "excluded_domain_groups": [slug for slug in all_domain_slugs() if slug in excluded],
        **saved,
    }


@router.post(
    "/api/profile/suggestions/{suggestion_id}/dismiss",
    response_model=ProfileSuggestionDismissResponse,
)
async def dismiss_profile_suggestion(suggestion_id: int, session: SessionDep) -> dict:
    """Dismissed = never re-raised for this key (the pass suppresses resolved
    dedupe keys). Nothing else changes."""
    # The lock an accept holds, so only one of the two decides it.
    await begin_scope_save(session)
    row = await _resolve_suggestion(session, suggestion_id, "dismissed")
    await session.commit()
    return {"suggestion": _serialize_suggestion(row)}


# --- pay floor (optional, narrows nothing) ------------------------

class PayFloorInput(BaseModel):
    amount: int = Field(gt=0, le=PAY_FLOOR_MAX)
    currency: str = Field(min_length=3, max_length=3, pattern="^[A-Za-z]{3}$")


@router.get("/api/profile/pay-floor", response_model=PayFloorResponse)
async def read_pay_floor(session: SessionDep) -> dict:
    """The optional pay floor; null when unset."""
    return {"pay_floor": await get_pay_floor(session)}


@router.put("/api/profile/pay-floor", response_model=PayFloorResponse)
async def save_pay_floor(payload: PayFloorInput, session: SessionDep) -> dict:
    """Save the floor. It narrows nothing: no scope, count or Board query reads it.
    Under first setup's lock, as an assistant's change of the filters is, so
    neither writes over the other."""
    await first_setup_store.lock(session)
    floor = await set_pay_floor(session, payload.amount, payload.currency)
    await session.commit()
    return {"pay_floor": floor}


@router.delete("/api/profile/pay-floor", response_model=PayFloorResponse)
async def remove_pay_floor(session: SessionDep) -> dict:
    await first_setup_store.lock(session)
    await clear_pay_floor(session)
    await session.commit()
    return {"pay_floor": None}


# --- the person's own offer (docs/pay.md, "Your offer") ---------------------
# Kept on this computer only (`tracker/user_profile/offer.py`).

PrivateCompany = Annotated[str, Path(max_length=120, pattern=r"^[a-z0-9][a-z0-9-]*$")]


async def _offer_response(session) -> dict:
    """The kept offer and valuations. A stored value the current shape cannot
    read is left out: it reads as never entered, never as other figures."""
    offer = None
    raw = await read_offer(session)
    if raw is not None:
        try:
            offer = StoredOffer.model_validate(raw).model_dump(mode="json")
        except ValidationError:
            offer = None
    valuations = {}
    for company, value in (await read_valuations(session)).items():
        try:
            valuations[company] = StoredValuation.model_validate(value).model_dump(mode="json")
        except ValidationError:
            continue
    return {"offer": offer, "valuations": valuations}


@router.get("/api/profile/offer", response_model=OfferResponse)
async def read_offer_ep(session: SessionDep) -> dict:
    """The person's offer and the private-company valuations they entered."""
    return await _offer_response(session)


@router.put("/api/profile/offer", response_model=OfferResponse)
async def save_offer_ep(payload: OfferDraft, session: SessionDep) -> dict:
    await save_offer(session, payload.model_dump(mode="json"), datetime.now(UTC))
    await session.commit()
    return await _offer_response(session)


@router.delete("/api/profile/offer", response_model=OfferResponse)
async def clear_offer_ep(session: SessionDep) -> dict:
    """Forget the offer. The valuations stay: they are per company, and the
    Stock tab's private table reads them too."""
    await clear_offer(session)
    await session.commit()
    return await _offer_response(session)


@router.put("/api/profile/offer/valuations/{company}", response_model=OfferResponse)
async def save_valuation_ep(company: PrivateCompany, payload: ValuationDraft, session: SessionDep) -> dict:
    try:
        await save_valuation(session, company, payload.model_dump(mode="json"), datetime.now(UTC))
    except TooManyValuations as exc:
        raise api_error(422, ErrorCode.INVALID_INPUT, str(exc)) from exc
    await session.commit()
    return await _offer_response(session)


@router.delete("/api/profile/offer/valuations/{company}", response_model=OfferResponse)
async def clear_valuation_ep(company: PrivateCompany, session: SessionDep) -> dict:
    await clear_valuation(session, company)
    await session.commit()
    return await _offer_response(session)


# --- pursuits (the HTTP twin of the agent pursuit writes) -------------------

@router.get("/api/pursuits", response_model=PursuitListResponse)
async def list_pursuits_ep(
    session: SessionDep,
    stage: PursuitStage | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict:
    return {"pursuits": await list_pursuits(session, stage=stage, limit=limit)}


@router.put("/api/jobs/{job_id}/pursuit", response_model=PursuitWriteResponse)
async def set_pursuit_ep(
    job_id: int, payload: PursuitWrite, session: SessionDep
) -> dict:
    """Create/update the pursuit for one opportunity. Same helper the agent
    pursuit writes use (one transaction: current row + append-only event), actor
    recorded as `user`. There is deliberately no DELETE: `withdrawn` is a
    stage, and history is the point. `undo_move_ep` takes back one move."""
    fields = payload.model_dump(exclude_unset=True)
    notes_was = fields.pop("notes_was", None)
    put_back = bool(fields.pop("notes_put_back", None))
    fields.pop("interview", None)
    try:
        written = await write_pursuit(
            session, job_id, PursuitUpdate.model_validate(fields), actor="user", notes_was=notes_was,
            new_notes_session=put_back, interview=payload.interview,
        )
    except LookupError as err:
        raise api_error(404, ErrorCode.JOB_NOT_FOUND, str(err)) from err
    except NotesMoved as err:
        raise api_error(409, ErrorCode.NOTES_MOVED, str(err), current=err.current or "") from err
    except StepNeedsWords as err:
        raise api_error(422, ErrorCode.INVALID_INPUT, str(err)) from err
    # Notes the person cleared leave no copy in an assistant's records.
    if "notes" in fields and not (written.pursuit.notes or "").strip():
        await forgetting.forget_notes(session, job_id)
    await session.commit()
    return {
        "pursuit": public_pursuit(written.pursuit),
        "move_id": written.move_id,
    }


@router.post("/api/jobs/{job_id}/pursuit/moves/{move_id}/undo", response_model=PursuitUndoResponse)
async def undo_move_ep(job_id: int, move_id: int, session: SessionDep) -> dict:
    """Take back one move and all it did, in one transaction. Sent again, it
    changes nothing more. A role that moved since (409 `moved-since`), or that
    holds a newer draft of a kind the move sent (409 `draft-held`), stays as it
    is."""
    try:
        undone = await undo_move(session, job_id, move_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.MOVE_NOT_FOUND, str(err)) from err
    except MovedSince as err:
        raise api_error(409, ErrorCode.MOVED_SINCE, str(err)) from err
    except DraftHeld as err:
        raise api_error(409, ErrorCode.DRAFT_HELD, str(err)) from err
    # What an assistant's records say of a round leaves with the round.
    if undone.round_removed:
        await forgetting.forget_round(session, job_id)
    await session.commit()
    return {
        "pursuit": public_pursuit(undone.pursuit) if undone.pursuit is not None else None, "is_favorite": undone.saved,
    }
