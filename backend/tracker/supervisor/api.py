"""The API, run by the supervisor as its own child.

Its process containment ends with the supervisor, and the next supervisor
starts it afresh. The supervisor restarts it when it
exits, and when it stops answering `/api/health`: alive but hung is what a
process watch alone cannot see. Restarts back off (1 s doubling to 60 s), so an
API that cannot start does not spin.
"""

from __future__ import annotations

import asyncio
import http.client
import logging
import os
import socket
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx

from tracker.db import job_store
from tracker.platform.local_http import Client, required
from tracker.platform.loopback import http_origin
from tracker.platform.paths import backend_dir
from tracker.supervisor import runner

logger = logging.getLogger("tracker.supervisor")

KEY = "api"

STOPPED = "stopped"
STARTING = "starting"
RUNNING = "running"
#: Exited or unhealthy, waiting out the backoff before the next start.
WAITING = "waiting"

#: Reason codes, beside the state.
EXITED = "api_exited"
UNHEALTHY = "api_unhealthy"


def uvicorn_command(python: str, host: str, port: int, *, authenticated: bool = False) -> list[str]:
    # No access log: one line per dashboard poll is most of the volume an
    # always-on API writes, and none of it is read. No proxy headers: the
    # loopback boundary refuses a peer that is not this computer, and with
    # them uvicorn would let `X-Forwarded-For` replace the socket's peer
    # address for any address `FORWARDED_ALLOW_IPS` names.
    if authenticated:
        return [python, "-m", "tracker.supervisor.http_server", "--host", host, "--port", str(port)]
    return [python, "-m", "uvicorn", "tracker.api.app:app", "--host", host, "--port", str(port), "--no-access-log",
            "--no-proxy-headers"]


class ApiService:
    def __init__(
        self,
        *,
        repo_root: Path,
        data_dir: Path,
        host: str,
        port: int,
        python: str = sys.executable,
        command: Sequence[str] | None = None,
        env: Mapping[str, str] | None = None,
        listeners: tuple[socket.socket, ...] = (),
        start_grace_seconds: float = 60.0,
        probe_every_seconds: float = 30.0,
        failures_to_restart: int = 3,
        max_backoff_seconds: float = 60.0,
    ) -> None:
        self.repo_root = repo_root
        self.data_dir = data_dir
        self.host, self.port = host, port
        self.authenticated = required() or (env is not None and (
            env.get("ROLEBAND_LOCAL_AUTH") == "1" or (sys.platform == "win32" and env.get("ROLEBAND_PACKAGED") == "1")
        ))
        self.python = python
        self.command = list(command) if command is not None else uvicorn_command(python, host, port, authenticated=self.authenticated)
        self.env = env
        self.log = data_dir / "logs" / "api.log"
        self.start_grace = start_grace_seconds
        self.probe_every = probe_every_seconds
        self.failures_to_restart = failures_to_restart
        self.max_backoff = max_backoff_seconds
        self.process: subprocess.Popen | None = None
        self._process_identity: datetime | None = None
        # An authenticated Windows API serves on sockets this supervisor holds while API processes come and go: an
        # API restart never frees the port, so no other account's process can take the engine's address meanwhile.
        # A move lets the old port go once the new one commits (decision 0041).
        self.shares_listener = sys.platform == "win32" and self.authenticated and command is None
        self._listener: socket.socket | None = None
        if listeners and not self.shares_listener:
            raise ValueError("Borrowed listeners require the authenticated Windows API")
        self._borrowed = listeners
        self._moving: tuple[int, tuple[socket.socket, ...]] | None = None
        #: Set when the API asks for a look sooner than its supervisor would take one.
        self.asked = asyncio.Event()
        self._handoff: asyncio.Task[None] | None = None
        self._handed_to: int | None = None
        self.state = STOPPED
        self.reason: str | None = None
        self.since = datetime.now(UTC)
        self.restarts = 0
        self._backoff = 1.0
        self._started_at = 0.0
        self._resume_at = 0.0
        self._probed_at = 0.0
        self._failures = 0
        self._last_probe = "none yet"
        self._last_probe_at: float | None = None

    @property
    def url(self) -> str:
        return f"{http_origin(self.host, self.port)}/api/health"

    def _set(self, state: str, reason: str | None = None) -> None:
        if (state, reason) != (self.state, self.reason):
            self.state, self.reason, self.since = state, reason, datetime.now(UTC)

    def _env(self) -> dict[str, str]:
        merged = runner.child_env(self.env, 0, self.repo_root)
        merged.pop(runner.RUN_ENV, None)
        if self.authenticated:
            merged["ROLEBAND_LOCAL_AUTH"] = "1"
            merged["ROLEBAND_STATE_DIR"] = str(self.data_dir)
        if self.shares_listener:
            from tracker.supervisor.http_server import SHARED_ENV

            merged[SHARED_ENV] = "1"
        return merged

    def _start(self, now: float) -> None:
        if self.authenticated and sys.platform == "win32":
            from tracker.platform.windows_private import private_directory

            private_directory(self.data_dir)
            if self.shares_listener:
                from tracker.supervisor.http_server import exclusive_socket

                private_directory(self.data_dir / "launcher")
                if self._listener is None and not self._borrowed:
                    self._listener = exclusive_socket(self.host, self.port)
        self.process = runner.start_service(
            self.command, cwd=backend_dir(self.repo_root), env=self._env(), log=self.log
        )
        if self.shares_listener:
            self._handoff = asyncio.get_running_loop().create_task(self._hand_over(self.process))
        self._process_identity = runner.process_started_at(self.process) if sys.platform == "win32" else None
        self._started_at = self._probed_at = now
        self._failures = 0
        self._last_probe, self._last_probe_at = "none yet", None
        self._set(STARTING)
        logger.info("api started (pid %s) on %s:%s", self.process.pid, self.host, self.port)

    async def _hand_over(self, process: subprocess.Popen) -> None:
        """Give the held socket to the API process, which runs under the Windows trampoline `process` started.

        It waits as long as the trampoline lives: `stop` cancels it, and an API that never asks is never healthy.
        """
        from tracker.supervisor.http_server import hand_over_all

        while process.poll() is None:
            pid = _requesting(process.pid, self.data_dir)
            listeners = self._borrowed or ((self._listener,) if self._listener is not None else ())
            if pid is not None and listeners:
                hand_over_all(listeners, self.data_dir, pid)
                self._handed_to = pid
                return
            await asyncio.sleep(0.05)

    def close(self) -> None:
        """Release the held socket once no API will run again; `stop` first."""
        if self._listener is not None:
            self._listener.close()
            self._listener = None

    async def _healthy(self, now: float) -> bool:
        self._last_probe_at = now
        try:
            if self.authenticated:
                status, _ = await asyncio.to_thread(lambda: Client(self.data_dir).request("GET", "/api/health"))
            else:
                async with httpx.AsyncClient(timeout=3.0, trust_env=False) as client:
                    status = (await client.get(self.url)).status_code
        except (OSError, ValueError, http.client.HTTPException, httpx.HTTPError) as error:
            # The client's errors name what failed, never a key or a token, so the text can be logged.
            self._last_probe = f"{type(error).__name__}: {error}"[:200]
            return False
        self._last_probe = f"status {status}"
        return status == 200

    def readiness(self, now: float) -> str:
        """Where the API stands, on one line: its state, how long since its start, its process, the
        socket hand-over and the last health probe's answer. `now` is on the clock `tend` is given."""
        parts = [self.state + (f" ({self.reason})" if self.reason else "")]
        if self.state != STOPPED:
            parts.append(f"{now - self._started_at:.1f} s after its last start")
        if self.process is not None:
            code = self.process.poll()
            parts.append(f"pid {self.process.pid} " + ("running" if code is None else f"exited {code}"))
        if self.shares_listener:
            parts.append(f"socket handed to pid {self._handed_to}" if self._handed_to is not None
                         else "socket not asked for yet")
        ago = "" if self._last_probe_at is None else f", {now - self._last_probe_at:.1f} s ago"
        parts.append(f"last probe: {self._last_probe}{ago}")
        return "; ".join(parts)

    async def _end(self, now: float, reason: str) -> None:
        """Stop the process (if it still runs) and wait out the backoff."""
        await self.stop()
        self.restarts += 1
        self._resume_at = now + self._backoff
        self._backoff = min(self._backoff * 2, self.max_backoff)
        self._set(WAITING, reason)

    def move(self, port: int, listeners: tuple[socket.socket, ...]) -> None:
        """Serve `port` on `listeners` from the next look, which stops the API process and starts one there.

        The caller keeps the sockets it handed over before and lets them go itself. Moving back to the
        address the API serves before the next look cancels the move.
        """
        if not self.shares_listener or not self._borrowed or not listeners:
            raise ValueError("Only an API on borrowed listeners can move")
        self._moving = None if (port, listeners) == (self.port, self._borrowed) else (port, listeners)
        self.asked.set()

    async def tend(self, now: float) -> None:
        """One look: start, probe, or restart, as the API's state asks."""
        self.asked.clear()
        if self._moving is not None:
            (self.port, self._borrowed), self._moving = self._moving, None
            await self.stop()
            self.command = uvicorn_command(self.python, self.host, self.port, authenticated=self.authenticated)
            self.env = {**(self.env if self.env is not None else os.environ), "ROLEBAND_API_PORT": str(self.port)}
            self._backoff, self._resume_at = 1.0, now
        if self.process is None:
            if now >= self._resume_at:
                self._start(now)
            return
        code = self.process.poll()
        if code is not None:
            logger.error("api exited (code %s); restarting in %.0f s", code, self._backoff)
            self.process = None
            await self._end(now, EXITED)
            return
        if self.state == STARTING:
            if await self._healthy(now):
                self._backoff = 1.0
                self._set(RUNNING)
            elif now - self._started_at > self.start_grace:
                logger.error("api not healthy %.0f s after its start; restarting: %s",
                             self.start_grace, self.readiness(now))
                await self._end(now, UNHEALTHY)
            return
        if now - self._probed_at < self.probe_every:
            return
        self._probed_at = now
        if await self._healthy(now):
            self._failures = 0
            return
        self._failures += 1
        if self._failures >= self.failures_to_restart:
            logger.error("api stopped answering its health check; restarting: %s", self.readiness(now))
            await self._end(now, UNHEALTHY)

    async def stop(self, grace_seconds: float = 30.0) -> None:
        """Request a stop, allow requests in flight, then force termination."""
        process, self.process = self.process, None
        identity, self._process_identity = self._process_identity, None
        handoff, self._handoff = self._handoff, None
        if handoff is not None and not handoff.done():
            handoff.cancel()
        handed_to, self._handed_to = self._handed_to, None
        if handed_to is not None:
            from tracker.supervisor.http_server import handoff_path

            # Only that process could use it; one that died before reading it leaves nothing behind.
            handoff_path(self.data_dir, handed_to).unlink(missing_ok=True)
        if self.shares_listener:
            # One API process runs at a time, so any request left is from one that is ending.
            for request in (self.data_dir / "launcher").glob("api-listener-*.request"):
                request.unlink(missing_ok=True)
        if process is None:
            return
        if process.poll() is None:
            if sys.platform == "win32":
                await runner.stop_group(
                    process.pid, grace_seconds, reap=process.poll, run_id=0, proc_started_at=identity,
                )
            else:
                process.terminate()
                try:
                    await asyncio.to_thread(process.wait, grace_seconds)
                except subprocess.TimeoutExpired:
                    process.kill()
                    await asyncio.to_thread(process.wait)
        self._set(STOPPED)

    def status(self) -> job_store.Status:
        detail: dict = {"restarts": self.restarts, "port": self.port}
        if self.process is not None:
            detail["pid"] = self.process.pid
        return job_store.Status(
            key=KEY, job=KEY, state=self.state, reason=self.reason, since=self.since, detail=detail
        )


def _requesting(trampoline: int, data: Path) -> int | None:
    """The process under `trampoline` that has asked for the socket, if one has."""
    import psutil

    from tracker.supervisor.http_server import request_path

    try:
        descendants = psutil.Process(trampoline).children(recursive=True)
    except psutil.Error:
        return None
    return next((process.pid for process in descendants if request_path(data, process.pid).exists()), None)
