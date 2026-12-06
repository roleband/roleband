"""Admission checks the authenticated target before a handler or receipt can run."""

from typing import Annotated

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from tracker.agents.config import AgentAccessConfig
from tracker.agents.operations.descriptor import EngineEffects, OperationDescriptor, Shape
from tracker.agents.operations.envelope import OperationError
from tracker.api import agent_operations
from tracker.api.agent_operations import Heard, OperationContext, admitted
from tracker.api.deps import get_session

WORKSPACE = "ws_" + "a" * 32


@pytest.mark.asyncio
@pytest.mark.parametrize("natural", [False, True])
@pytest.mark.parametrize("expected,code", [
    (None, "invalid_input"),
    ("ws_" + "b" * 32, "workspace_mismatch"),
    ("bad", "invalid_input"),
    ([WORKSPACE, WORKSPACE], "invalid_input"),
    (WORKSPACE, None),
])
async def test_signed_write_requires_one_matching_workspace_before_dispatch(monkeypatch, natural, expected, code):
    descriptor = OperationDescriptor(
        id="testing.workspace", summary="Exercise workspace admission.", input=Shape, result=Shape,
        access="write", action_group="tracking_progress", idempotency="natural_key" if natural else "required_key",
        engine_effects=EngineEffects(state_write=True), tool_tiers=("full",),
    )
    async def access(_session):
        return AgentAccessConfig(enabled=True, allow_writes=True)
    async def workspace(_session):
        return WORKSPACE
    async def session():
        yield object()
    monkeypatch.setattr(agent_operations, "get_agent_access", access)
    monkeypatch.setattr(agent_operations, "get_workspace_id", workspace)
    app = FastAPI()
    app.state.local_authority = object()
    app.dependency_overrides[get_session] = session
    dispatched = []

    @app.middleware("http")
    async def route_state(request: Request, call_next):
        request.state.agent_host = "other"
        request.state.agent_request_id = "req_test"
        request.state.agent_idempotency_key = "idk_testing"
        request.state.agent_heard = Heard()
        return await call_next(request)

    @app.exception_handler(OperationError)
    async def refused(request: Request, error: OperationError):
        return JSONResponse({"error": {"code": error.code}}, status_code=409)

    @app.post("/testing")
    async def write(op: Annotated[OperationContext, Depends(admitted(descriptor))]):
        dispatched.append(op.workspace_id)
        return op.ok(Shape())

    query = {} if expected is None else {"_roleband_workspace": expected}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        response = await client.post("/testing", params=query, json={},
                                     headers={"X-RoleBand-Idempotency-Key": "idk_testing"})
    packet = response.json()
    if code is None:
        assert packet["ok"] and dispatched == [WORKSPACE]
    else:
        assert packet["error"]["code"] == code
        assert dispatched == []
