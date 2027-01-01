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

    @property
    def held_until(self) -> float:
        return max(self.until, self.probe_until)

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
        self._path = directory / f"{host}.json"
        self._lock_path = self._path.with_suffix(".lock")

    def held_until(self) -> float:
        return _Cooldown.load(self._path).held_until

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
            remaining = state.held_until - now
            if remaining > 0:
                raise WorkdayRateLimited(self.host, remaining)
            if not state.streak:
                return None
            probe = now + _PROBE_SECONDS
            private_records.save(self._path, asdict(_Cooldown(state.until, state.streak, probe)))
            return probe

    def throttled(self, retry_after: str | None) -> WorkdayRateLimited:
        # A checkout's pacing directory can inherit permissions that Windows
        # rejects for private records. Keep these records in their own directory.
        private_records.private_folder(self._path.parent)
        with self._locked() as state:
            now = _now()
            wait = retry_after_seconds(retry_after, datetime.fromtimestamp(now, UTC))
            streak = min(_MAX_STREAK, state.streak + (state.until <= now))
            if wait is None:
                wait = _INITIAL_BACKOFF * 2 ** (streak - 1)
            delay = min(_MAX_BACKOFF, max(1.0, wait))
            until = max(state.until, now + delay)
            private_records.save(self._path, asdict(_Cooldown(until, streak)))
        return WorkdayRateLimited(self.host, until - now, attempted=True)

    def answered_probe(self, probe: float) -> None:
        with self._locked() as state:
            # A late response cannot clear a newer cooldown or another worker's probe.
            if probe == state.probe_until:
                private_records.save(self._path, asdict(_Cooldown()))


def _cooldown_directory() -> Path | None:
    if directory := shared_pacing_directory():
        return directory / "workday-cooldowns"
    return None


def cooling_workday_hosts() -> tuple[str, ...]:
    directory = _cooldown_directory()
    if directory is None:
        return ()
    now = _now()
    return tuple(sorted(
        path.stem for path in directory.glob("*.json")
        if _HOST.fullmatch(path.stem) and _Cooldown.load(path).held_until > now
    ))


def cooldown_for_host(host: str) -> WorkdayCooldown | None:
    directory = _cooldown_directory()
    host = host.lower().rstrip(".")
    if directory is not None and _HOST.fullmatch(host):
        return WorkdayCooldown(directory, host)
    return None
