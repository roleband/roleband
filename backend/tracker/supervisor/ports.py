"""Parent-pipe port selection and authenticated adoption for the desktop engine."""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import sys
from typing import Any

from tracker.platform.browser_port import PortConflict, PortError, ReadyProof, usable
from tracker.platform.local_http import Client
from tracker.platform.windows_ports import PortSession

logger = logging.getLogger(__name__)

if sys.platform != "win32":
    raise ImportError("Desktop port adoption requires Windows")


async def select_port(session: PortSession, commands: asyncio.Queue[dict[str, Any]], stop: asyncio.Event) -> int | None:
    requested = None
    while not stop.is_set():
        try:
            return session.begin(requested=requested)
        except PortConflict as conflict:
            requested = conflict.port
        retry = asyncio.get_running_loop().time() + 5
        while not stop.is_set() and asyncio.get_running_loop().time() < retry:
            try:
                command = await asyncio.wait_for(commands.get(), 0.25)
            except TimeoutError:
                continue
            if command.get("command") == "choose-port" and command.get("marker") == session.marker and usable(command.get("port")):
                requested = command["port"]
                break
    return None


def _ready(session: PortSession) -> ReadyProof:
    status, content = Client(session.data).request("GET", "/api/launcher-health")
    if status != 200:
        raise PortError("The candidate is not answering")
    return ReadyProof.read(json.loads(content).get("browser_port"))


async def adopt_port(session: PortSession, commands: asyncio.Queue[dict[str, Any]], stop: asyncio.Event) -> None:
    """Advance the adoption until stopped. A failed step is retried on a later
    poll or acceptance: this task shares the engine's task group, so an error
    escaping it would stop the engine."""
    while not stop.is_set():
        if session.phase == "bound":
            try:
                session.published(await asyncio.to_thread(_ready, session))
            except (OSError, ValueError, http.client.HTTPException):
                logger.debug("The candidate port is not yet proven ready", exc_info=True)
        try:
            command = await asyncio.wait_for(commands.get(), 0.25)
        except TimeoutError:
            continue
        if command.get("command") not in {"accept-port", "acknowledge-port"}:
            continue
        try:
            proof = ReadyProof.read(command)
            if proof != await asyncio.to_thread(_ready, session):
                raise PortError("The native acceptance does not match the live endpoint")
        except (OSError, ValueError, http.client.HTTPException):
            logger.warning("The port acceptance could not be verified", exc_info=True)
            continue
        try:
            if command["command"] == "accept-port":
                session.commit(proof)
            else:
                session.acknowledge(proof)
        except (OSError, PortError):
            logger.warning("The port acceptance could not be recorded", exc_info=True)
