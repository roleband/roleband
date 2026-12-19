"""Parent-pipe port selection and authenticated adoption for the desktop engine."""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import socket
import sys
from typing import Any, Protocol

from tracker.platform.browser_port import IDENTIFIER, PortConflict, PortError, ReadyProof, usable
from tracker.platform.local_http import Client
from tracker.platform.windows_ports import PortSession

logger = logging.getLogger(__name__)


class MovableApi(Protocol):
    """The API service as a move uses it: this module asks it to serve elsewhere and starts nothing itself."""

    def move(self, port: int, listeners: tuple[socket.socket, ...]) -> None: ...


if sys.platform != "win32":
    raise ImportError("Desktop port adoption requires Windows")


async def select_port(session: PortSession, commands: asyncio.Queue[dict[str, Any]], stop: asyncio.Event, *,
                      preferred: int) -> int | None:
    """The port this session serves on. A first use searches from ``preferred``, the port the native host names for its
    copy; a saved selection or a port the person chose is kept."""
    requested = None
    while not stop.is_set():
        try:
            return session.begin(preferred=preferred, requested=requested)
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


#: How long a move may take, from its request to native acceptance, before the engine returns to the
#: port it moved from. An API process start is bounded by a minute of its own.
MOVE_SECONDS = 120.0


def _move(session: PortSession, api: MovableApi, command: dict[str, Any]) -> bool:
    port, request = command.get("port"), command.get("request")
    if (command.get("marker") != session.marker or not isinstance(port, int) or not usable(port)
            or not isinstance(request, str) or not IDENTIFIER.fullmatch(request)):
        return False
    try:
        session.move(port, request)
    except PortConflict:
        return False
    except (OSError, PortError):
        logger.warning("The port could not move", exc_info=True)
        try:
            session.refuse(request, port, None, "failed")
        except (OSError, PortError):
            logger.warning("The refused move could not be reported", exc_info=True)
        return False
    api.move(port, session.listeners)
    return True


def _return(session: PortSession, api: MovableApi, request: str, port: int) -> bool:
    try:
        session.abandon_move()
    except (OSError, PortError):
        logger.warning("The engine could not yet return to its port", exc_info=True)
        return False
    assert session.selected is not None
    api.move(session.selected, session.listeners)
    try:
        session.refuse(request, port, None, "failed")
    except (OSError, PortError):
        logger.warning("The failed move could not be reported", exc_info=True)
    return True


async def adopt_port(session: PortSession, commands: asyncio.Queue[dict[str, Any]], stop: asyncio.Event,
                     api: MovableApi | None = None) -> None:
    """Advance the adoption until stopped, and move a serving engine to another
    port when the native host asks. A failed step is retried on a later poll or
    acceptance: this task shares the engine's task group, so an error escaping it
    would stop the engine."""
    move: tuple[str, int, float] | None = None
    while not stop.is_set():
        now = asyncio.get_running_loop().time()
        if move is not None and not session.moving:
            move = None
        if move is not None and api is not None and now - move[2] > MOVE_SECONDS:
            logger.warning("Port %s was not proven and accepted in time; returning to port %s", move[1], session.selected)
            if _return(session, api, move[0], move[1]):
                move = None
        if session.phase == "bound":
            try:
                session.published(await asyncio.to_thread(_ready, session))
            except (OSError, ValueError, http.client.HTTPException):
                logger.debug("The candidate port is not yet proven ready", exc_info=True)
        try:
            command = await asyncio.wait_for(commands.get(), 0.25)
        except TimeoutError:
            continue
        if command.get("command") == "move-port":
            if api is not None and _move(session, api, command):
                move = (command["request"], command["port"], now)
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
