"""The API as the supervisor's child: started, probed, restarted when it exits or
stops answering, with a backoff, and stopped gracefully.

A small HTTP server stands in for uvicorn, on a free port; its health answer is
read from a file the test writes, so a test can make a running API turn sick.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from tracker.platform.paths import REPO_ROOT
from tracker.supervisor import api as api_module
from tracker.supervisor.api import ApiService

REAL_POPEN = subprocess.Popen
REAL_KILL = os.kill
REAL_ASYNC_HTTP = httpx.AsyncHTTPTransport.handle_async_request

if sys.platform == "win32":
    from tracker.platform import windows_process

    REAL_WINDOWS_KERNEL = windows_process._kernel

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]


@pytest.fixture(autouse=True)
def real_processes(no_escape, monkeypatch):
    """The fake API is a real process this file starts and stops, and the only
    host the health probe reaches is it, on the loopback."""
    monkeypatch.setattr(subprocess, "Popen", REAL_POPEN)
    monkeypatch.setattr(os, "kill", REAL_KILL)
    if sys.platform == "win32":
        monkeypatch.setattr(windows_process, "_kernel", REAL_WINDOWS_KERNEL)

    async def loopback_only(self, request):
        assert request.url.host in {"127.0.0.1", "::1"}, request.url
        return await REAL_ASYNC_HTTP(self, request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", loopback_only)


SERVER = """
import http.server, pathlib, socket, socketserver, sys
answer = pathlib.Path(sys.argv[2])
host = sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1"
class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        code = int(answer.read_text().strip() or 200) if answer.exists() else 200
        self.send_response(code); self.end_headers()
    def log_message(self, *args):
        pass
class Quick(http.server.HTTPServer):
    address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
    def server_bind(self):
        # HTTPServer would look its own name up in DNS first, which can take seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = host, self.server_address[1]
Quick((host, int(sys.argv[1])), Health).serve_forever()
"""


def _free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as probe:
        probe.bind((host, 0))
        return probe.getsockname()[1]


def _ipv6_loopback() -> bool:
    try:
        _free_port("::1")
    except OSError:
        return False
    return True


def _service(tmp_path: Path, *, command=None, host: str = "127.0.0.1", **timing) -> tuple[ApiService, Path]:
    port = _free_port(host)
    answer = tmp_path / "answer"
    script = tmp_path / "server.py"
    script.write_text(SERVER)
    service = ApiService(
        repo_root=REPO_ROOT, data_dir=tmp_path, host=host, port=port,
        command=command or [sys.executable, str(script), str(port), str(answer), host],
        **{"start_grace_seconds": 5, "probe_every_seconds": 0, "failures_to_restart": 2, **timing},
    )
    return service, answer


async def _until(service: ApiService, state: str, *, clock: list[float], timeout: float = 10) -> None:
    for _ in range(int(timeout / 0.05)):
        clock[0] += 0.05
        await service.tend(clock[0])
        if service.state == state:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"api never reached {state} (is {service.state}, {service.reason})")


async def test_the_api_starts_answers_and_stops_gracefully(tmp_path):
    service, _ = _service(tmp_path)
    clock = [0.0]
    try:
        await _until(service, api_module.RUNNING, clock=clock)
        status = service.status()
        assert (status.key, status.state, status.detail["port"]) == ("api", "running", service.port)
        process = service.process
        await service.stop()
        assert process.poll() is not None
        assert service.state == api_module.STOPPED
    finally:
        await service.stop()


@pytest.mark.skipif(not _ipv6_loopback(), reason="this machine has no IPv6 loopback")
async def test_an_api_bound_on_the_ipv6_loopback_is_probed_there(tmp_path):
    service, _ = _service(tmp_path, host="::1")
    clock = [0.0]
    try:
        await _until(service, api_module.RUNNING, clock=clock)
        assert service.restarts == 0
    finally:
        await service.stop()


async def test_an_api_that_exits_is_restarted_and_the_wait_resets_after_a_healthy_run(tmp_path):
    service, _ = _service(tmp_path)
    clock = [0.0]
    try:
        await _until(service, api_module.RUNNING, clock=clock)
        service.process.kill()
        service.process.wait()
        await service.tend(clock[0])
        assert (service.state, service.reason) == (api_module.WAITING, api_module.EXITED)
        await service.tend(clock[0] + 0.5)
        assert service.process is None, "not before the wait has passed"
        clock[0] += 1.0
        await _until(service, api_module.RUNNING, clock=clock)
        assert service.restarts == 1

        service.process.kill()
        service.process.wait()
        await service.tend(clock[0])
        clock[0] += 1.0
        await service.tend(clock[0])
        assert service.process is not None, "a healthy run reset the wait to a second"
    finally:
        await service.stop()


async def test_an_api_that_cannot_start_waits_longer_each_time(tmp_path):
    service, _ = _service(tmp_path, command=[sys.executable, "-c", "raise SystemExit(3)"])
    try:
        waits = []
        clock = 0.0
        for _ in range(3):
            await service.tend(clock)
            service.process.wait()
            await service.tend(clock)
            assert service.state == api_module.WAITING
            waits.append(service._resume_at - clock)
            clock = service._resume_at
        assert waits == [1.0, 2.0, 4.0]
    finally:
        await service.stop()


async def test_an_api_that_stops_answering_is_restarted(tmp_path):
    service, answer = _service(tmp_path)
    clock = [0.0]
    try:
        await _until(service, api_module.RUNNING, clock=clock)
        first = service.process.pid
        answer.write_text("503")
        clock[0] += 1
        await service.tend(clock[0])
        assert service.state == api_module.RUNNING, "one failed probe is not enough"
        clock[0] += 1
        await service.tend(clock[0])
        assert (service.state, service.reason) == (api_module.WAITING, api_module.UNHEALTHY)
        answer.write_text("200")
        clock[0] += 2
        await _until(service, api_module.RUNNING, clock=clock)
        assert service.process.pid != first
    finally:
        await service.stop()


async def test_an_api_that_never_becomes_healthy_is_restarted_after_its_grace(tmp_path):
    service, _ = _service(tmp_path, command=[sys.executable, "-c", "import time; time.sleep(60)"])
    clock = [0.0]
    try:
        await service.tend(clock[0])
        assert service.state == api_module.STARTING
        await service.tend(clock[0] + 4)
        assert service.state == api_module.STARTING
        await service.tend(clock[0] + 6)
        assert (service.state, service.reason) == (api_module.WAITING, api_module.UNHEALTHY)
        assert service.process is None
    finally:
        await service.stop()


async def test_an_api_that_never_answers_says_where_its_start_stands(tmp_path, caplog):
    service, _ = _service(tmp_path, command=[sys.executable, "-c", "import time; time.sleep(60)"])
    assert service.readiness(0) == "stopped; last probe: none yet"
    try:
        await service.tend(0)
        await service.tend(4)
        line = service.readiness(4.5)
        assert line.startswith(f"starting; 4.5 s after its last start; pid {service.process.pid} running; ")
        assert line.endswith(", 0.5 s ago") and "last probe: ConnectError" in line
        with caplog.at_level(logging.ERROR, logger="tracker.supervisor"):
            await service.tend(6)
        assert (service.state, service.reason) == (api_module.WAITING, api_module.UNHEALTHY)
        [restart] = [record.getMessage() for record in caplog.records if "not healthy" in record.getMessage()]
        assert "6.0 s after its last start" in restart and "last probe: ConnectError" in restart
    finally:
        await service.stop()


async def test_a_restarted_api_reports_no_probe_of_its_own_until_one_is_made(tmp_path):
    service, _ = _service(tmp_path)
    clock = [0.0]
    try:
        await _until(service, api_module.RUNNING, clock=clock)
        assert "last probe: status 200" in service.readiness(clock[0])
        await service.stop()
        # The engine tests start the next process on a clock from zero again.
        await service.tend(0)
        assert service.readiness(0).endswith(f"pid {service.process.pid} running; last probe: none yet")
    finally:
        await service.stop()


async def test_the_readiness_line_names_the_status_a_sick_api_answered(tmp_path):
    service, answer = _service(tmp_path, start_grace_seconds=30)
    answer.write_text("503")
    clock = [0.0]
    try:
        for _ in range(200):
            clock[0] += 0.05
            await service.tend(clock[0])
            if "status" in service.readiness(clock[0]):
                break
            await asyncio.sleep(0.05)
        assert service.state == api_module.STARTING
        assert service.readiness(clock[0]).endswith("last probe: status 503, 0.0 s ago")
    finally:
        await service.stop()


async def test_a_stop_kills_an_api_that_ignores_sigterm(tmp_path):
    stubborn = [sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"]
    service, _ = _service(tmp_path, command=stubborn)
    await service.tend(0)
    process = service.process
    await asyncio.sleep(0.3)
    await asyncio.wait_for(service.stop(grace_seconds=0.5), timeout=5)
    assert process.poll() is not None


async def test_uvicorn_runs_the_app_without_access_lines():
    command = api_module.uvicorn_command("/py", "127.0.0.1", 8010)
    assert command[:4] == ["/py", "-m", "uvicorn", "tracker.api.app:app"]
    assert "--no-access-log" in command


async def test_neither_server_lets_a_forwarded_header_name_the_peer():
    """The loopback boundary refuses peers that are not this computer; uvicorn's proxy
    headers would let `X-Forwarded-For` rename the peer for any address
    `FORWARDED_ALLOW_IPS` trusts."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    from tracker.supervisor.http_server import server_config

    assert "--no-proxy-headers" in api_module.uvicorn_command("/py", "127.0.0.1", 8010)
    config = server_config("127.0.0.1", 8010)
    config.load()
    assert config.proxy_headers is False
    assert not isinstance(config.loaded_app, ProxyHeadersMiddleware)


async def test_a_look_the_api_asks_for_ends_the_supervisors_idle_wait():
    from tracker.supervisor.service import _first

    stop, wake, asked = asyncio.Event(), asyncio.Event(), asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.call_later(0.05, asked.set)
    began = loop.time()
    await _first(stop, wake, 30, asked)
    assert loop.time() - began < 5


async def test_a_failed_renewal_keeps_serving_and_a_later_one_is_still_taken(caplog):
    """The renewal writes the record off the event loop; the served context takes the new leaf on the loop's own
    thread, between the handshakes that read it."""
    import threading

    from tracker.supervisor.http_server import keep_renewed

    loop_thread = threading.get_ident()

    class Identity:
        def __init__(self):
            self.refreshes, self.reloads = 0, 0
            self.refreshed_on, self.reloaded_on = set(), set()
            self.second_reload = asyncio.Event()

        def refresh(self, now):
            self.refreshed_on.add(threading.get_ident())
            self.refreshes += 1
            if self.refreshes == 1:
                raise OSError("the record could not be written")

        def reload(self, now):
            self.reloaded_on.add(threading.get_ident())
            self.reloads += 1
            if self.reloads == 2:
                self.second_reload.set()
            return True

    identity = Identity()
    renewal = asyncio.create_task(keep_renewed(identity, every=0))
    try:
        await asyncio.wait_for(identity.second_reload.wait(), timeout=30)
    finally:
        renewal.cancel()
    assert identity.refreshes >= 3 and identity.reloads >= 2, "renewal goes on after a failure"
    assert "could not be renewed" in caplog.text
    assert identity.reloaded_on == {loop_thread}
    assert loop_thread not in identity.refreshed_on
