"""Sending a write: to one workspace, and under one idempotency key when it takes one.

Every write is first pinned to the workspace it is for (the context's pin,
`--expected-workspace`, or else the one the engine's status names), which the
signed request target carries and the engine checks before anything runs. The
answer names it in `meta.expected_workspace`, and a failure in
`error.details.workspace_id`.

A keyed write is sent under one idempotency key. When the caller gives none
the client makes one, sends every attempt of this invocation under it, and
returns it in `meta.idempotency_key`, on the result and on a failure alike. A
keyed write that timed out or was interrupted may have committed: the caller
retries it with that key and the same expected workspace (the pinned context,
or `--expected-workspace`), which replays the committed outcome, and never
with a new key, which could write again. The client refuses a reused key
without an expected workspace, since the engine could otherwise name another
one. A natural-key write takes no key: repeating it changes nothing, and it is
not resent after a lost reply.
"""

from __future__ import annotations

import re
import secrets
import time
from typing import Any

from tracker.cli import transport
from tracker.cli.contexts import Context
from tracker.cli.errors import ClientError

#: The header the engine reads a write's key from.
IDEMPOTENCY_KEY_HEADER = "X-RoleBand-Idempotency-Key"
#: The engine's rule for a key: an opaque token, no content.
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,127}$")
#: Failures that leave a write unsent or its reply lost: resending it under
#: the same key is safe, since a write that did land replays.
_RESENDABLE = frozenset({"engine_unavailable", "transport_error"})
#: Attempts within one invocation, the first included.
ATTEMPTS = 3
_PAUSE_SECONDS = 0.25


def new_idempotency_key() -> str:
    return f"idk_{secrets.token_hex(16)}"


def send_write(
    context: Context,
    method: str,
    path: str,
    *,
    operation: str,
    body: dict[str, Any],
    deadline: float,
    request_id: str,
    user_agent: str,
    keyed: bool,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """The engine's envelope for one write, pinned to one workspace and, when
    `keyed`, sent under `idempotency_key` or a new one.

    An engine's refusal is returned as it answered, its own
    `workspace_mismatch` included; a success from another workspace than the
    pinned one is refused. Every failure, Ctrl+C included, names the
    operation, the workspace and the key."""
    if idempotency_key is not None and not _KEY.fullmatch(idempotency_key):
        raise ClientError(
            "invalid_arguments",
            "An idempotency key is a token of 8 to 128 letters, digits and _.:-, starting with a letter or digit.",
        )
    key = (idempotency_key or new_idempotency_key()) if keyed else None
    workspace = context.workspace_id
    try:
        transport.encode_body(body)
        if idempotency_key is not None and workspace is None:
            raise ClientError("invalid_arguments", "Reusing a key requires a pinned context or --expected-workspace.")
        workspace = transport.pin_workspace(context, deadline=deadline, request_id=request_id, user_agent=user_agent)
        envelope = _deliver(context, method, transport.workspace_target(path, workspace), operation=operation,
                            body=body, deadline=deadline, request_id=request_id, user_agent=user_agent, key=key)
        meta = envelope["meta"]
        if key is not None:
            meta["idempotency_key"] = key
        meta["expected_workspace"] = workspace
        if envelope["ok"] and envelope.get("workspace_id") != workspace:
            raise ClientError("workspace_mismatch", "The write was answered by another workspace.",
                              details={"context": context.name, "expected": workspace,
                                       "answered": envelope.get("workspace_id")})
        return envelope
    except ClientError as error:
        _name(error, operation=operation, key=key, workspace=workspace)
        raise
    except KeyboardInterrupt:
        interrupted = ClientError("interrupted", "Interrupted. Work the engine accepted continues.")
        _name(interrupted, operation=operation, key=key, workspace=workspace)
        raise interrupted from None


def _deliver(context: Context, method: str, target: str, *, operation: str, body: dict[str, Any],
             deadline: float, request_id: str, user_agent: str, key: str | None) -> dict[str, Any]:
    """The engine's envelope, resending a keyed write after a failure that left
    it unsent or its reply lost. Each attempt reads discovery afresh."""
    headers = None if key is None else {IDEMPOTENCY_KEY_HEADER: key}
    attempt = 1
    while True:
        try:
            return transport.send(context, method, target, operation=operation, deadline=deadline,
                                  request_id=request_id, user_agent=user_agent, body=body, headers=headers)
        except ClientError as error:
            pause = _PAUSE_SECONDS * attempt
            # A resend with no time left after its pause fails on the deadline
            # alone, and that answer would replace this one, which says what
            # became of the write.
            if (key is None or error.code not in _RESENDABLE or attempt >= ATTEMPTS
                    or deadline - time.monotonic() <= pause):
                raise
            time.sleep(pause)
            attempt += 1


def _name(error: ClientError, *, operation: str, key: str | None, workspace: str | None) -> None:
    """What a caller needs to retry the write safely, on any failure of it."""
    error.details.update({"operation": operation, "workspace_id": workspace})
    if key is not None:
        error.idempotency_key = key
        error.details["idempotency_key"] = key
