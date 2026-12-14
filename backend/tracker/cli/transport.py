"""One request to the engine over loopback, answered as the engine's envelope.

`http.client` directly: it follows no redirect and consults no proxy, so a
request reaches the configured address or fails. A reply is accepted only as
an envelope of this contract's major version for the operation asked; anything
else (an older engine, another program on the port) is `contract_incompatible`.
Discovery contexts authenticate the complete response before interpreting it.
Only plain HTTP is spoken: a discovery record naming an HTTPS engine is refused.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import socket
import threading
import time
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from tracker.agents.operations.outcomes import EXPECTED_WORKSPACE_QUERY, OUTCOMES, compatible
from tracker.cli import credentials, interrupt
from tracker.cli.contexts import Context
from tracker.cli.errors import ClientError
from tracker.platform.agent_hosts import CREDENTIAL_HEADER, HOST_HEADER, Host, running_host
from tracker.platform.cli_context import WORKSPACE
from tracker.platform.local_http import (
    PROOF_HEADER,
    Client,
    authorization,
    response_proof,
)

PREFIX = "/api/agent/v1"
REQUEST_ID_HEADER = "X-RoleBand-Request-Id"
#: The bounded part of the deadline spent connecting.
CONNECT_SECONDS = 3.0
#: A reply larger than this is refused rather than buffered.
MAX_REPLY_BYTES = 16 * 1024 * 1024
#: The code an engine that accepts only signed requests refuses an unsigned one with.
_SIGNATURE_REQUIRED = "engine-locked"
_ENVELOPE_KEYS = {"contract_version", "request_id", "workspace_id", "operation", "ok", "data", "meta", "warnings", "error"}
#: The failures after which a request is sent once more when discovery changed
#: meanwhile, within its deadline. An unverified reply came from a listener
#: that did not hold the key the request was signed with, such as an API
#: process started since discovery was read, so any request follows it; a
#: write goes as it was, under the same key and expected workspace, so one that
#: did land is not made twice. A read also follows a failed connection, since
#: reading again changes nothing.
_FOLLOW_ANY = frozenset({"transport_unverified"})
_FOLLOW_READ = frozenset({"engine_unavailable", "transport_error", "transport_unverified"})


def pin_workspace(context: Context, *, deadline: float, request_id: str, user_agent: str) -> str:
    """The one workspace an invocation writes to, through every retry of its
    mutations: the context's pin, else the one the engine's status names."""
    if context.workspace_id is not None:
        return context.workspace_id
    envelope = get(context, path_for("status"), operation="status", deadline=deadline,
                   request_id=request_id, user_agent=user_agent)
    if not envelope["ok"]:
        raise _refusal(envelope["error"])
    workspace = envelope.get("workspace_id")
    if not isinstance(workspace, str) or not WORKSPACE.fullmatch(workspace):
        raise ClientError("contract_incompatible", "The engine did not establish a workspace for the write.")
    return workspace


def _refusal(error: dict[str, Any]) -> ClientError:
    """An engine's refusal as the client's own failure. A newer engine of this
    contract may answer a code this client's table lacks: that is an internal
    failure naming the engine's code."""
    code, details = error["code"], dict(error["details"])
    if code not in OUTCOMES:
        code, details["engine_code"] = "internal_error", code
    return ClientError(code, error["message"], details=details, next_actions=error["next_actions"])


def workspace_target(path: str, workspace: str) -> str:
    return path + ("&" if "?" in path else "?") + EXPECTED_WORKSPACE_QUERY + "=" + workspace


def path_for(*segments: str, query: dict[str, str] | None = None) -> str:
    path = "/".join([PREFIX, *(quote(segment, safe="") for segment in segments)])
    return f"{path}?{urlencode(query)}" if query else path


def get(
    context: Context,
    path: str,
    *,
    operation: str,
    deadline: float,
    request_id: str,
    user_agent: str,
) -> dict[str, Any]:
    """The engine's envelope for `operation`, whether it succeeded or not."""
    return send(
        context, "GET", path, operation=operation, deadline=deadline, request_id=request_id, user_agent=user_agent
    )


def send(
    context: Context,
    method: str,
    path: str,
    *,
    operation: str,
    deadline: float,
    request_id: str,
    user_agent: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """`get` for any method, with an optional JSON object body and extra headers.

    A call under a host carries that host's credential (decision 0048), made
    and registered on the first call that finds none saved for the context's
    workspace. When the engine does not know the credential because the
    context now reaches another workspace, the call is sent once more with
    that workspace's credential."""
    payload = encode_body(body)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ClientError("deadline_exceeded", "The deadline passed before the request was sent.")
    host = running_host(os.environ)
    store = None if host is None else credentials.Store(host)
    call = Call(context, deadline=deadline, request_id=request_id, user_agent=user_agent)
    credential = None if store is None else _credential(call, store)
    envelope = call.send(method, path, operation=operation, payload=payload,
                         headers=_with_credential(headers, credential))
    if store is None or credential is None or _refused_as(envelope) != "credential_unknown":
        return envelope
    moved = call.workspace()
    if moved is None:
        return envelope
    if moved != (store.for_context(context.name) or ("", None))[0]:
        try:
            with store.locked():
                store.remember(context.name, moved)
        except OSError:
            return envelope
    # Another command may have moved the context already: what decides is
    # whether the workspace it reaches now holds a credential other than the one sent.
    again = _credential(call, store)
    if again is None or again == credential:
        return envelope
    return call.send(method, path, operation=operation, payload=payload, headers=_with_credential(headers, again))


@dataclass(frozen=True)
class Call:
    """One invocation's way to the engine: its context, deadline and request id."""

    context: Context
    deadline: float
    request_id: str
    user_agent: str

    def send(self, method: str, path: str, *, operation: str, payload: bytes | None,
             headers: dict[str, str] | None) -> dict[str, Any]:
        """One request, sent once more to the engine discovery names now when it
        changed after a failure that allows it (`_FOLLOW_READ`, `_FOLLOW_ANY`)."""
        context = self.context
        discovery = _discovery(context)
        try:
            return _send(context, method, path, operation=operation, deadline=self.deadline,
                         request_id=self.request_id, user_agent=self.user_agent, payload=payload,
                         headers=headers, discovery=discovery)
        except ClientError as error:
            if discovery is None or error.code not in (_FOLLOW_READ if method == "GET" else _FOLLOW_ANY):
                raise
            refreshed = _discovery(context)
            if refreshed is None or (refreshed.endpoint, refreshed.secret) == (discovery.endpoint, discovery.secret):
                raise
            return _send(context, method, path, operation=operation, deadline=self.deadline,
                         request_id=self.request_id, user_agent=self.user_agent, payload=payload,
                         headers=headers, discovery=refreshed)

    def workspace(self, credential: str | None = None) -> str | None:
        """The workspace the engine's `status` names, asked with `credential` or
        none; None when it does not answer one."""
        try:
            envelope = self.send("GET", path_for("status"), operation="status", payload=None,
                                 headers=_with_credential(None, credential))
        except ClientError:
            return None
        workspace = envelope.get("workspace_id") if envelope.get("ok") is True else None
        return workspace if isinstance(workspace, str) and WORKSPACE.fullmatch(workspace) else None

    def register(self, host: Host, saved: credentials.Saved, workspace: str) -> str | None:
        """Register `saved` for `host`'s app with the engine of `workspace` and
        say the state it gave it; None when that engine did not take it, which
        includes an engine that now holds another workspace."""
        body = {"app": host, "id": saved.id, "secret_sha256": hashlib.sha256(saved.secret.encode()).hexdigest()}
        try:
            envelope = self.send("POST", workspace_target(REGISTER_PATH, workspace), operation=REGISTER_OPERATION,
                                 payload=encode_body(body), headers=None)
        except ClientError:
            return None
        if envelope.get("workspace_id") != workspace:
            return None
        data = envelope.get("data") if envelope.get("ok") is True else None
        state = data.get("state") if isinstance(data, dict) else None
        return state if state in ("active", "pending", "revoked") else None


#: Where the command registers a credential, and the operation its envelope names (decision 0048).
REGISTER_PATH = "/api/agent/credentials"
REGISTER_OPERATION = "credential.register"


def _with_credential(headers: dict[str, str] | None, credential: str | None) -> dict[str, str] | None:
    return headers if credential is None else {**(headers or {}), CREDENTIAL_HEADER: credential}


def _refused_as(envelope: dict[str, Any]) -> str | None:
    error = envelope.get("error") if envelope.get("ok") is False else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else None


def _credential(call: Call, store: credentials.Store) -> str | None:
    """The credential header for this call: the one saved for the context's
    workspace, else a new one made, saved and registered (`ensure_credential`).
    None when there is none to send."""
    context = call.context
    found = store.for_context(context.name)
    if found is not None and found[1].registered and context.workspace_id in (None, found[0]):
        return found[1].header
    result = ensure_credential(call, store, renew=False)
    return result.header if result is not None else None


@dataclass(frozen=True)
class Ensured:
    workspace_id: str
    #: `active`, `pending` or `revoked`, as the engine named it.
    state: str
    header: str
    #: Whether this call made and registered the credential.
    new: bool


def ensure_credential(call: Call, store: credentials.Store, *, renew: bool) -> Ensured | None:
    """The host's credential for the context's workspace, made, saved and
    registered when it has none, all under the file's lock. With `renew`, a
    saved credential the engine revoked or does not know is replaced by a new
    one, which then waits for the person. None when the workspace cannot be
    learned, the file cannot be written, or the engine takes no registration."""
    context = call.context
    try:
        with store.locked():
            workspace = context.workspace_id or call.workspace()
            if workspace is None:
                return None
            saved = store.for_workspace(workspace)
            new = saved is None
            if saved is not None and saved.registered and renew:
                state = _state_of(call, saved)
                if state in ("revoked", "unknown"):
                    saved, new = None, True
                elif state is not None:
                    store.remember(context.name, workspace)
                    return Ensured(workspace, state, saved.header, False)
            if saved is None:
                saved = credentials.make()
                # Kept before the engine hears of it, so it never holds one this file lacks.
                store.save(workspace, saved, context=context.name)
            else:
                store.remember(context.name, workspace)
            state = call.register(store.host, saved, workspace)
            if state is None:
                return None
            if not saved.registered:
                saved = replace(saved, registered=True)
                store.save(workspace, saved, context=context.name)
            return Ensured(workspace, state, saved.header, new)
    except OSError:
        return None


def _state_of(call: Call, saved: credentials.Saved) -> str | None:
    """What the engine makes of a saved credential: `active`, `pending`,
    `revoked`, `unknown`, or None when it gives no answer about it."""
    try:
        envelope = call.send("GET", path_for("status"), operation="status", payload=None,
                             headers=_with_credential(None, saved.header))
    except ClientError:
        return None
    if envelope.get("ok") is True:
        return "active"
    return {"credential_pending": "pending", "credential_revoked": "revoked",
            "credential_unknown": "unknown"}.get(_refused_as(envelope) or "")


def encode_body(body: dict[str, Any] | None) -> bytes | None:
    try:
        return None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise ClientError(
            "invalid_arguments", "The input is not JSON: it holds a value JSON cannot carry, such as NaN."
        ) from None


def _discovery(context: Context) -> Client | None:
    if context.state_dir is None:
        return None
    try:
        discovery = Client(context.state_dir)
    except FileNotFoundError:
        raise ClientError("engine_unavailable", "The app has no running engine. Open the app and try again.",
                          details={"context": context.name}) from None
    except (OSError, ValueError):
        raise ClientError("transport_unverified", "Private engine discovery is missing or unsafe.",
                          details={"context": context.name}) from None
    if urlsplit(discovery.endpoint).scheme != "http":
        raise ClientError(
            "contract_incompatible",
            "The engine at this context serves HTTPS, which this command cannot reach yet; it reaches only "
            "engines that serve plain HTTP. Use the roleband command that came with that engine.",
            details={"context": context.name},
        )
    return discovery


def _send(context: Context, method: str, path: str, *, operation: str, deadline: float,
          request_id: str, user_agent: str, payload: bytes | None, headers: dict[str, str] | None,
          discovery: Client | None) -> dict[str, Any]:
    if time.monotonic() >= deadline:
        raise _late(context, operation)
    signed_headers: dict[str, str] = {}
    signed = ""
    if discovery is not None:
        signed = authorization(discovery.secret, "control", method, path, discovery.endpoint, payload or b"")
        signed_headers = {"Authorization": signed, "Host": urlsplit(discovery.endpoint).netloc}
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _late(context, operation)
    connection = http.client.HTTPConnection(context.host, discovery.port if discovery else context.port,
                                            timeout=min(CONNECT_SECONDS, remaining))
    try:
        try:
            connection.connect()
        except OSError as error:
            if isinstance(error, TimeoutError) and time.monotonic() >= deadline:
                raise _late(context, operation) from None
            raise ClientError(
                "engine_unavailable",
                f"No engine answers at context {context.name!r}. Open the app, or start the engine for this context.",
                details={"context": context.name, "url": context.url, "reason": type(error).__name__},
            ) from None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ClientError("deadline_exceeded", "The deadline passed while connecting.")
        assert connection.sock is not None
        sock = interrupt.wrap(connection.sock)
        connection.sock = sock
        sock.settimeout(remaining)
        # A socket timeout bounds each receive, not the whole exchange: a peer
        # that trickles bytes would outlast it. The watchdog ends the exchange
        # at the deadline itself.
        expired = threading.Event()
        watchdog = threading.Timer(remaining, _expire, args=(sock, expired))
        watchdog.daemon = True
        watchdog.start()
        try:
            connection.request(
                    method,
                    path,
                    body=payload,
                    headers={
                        **(headers or {}),
                        **({"Content-Type": "application/json"} if payload is not None else {}),
                        "Accept": "application/json",
                        "User-Agent": user_agent,
                        REQUEST_ID_HEADER: request_id,
                        # The host this command runs under, for the person's activity list.
                        **({HOST_HEADER: host} if (host := running_host(os.environ)) else {}),
                        **signed_headers,
                    },
                )
            response = connection.getresponse()
            reply = response.read(MAX_REPLY_BYTES + 1)
        except (TimeoutError, http.client.HTTPException, OSError) as error:
            if expired.is_set() or isinstance(error, TimeoutError):
                raise _late(context, operation) from None
            raise ClientError(
                "transport_error",
                "The connection to the engine failed before a reply arrived.",
                details={"context": context.name, "reason": type(error).__name__},
            ) from None
        finally:
            watchdog.cancel()
        if expired.is_set():
            raise _late(context, operation)
    finally:
        connection.close()
    if len(reply) > MAX_REPLY_BYTES:
        raise ClientError("transport_error", "The engine's reply is larger than the client accepts.")
    if discovery is not None:
        proofs = response.headers.get_all(PROOF_HEADER, [])
        if len(proofs) != 1 or not hmac.compare_digest(
            proofs[0].encode("utf-8"), response_proof(discovery.secret, signed, response.status, reply).encode("ascii")
        ):
            raise ClientError("transport_unverified", "The listener did not authenticate as this engine.")
    envelope = _envelope(reply, status=response.status, content_type=response.getheader("Content-Type", ""),
                         operation=operation, context=context)
    if EXPECTED_WORKSPACE_QUERY in parse_qs(urlsplit(path).query) and _refuses_workspace_field(envelope):
        # The write cannot succeed against this engine whatever else it refused, so
        # the version gap leads; the engine's own errors stay in the details.
        raise ClientError(
            "contract_incompatible",
            "The engine is older than this command and cannot check which workspace a write is for, "
            "so it wrote nothing. If it is the app's engine, quit and reopen RoleBand; otherwise use "
            "the roleband command of that engine's version. Then run the command again.",
            details={"context": context.name, "field": EXPECTED_WORKSPACE_QUERY,
                     "engine_errors": envelope["error"]["details"]["errors"]},
        )
    return envelope


def _expire(sock: socket.socket, expired: threading.Event) -> None:
    expired.set()
    interrupt.expire(sock)
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _late(context: Context, operation: str) -> ClientError:
    return ClientError(
        "deadline_exceeded",
        "The engine did not answer before the deadline. Accepted work, if any, continues.",
        details={"context": context.name, "operation": operation},
    )


def _envelope(body: bytes, *, status: int, content_type: str, operation: str, context: Context) -> dict[str, Any]:
    incompatible = ClientError(
        "contract_incompatible",
        "The engine at this context does not answer this client's agent contract. Update the app or the client.",
        details={"http_status": status},
    )
    if not content_type.startswith("application/json"):
        raise incompatible
    try:
        envelope = json.loads(body)
    except ValueError:
        raise incompatible from None
    if status in (401, 403) and _signature_required(envelope):
        raise ClientError(
            "transport_unverified",
            "The engine at this context requires private discovery. Select the app's discovery context.",
            details={"context": context.name, "trust": "signed_local_http"},
        )
    if not isinstance(envelope, dict) or not set(envelope) >= _ENVELOPE_KEYS:
        raise incompatible
    if not compatible(envelope.get("contract_version")):
        incompatible.details["contract_version"] = envelope.get("contract_version")
        raise incompatible
    if (
        envelope.get("operation") != operation
        or not isinstance(envelope.get("ok"), bool)
        or not isinstance(envelope.get("request_id"), str)
        or not isinstance(envelope.get("workspace_id"), str | None)
        or not isinstance(envelope.get("meta"), dict)
        or not isinstance(envelope.get("warnings"), list)
    ):
        raise incompatible
    if envelope["ok"] is False and not _is_error(envelope.get("error")):
        raise incompatible
    return envelope


def _refuses_workspace_field(envelope: dict[str, Any]) -> bool:
    """Whether an engine refused a write for not knowing the expected-workspace field.

    An engine from before that field validates every query field as operation
    input and refuses an unknown one before any receipt or write, naming it in
    the error's location. Those engines no longer change, so their reply is a
    fixed shape to recognise."""
    error = envelope.get("error")
    if envelope["ok"] or not isinstance(error, dict) or error.get("code") != "invalid_input":
        return False
    problems = error.get("details", {}).get("errors")
    return isinstance(problems, list) and any(
        isinstance(problem, dict)
        and problem.get("location") == [EXPECTED_WORKSPACE_QUERY]
        and problem.get("type") == "extra_forbidden"
        for problem in problems
    )


def _signature_required(reply: object) -> bool:
    detail = reply.get("detail") if isinstance(reply, dict) else None
    return isinstance(detail, dict) and detail.get("code") == _SIGNATURE_REQUIRED


def _is_error(error: object) -> bool:
    """Whether a failure carries every field the client reads from it."""
    return (
        isinstance(error, dict)
        and isinstance(error.get("code"), str)
        and isinstance(error.get("message"), str)
        and isinstance(error.get("retryable"), bool)
        and isinstance(error.get("details"), dict)
        and isinstance(error.get("next_actions"), list)
    )
