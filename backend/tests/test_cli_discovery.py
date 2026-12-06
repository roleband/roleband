"""The process CLI authenticates the real HTTP boundary using private discovery."""

from __future__ import annotations

import json
import os
import shutil
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi import FastAPI, Request

from tests import test_cli
from tests.test_cli import _envelope, cli
from tracker.api.boundary import LoopbackBoundary
from tracker.api.local_auth import LocalAuthentication
from tracker.cli import contexts, transport
from tracker.cli.contexts import Context
from tracker.cli.errors import ClientError
from tracker.cli.writes import send_write
from tracker.platform import cli_context, filelock
from tracker.platform.local_http import PROOF_HEADER, Authority, record_path

home = test_cli.home
WORKSPACE = "ws_" + "a" * 32


@contextmanager
def engine(state, *, workspace=WORKSPACE):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    authority = Authority(state, f"http://127.0.0.1:{listener.getsockname()[1]}")
    app = FastAPI()
    seen = []

    @app.get("/api/agent/v1/status")
    async def status(request: Request):
        seen.append(("status", dict(request.headers)))
        return json.loads(_envelope("status", workspace_id=workspace, data={"sentinel": "private history"}))

    @app.patch("/api/agent/v1/pursuits/7")
    async def write(request: Request):
        seen.append((str(request.url), await request.json(), dict(request.headers)))
        return json.loads(_envelope("pursuits.patch", workspace_id=workspace, data={"revision": 2}))

    app.state.local_authority = authority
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
        yield authority, seen
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        authority.close()
        listener.close()
        assert not thread.is_alive()


def configure(home, state, *, workspace=None):
    entry = {"state_dir": str(state)}
    if workspace:
        entry["workspace_id"] = workspace
    home.config.write_text(json.dumps({"format": 2, "current": "app", "contexts": {"app": entry}}), encoding="utf-8")


def test_cli_authenticates_the_boundary_and_preserves_request_metadata(home, tmp_path):
    state = tmp_path / "state"
    with engine(state) as (authority, seen):
        configure(home, state)
        result = cli(home, "status", "--json", CODEX_THREAD_ID="synthetic", HTTP_PROXY="http://127.0.0.1:1")
        assert result.status == 0, result
        assert result.envelope["data"] == {"sentinel": "private history"}
        headers = seen[0][1]
        assert headers["host"] == authority.endpoint.removeprefix("http://")
        assert headers["x-roleband-host"] == "codex"
        assert headers["user-agent"].startswith("roleband/")
        assert headers["x-roleband-request-id"].startswith("req_")
        assert authority.secret not in result.stdout + result.stderr


def test_an_unsigned_context_cannot_reach_the_installed_boundary(home, tmp_path):
    with engine(tmp_path / "state") as (authority, seen):
        port = authority.endpoint.rsplit(":", 1)[1]
        home.contexts(current="app", app={"url": f"http://127.0.0.1:{port}"})
        result = cli(home, "status", "--json")
        assert result.status == 3
        assert result.envelope["error"]["code"] == "transport_unverified"
        assert seen == []


def test_a_write_establishes_workspace_then_signs_utf8_body_and_precondition(tmp_path):
    state = tmp_path / "state"
    context = Context("app", "127.0.0.1", 0, state_dir=state)
    with engine(state) as (_, seen):
        reply = send_write(context, "PATCH", "/api/agent/v1/pursuits/7", operation="pursuits.patch",
                           body={"notes": "café / 你好", "if_revision": 1}, deadline=time.monotonic() + 5,
                           request_id="req_test", user_agent="roleband/test")
    assert reply["ok"]
    assert seen[0][0] == "status"
    target, body, headers = seen[1]
    assert target.endswith("?_roleband_workspace=" + WORKSPACE)
    assert body == {"notes": "café / 你好", "if_revision": 1}
    assert headers["x-roleband-idempotency-key"] == reply["meta"]["idempotency_key"]
    assert reply["meta"]["expected_workspace"] == WORKSPACE


def test_signing_cannot_extend_the_request_deadline(tmp_path, monkeypatch):
    state = tmp_path / "state"
    clock = [time.monotonic()]
    real_authorization = transport.authorization
    def signing(*args, **kwargs):
        result = real_authorization(*args, **kwargs)
        clock[0] += 10
        return result
    with engine(state) as (_, seen):
        monkeypatch.setattr(transport, "time", SimpleNamespace(monotonic=lambda: clock[0]))
        monkeypatch.setattr(transport, "authorization", signing)
        with pytest.raises(ClientError) as raised:
            transport.get(Context("app", "127.0.0.1", 0, state_dir=state), transport.path_for("status"),
                          operation="status", deadline=clock[0] + 5, request_id="req_test", user_agent="test")
        assert raised.value.code == "deadline_exceeded"
        assert seen == []


def test_one_context_follows_fresh_discovery_after_restart(tmp_path):
    state = tmp_path / "state"
    context = Context("app", "127.0.0.1", 0, state_dir=state)
    def read():
        return transport.get(context, transport.path_for("status"), operation="status", deadline=time.monotonic() + 5,
                             request_id="req_test", user_agent="roleband/test")
    with engine(state) as (first, _):
        assert read()["ok"]
        first_identity = (first.endpoint, first.secret)
    with engine(state) as (second, _):
        assert first_identity != (second.endpoint, second.secret)
        assert read()["ok"]


@pytest.mark.parametrize("proof", [None, "wrong", "é", "duplicate", "redirect"])
def test_an_unrelated_listener_cannot_supply_a_reply(tmp_path, proof):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = _envelope("status", data={"sentinel": "counterfeit"})
            self.send_response(302 if proof == "redirect" else 200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Location", "http://example.test/")
            self.send_header("Content-Length", str(len(body)))
            if proof is not None:
                self.send_header(PROOF_HEADER, proof)
                if proof == "duplicate":
                    self.send_header(PROOF_HEADER, proof)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state = tmp_path / "state"
    authority = Authority(state, f"http://127.0.0.1:{server.server_address[1]}")
    try:
        with pytest.raises(ClientError, match="authenticate") as raised:
            transport.get(Context("app", "127.0.0.1", 0, state_dir=state), transport.path_for("status"),
                          operation="status", deadline=time.monotonic() + 5, request_id="req_test", user_agent="test")
        assert raised.value.code == "transport_unverified"
    finally:
        authority.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_missing_discovery_does_not_fall_back_to_a_numeric_context(home, tmp_path):
    configure(home, tmp_path / "missing")
    result = cli(home, "status", "--json")
    assert result.envelope["error"]["code"] == "transport_unverified"


def test_stopped_engine_is_distinct_from_an_unverified_listener(home, tmp_path):
    state = tmp_path / "state"
    with engine(state):
        configure(home, state)
    result = cli(home, "status", "--json")
    assert result.envelope["error"]["code"] == "engine_unavailable"


def test_preparing_engine_authenticates_its_status_without_opening_a_database(tmp_path, monkeypatch):
    from tracker.supervisor import prepare

    state = tmp_path / "state"
    monkeypatch.setattr(prepare, "DATA_DIR", state)
    monkeypatch.setenv("ROLEBAND_LOCAL_AUTH", "1")
    with prepare.PreparationServer("127.0.0.1", 0):
        response = transport.get(Context("app", "127.0.0.1", 0, state_dir=state), transport.path_for("status"),
                                 operation="status", deadline=time.monotonic() + 5,
                                 request_id="req_test", user_agent="test")
    assert response["error"]["code"] == "engine_not_ready"
    assert response["workspace_id"] is None
    assert response["request_id"] == "req_test"


def test_discovery_upgrade_preserves_pins_selection_and_other_contexts(home, tmp_path, monkeypatch):
    home.contexts(current="dev", app={"url": "http://127.0.0.1:8010", "workspace_id": WORKSPACE},
                  dev={"url": "http://127.0.0.1:8011"})
    state = tmp_path / "state"
    assert cli_context.write_discovery_context(home.config, state) == cli_context.WRITTEN
    monkeypatch.setenv("ROLEBAND_CLI_CONFIG", str(home.config))
    assert contexts.resolve(None).url == "http://127.0.0.1:8011"
    assert contexts.resolve("app") == Context("app", "127.0.0.1", 0, WORKSPACE, state)
    assert cli_context.write_discovery_context(home.config, state) == cli_context.UNCHANGED
    assert "secret" not in home.config.read_text()


def test_explicit_recovery_workspace_is_checked_before_output(home, tmp_path):
    with engine(tmp_path / "state") as (_, seen):
        configure(home, tmp_path / "state")
        result = cli(home, "status", "--expected-workspace", "ws_" + "b" * 32, "--json")
        assert result.envelope["error"]["code"] == "workspace_mismatch"
        assert "private history" not in result.stdout
        assert len(seen) == 1


def test_an_explicit_workspace_cannot_replace_a_context_pin(home, tmp_path):
    configure(home, tmp_path / "state", workspace=WORKSPACE)
    result = cli(home, "status", "--expected-workspace", "ws_" + "b" * 32, "--json")
    assert result.envelope["error"]["code"] == "workspace_mismatch"


def test_malformed_discovery_selector_is_refused(home):
    configure(home, "relative")
    result = cli(home, "status", "--json")
    assert result.envelope["error"]["code"] == "context_invalid"


def test_context_publication_reads_after_acquiring_the_writer_lock(home, tmp_path, monkeypatch):
    lock_path = home.config.with_name(home.config.name + ".lock")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    real_lock = filelock.lock
    real_lock(descriptor)
    waiting = threading.Event()
    def observe_lock(file, *, blocking=True):
        try:
            real_lock(file, blocking=blocking)
        except filelock.LockHeld:
            waiting.set()
            raise
    monkeypatch.setattr(filelock, "lock", observe_lock)
    results = []
    worker = threading.Thread(target=lambda: results.append(cli_context.write_discovery_context(home.config, tmp_path / "state")))
    worker.start()
    try:
        assert waiting.wait(5)
        home.contexts(current="dev", app={"url": "http://127.0.0.1:8010", "workspace_id": WORKSPACE},
                      dev={"url": "http://127.0.0.1:8011"})
    finally:
        os.close(descriptor)
        worker.join(timeout=5)
    assert not worker.is_alive()
    assert results == [cli_context.WRITTEN]
    document = json.loads(home.config.read_text())
    assert document["current"] == "dev"
    assert document["contexts"]["dev"] == {"url": "http://127.0.0.1:8011"}
    assert document["contexts"]["app"]["workspace_id"] == WORKSPACE


def test_a_read_revalidates_changed_discovery_once_after_an_unverified_reply(tmp_path):
    state = tmp_path / "state"
    replacement = tmp_path / "replacement"
    attempted = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            attempted.append(self.path)
            shutil.copyfile(record_path(replacement), record_path(state))
            body = _envelope("status", data={"sentinel": "counterfeit"})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    authority = Authority(state, f"http://127.0.0.1:{server.server_address[1]}")
    try:
        with engine(replacement) as (_, seen):
            response = transport.get(Context("app", "127.0.0.1", 0, state_dir=state), transport.path_for("status"),
                                     operation="status", deadline=time.monotonic() + 5,
                                     request_id="req_test", user_agent="test")
            assert response["data"] == {"sentinel": "private history"}
            assert [item[0] for item in seen] == ["status"]
        assert attempted == [transport.path_for("status")]
    finally:
        authority.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
