"""`POST /api/agent/credentials`: the command registers an app's credential.

Registration is part of the agent transport, not a catalogued operation
(decision 0048): it needs the master switch on and nothing else, so an app the
person lets only read still gets its credential. The command made the secret
and sends only its SHA-256 hash; the answer is an envelope of the pseudo
operation `credential.register`, so the command reads it like any other.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tracker.agents import credentials
from tracker.agents.config import get_agent_access
from tracker.agents.operations.envelope import (
    Envelope,
    OperationError,
    failure,
    request_id_or_new,
    success,
)
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.workspace import get_workspace_id
from tracker.api.agent_operations import REQUEST_ID_HEADER
from tracker.api.deps import SessionDep
from tracker.platform.agent_hosts import Host

router = APIRouter(tags=["agent"])

REGISTER_PATH = "/api/agent/credentials"
REGISTER_OPERATION = "credential.register"
_MAX_BODY = 4096


class CredentialRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    app: Host
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    secret_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class CredentialRegistered(BaseModel):
    app: Host
    #: `active`: calls with it act as the app now. `pending`: the app held a
    #: credential before, so this one waits for the person to allow it in
    #: Settings > AI. `revoked`: the person revoked this very credential.
    state: Literal["active", "pending", "revoked"]


def _answer(request_id: str, workspace_id: str | None, *, data: BaseModel | None = None,
            error: OperationError | None = None) -> JSONResponse:
    if error is not None:
        envelope = failure(REGISTER_OPERATION, error, request_id=request_id, workspace_id=workspace_id)
        status = outcome(error.code).http_status
    else:
        assert data is not None
        envelope = success(REGISTER_OPERATION, data, request_id=request_id, workspace_id=workspace_id)
        status = 200
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status)


@router.post(REGISTER_PATH, response_model=Envelope[CredentialRegistered])
async def register_credential(request: Request, session: SessionDep) -> JSONResponse:
    request_id = request_id_or_new(request.headers.get(REQUEST_ID_HEADER))
    if not (await get_agent_access(session)).enabled:
        return _answer(request_id, None, error=OperationError(
            "access_disabled", "Agent access is off. The person can turn it on in Settings.",
            details={"setting": "agent_access.enabled"},
        ))
    raw = await request.body()
    try:
        if len(raw) > _MAX_BODY:
            raise ValueError("too large")
        body: Any = json.loads(raw)
        registration = CredentialRegistration.model_validate(body)
    except (ValueError, ValidationError):
        return _answer(request_id, None, error=OperationError(
            "invalid_input", "A registration names the app, a 32-character hex id and the secret's SHA-256.",
        ))
    workspace_id = await get_workspace_id(session)
    if workspace_id is None:
        return _answer(request_id, None, error=OperationError(
            "engine_not_ready", "The engine has not finished preparing the workspace.",
        ))
    state = await credentials.register(
        session, workspace_id, registration.app, registration.id, registration.secret_sha256,
    )
    if state is None:
        await session.rollback()
        return _answer(request_id, workspace_id, error=OperationError(
            "invalid_input", "This credential id is taken. Make a new credential and register that.",
            details={"field": "id", "reason": "taken"},
        ))
    await session.commit()
    return _answer(request_id, workspace_id, data=CredentialRegistered(app=registration.app, state=state))
