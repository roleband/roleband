"""Own the Windows engine, with a private lease and a parent-only stop pipe."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import psutil

from tracker.agents.operations.workspace import get_workspace_id
from tracker.config import get_settings
from tracker.db.session import get_engine, get_session_factory
from tracker.platform import browser_port, cli_context, preparation
from tracker.platform.embedded_db import claim_cluster, stop_server
from tracker.platform.local_http import (
    ENGINE_SESSION_ENV,
    begin_engine_session,
    end_engine_session,
    tls_host,
)
from tracker.platform.local_zone import local_zone
from tracker.platform.paths import BACKEND_DIR, DATA_DIR, PACKAGED, RELEASE, REPO_ROOT
from tracker.supervisor import runner
from tracker.supervisor.api import ApiService
from tracker.supervisor.clock import awake_seconds
from tracker.supervisor.dispatch import Dispatcher
from tracker.supervisor.prepare import (
    PREPARE_TIMEOUT_SECONDS,
    PreparationServer,
    checkpoint_pending_migration,
)
from tracker.supervisor.registry import JOBS
from tracker.supervisor.service import serve

logger = logging.getLogger(__name__)


def _write_record(path: Path, marker: str) -> None:
    from tracker.platform.windows_fs import publish

    record = {"format": 1, "pid": os.getpid(), "started": psutil.Process().create_time(),
              "executable": psutil.Process().exe(), "resources": str(REPO_ROOT.resolve()),
              "state": str(DATA_DIR.resolve()), "marker": marker}
    # The native host polls this record while the engine starts.
    publish(path, json.dumps(record).encode())


def _prepare_tls(host: str) -> None:
    """Create the account's TLS identity on its first start, or renew a due leaf, before any API process serves it.
    An identity that needs repair leaves the API serving plain HTTP (`http_server.serving_identity`)."""
    from tracker.platform.windows_tls import Store, prepare
    from tracker.supervisor.http_server import tls_directory

    try:
        prepare(Store(tls_directory(DATA_DIR), host), datetime.now(UTC))
    except (OSError, ValueError) as error:
        # The reasons are codes or paths, never key material.
        logger.warning("The engine's TLS identity needs repair; the engine serves plain HTTP (%s)", error)


async def _prepare_process(stop: asyncio.Event, development: bool, action: str) -> bool:
    args = [sys.executable, "-I", "-B", str(BACKEND_DIR / "desktop.py")]
    if development:
        args.append("--source")
    args.append(action)
    process = runner.start_service(args, cwd=BACKEND_DIR, env=runner.child_env(None, 0, REPO_ROOT),
                                   log=DATA_DIR / "logs" / "preparation.log")
    began = awake_seconds()
    try:
        while process.poll() is None and not stop.is_set():
            if awake_seconds() - began > PREPARE_TIMEOUT_SECONDS:
                raise TimeoutError("Desktop preparation exceeded its time limit")
            await asyncio.sleep(0.1)
        if stop.is_set():
            return False
        if process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, args)
        return True
    finally:
        if process.poll() is None:
            await runner.stop_group(process.pid, 5, reap=process.poll, run_id=0,
                                    proc_started_at=runner.process_started_at(process))
        await asyncio.to_thread(process.wait)


async def _database_failed(stop: asyncio.Event, what: str) -> int:
    """Report a database that could not be prepared, then wait to be stopped. Called while the failure is handled.

    The native host reads the failure from the responder and offers what fits: Undo after an update, Restart
    otherwise. An exit would read as a crash that each restart repeats."""
    logger.exception(what)
    preparation.update(DATA_DIR, database="failed", reason="database_failed")
    await stop.wait()
    return 0


async def run(marker: str, *, development: bool, fixture: bool, dry_run: bool) -> int:
    if sys.platform != "win32":
        raise ValueError("The desktop engine requires Windows")
    if not os.environ.get("ROLEBAND_STATE_DIR") or not DATA_DIR.is_absolute():
        raise ValueError("The desktop engine requires explicit retained state")
    settings = get_settings()
    if (settings.database_url_override or not settings.db_embedded
            or settings.embedded_pgdata().resolve() != (DATA_DIR / "db").resolve()
            or settings.cache_dir().resolve() != (DATA_DIR / "cache").resolve()
            or settings.plugins_dir().resolve() != (DATA_DIR / "plugins").resolve()):
        raise ValueError("The desktop engine requires its own database and state")
    if development and not dry_run:
        raise ValueError("Source desktop trials require network dry-run mode")
    if fixture and not dry_run:
        raise ValueError("Synthetic desktop fixtures require network dry-run mode")
    from tracker.platform.windows_leases import ENGINE, lease
    from tracker.platform.windows_private import private_directory, require_private

    for directory in (DATA_DIR, DATA_DIR / "launcher", DATA_DIR / "logs"):
        private_directory(directory)
    logging.basicConfig(filename=DATA_DIR / "logs" / "engine.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    held = ExitStack()
    record = DATA_DIR / "launcher" / "owned-engine.json"
    leased = False
    server = None
    engine = None
    stop = asyncio.Event()
    commands: asyncio.Queue[dict] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def listen() -> None:
        for line in sys.stdin:
            if line.strip() == "stop":
                break
            if len(line) > 4096:
                continue
            try:
                command = json.loads(line)
            except ValueError:
                continue
            if isinstance(command, dict):
                loop.call_soon_threadsafe(commands.put_nowait, command)
        loop.call_soon_threadsafe(stop.set)

    threading.Thread(target=listen, name="desktop-parent", daemon=True).start()
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGBREAK):
        signal.signal(signum, lambda *_: loop.call_soon_threadsafe(stop.set))
    try:
        held.enter_context(lease(DATA_DIR / "launcher" / ENGINE))
        leased = True
        if record.exists():
            require_private(record)
        _write_record(record, marker)
        begin_engine_session(DATA_DIR)
        claim_cluster(settings.embedded_pgdata(), "app")
        if RELEASE and not development and not fixture:
            try:
                cli_context.write_discovery_context(cli_context.context_file(os.environ), DATA_DIR)
            except OSError:
                logger.warning("The app's command context could not be published", exc_info=True)
        preparation.update(DATA_DIR, database="creating", service="starting", model="waiting", reason=None)
        with PreparationServer("127.0.0.1", 0):
            # The database is owned here, outside every cancellable trampoline.
            server = await asyncio.to_thread(settings.ensure_embedded_server)
            try:
                # Nothing migrates without its checkpoint.
                await asyncio.to_thread(checkpoint_pending_migration, server)
            except Exception:
                return await _database_failed(stop, "pre-migration checkpoint failed")
            if stop.is_set():
                return 0
            try:
                prepared = await _prepare_process(stop, development, "prepare")
            except (subprocess.CalledProcessError, TimeoutError):
                return await _database_failed(stop, "database preparation failed")
            if not prepared:
                return 0
            preparation.update(DATA_DIR, database="ready", model="unused" if dry_run else "waiting")
            if fixture and not stop.is_set():
                if not await _prepare_process(stop, development, "seed"):
                    return 0
            from tracker.platform.windows_ports import PortSession
            from tracker.supervisor.ports import adopt_port, select_port

            engine = get_engine()
            async with get_session_factory()() as session:
                workspace_id = await get_workspace_id(session)
            if workspace_id is None:
                raise browser_port.PortError("The prepared database has no workspace identity")
            ports = held.enter_context(PortSession(DATA_DIR, marker, workspace_id))
            # The preparation responder stays available while a saved port is occupied.
            os.environ[browser_port.PORT_SESSION_ENV] = marker
            port = await select_port(ports, commands, stop, preferred=settings.api_port)
            if port is None:
                return 0
            os.environ["ROLEBAND_API_PORT"] = str(port)
            if host := tls_host():
                await asyncio.to_thread(_prepare_tls, host)
        if stop.is_set():
            return 0
        jobs = tuple(
            replace(job, command=("{python}", "-m", "tracker.supervisor.entries", "backup"), cwd="backend")
            if job.name == "backup" else job
            for job in JOBS if job.name not in {"preflight", "dashboard_build"}
        )
        dispatcher = Dispatcher(get_session_factory(), REPO_ROOT, DATA_DIR, zone=local_zone(), jobs=jobs,
                                read_gate=None, dry_run_network=dry_run)
        api = ApiService(repo_root=REPO_ROOT, data_dir=DATA_DIR, host="127.0.0.1", port=port,
                         env={**os.environ, ENGINE_SESSION_ENV: "1"}, listeners=ports.listeners)
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(adopt_port(ports, commands, stop, api))
            await serve(dispatcher, engine, stop, api=api, cancel_on_stop=True)
        return 0
    except Exception:
        logger.exception("desktop engine stopped")
        if leased:
            preparation.update(DATA_DIR, service="failed", reason="service_failed")
        raise
    finally:
        if engine is not None:
            await engine.dispose()
        if server is not None:
            await asyncio.to_thread(stop_server, server.pgdata)
        if leased:
            end_engine_session(DATA_DIR)
            record.unlink(missing_ok=True)
        held.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marker", required=True)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--synthetic-fixture", action="store_true")
    parser.add_argument("--dry-run-network", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{32}", args.marker):
        parser.error("invalid desktop process marker")
    if args.development == PACKAGED:
        parser.error("desktop resource layout does not match its launch mode")
    return asyncio.run(run(args.marker, development=args.development,
                           fixture=args.synthetic_fixture, dry_run=args.dry_run_network))


if __name__ == "__main__":
    sys.exit(main())
