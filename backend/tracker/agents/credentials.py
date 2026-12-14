"""Assistant credentials: which app a call comes from, as the engine accepted it.

Each app (`agent_hosts.HOSTS`) holds at most one active credential per
workspace, and at most one waiting for the person
([decision 0048](../../../docs/decisions/0048-each-assistant-app-holds-a-credential.md)).
The command makes the secret and registers its SHA-256 hash; a call carries
`<id>.<secret>` in `CREDENTIAL_HEADER`, and the engine keeps nothing it could
sign or answer with.

- `register` makes an app's first credential active at once, and every later
  one pending until the person allows it (`allow`), which retires the one it
  replaces.
- `identify` names the caller. An active credential names its app, which is
  then the principal of the call's receipts, activity rows and feed positions.
  A pending, revoked or unknown credential is refused. With no credential the
  header names the app only while that app has never held a credential; after
  that the call is `other`. Every call without a credential acts as
  `LEGACY_AGENT_PRINCIPAL`.

Nothing here commits: the route that calls it owns the transaction.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.receipts import LEGACY_AGENT_PRINCIPAL
from tracker.db.models import AgentCredential
from tracker.platform.agent_hosts import HOSTS, OTHER, caller
from tracker.platform.locks import advisory_xact_lock_pair

#: The two-int lock namespace for one app's credentials (see `tracker/platform/locks.py`).
CREDENTIAL_LOCK_NAMESPACE = 91256

CredentialState = Literal["active", "pending", "revoked"]

_ID = re.compile(r"[0-9a-f]{32}")
_SECRET = re.compile(r"[0-9a-f]{64}")
_HASH = _SECRET


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


def parse(value: str) -> tuple[str, str] | None:
    """The id and secret of a header value `<id>.<secret>`, or None when it is not one."""
    credential_id, _, secret = value.partition(".")
    return (credential_id, secret) if _ID.fullmatch(credential_id) and _SECRET.fullmatch(secret) else None


def valid_registration(credential_id: str, secret_hash: str) -> bool:
    return bool(_ID.fullmatch(credential_id) and _HASH.fullmatch(secret_hash))


class CredentialRefused(Exception):
    """A call whose credential the engine will not act on. `app` is the app the
    credential was registered for, or `other` for one it does not know."""

    def __init__(self, code: Literal["credential_pending", "credential_revoked", "credential_unknown"],
                 app: str) -> None:
        super().__init__(code)
        self.code = code
        self.app = app


@dataclass(frozen=True)
class Caller:
    #: The app whose choices narrow the call: a host in `HOSTS`, or `OTHER`.
    app: str
    principal_id: str
    credentialed: bool
    #: When the app's first credential became active. An `agent` receipt or
    #: feed position from before then is the app's own, made before it held one.
    since: datetime | None = None

    @property
    def legacy_principal(self) -> str | None:
        """The principal whose receipts and positions this caller may continue."""
        return LEGACY_AGENT_PRINCIPAL if self.credentialed else None


async def _lock(session: AsyncSession, workspace_id: str, app: str) -> None:
    key = int.from_bytes(hashlib.sha256(f"{workspace_id}\x1f{app}".encode()).digest()[:4], "big", signed=True)
    await advisory_xact_lock_pair(session, CREDENTIAL_LOCK_NAMESPACE, key)


async def _first_active(session: AsyncSession, workspace_id: str, app: str) -> datetime | None:
    """When `app` first held an active credential in this workspace; None if it never has."""
    return await session.scalar(
        select(func.min(AgentCredential.allowed_at)).where(
            AgentCredential.workspace_id == workspace_id,
            AgentCredential.app == app,
            AgentCredential.allowed_at.is_not(None),
        )
    )


async def identify(session: AsyncSession, workspace_id: str, *, host_header: str | None,
                   credential: str | None) -> Caller:
    """The caller of one request. Raises `CredentialRefused` for a credential
    that is pending, revoked, malformed or not this workspace's."""
    if credential is not None:
        parsed = parse(credential)
        if parsed is None:
            raise CredentialRefused("credential_unknown", OTHER)
        credential_id, secret = parsed
        row = await session.get(AgentCredential, credential_id)
        if (row is None or row.workspace_id != workspace_id
                or not hmac.compare_digest(row.secret_hash, hash_secret(secret))):
            raise CredentialRefused("credential_unknown", OTHER)
        if row.state != "active":
            raise CredentialRefused("credential_pending" if row.state == "pending" else "credential_revoked", row.app)
        return Caller(row.app, row.app, True, await _first_active(session, workspace_id, row.app))
    named = caller(host_header)
    if named in HOSTS and await _first_active(session, workspace_id, named) is not None:
        named = OTHER
    return Caller(named, LEGACY_AGENT_PRINCIPAL, False)


async def register(session: AsyncSession, workspace_id: str, app: str, credential_id: str,
                   secret_hash: str) -> CredentialState | None:
    """Record a credential the command made for `app` and say its state: active
    when the app never held one, else pending. Registering the same id and hash
    again answers its current state. None when the id is taken by another
    credential, which the command answers by making a new one."""
    await _lock(session, workspace_id, app)
    existing = await session.get(AgentCredential, credential_id)
    if existing is not None:
        same = (existing.workspace_id == workspace_id and existing.app == app
                and hmac.compare_digest(existing.secret_hash, secret_hash))
        return existing.state if same else None  # type: ignore[return-value]
    now = datetime.now(UTC)
    if await _first_active(session, workspace_id, app) is None:
        state: CredentialState = "active"
    else:
        state = "pending"
        # A newer request stands in for one still waiting.
        await session.execute(
            update(AgentCredential)
            .where(AgentCredential.workspace_id == workspace_id, AgentCredential.app == app,
                   AgentCredential.state == "pending")
            .values(state="revoked", revoked_at=now)
        )
    session.add(AgentCredential(
        id=credential_id, workspace_id=workspace_id, app=app, secret_hash=secret_hash, state=state,
        registered_at=now, allowed_at=now if state == "active" else None,
    ))
    await session.flush()
    return state


async def allow(session: AsyncSession, workspace_id: str, app: str) -> bool:
    """Make `app`'s pending credential its active one, retiring the one it
    replaces. False when none is pending."""
    await _lock(session, workspace_id, app)
    pending = await session.scalar(
        select(AgentCredential).where(
            AgentCredential.workspace_id == workspace_id, AgentCredential.app == app,
            AgentCredential.state == "pending",
        )
    )
    if pending is None:
        return False
    await session.execute(
        update(AgentCredential)
        .where(AgentCredential.workspace_id == workspace_id, AgentCredential.app == app,
               AgentCredential.state == "active")
        .values(state="revoked", revoked_at=datetime.now(UTC))
    )
    await session.flush()
    pending.state = "active"
    pending.allowed_at = datetime.now(UTC)
    await session.flush()
    return True


async def revoke(session: AsyncSession, workspace_id: str, app: str) -> bool:
    """Revoke `app`'s active and pending credentials. False when it held neither."""
    await _lock(session, workspace_id, app)
    revoked = await session.execute(
        update(AgentCredential)
        .where(AgentCredential.workspace_id == workspace_id, AgentCredential.app == app,
               AgentCredential.state.in_(("active", "pending")))
        .values(state="revoked", revoked_at=datetime.now(UTC))
        .returning(AgentCredential.id)
    )
    return bool(revoked.all())


@dataclass(frozen=True)
class AppCredential:
    """What Settings shows of one app's credentials."""

    #: `active`, `pending` (one waits, none is active), `revoked` (the last one
    #: was revoked) or None (the app never registered one).
    state: CredentialState | None
    #: When the active one was allowed, the pending one registered, or the last one revoked.
    since: datetime | None
    #: Whether a credential waits for the person beside an active one.
    waiting: bool


async def summary(session: AsyncSession, workspace_id: str) -> dict[str, AppCredential]:
    rows = (await session.scalars(
        select(AgentCredential).where(AgentCredential.workspace_id == workspace_id)
    )).all()
    found: dict[str, AppCredential] = {}
    for app in HOSTS:
        mine = [row for row in rows if row.app == app]
        active = next((row for row in mine if row.state == "active"), None)
        pending = next((row for row in mine if row.state == "pending"), None)
        if active is not None:
            found[app] = AppCredential("active", active.allowed_at, pending is not None)
        elif pending is not None:
            found[app] = AppCredential("pending", pending.registered_at, True)
        elif mine:
            last = max(mine, key=lambda row: row.revoked_at or row.registered_at)
            found[app] = AppCredential("revoked", last.revoked_at, False)
        else:
            found[app] = AppCredential(None, None, False)
    return found
