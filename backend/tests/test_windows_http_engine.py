"""The real HTTP engine authenticates native control and browser access against SQL."""

from __future__ import annotations

import asyncio
import http.client
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from tests.conftest import allow_windows_process_control
from tracker.platform.local_http import (
    SESSION_PATH,
    AuthenticationError,
    Client,
    authorization,
    record_path,
)
from tracker.platform.paths import REPO_ROOT
from tracker.supervisor.api import RUNNING, ApiService

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="Windows state discovery requires Windows"),
    pytest.mark.usefixtures("no_escape"),
]

#: Captured at import, before `no_escape` replaces them. The fixture below hands them back to these tests
#: only: starting, signalling and stopping processes is the behaviour under test, and every process is one
#: this file started.
REAL_POPEN = subprocess.Popen
REAL_KILL = os.kill


@pytest.fixture(autouse=True)
def real_processes(no_escape, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", REAL_POPEN)
    monkeypatch.setattr(os, "kill", REAL_KILL)
    allow_windows_process_control(monkeypatch)


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    from tests.embedded_utils import destroy
    from tracker.platform.embedded_db import ensure_server
    from tracker.platform.windows_private import private_directory

    root = tmp_path_factory.mktemp("http-engine") / "state"
    private_directory(root)
    server = ensure_server(root / "db", database="http_fixture", required_extensions=("vector", "pg_trgm"))
    env = {**os.environ, "ROLEBAND_STATE_DIR": str(root), "ROLEBAND_PGDATA": str(server.pgdata),
           "ROLEBAND_POSTGRES_DB": "http_fixture", "ROLEBAND_DATABASE_URL": "", "ROLEBAND_DB_EMBEDDED": "true",
           "ROLEBAND_CACHE_DIR": str(root / "cache"), "ROLEBAND_PLUGINS_DIR": str(root / "plugins"),
           "ROLEBAND_SECRET_KEY_FILE": str(root / "secret.key"), "ROLEBAND_PACKAGED": "0",
           "ROLEBAND_LOCAL_AUTH": "1", "ROLEBAND_API_HOST": "127.0.0.1",
           "ROLEBAND_SEARCH_SEMANTIC_ENABLED": "false", "ROLEBAND_SEARCH_WARM_MODEL_ON_STARTUP": "false",
           "ROLEBAND_NO_USAGE_STATS": "1"}
    try:
        result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                cwd=REPO_ROOT / "backend", env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stderr
        yield root, server, env
    finally:
        destroy(server.pgdata)


def can_bind(port):
    """Whether another process could take the port now, as an ordinary socket would."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def raw(port, method, path, body=None, headers=None, *, address="127.0.0.1"):
    connection = http.client.HTTPConnection(address, port, timeout=5)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def not_running(service, now):
    """Why the API is not running yet: its readiness line, then its log."""
    return f"{service.readiness(now)}\n{service.log.read_text(encoding='utf-8')}"


def test_real_api_signs_control_and_browser_responses_and_keeps_committed_state_after_stop(database):
    from tracker.platform.embedded_db import run_psql

    root, server, env = database
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    environment = {**env, "ROLEBAND_API_PORT": str(port)}
    # Importing the API alone takes seconds; parallel database work stretches every start.
    startup_budget = 60
    service = ApiService(repo_root=REPO_ROOT, data_dir=root, host="127.0.0.1", port=port,
                         env=environment, start_grace_seconds=startup_budget)

    async def exercise():
        started = time.monotonic()
        try:
            await service.tend(0)
            while service.state != RUNNING and time.monotonic() - started < startup_budget:
                await asyncio.sleep(0.1)
                await service.tend(time.monotonic() - started)
            assert service.state == RUNNING, not_running(service, time.monotonic() - started)
            client = Client(root)
            assert client.endpoint.endswith(f".localhost:{port}")
            host = client.endpoint.removeprefix("http://")
            status, content = await asyncio.to_thread(client.request, "GET", "/api/health")
            assert status == 200 and json.loads(content)["status"] == "ok"
            assert (await asyncio.to_thread(raw, port, "GET", "/api/settings/locale", None, {"Host": host}))[0] == 401
            assert (await asyncio.to_thread(raw, port, "PUT", "/api/settings/locale", b'{"language":"zh-Hans"}',
                                           {"Content-Type": "application/json", "Host": host}))[0] == 401
            status, content = await asyncio.to_thread(client.request, "PUT", "/api/settings/locale", b'{"language":"es","region":"es-ES"}')
            assert status == 200 and json.loads(content)["language"] == "es"
            browser_url = await asyncio.to_thread(client.browser_url)
            ticket = browser_url.split("#roleband=")[1]
            status, content = await asyncio.to_thread(raw, port, "POST", SESSION_PATH,
                                                     json.dumps({"ticket": ticket}).encode(), {"Content-Type": "application/json", "Host": host})
            assert status == 200
            browser = json.loads(content)
            assert browser["secret"] != client.secret
            header = authorization(browser["secret"], browser["key_id"], "GET", "/api/settings/locale", client.endpoint)
            status, content = await asyncio.to_thread(raw, port, "GET", "/api/settings/locale", None, {"Authorization": header, "Host": host})
            assert status == 200 and json.loads(content)["language"] == "es"
            assert (await asyncio.to_thread(raw, port, "GET", "/api/settings/locale", None, {"Authorization": header, "Host": host}))[0] == 401
            assert (await asyncio.to_thread(raw, port, "POST", SESSION_PATH, json.dumps({"ticket": ticket}).encode(),
                                           {"Content-Type": "application/json", "Host": host}))[0] == 401
            with socket.socket() as foreign:
                foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with pytest.raises(OSError):
                    foreign.bind(("127.0.0.1", port))
            # A successful health status alone cannot make an unrelated private key valid.
            client.secret = "00" * 32
            with pytest.raises(AuthenticationError):
                await asyncio.to_thread(client.request, "GET", "/api/health")
            old = Client(root)
            keepalive = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                header = authorization(old.secret, "control", "GET", "/api/launcher-health", old.endpoint)
                keepalive.request("GET", "/api/launcher-health", headers={"Host": host, "Authorization": header})
                response = keepalive.getresponse()
                assert response.status == 200
                response.read()
                await service.stop(grace_seconds=5)
                began = time.monotonic()
                await service.tend(0)
                while service.state != RUNNING and time.monotonic() - began < startup_budget:
                    await asyncio.sleep(.1)
                    await service.tend(time.monotonic() - began)
                assert service.state == RUNNING, not_running(service, time.monotonic() - began)
                replacement = Client(root)
                assert replacement.secret != old.secret
                assert replacement.endpoint != old.endpoint
                status, content = await asyncio.to_thread(replacement.request, "GET", "/api/settings/locale")
                assert status == 200 and json.loads(content)["language"] == "es"
            finally:
                keepalive.close()
        finally:
            await service.stop(grace_seconds=5)
            service.close()
        assert not record_path(root).exists()
        assert run_psql(server.dsn(), server.bin_dir, "SELECT value->>'language' FROM app_settings WHERE key='locale'") == "es"

    asyncio.run(exercise())


@pytest.mark.parametrize("both_loopbacks", [False, True])
def test_a_restarted_api_keeps_the_engines_browser_address_and_open_tabs(database, both_loopbacks):
    from tracker.platform.local_http import (
        ENGINE_SESSION_ENV,
        PROOF_HEADER,
        begin_engine_session,
        end_engine_session,
        response_proof,
    )

    root, _server, env = database
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    listeners = ()
    if both_loopbacks:
        from tracker.platform.windows_ports import loopback_listeners

        listeners = loopback_listeners(0)
        port = listeners[0].getsockname()[1]
    begin_engine_session(root)
    startup_budget = 60
    service = ApiService(repo_root=REPO_ROOT, data_dir=root, host="127.0.0.1", port=port,
                         env={**env, "ROLEBAND_API_PORT": str(port), ENGINE_SESSION_ENV: "1"},
                         start_grace_seconds=startup_budget, listeners=listeners)

    async def running():
        began = time.monotonic()
        await service.tend(0)
        while service.state != RUNNING and time.monotonic() - began < startup_budget:
            await asyncio.sleep(.1)
            await service.tend(time.monotonic() - began)
        assert service.state == RUNNING, not_running(service, time.monotonic() - began)

    def signed_read(browser, endpoint):
        header = authorization(browser["secret"], browser["key_id"], "GET", "/api/settings/locale", endpoint)
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            connection.request("GET", "/api/settings/locale", headers={"Authorization": header,
                                                                       "Host": endpoint.removeprefix("http://")})
            response = connection.getresponse()
            body = response.read()
            return header, response.status, response.getheader(PROOF_HEADER), body
        finally:
            connection.close()

    def browser_read(browser, endpoint):
        # A new API process refuses, with a 401 and no proof, a signature stamped in or before the
        # second it started. The dashboard signs once more in a later second; so does this tab.
        header, status, proof, body = signed_read(browser, endpoint)
        if status == 401 and proof is None:
            refused, deadline = int(time.time()), time.monotonic() + 2
            while int(time.time()) <= refused and time.monotonic() < deadline:
                time.sleep(.05)
            header, status, proof, body = signed_read(browser, endpoint)
        assert proof == response_proof(browser["secret"], header, status, body)
        return status

    async def exercise():
        try:
            await running()
            first = Client(root)
            if both_loopbacks:
                signed = authorization(first.secret, "control", "GET", "/api/health", first.endpoint)
                status, _ = await asyncio.to_thread(raw, port, "GET", "/api/health", None,
                                                    {"Host": first.endpoint.removeprefix("http://"), "Authorization": signed}, address="::1")
                assert status == 200
            ticket = (await asyncio.to_thread(first.browser_url)).split("#roleband=")[1]
            status, content = await asyncio.to_thread(raw, port, "POST", SESSION_PATH, json.dumps({"ticket": ticket}).encode(),
                                                     {"Content-Type": "application/json", "Host": first.endpoint.removeprefix("http://")})
            assert status == 200
            browser = json.loads(content)
            assert await asyncio.to_thread(browser_read, browser, first.endpoint) == 200
            await service.stop(grace_seconds=5)
            # Between API processes the tab's address must stay the engine's: another account's process that
            # bound the port now would be served the tab's next request, and its stored browser key.
            assert not can_bind(port), "the engine's port is free while its API restarts"
            if both_loopbacks:
                assert all(listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 1 for listener in listeners)
                with socket.socket(socket.AF_INET6) as foreign:
                    with pytest.raises(OSError):
                        foreign.bind(("::1", port))
            await running()
            second = Client(root)
            assert second.endpoint == first.endpoint, "the tab's address survives the API restart"
            assert second.secret != first.secret
            assert await asyncio.to_thread(browser_read, browser, second.endpoint) == 200
        finally:
            await service.stop(grace_seconds=5)
            service.close()
            if both_loopbacks:
                assert not can_bind(port), "the API must not close its supervisor's borrowed sockets"
            for listener in listeners:
                listener.close()
            end_engine_session(root)

    asyncio.run(exercise())
    assert can_bind(port), "the engine releases its port when it ends"
    assert not list((root / "launcher").glob("api-listener-*")), "every handed-over socket was taken"


def test_a_moved_api_serves_the_new_port_while_its_supervisor_still_holds_the_old_one(database):
    from tracker.platform.local_http import (
        ENGINE_SESSION_ENV,
        begin_engine_session,
        end_engine_session,
    )
    from tracker.platform.windows_ports import loopback_listeners

    root, _server, env = database
    old, new = loopback_listeners(0), loopback_listeners(0)
    port, moved = old[0].getsockname()[1], new[0].getsockname()[1]
    begin_engine_session(root)
    startup_budget = 60
    service = ApiService(repo_root=REPO_ROOT, data_dir=root, host="127.0.0.1", port=port,
                         env={**env, "ROLEBAND_API_PORT": str(port), ENGINE_SESSION_ENV: "1"},
                         start_grace_seconds=startup_budget, listeners=old)

    async def running():
        began = time.monotonic()
        await service.tend(0)
        while service.state != RUNNING and time.monotonic() - began < startup_budget:
            await asyncio.sleep(.1)
            await service.tend(time.monotonic() - began)
        assert service.state == RUNNING, not_running(service, time.monotonic() - began)

    def health(client, address):
        signed = authorization(client.secret, "control", "GET", "/api/health", client.endpoint)
        return raw(moved, "GET", "/api/health", None,
                   {"Host": client.endpoint.removeprefix("http://"), "Authorization": signed}, address=address)[0]

    async def exercise():
        try:
            await running()
            first = Client(root)
            assert first.endpoint.endswith(f".localhost:{port}")
            service.move(moved, new)
            assert service.asked.is_set(), "a move asks its supervisor for a look at once"
            await running()
            assert not service.asked.is_set()
            second = Client(root)
            # The engine keeps its browser address name; only the port the API serves changed.
            assert second.endpoint == first.endpoint.removesuffix(f":{port}") + f":{moved}"
            assert service.status().detail["port"] == moved
            # Where the system has no IPv6 loopback the API serves IPv4 alone.
            served = ("127.0.0.1", *(("::1",) if any(item.family == socket.AF_INET6 for item in new) else ()))
            for address in served:
                assert await asyncio.to_thread(health, second, address) == 200
            assert not can_bind(port), "the API does not let go of the port it moved from; its supervisor does"
        finally:
            await service.stop(grace_seconds=5)
            service.close()
            for listener in (*old, *new):
                listener.close()
            end_engine_session(root)

    asyncio.run(exercise())
    assert can_bind(port) and can_bind(moved)
    assert not list((root / "launcher").glob("api-listener-*")), "every handed-over socket was taken"


#: A source run serves HTTPS only for a trial hostname; the release one belongs to an installed release.
TLS_HOST = "roleband-trial-" + "d" * 32 + ".localhost"


@pytest.mark.parametrize(("release", "asked", "served"), [
    (False, "roleband-trial-" + "d" * 32 + ".localhost", True),
    (False, "roleband.localhost", False),
    (True, "roleband.localhost", True),
    (True, "roleband-trial-" + "d" * 32 + ".localhost", False),
])
def test_only_an_installed_release_serves_https_at_the_release_address(tmp_path, monkeypatch, caplog,
                                                                         release, asked, served):
    """The variable names the hostname; the engine's own release identity decides whether it may claim it. A trial
    or source engine at the release address would share its origin, and its tabs' storage, with the person's app."""
    from datetime import UTC, datetime

    from tracker.platform import local_http
    from tracker.platform.windows_tls import Store, prepare
    from tracker.supervisor.http_server import serving_identity, tls_directory

    now = datetime.now(UTC)
    prepare(Store(tls_directory(tmp_path), asked), now)
    monkeypatch.setattr(local_http, "RELEASE", release)
    monkeypatch.setenv(local_http.TLS_HOST_ENV, asked)
    identity = serving_identity(tmp_path, now)
    assert (identity is not None) is served
    if served:
        assert identity.host == asked
    else:
        assert "serves plain HTTP" in caplog.text


async def run_until_running(service, budget=60):
    began = time.monotonic()
    await service.tend(0)
    while service.state != RUNNING and time.monotonic() - began < budget:
        await asyncio.sleep(.1)
        await service.tend(time.monotonic() - began)
    assert service.state == RUNNING, not_running(service, time.monotonic() - began)


def free_port():
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        return reservation.getsockname()[1]


def test_an_engine_asked_for_https_serves_its_identity_to_clients_that_pin_its_issuer(database):
    import ssl
    from datetime import UTC, datetime

    from tracker.platform import windows_fs
    from tracker.platform.local_tls import Identity
    from tracker.platform.windows_tls import Store, prepare

    root, _server, env = database
    port = free_port()
    identity = prepare(Store(root / "tls", TLS_HOST), datetime.now(UTC))
    service = ApiService(repo_root=REPO_ROOT, data_dir=root, host="127.0.0.1", port=port,
                         env={**env, "ROLEBAND_API_PORT": str(port), "ROLEBAND_TLS_HOST": TLS_HOST},
                         start_grace_seconds=60)

    async def exercise():
        try:
            # Running means the supervisor's own health probe already verified the engine over TLS.
            await run_until_running(service)
            client = Client(root)
            assert client.endpoint == f"https://{TLS_HOST}:{port}"
            record = json.loads(windows_fs.read_private(record_path(root), 8192))
            assert record["format"] == 2
            assert record["issuer"] == identity.material()["issuer_certificate"]
            status, content = await asyncio.to_thread(client.request, "GET", "/api/health")
            assert status == 200 and json.loads(content)["status"] == "ok"
            assert (await asyncio.to_thread(client.browser_url)).startswith(f"https://{TLS_HOST}:{port}/#roleband=")
            # The port no longer speaks plain HTTP.
            with pytest.raises((http.client.HTTPException, OSError)):
                await asyncio.to_thread(raw, port, "GET", "/api/health", None, {"Host": f"{TLS_HOST}:{port}"})
            # A client pinning another issuer refuses the listener before it signs anything.
            other = Identity.create(TLS_HOST, datetime.now(UTC)).material()["issuer_certificate"]
            windows_fs.publish(record_path(root), json.dumps({**record, "issuer": other}).encode())
            with pytest.raises(ssl.SSLCertVerificationError):
                await asyncio.to_thread(Client(root).request, "GET", "/api/health")
        finally:
            await service.stop(grace_seconds=5)
            service.close()

    asyncio.run(exercise())


def test_an_identity_that_cannot_be_served_leaves_the_engine_on_plain_http(database):
    from datetime import UTC, datetime

    from tracker.platform.windows_tls import Store, prepare

    root, _server, env = database
    port = free_port()
    prepare(Store(root / "tls", TLS_HOST), datetime.now(UTC))
    # The record is bound to another hostname than the one asked for, as a damaged or foreign identity would be.
    trial = "roleband-trial-" + "c" * 32 + ".localhost"
    service = ApiService(repo_root=REPO_ROOT, data_dir=root, host="127.0.0.1", port=port,
                         env={**env, "ROLEBAND_API_PORT": str(port), "ROLEBAND_TLS_HOST": trial},
                         start_grace_seconds=60)

    async def exercise():
        try:
            await run_until_running(service)
            client = Client(root)
            assert client.endpoint.startswith("http://") and client.endpoint.endswith(f".localhost:{port}")
            assert (await asyncio.to_thread(client.request, "GET", "/api/health"))[0] == 200
            assert "serves plain HTTP" in service.log.read_text(encoding="utf-8")
        finally:
            await service.stop(grace_seconds=5)
            service.close()

    asyncio.run(exercise())
