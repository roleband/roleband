"""The `roleband` command keeps each host's credential and calls with it.

`docs/decisions/0048-each-assistant-app-holds-a-credential.md`. The command runs
as a process with a scratch HOME, as in `tests/test_cli.py`; a host is named by
the variable its command runner sets (`CLAUDECODE=1`, `CODEX_THREAD_ID`), and its
folder by `CLAUDE_CONFIG_DIR` / `CODEX_HOME` under that HOME. A real engine on
the throwaway cluster answers over loopback; a signed engine in this process
stands in for the Windows boundary.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import socket
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, Request

from tests import test_cli
from tests.test_cli import _envelope, cli
from tracker.api.boundary import LoopbackBoundary
from tracker.api.local_auth import LocalAuthentication
from tracker.platform.agent_hosts import CREDENTIAL_HEADER, CREDENTIALS_FILE
from tracker.platform.local_http import Authority

home = test_cli.home
engine_database = test_cli.engine_database
engine = test_cli.engine


def _claude(home) -> dict[str, str]:
    return {"CLAUDECODE": "1", "CLAUDE_CONFIG_DIR": str(home.root / ".claude")}


def _codex(home, folder: Path | None = None) -> dict[str, str]:
    return {"CODEX_THREAD_ID": "019a7c1e-thread", "CODEX_HOME": str(folder or home.root / ".codex")}


def _saved(folder: Path) -> dict:
    return json.loads((folder / CREDENTIALS_FILE).read_text(encoding="utf-8"))


def _seed(path: Path, document: dict) -> None:
    """Put `document` in a credentials file as the command writes one: on
    Windows a file that grants another account access is not read."""
    from tracker.cli.credentials import Store

    Store("claude-code", path)._write(document)


def _post(running, path: str) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", running.port, timeout=10)
    connection.request("POST", path, body=b"{}", headers={"Content-Type": "application/json"})
    return connection.getresponse().status


def _apps(running) -> dict[str, dict]:
    connection = http.client.HTTPConnection("127.0.0.1", running.port, timeout=10)
    connection.request("GET", "/api/intelligence/agents")
    return {app["app"]: app for app in json.loads(connection.getresponse().read())["apps"]}


@pytest.fixture
def connected(home, engine):
    assert engine.put_json("/api/intelligence/agents", {"enabled": True, "allow_writes": False}) == 200
    home.contexts(current="dev", dev={"url": engine.url})
    return engine


def test_a_call_under_a_host_registers_the_apps_credential_once_and_calls_as_the_app(home, connected):
    first = cli(home, "status", "--json", **_claude(home))
    assert first.status == 0, first
    assert first.envelope["data"]["caller"] == {"app": "claude-code", "credential": True}
    workspace = first.envelope["data"]["workspace_id"]

    saved = _saved(home.root / ".claude")
    assert saved["contexts"] == {"dev": workspace}
    entry = saved["workspaces"][workspace]
    assert entry["registered"] is True
    assert entry["secret"] not in first.stdout + first.stderr
    assert _apps(connected)["claude-code"]["credential"]["state"] == "active"

    again = cli(home, "status", "--json", **_claude(home))
    assert again.envelope["data"]["caller"] == {"app": "claude-code", "credential": True}
    assert _saved(home.root / ".claude") == saved, "a second call keeps the credential it has"
    # The control: a call from a plain terminal sends none and is another app.
    terminal = cli(home, "status", "--json")
    assert terminal.envelope["data"]["caller"] == {"app": "other", "credential": False}
    assert not (home.root / ".codex" / CREDENTIALS_FILE).exists()


def test_a_revoked_app_is_refused_until_connected_again_and_allowed(home, connected):
    assert cli(home, "status", "--json", **_claude(home)).status == 0
    assert _post(connected, "/api/intelligence/agents/apps/claude-code/credential/revoke") == 200

    refused = cli(home, "status", "--json", **_claude(home))
    assert refused.status == 4, refused
    assert refused.envelope["error"]["code"] == "credential_revoked"
    # A later call does not quietly ask for a new one: the person has to.
    assert cli(home, "status", "--json", **_claude(home)).envelope["error"]["code"] == "credential_revoked"

    applied = cli(home, "connect", "claude-code", "--apply", "--json", **_claude(home))
    assert applied.status == 0, applied
    assert applied.envelope["data"]["credential"]["state"] == "pending"
    assert applied.envelope["data"]["credential"]["new"] is True

    waiting = cli(home, "status", "--json", **_claude(home))
    assert waiting.status == 7, waiting
    assert waiting.envelope["error"]["code"] == "credential_pending"

    assert _post(connected, "/api/intelligence/agents/apps/claude-code/credential/allow") == 200
    allowed = cli(home, "status", "--json", **_claude(home))
    assert allowed.status == 0, allowed
    assert allowed.envelope["data"]["caller"] == {"app": "claude-code", "credential": True}


def test_a_host_folder_the_command_cannot_write_leaves_the_call_as_before(home, connected, tmp_path):
    """A sandbox that keeps the command out of the host's folder: nothing is
    registered, so the engine still takes the header's word for the app."""
    blocked = tmp_path / "not-a-folder"
    blocked.write_text("a file where the host's folder would be")

    result = cli(home, "status", "--json", **_codex(home, blocked / "codex"))
    assert result.status == 0, result
    assert result.envelope["data"]["caller"] == {"app": "codex", "credential": False}
    assert _apps(connected)["codex"]["credential"]["state"] is None


def test_a_context_that_reaches_another_workspace_gets_that_workspaces_credential(home, connected):
    folder = home.root / ".claude"
    folder.mkdir(parents=True)
    elsewhere = "ws_" + "e" * 32
    stale = {"id": "c" * 32, "secret": "d" * 64, "registered": True}
    _seed(folder / CREDENTIALS_FILE, {"format": 1, "workspaces": {elsewhere: stale}, "contexts": {"dev": elsewhere}})

    result = cli(home, "status", "--json", **_claude(home))
    assert result.status == 0, result
    assert result.envelope["data"]["caller"] == {"app": "claude-code", "credential": True}
    workspace = result.envelope["data"]["workspace_id"]
    saved = _saved(folder)
    assert saved["contexts"] == {"dev": workspace}
    assert saved["workspaces"][elsewhere] == stale, "the other workspace keeps its own credential"


def test_a_credential_this_workspace_does_not_know_is_refused_not_replaced(home, connected):
    workspace = cli(home, "status", "--json").envelope["data"]["workspace_id"]
    folder = home.root / ".claude"
    folder.mkdir(parents=True)
    unknown = {"id": "c" * 32, "secret": "d" * 64, "registered": True}
    _seed(folder / CREDENTIALS_FILE, {"format": 1, "workspaces": {workspace: unknown}, "contexts": {"dev": workspace}})

    refused = cli(home, "status", "--json", **_claude(home))
    assert refused.status == 4, refused
    assert refused.envelope["error"]["code"] == "credential_unknown"
    assert _saved(folder)["workspaces"][workspace] == unknown


@pytest.mark.parametrize(("workspaces", "contexts"), [
    (["not", "a", "map"], {"dev": "ws_" + "a" * 32}),
    ({"ws_" + "a" * 32: {"id": "c" * 32, "secret": "d" * 64, "registered": True}}, "not a map"),
    (None, ["dev"]),
])
def test_a_credentials_file_of_another_shape_keeps_what_it_can_and_never_fails(tmp_path, workspaces, contexts):
    from tracker.cli.credentials import Store

    path = tmp_path / CREDENTIALS_FILE
    _seed(path, {"format": 1, "workspaces": workspaces, "contexts": contexts})
    document = Store("codex", path).read()
    kept = workspaces if isinstance(workspaces, dict) else {}
    assert document["workspaces"] == kept
    assert document["contexts"] == (contexts if isinstance(contexts, dict) else {})
    assert Store("codex", path).for_context("dev") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows private storage requires Windows")
def test_on_windows_the_file_is_account_only_and_a_shared_one_is_not_used(tmp_path):
    from tracker.cli.credentials import Saved, Store
    from tracker.platform.windows_private import PrivatePathError, require_private

    shared = tmp_path / "shared"
    shared.mkdir()
    store = Store("codex", shared / CREDENTIALS_FILE)
    store.save("ws_" + "a" * 32, Saved("c" * 32, "d" * 64, True), context="dev")
    require_private(store.path)
    assert store.for_context("dev") is not None

    # The control: the same document written as the folder makes files is not used.
    plain = shared / "plain.json"
    plain.write_text(store.path.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        require_private(plain)
    except PrivatePathError:
        pass
    else:
        pytest.skip("this temporary folder grants no other account access, so there is nothing to refuse")
    assert Store("codex", plain).for_context("dev") is None


# --------------------------------------------------------------------------- #
# The signed boundary (packaged Windows, or ROLEBAND_LOCAL_AUTH=1)
# --------------------------------------------------------------------------- #

WORKSPACE = "ws_" + "a" * 32


@contextmanager
def signed_engine(state: Path):
    """An engine that verifies every request's signature, records what each
    carried, and accepts a credential registration."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    authority = Authority(state, f"http://127.0.0.1:{listener.getsockname()[1]}")
    app = FastAPI()
    seen: list[tuple[str, dict, bytes]] = []
    registered: dict[str, str] = {}

    @app.post("/api/agent/credentials")
    async def register(request: Request):
        body = await request.body()
        seen.append(("register", dict(request.headers), body))
        registration = json.loads(body)
        registered[registration["id"]] = registration["secret_sha256"]
        return json.loads(_envelope("credential.register", workspace_id=WORKSPACE,
                                    data={"app": registration["app"], "state": "active"}))

    @app.get("/api/agent/v1/status")
    async def status(request: Request):
        seen.append(("status", dict(request.headers), b""))
        return json.loads(_envelope("status", workspace_id=WORKSPACE, data={"workspace_id": WORKSPACE}))

    app.add_middleware(LocalAuthentication, authority=lambda: authority, enabled=True)
    app.add_middleware(LoopbackBoundary, local_origin=lambda: authority.endpoint)
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="critical", proxy_headers=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        yield seen, registered
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        authority.close()


def test_under_signed_requests_the_credential_rides_inside_a_signed_request(home, tmp_path):
    state = tmp_path / "state"
    with signed_engine(state) as (seen, registered):
        home.config.write_text(json.dumps(
            {"format": 2, "current": "app", "contexts": {"app": {"state_dir": str(state)}}}
        ), encoding="utf-8")
        result = cli(home, "status", "--json", **_claude(home))
        assert result.status == 0, result

    # Every request was signed, the registration included: the middleware let them through.
    assert [kind for kind, _headers, _body in seen] == ["status", "register", "status"]
    assert all(headers["authorization"].startswith("RoleBand control:") for _kind, headers, _body in seen)
    saved = _saved(home.root / ".claude")["workspaces"][WORKSPACE]
    _kind, _headers, body = seen[1]
    assert saved["secret"].encode() not in body, "registration sends the hash, never the secret"
    assert registered == {saved["id"]: hashlib.sha256(saved["secret"].encode()).hexdigest()}
    # The workspace was learned without a credential; the call itself carries it.
    assert CREDENTIAL_HEADER.lower() not in seen[0][1]
    assert seen[2][1][CREDENTIAL_HEADER.lower()] == f"{saved['id']}.{saved['secret']}"
