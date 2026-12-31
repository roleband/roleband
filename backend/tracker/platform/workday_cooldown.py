"""Share Workday's HTTP 429 cooldown across the app's network workers."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from tracker.platform import filelock, private_records
from tracker.platform.breaker import CircuitOpenError
from tracker.platform.ratelimit import shared_pacing_directory
from tracker.platform.transport_tally import retry_after_seconds

_HOST = re.compile(r"[a-z0-9.-]+\.myworkday(?:jobs|site)\.com")
_INITIAL_BACKOFF = 900
_MAX_BACKOFF = 86_400
_MAX_STREAK = 8
_PROBE_SECONDS = 60


def _now() -> float:
    return time.time()


class WorkdayRateLimited(CircuitOpenError):
    def __init__(self, host: str, delay: float, *, attempted: bool = False) -> None:
        super().__init__(host, 0, attempted=attempted, retry_after=delay)
        self.args = (f"Workday host {host!r} is cooling down after HTTP 429",)


@dataclass(frozen=True)
class _Cooldown:
    until: float = 0.0
    streak: int = 0
    probe_until: float = 0.0

    @classmethod
    def load(cls, path: Path) -> _Cooldown:
        record = private_records.load(path) or {}
        until, streak, probe = (record.get(field) for field in ("until", "streak", "probe_until"))
        if (
            isinstance(until, (int, float)) and math.isfinite(until)
            and isinstance(streak, int) and 0 <= streak <= _MAX_STREAK
            and isinstance(probe, (int, float)) and math.isfinite(probe)
        ):
            return cls(until, streak, probe)
        return cls()


class WorkdayCooldown:
    def __init__(self, directory: Path, host: str) -> None:
        self.host = host
        self._path = directory / f"{host}.cooldown.json"
        self._lock_path = self._path.with_suffix(".lock")

    def held_until(self) -> float:
        state = _Cooldown.load(self._path)
        return max(state.until, state.probe_until)

    def check(self, *, attempted: bool = False) -> None:
        remaining = self.held_until() - _now()
        if remaining > 0:
            raise WorkdayRateLimited(self.host, remaining, attempted=attempted)

    @contextmanager
    def _locked(self) -> Iterator[_Cooldown]:
        # Replacing the record must not replace the inode other processes lock.
        with self._lock_path.open("a+b") as handle:
            filelock.lock(handle)
            try:
                yield _Cooldown.load(self._path)
            finally:
                filelock.unlock(handle)

    def admit(self) -> float | None:
        if not self._path.is_file():
            return None
        with self._locked() as state:
            now = _now()
            remaining = max(state.until, state.probe_until) - now
            if remaining > 0:
                raise WorkdayRateLimited(self.host, remaining)
            if not state.streak:
                return None
            probe = now + _PROBE_SECONDS
            private_records.save(self._path, asdict(_Cooldown(state.until, state.streak, probe)))
            return probe

    def throttled(self, retry_after: str | None) -> WorkdayRateLimited:
        with self._locked() as state:
            now = _now()
            wait = retry_after_seconds(retry_after, datetime.fromtimestamp(now, UTC))
            streak = min(_MAX_STREAK, state.streak + (state.until <= now))
            if wait is None or not math.isfinite(wait):
                wait = min(_MAX_BACKOFF, _INITIAL_BACKOFF * 2 ** (streak - 1))
            until = max(state.until, now + max(1.0, wait))
            private_records.save(self._path, asdict(_Cooldown(until, streak)))
        return WorkdayRateLimited(self.host, until - now, attempted=True)

    def answered_probe(self, probe: float) -> None:
        with self._locked() as state:
            # A late response cannot clear a newer cooldown or another worker's probe.
            if probe == state.probe_until:
                private_records.save(self._path, asdict(_Cooldown()))


def cooldown_for_host(host: str) -> WorkdayCooldown | None:
    directory = shared_pacing_directory()
    host = host.lower().rstrip(".")
    if directory is not None and _HOST.fullmatch(host):
        return WorkdayCooldown(directory, host)
    return None
