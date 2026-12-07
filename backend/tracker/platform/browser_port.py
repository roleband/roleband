"""Browser port policy and the native/engine adoption proof."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

POLICY = json.loads(Path(__file__).with_name("browser_ports.json").read_bytes())
PREFERRED: int = POLICY["preferred"]
SEARCH_SPAN: int = POLICY["search_span"]
BLOCKED = frozenset(POLICY["blocked"])
#: Set by the desktop supervisor to its engine marker: the API reports and proves the browser port adoption.
PORT_SESSION_ENV = "ROLEBAND_PORT_SESSION"
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
WORKSPACE = re.compile(r"ws_[0-9a-f]{32}")
PHASES = frozenset({"bound", "published", "committed", "acknowledged"})


def usable(value: object) -> bool:
    return type(value) is int and POLICY["minimum"] <= value <= POLICY["maximum"] and value not in BLOCKED


def candidates(after: int) -> range:
    first = max(POLICY["minimum"], after + 1)
    return range(first, min(POLICY["maximum"] + 1, first + SEARCH_SPAN))


class PortError(ValueError):
    """The retained port or its adoption cannot be verified."""


class PortConflict(PortError):
    def __init__(self, port: int, suggestion: int | None) -> None:
        self.port, self.suggestion = port, suggestion
        super().__init__(f"Port {port} is unavailable")


@dataclass(frozen=True)
class ReadyProof:
    marker: str
    attempt_id: str
    port: int
    workspace_id: str

    @classmethod
    def read(cls, value: Any) -> ReadyProof:
        if (not isinstance(value, dict) or not usable(value.get("candidate")) or value.get("ready") is not True
                or not isinstance(value.get("marker"), str) or not IDENTIFIER.fullmatch(value["marker"])
                or not isinstance(value.get("attempt_id"), str) or not IDENTIFIER.fullmatch(value["attempt_id"])
                or not isinstance(value.get("workspace_id"), str) or not WORKSPACE.fullmatch(value["workspace_id"])):
            raise PortError("The endpoint did not prove the candidate port and workspace ready")
        return cls(value["marker"], value["attempt_id"], value["candidate"], value["workspace_id"])


def decorate_health(body: dict[str, Any], data: Path, port: int, workspace_id: str | None = None) -> dict[str, Any]:
    marker = os.environ.get(PORT_SESSION_ENV)
    if sys.platform != "win32" or not marker:
        return body
    from tracker.platform.windows_ports import read_record, read_refusal

    record = read_record(data)
    if record is None:
        raise PortError("The engine's port record is missing")
    if record["marker"] != marker:
        raise PortError("The port record belongs to another engine session")
    attempt, conflict = record["attempt"], record["conflict"]
    preparation = body.get("preparation")
    ready = bool(attempt and attempt["candidate"] == port and record["workspace_id"] == workspace_id
                 and preparation and preparation["database"] == "ready" and preparation["service"] == "ready")
    state = {"format": 1, "marker": marker, "workspace_id": record["workspace_id"], "selected": record["selected"],
             "attempt_id": attempt["id"] if attempt else None, "candidate": attempt["candidate"] if attempt else None,
             "phase": attempt["phase"] if attempt else None,
             "blocked": conflict["port"] if conflict else None, "suggested": conflict["suggested"] if conflict else None,
             "ready": ready, "refused": read_refusal(data, marker)}
    body = {**body, "browser_port": state}
    if preparation and (not ready or attempt["phase"] not in {"committed", "acknowledged"}):
        body["preparation"] = {**preparation, "service": "starting" if preparation["service"] != "failed" else "failed"}
    return body
