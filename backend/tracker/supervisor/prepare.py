"""Prepare an app-owned database while a schema-free loopback responder answers."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tracker import __version__
from tracker.agents.operations.envelope import OperationError, failure, request_id_or_new
from tracker.agents.operations.outcomes import outcome
from tracker.config import get_settings
from tracker.platform import cli_context, command_shim, preparation
from tracker.platform.browser_port import PortError, decorate_health
from tracker.platform.embedded_db import claim_cluster
from tracker.platform.launcher import installation_identity
from tracker.platform.local_http import (
    PROOF_HEADER,
    AuthenticationError,
    Authority,
    origin,
    required,
    response_proof,
)
from tracker.platform.paths import BACKEND_DIR, DATA_DIR, REPO_ROOT

logger = logging.getLogger(__name__)

# Bounds a hung migration. Upgrading a large database, after the dump taken before it, can take
# many minutes; the update helper in the Mac app waits this long before it rolls the update back.
PREPARE_TIMEOUT_SECONDS = 1800


def health(*, port: int | None = None, endpoint: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    identity = installation_identity(
        REPO_ROOT, api_host=settings.api_host, api_port=port or settings.api_port, version=__version__,
    )
    if endpoint:
        identity["api_origin"] = endpoint
    body = preparation.payload(DATA_DIR, identity)
    try:
        return decorate_health(body, DATA_DIR, port or settings.api_port)
    except PortError:
        # Until the session's first adoption write, the record is absent or the
        # previous engine's; the responder still reports its own preparation.
        return body


class PreparationServer:
    def __init__(self, host: str, port: int) -> None:
        if host != "127.0.0.1":
            raise ValueError("Preparation must bind the loopback address")
        authority: Authority | None = None

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                assert isinstance(self.server, ThreadingHTTPServer)
                actual_port = self.server.server_address[1]
                allowed_hosts = {authority.host} if authority else {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"}
                if self.headers.get("Host") not in allowed_hosts:
                    self.send_error(400)
                    return
                if self.path not in {"/api/launcher-health", "/api/agent/v1/status"}:
                    self.send_error(404)
                    return
                signed = self.headers.get("Authorization", "")
                if authority is not None:
                    try:
                        if (self.headers.get_all("Host") != [authority.host]
                                or len(self.headers.get_all("Authorization", [])) != 1
                                or self.headers.get("Origin", authority.endpoint) != authority.endpoint
                                or self.headers.get("Transfer-Encoding") is not None
                                or self.headers.get("Content-Length", "0") != "0"):
                            raise AuthenticationError("Invalid preparation request")
                        authority.authenticate(signed, "GET", self.path, b"")
                    except AuthenticationError:
                        self.send_error(401)
                        return
                status = 200
                if self.path == "/api/agent/v1/status":
                    error = OperationError("engine_not_ready", "The engine is preparing its workspace. Try again shortly.")
                    status = outcome(error.code).http_status
                    body = failure("status", error, request_id=request_id_or_new(self.headers.get("X-RoleBand-Request-Id")),
                                   workspace_id=None).model_dump(mode="json")
                else:
                    body = health(port=actual_port, endpoint=authority.endpoint if authority else None)
                content = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(content)))
                if authority is not None:
                    self.send_header(PROOF_HEADER, response_proof(authority.secret, signed, status, content))
                self.end_headers()
                self.wfile.write(content)

        class Server(ThreadingHTTPServer):
            allow_reuse_address = not required()

            def server_bind(self) -> None:
                if sys.platform == "win32" and not self.allow_reuse_address:
                    self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()

        self.server = Server((host, port), Handler)
        try:
            if required():
                authority = Authority(DATA_DIR, origin(host, self.server.server_address[1]))
        except BaseException:
            self.server.server_close()
            raise
        self.authority = authority
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> PreparationServer:
        self.thread.start()
        return self

    def __exit__(self, *args: Any) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        if self.authority is not None:
            self.authority.close()


def _alembic_config() -> Any:
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def _heads(engine: Any, config: Any) -> tuple[set[str], set[str]]:
    """The database's current schema heads and the heads this engine's migrations reach."""
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory

    with engine.connect() as connection:
        current = set(MigrationContext.configure(connection).get_current_heads())
    return current, set(ScriptDirectory.from_config(config).get_heads())


def checkpoint_pending_migration(server: Any) -> None:
    """Take the pre-migration checkpoint in the Windows process that owns the database.

    Verifying a checkpoint restores it into a scratch cluster, and the supervisor runs
    preparation as a cancellable process, which may not start PostgreSQL. Preparation then
    finds the recorded checkpoint still matching and migrates without making another.
    """
    from sqlalchemy import create_engine

    from tracker.platform.windows_migration import checkpoint_before_migration

    engine = create_engine(get_settings().sync_database_url)
    try:
        current, target = _heads(engine, _alembic_config())
    finally:
        engine.dispose()
    if current and current != target:
        checkpoint_before_migration(server, DATA_DIR, current, target)


def migrate() -> None:
    import asyncio

    from sqlalchemy import create_engine

    from alembic import command
    from tracker.platform.backups import back_up

    settings = get_settings()
    config = _alembic_config()
    engine = create_engine(settings.sync_database_url)
    try:
        current, target = _heads(engine, config)
        # A schema that already holds data is backed up before any upgrade. On Windows the
        # backup is a restore-verified checkpoint bound to these heads and credentials, the
        # only form `restore begin` accepts; no checkpoint, no upgrade.
        if current and current != target:
            server = settings.ensure_embedded_server()
            if sys.platform == "win32":
                from tracker.platform.windows_migration import checkpoint_before_migration

                checkpoint_before_migration(server, DATA_DIR, current, target)
            else:
                # No migration touches a kept file, so one that is damaged or has no copy holds up no update.
                for name, why in back_up(server, DATA_DIR, before_migration=True).failed.items():
                    logger.warning("in the backup before the migration, %s: %s", name, why)
        if current != target:
            command.upgrade(config, "head")
    finally:
        engine.dispose()
    # Roles stored before `jobs.arrival` existed are classified before the
    # engine starts: no reader may count a first read's finds as new. A
    # preparation stopped part way resumes here.
    from tracker.workflows.arrival_backfill import backfill_arrivals
    from tracker.workflows.posting_facts_backfill import repair_posting_facts

    async def repairs() -> None:
        """Both repairs on one event loop: the async engine is cached across
        calls and its connections belong to the loop that opened them, so a
        second `asyncio.run` would reuse them from a loop they are not in."""
        await backfill_arrivals()
        # The facts a tracked-posting check reads, where a row holds none or
        # the wrong board. A tracked posting no listing serves any more (an
        # unfollowed company, a place no longer queried, out of scope) is
        # written by no scan, so no scan would repair it.
        await repair_posting_facts()

    asyncio.run(repairs())


def write_command_shim(home: Path) -> str:
    """Point `~/.local/bin/roleband` at this bundle. Runs on every start of the app's own engine,
    which the app makes only from an installed copy; `command_shim.install` refuses any other
    location itself. A shim that cannot be written never stops the engine."""
    app = REPO_ROOT.parent.parent
    try:
        outcome = command_shim.install(app, Path(sys.executable), home)
    except OSError:
        logger.warning("the roleband command could not be written to %s", command_shim.shim_path(home), exc_info=True)
        return "failed"
    if outcome == command_shim.KEPT_FOREIGN:
        logger.warning("%s is not RoleBand's command; it is left as it is", command_shim.shim_path(home))
    return outcome


def write_app_context(home: Path, port: int) -> str:
    """Name this engine as the `app` context of the `roleband` command, on every start of the
    app's own engine, so the command reaches it without a file the person writes by hand. A
    context file that cannot be written never stops the engine."""
    path = cli_context.context_file(os.environ, home)
    try:
        outcome = cli_context.write_app_context(path, port)
    except OSError:
        logger.warning("the roleband context file %s could not be written", path, exc_info=True)
        return "failed"
    if outcome == cli_context.KEPT_FOREIGN:
        logger.warning("%s is not a context file the roleband command reads; it is left as it is", path)
    return outcome


def run() -> None:
    settings = get_settings()
    if settings.database_url_override or not settings.db_embedded:
        raise ValueError("App preparation requires its own embedded database")
    home = Path.home()
    if (DATA_DIR / "launcher" / "installation.json").exists() or (home / "Library/LaunchAgents/com.roleband.plist").exists():
        raise ValueError("An install from source keeps its own engine")
    if sys.platform == "darwin":
        write_command_shim(home)
    claim_cluster(settings.embedded_pgdata(), "app")
    if sys.platform == "darwin":
        # After the claim: an engine refused its database names no context.
        write_app_context(home, settings.api_port)
    preparation.update(DATA_DIR, database="creating", service="starting", reason=None)
    # Authenticated discovery follows each server's actual endpoint. A separate
    # preparation port avoids rebinding a Windows exclusive socket in TIME_WAIT.
    port = 0 if sys.platform == "win32" and required() else settings.api_port
    with PreparationServer(settings.api_host, port):
        try:
            subprocess.run(
                [sys.executable, "-I", str(BACKEND_DIR / "packaged.py"), "prepare-database"],
                check=True, timeout=PREPARE_TIMEOUT_SECONDS,
            )
        except Exception:  # noqa: BLE001 - the responder remains available for Retry and Quit
            logger.exception("database preparation failed")
            preparation.update(DATA_DIR, database="failed", reason="database_failed")
            threading.Event().wait()
        preparation.update(DATA_DIR, database="ready")
