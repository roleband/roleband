"""First setup through the person's assistant, as the dashboard reads it."""

from __future__ import annotations

import typing

from fastapi import APIRouter

from tracker.agents.operations import first_setup
from tracker.api.deps import SessionDep
from tracker.api.schemas.setup import (
    SetupCall,
    SetupDraft,
    SetupLevel,
    SetupPay,
    SetupPlaces,
    SetupStateResponse,
    SetupWorld,
)
from tracker.platform.agent_hosts import Host, host_dir

router = APIRouter(tags=["setup"])


@router.get("/api/setup/state", response_model=SetupStateResponse)
async def setup_state(session: SessionDep) -> SetupStateResponse:
    """The draft, the answers saved and the assistant that called last: the
    screen polls this while the person talks to their assistant."""
    status = await first_setup.status(session)
    draft = status.draft
    call = await first_setup.last_call(session)
    return SetupStateResponse(
        state=status.state,
        answers=status.answers,
        saved=status.saved,
        draft=SetupDraft(
            track=draft.track,
            level=SetupLevel(now=draft.level.now, aim=draft.level.aim) if draft.level else None,
            places=SetupPlaces(include=draft.places.include, exclude=draft.places.exclude) if draft.places else None,
            discipline=draft.discipline,
            world=SetupWorld(include=draft.world.include, exclude=draft.world.exclude) if draft.world else None,
            pay_floor=(
                SetupPay(amount=draft.pay_floor.amount, currency=draft.pay_floor.currency)
                if draft.pay_floor else None
            ),
            company_set=draft.companies.set if draft.companies else None,
        ),
        last_call=SetupCall(host=call.host, at=call.at) if call is not None else None,
        assistants_found=[host for host in typing.get_args(Host) if _found(host)],
    )


def _found(host: Host) -> bool:
    try:
        return host_dir(host).is_dir()
    except (OSError, RuntimeError):
        # No home folder to look in: nothing found, and the door stays open.
        return False
