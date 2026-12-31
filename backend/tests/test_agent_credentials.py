"""Assistant credentials: which app a call comes from, as the engine accepted it.

`docs/decisions/0048-each-assistant-app-holds-a-credential.md`. Each case that
shows a credential working also shows the same call refused or treated
differently without it, so none passes because the engine ignores credentials.

The workspace is `scripts.seed_synthetic`'s, with its agent-task pursuits.
"""

from __future__ import annotations

import hashlib
import secrets

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from scripts.seed_synthetic import seed
from tests.snapshots import built_once
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.models import AgentActivity, AgentCredential, CommandReceipt
from tracker.platform.agent_hosts import CREDENTIAL_HEADER, HOST_HEADER

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

SETTINGS = "/api/intelligence/agents"
REGISTER = "/api/agent/credentials"


class Credential:
    """A credential the way the command makes one: id and secret here, only the hash sent."""

    def __init__(self, app: str) -> None:
        self.app = app
        self.id = secrets.token_hex(16)
        self.secret = secrets.token_hex(32)

    @property
    def registration(self) -> dict[str, str]:
        return {"app": self.app, "id": self.id, "secret_sha256": hashlib.sha256(self.secret.encode()).hexdigest()}

    def headers(self, host: str | None = None) -> dict[str, str]:
        """The headers a call carries: this credential, and the host header the
        call names, which defaults to the credential's own app."""
        return {CREDENTIAL_HEADER: f"{self.id}.{self.secret}", HOST_HEADER: host or self.app}


@pytest_asyncio.fixture
async def workspace(db_session, scratch_scope):
    async def build() -> None:
        await seed(db_session, 8, seed_value=1, derived=False, agent_tasks=True)
        await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
        await ensure_workspace_id(db_session)

    await built_once(db_session, "credentials", build)
    return db_session


async def _register(api_client, credential: Credential) -> dict:
    response = await api_client.post(REGISTER, json=credential.registration)
    body = response.json()
    assert response.status_code == 200 and body["ok"] is True, body
    assert body["operation"] == "credential.register"
    return body["data"]


async def _status(api_client, headers: dict[str, str]) -> dict:
    response = await api_client.get(f"{PREFIX}/status", headers=headers)
    body = response.json()
    assert response.status_code == 200, body
    return body["data"]["caller"]


async def _pursuits(api_client, headers: dict[str, str]):
    response = await api_client.get(f"{PREFIX}/pursuits", headers=headers)
    return response, response.json()


def _refused(response, body: dict, code: str, status: int = 403) -> dict:
    assert response.status_code == status and body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code
    return body["error"]


async def _activity(api_client, **params) -> list[dict]:
    response = await api_client.get("/api/agent-activity", params=params)
    assert response.status_code == 200, response.json()
    return response.json()["items"]


# --------------------------------------------------------------------------- #
# Two apps, each with its own access
# --------------------------------------------------------------------------- #


async def test_two_apps_with_credentials_get_their_own_access(api_client, workspace):
    claude, codex = Credential("claude-code"), Credential("codex")
    assert (await _register(api_client, claude))["state"] == "active"
    assert (await _register(api_client, codex))["state"] == "active"
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "not_shared"}})

    assert await _status(api_client, claude.headers()) == {"app": "claude-code", "credential": True}
    assert await _status(api_client, codex.headers()) == {"app": "codex", "credential": True}
    error = _refused(*await _pursuits(api_client, codex.headers()), "category_disabled")
    assert error["details"]["setting"] == "agent_access.apps.codex.categories.private_pursuit"
    response, body = await _pursuits(api_client, claude.headers())
    assert response.status_code == 200 and body["data"]["items"], body


async def test_a_credential_names_its_app_whatever_header_it_sends(api_client, workspace):
    """A forged header: Codex's credential with a header naming Claude Code
    acts as Codex, and is refused what Codex is held back from."""
    claude, codex = Credential("claude-code"), Credential("codex")
    await _register(api_client, claude)
    await _register(api_client, codex)
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "not_shared"}})

    forged = codex.headers(host="claude-code")
    assert await _status(api_client, forged) == {"app": "codex", "credential": True}
    _refused(*await _pursuits(api_client, forged), "category_disabled")


async def test_a_header_alone_names_an_app_only_until_the_app_holds_a_credential(api_client, workspace):
    await api_client.patch(f"{SETTINGS}/apps/other", json={"categories": {"private_pursuit": "not_shared"}})
    header_only = {HOST_HEADER: "claude-code"}
    # A connection made before credentials keeps working as the app it names.
    assert await _status(api_client, header_only) == {"app": "claude-code", "credential": False}
    response, _body = await _pursuits(api_client, header_only)
    assert response.status_code == 200

    await _register(api_client, Credential("claude-code"))

    # Now the header is anyone's word: the call is `other`, and gets what other apps get.
    assert await _status(api_client, header_only) == {"app": "other", "credential": False}
    _refused(*await _pursuits(api_client, header_only), "category_disabled")
    # An app that has never held one is still named by its header.
    assert await _status(api_client, {HOST_HEADER: "codex"}) == {"app": "codex", "credential": False}


# --------------------------------------------------------------------------- #
# Revocation, and a credential that waits for the person
# --------------------------------------------------------------------------- #


async def test_revoking_one_app_leaves_the_other_working(api_client, workspace):
    claude, codex = Credential("claude-code"), Credential("codex")
    await _register(api_client, claude)
    await _register(api_client, codex)

    response = await api_client.post(f"{SETTINGS}/apps/claude-code/credential/revoke")
    assert response.status_code == 200, response.json()
    apps = {app["app"]: app for app in response.json()["apps"]}
    assert apps["claude-code"]["credential"]["state"] == "revoked"
    assert apps["codex"]["credential"]["state"] == "active"
    assert apps["other"]["credential"] is None

    error = _refused(*await _pursuits(api_client, claude.headers()), "credential_revoked")
    assert error["details"]["app"] == "claude-code"
    response, _body = await _pursuits(api_client, codex.headers())
    assert response.status_code == 200
    # The refusal is listed under the app whose credential it was.
    refused = await _activity(api_client, kind="refused")
    assert refused[0]["host"] == "claude-code"
    assert refused[0]["refusal"] == "credential_revoked"
    # Revoking again finds nothing to revoke.
    again = await api_client.post(f"{SETTINGS}/apps/claude-code/credential/revoke")
    assert again.status_code == 404 and again.json()["detail"]["code"] == "credential-not-found"


async def test_a_new_credential_after_one_waits_for_the_person(api_client, workspace):
    first = Credential("claude-code")
    await _register(api_client, first)
    await api_client.post(f"{SETTINGS}/apps/claude-code/credential/revoke")

    second = Credential("claude-code")
    assert (await _register(api_client, second))["state"] == "pending"
    error = _refused(*await _pursuits(api_client, second.headers()), "credential_pending", status=409)
    assert error["details"]["app"] == "claude-code"
    apps = {app["app"]: app for app in (await api_client.get(SETTINGS)).json()["apps"]}
    assert apps["claude-code"]["credential"]["state"] == "pending"

    response = await api_client.post(f"{SETTINGS}/apps/claude-code/credential/allow")
    assert response.status_code == 200, response.json()

    response, _body = await _pursuits(api_client, second.headers())
    assert response.status_code == 200
    _refused(*await _pursuits(api_client, first.headers()), "credential_revoked")
    again = await api_client.post(f"{SETTINGS}/apps/claude-code/credential/allow")
    assert again.status_code == 404 and again.json()["detail"]["code"] == "credential-not-found"


async def test_allowing_a_waiting_credential_retires_the_active_one(api_client, workspace):
    """A caller that names an app cannot take it over while the app holds a
    credential: its own waits, and the app keeps working until the person allows it."""
    held, newcomer = Credential("codex"), Credential("codex")
    await _register(api_client, held)
    assert (await _register(api_client, newcomer))["state"] == "pending"

    response, _body = await _pursuits(api_client, held.headers())
    assert response.status_code == 200
    apps = {app["app"]: app for app in (await api_client.get(SETTINGS)).json()["apps"]}
    assert apps["codex"]["credential"] == {**apps["codex"]["credential"], "state": "active", "waiting": True}

    await api_client.post(f"{SETTINGS}/apps/codex/credential/allow")
    _refused(*await _pursuits(api_client, held.headers()), "credential_revoked")
    response, _body = await _pursuits(api_client, newcomer.headers())
    assert response.status_code == 200


@pytest.mark.parametrize("value", ["not-a-credential", f"{'a' * 32}.{'b' * 64}", f"{'A' * 32}.{'b' * 64}"])
async def test_an_unknown_or_malformed_credential_is_refused(api_client, workspace, value):
    error = _refused(*await _pursuits(api_client, {CREDENTIAL_HEADER: value, HOST_HEADER: "codex"}),
                     "credential_unknown")
    assert error["details"]["app"] == "other"
    refused = await _activity(api_client, kind="refused")
    assert refused[0]["host"] == "other" and refused[0]["refusal"] == "credential_unknown"


async def test_a_known_id_with_another_secret_is_refused(api_client, workspace):
    real = Credential("codex")
    await _register(api_client, real)
    guessed = {CREDENTIAL_HEADER: f"{real.id}.{secrets.token_hex(32)}"}
    _refused(*await _pursuits(api_client, guessed), "credential_unknown")


async def test_a_credential_from_another_workspace_is_refused(api_client, workspace):
    """A scratch copy that takes a new workspace identity accepts none of the original's."""
    copied = Credential("codex")
    await _register(api_client, copied)
    await workspace.execute(update(AgentCredential).values(workspace_id="ws_" + "0" * 32))
    await workspace.commit()

    _refused(*await _pursuits(api_client, copied.headers()), "credential_unknown")
    # And there the app holds none, so its next credential is its first.
    assert (await _register(api_client, Credential("codex")))["state"] == "active"


# --------------------------------------------------------------------------- #
# Registration
# --------------------------------------------------------------------------- #


async def test_registration_keeps_only_the_hash(api_client, workspace):
    credential = Credential("claude-code")
    await _register(api_client, credential)
    row = await workspace.scalar(select(AgentCredential).where(AgentCredential.id == credential.id))
    assert row is not None and row.secret_hash == credential.registration["secret_sha256"]
    assert credential.secret not in {row.id, row.secret_hash}
    # Registering the same credential again answers its state and adds nothing.
    assert (await _register(api_client, credential))["state"] == "active"
    count = len((await workspace.scalars(select(AgentCredential))).all())
    assert count == 1


@pytest.mark.parametrize("change", [
    {"app": "other"}, {"app": "gemini"}, {"id": "short"}, {"secret_sha256": "z" * 64}, {"extra": "field"},
])
async def test_registration_takes_only_a_host_app_an_id_and_a_hash(api_client, workspace, change):
    body = {**Credential("codex").registration, **change}
    response = await api_client.post(REGISTER, json=body)
    _refused(response, response.json(), "invalid_input", status=422)


async def test_an_id_taken_by_another_credential_is_refused(api_client, workspace):
    held = Credential("codex")
    await _register(api_client, held)
    clash = Credential("codex")
    clash.id = held.id
    response = await api_client.post(REGISTER, json=clash.registration)
    error = _refused(response, response.json(), "invalid_input", status=422)
    assert error["details"] == {"field": "id", "reason": "taken"}


async def test_registration_is_refused_while_agent_access_is_off(api_client, workspace):
    await set_agent_access(workspace, AgentAccessConfig(enabled=False))
    await workspace.commit()
    response = await api_client.post(REGISTER, json=Credential("codex").registration)
    _refused(response, response.json(), "access_disabled")
    assert (await workspace.scalars(select(AgentCredential))).all() == []


async def test_an_app_the_person_lets_only_read_still_registers(api_client, workspace):
    await set_agent_access(workspace, AgentAccessConfig(enabled=True, allow_writes=False))
    await workspace.commit()
    assert (await _register(api_client, Credential("codex")))["state"] == "active"


# --------------------------------------------------------------------------- #
# Retry attribution
# --------------------------------------------------------------------------- #


async def _first_pursuit(api_client, headers: dict[str, str]) -> dict:
    response, body = await _pursuits(api_client, headers)
    assert response.status_code == 200, body
    return body["data"]["items"][0]


async def _patch(api_client, item: dict, key: str, headers: dict[str, str], stage: str = "applied"):
    response = await api_client.patch(
        f"{PREFIX}/pursuits/{item['opportunity_id']}",
        json={"if_revision": item["revision"], "stage": stage},
        headers={**headers, IDEMPOTENCY_KEY_HEADER: key},
    )
    return response, response.json()


async def test_a_retry_that_crosses_the_upgrade_replays_and_writes_once(api_client, workspace):
    """An app wrote under a key before it held a credential, lost the reply,
    and retries after the upgrade: the write is replayed, not made twice."""
    key = "idk_" + "1" * 32
    item = await _first_pursuit(api_client, {HOST_HEADER: "claude-code"})
    response, first = await _patch(api_client, item, key, {HOST_HEADER: "claude-code"})
    assert response.status_code == 200 and first["meta"]["replayed"] is False, first

    claude = Credential("claude-code")
    await _register(api_client, claude)
    response, retried = await _patch(api_client, item, key, claude.headers())
    assert response.status_code == 200, retried
    assert retried["meta"]["replayed"] is True
    assert retried["data"] == first["data"]
    receipts = (await workspace.scalars(select(CommandReceipt))).all()
    assert [receipt.principal_id for receipt in receipts] == ["agent"]

    found = await api_client.get(f"{PREFIX}/receipts", params={"operation": "pursuits.patch", "key": key},
                                 headers=claude.headers())
    assert found.status_code == 200, found.json()


async def test_a_write_that_ran_while_the_credential_registered_is_replayed(api_client, workspace):
    """A header-only write admitted before the app's first credential committed
    can be recorded after the credential's allowed time; its retry still
    replays it rather than writing again."""
    key = "idk_" + "6" * 32
    item = await _first_pursuit(api_client, {HOST_HEADER: "claude-code"})
    claude = Credential("claude-code")
    await _register(api_client, claude)
    # The write was admitted under the header while the registration was still
    # open: its rows carry the app, and its receipt is younger than allowed_at.
    await workspace.execute(update(AgentCredential).values(allowed_at=None))
    await workspace.commit()
    response, first = await _patch(api_client, item, key, {HOST_HEADER: "claude-code"})
    assert response.status_code == 200 and first["meta"]["replayed"] is False, first
    receipt = (await workspace.scalars(select(CommandReceipt))).one()
    await workspace.execute(update(AgentCredential).values(allowed_at=receipt.created_at.replace(year=2000)))
    await workspace.commit()

    response, retried = await _patch(api_client, item, key, claude.headers())
    assert response.status_code == 200, retried
    assert retried["meta"]["replayed"] is True
    assert retried["data"] == first["data"]
    assert len((await workspace.scalars(select(CommandReceipt))).all()) == 1


async def test_another_app_does_not_replay_a_legacy_receipt_it_did_not_make(api_client, workspace):
    key = "idk_" + "2" * 32
    item = await _first_pursuit(api_client, {HOST_HEADER: "claude-code"})
    response, _first = await _patch(api_client, item, key, {HOST_HEADER: "claude-code"})
    assert response.status_code == 200

    codex = Credential("codex")
    await _register(api_client, codex)
    found = await api_client.get(f"{PREFIX}/receipts", params={"operation": "pursuits.patch", "key": key},
                                 headers=codex.headers())
    _refused(found, found.json(), "not_found", status=404)


async def test_an_app_refused_under_a_key_does_not_replay_another_apps_receipt_for_it(api_client, workspace):
    """Only the write's own change row carries the key and names the app that
    wrote; the refused app's attempt under the same key does not let it adopt
    the receipt."""
    key = "idk_" + "5" * 32
    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "not_shared"}})
    item = await _first_pursuit(api_client, {HOST_HEADER: "claude-code"})
    response, refused = await _patch(api_client, item, key, {HOST_HEADER: "codex"})
    _refused(response, refused, "category_disabled")
    response, _written = await _patch(api_client, item, key, {HOST_HEADER: "claude-code"})
    assert response.status_code == 200
    keyed = (await workspace.execute(
        select(AgentActivity.host, AgentActivity.kind).where(AgentActivity.idempotency_key == key)
    )).all()
    assert [tuple(row) for row in keyed] == [("claude-code", "change")]
    refusals = (await workspace.scalars(
        select(AgentActivity.host).where(AgentActivity.kind == "refused", AgentActivity.refusal == "category_disabled")
    )).all()
    assert refusals == ["codex"]

    await api_client.patch(f"{SETTINGS}/apps/codex", json={"categories": {"private_pursuit": "shared"}})
    codex, claude = Credential("codex"), Credential("claude-code")
    await _register(api_client, codex)
    await _register(api_client, claude)
    found = await api_client.get(f"{PREFIX}/receipts", params={"operation": "pursuits.patch", "key": key},
                                 headers=codex.headers())
    _refused(found, found.json(), "not_found", status=404)
    # The control: the app that wrote it still finds it.
    found = await api_client.get(f"{PREFIX}/receipts", params={"operation": "pursuits.patch", "key": key},
                                 headers=claude.headers())
    assert found.status_code == 200, found.json()


async def test_registration_for_another_workspace_is_refused(api_client, workspace):
    response = await api_client.post(f"{REGISTER}?_roleband_workspace=ws_{'e' * 32}",
                                     json=Credential("codex").registration)
    _refused(response, response.json(), "workspace_mismatch", status=409)
    apps = {app["app"]: app for app in (await api_client.get(SETTINGS)).json()["apps"]}
    assert apps["codex"]["credential"]["state"] is None
    # The control: the workspace it reaches takes it.
    answered = response.json()["workspace_id"]
    response = await api_client.post(f"{REGISTER}?_roleband_workspace={answered}", json=Credential("codex").registration)
    assert response.status_code == 200 and response.json()["data"]["state"] == "active"


async def test_a_registration_larger_than_the_engine_takes_is_refused(api_client, workspace):
    body = {**Credential("codex").registration, "padding": "x" * 5000}
    response = await api_client.post(REGISTER, json=body)
    _refused(response, response.json(), "invalid_input", status=422)
    apps = {app["app"]: app for app in (await api_client.get(SETTINGS)).json()["apps"]}
    assert apps["codex"]["credential"]["state"] is None


async def test_each_app_keeps_its_own_receipts_under_one_key(api_client, workspace):
    """Two apps that happen to send one key write their own changes; without
    credentials the same pair is one principal, and the second is a conflict."""
    claude, codex = Credential("claude-code"), Credential("codex")
    await _register(api_client, claude)
    await _register(api_client, codex)
    key = "idk_" + "3" * 32
    response, listed = await _pursuits(api_client, claude.headers())
    one, two, three, four = listed["data"]["items"][:4]

    response, by_claude = await _patch(api_client, one, key, claude.headers())
    assert response.status_code == 200 and by_claude["meta"]["replayed"] is False, by_claude
    response, by_codex = await _patch(api_client, two, key, codex.headers())
    assert response.status_code == 200 and by_codex["meta"]["replayed"] is False, by_codex

    # The control: two calls without credentials share the legacy principal.
    legacy_key = "idk_" + "4" * 32
    await _patch(api_client, three, legacy_key, {})
    response, conflict = await _patch(api_client, four, legacy_key, {})
    _refused(response, conflict, "idempotency_conflict", status=409)

    changes = (await workspace.scalars(
        select(AgentActivity).where(AgentActivity.kind == "change", AgentActivity.idempotency_key == key)
    )).all()
    assert sorted((row.principal_id, row.host) for row in changes) == [
        ("claude-code", "claude-code"), ("codex", "codex"),
    ]


async def test_a_retry_by_the_same_app_replays_under_its_credential(api_client, workspace):
    claude = Credential("claude-code")
    await _register(api_client, claude)
    key = "idk_" + "5" * 32
    item = await _first_pursuit(api_client, claude.headers())
    await _patch(api_client, item, key, claude.headers())
    response, retried = await _patch(api_client, item, key, claude.headers())
    assert response.status_code == 200 and retried["meta"]["replayed"] is True, retried
    # Another app's call under that key does not see Claude Code's receipt.
    codex = Credential("codex")
    await _register(api_client, codex)
    found = await api_client.get(f"{PREFIX}/receipts", params={"operation": "pursuits.patch", "key": key},
                                 headers=codex.headers())
    _refused(found, found.json(), "not_found", status=404)


# --------------------------------------------------------------------------- #
# The changes feed
# --------------------------------------------------------------------------- #


async def _feed(api_client, headers: dict[str, str], since: str | None = None):
    params = {} if since is None else {"since": since}
    response = await api_client.get(f"{PREFIX}/changes", params=params, headers=headers)
    return response, response.json()


async def test_a_feed_position_taken_before_the_upgrade_continues_after_it(api_client, workspace):
    response, first = await _feed(api_client, {HOST_HEADER: "claude-code"})
    assert response.status_code == 200, first
    claude, codex = Credential("claude-code"), Credential("codex")
    await _register(api_client, claude)
    await _register(api_client, codex)

    response, continued = await _feed(api_client, claude.headers(), first["data"]["next_since"])
    assert response.status_code == 200, continued
    # A position the app now takes is its own: another app cannot continue it.
    response, refused = await _feed(api_client, codex.headers(), continued["data"]["next_since"])
    error = _refused(response, refused, "invalid_input", status=422)
    assert error["details"]["reason"] == "other_principal"
