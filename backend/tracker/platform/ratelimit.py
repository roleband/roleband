"""Async min-delay rate limiting, shareable per backend scope.

Within a process, `RateLimiterPool` gives every consumer of one backend scope
one pacer. Across processes it cannot: the scheduler (and the manual sync it
also runs), the directory pass and role discovery each build their own pool, and
the directory reads Greenhouse, Workable, Ashby, SmartRecruiters and Lever under
the very scope names the scheduler paces. Two pools would mean up to twice a
host's allowance whenever both ran.

`enable_shared_pacing(directory)` closes that: every pool built afterwards in
the process reserves its slots in one small file per scope, so the per-scope
`min_delay` is the COMBINED bound for every process that enabled it. Only the
provider-facing entrypoints enable it; tests and ad-hoc scripts stay
process-local and never touch the live pacing state.

A reservation holds the file lock for a read and a write, never for the wait,
so neither process blocks behind the other's work: requests interleave at the
shared rate, first come first served. A manual sync started during a directory
pass therefore shares the host's allowance with it rather than waiting for the
pass to end.

**Two lanes, one rate.** A claim is in the scan lane unless its pool names a
`WatchLane`. The watch lane is the posting checks that keep a tracked role
current: when a provider is busy they should not queue behind the roster read,
and they must not deepen the queue either. Instants already promised cannot be
taken back, so the lane works on the instants not yet promised. While a watch
claim has been made within `demand_seconds`, a demand marker is set; a scan
claim then leaves the instant it would have taken free and takes the one after,
and the next watch claim takes the free one. A few such instants are held at
most (`MAX_FREE_INSTANTS`), and a scan leaves one only as often as the marker's
share allows, counting the instants the watch lane took without one. A check
that finds no instant free queues like any claim, so the share bounds the
priority the lane is given, never the order claims have always had. Every claim,
in either lane, still lands at least `min_delay` after every other, so the
provider's request rate never rises; an instant the watch lane does not use is
only lost, never handed to anyone early. The marker expires by itself, so a
killed watch process holds the scan back for at most `demand_seconds`, and once
it is gone nothing is held and the lane has left nothing behind.

The slot file itself keeps the one number it has always held, and the lane's
state lives in a `.lane` file beside it, read and written inside the slot file's
own lock. The two are one critical section and not two mechanisms: what the
split buys is a reader from BEFORE the lane. Jobs outlive the supervisor that
started them (`supervisor/adopt.py`), so a scan worker from the installed
version can still be running while the updated one claims. It reads the slot
file as the single float it expects, rather than reading an extended form as
damage and granting its request at once, which is the one way a second lane
could have raised a provider's rate. Such a worker leaves no instant free, so
the lane simply has no priority over it until it ends.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from tracker.platform import filelock

#: A stored slot further ahead than this is stale (a clock step, or a file left
#: by a run whose clock we do not share), never a queue to wait behind.
STALE_RESERVATION_SECONDS = 300.0

_shared_dir: Path | None = None


def enable_shared_pacing(directory: Path | None) -> None:
    """Pace every pool built afterwards in this process through `directory`."""
    global _shared_dir
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
    _shared_dir = directory


def shared_pacing_directory() -> Path | None:
    return _shared_dir


#: The most of a provider's instants the watch lane can take while a scan is
#: waiting. The mechanism cannot give more: a scan leaves at most one free
#: instant per claim, so no declared share above this is honoured.
MAX_WATCH_SHARE = 0.5

#: How many instants scans may hold free for the watch lane at once. The watch
#: lane has one claim in flight and makes its next one a request later, by which
#: time the scans queued ahead of it have used the instants that were free. One
#: process claims for each scan consumer of a scope (scheduler, directory pass,
#: role discovery, manual sync), so a handful is as many as can be queued.
MAX_FREE_INSTANTS = 4

#: Floating-point slack when a credit is compared with one whole instant.
_CREDIT_EPSILON = 1e-9


@dataclass(frozen=True)
class WatchLane:
    """How the watch lane claims, declared once in `provider_pacing`."""

    #: The share of a provider's claims the lane may take while scans queue.
    share: float
    #: How long one watch claim keeps the demand marker alive.
    demand_seconds: float


@dataclass
class _Slot:
    """One scope's pacing state: the slot file's number, and the lane's own file."""

    #: The latest instant claimed in either lane. The slot file, by itself.
    last: float = float("-inf")
    #: Instants scans left free for the watch lane, earliest first, all before `last`.
    held: list[float] = field(default_factory=list)
    #: Wall-clock expiry of the watch lane's demand marker.
    demand_until: float | None = None
    #: The share the marker's lane declared.
    share: float = 0.0
    #: Instants owed to the watch lane by the scans that passed without leaving one.
    credit: float = 0.0

    @classmethod
    def parse(cls, slot_text: str, lane_text: str = "") -> _Slot:
        """The slot file's number, then the lane file's fields. Either may be
        empty, absent or damaged: what cannot be read is state we do not have."""
        slot = cls()
        try:
            slot.last = float(slot_text)
        except ValueError:
            return slot
        for token in lane_text.split():
            key, _, raw = token.partition("=")
            try:
                value = float(raw)
            except ValueError:
                continue
            if not math.isfinite(value):
                continue
            if key == "held":
                slot.held.append(value)
            elif key == "until":
                slot.demand_until = value
            elif key == "share":
                slot.share = value
            elif key == "credit":
                slot.credit = value
        return slot

    def render_slot(self) -> str:
        """The slot file: the one number every version of this module reads."""
        return repr(self.last)

    def render_lane(self) -> str:
        """The lane file, empty when the lane is asking for nothing."""
        if self.demand_until is None:
            return ""
        parts = [f"held={at!r}" for at in self.held]
        parts += [f"until={self.demand_until!r}", f"share={self.share!r}", f"credit={self.credit!r}"]
        return " ".join(parts)

    def expire(self, now: float) -> None:
        """Drop what a clock step, a killed process or a stale file left behind."""
        if self.last - now > STALE_RESERVATION_SECONDS:
            self.last, self.held, self.demand_until = float("-inf"), [], None
        if self.demand_until is not None and not now < self.demand_until <= now + STALE_RESERVATION_SECONDS:
            self.demand_until = None
        if self.demand_until is None:
            # No lane is asking. An instant held for it is not held for anyone:
            # keeping it would hand a check that came back long after its sweep
            # died a place in the queue it never paid for.
            self.held, self.share, self.credit = [], 0.0, 0.0
            return
        # A held instant is one no claim has been granted: it lies before the
        # last claim, and `now` has not passed it.
        self.held = sorted(at for at in self.held if now <= at < self.last)[:MAX_FREE_INSTANTS]

    def claim_scan(self, min_delay: float, now: float) -> float:
        base = max(now, self.last + min_delay)
        start = base
        if self.demand_until is not None:
            share = min(max(self.share, 0.0), MAX_WATCH_SHARE)
            self.credit = min(1.0, self.credit + share / (1.0 - share))
            if len(self.held) < MAX_FREE_INSTANTS and self.credit >= 1.0 - _CREDIT_EPSILON:
                self.credit = 0.0
                self.held.append(base)
                start = base + min_delay
        self.last = start
        return start

    def claim_watch(self, min_delay: float, now: float, lane: WatchLane) -> float:
        asking = self.demand_until is not None
        self.demand_until = now + lane.demand_seconds
        self.share = lane.share
        if self.held:
            return self.held.pop(0)
        start = max(now, self.last + min_delay)
        self.last = start
        if asking:
            # An instant taken in the scan's order, though the lane was asking:
            # it counts against the share like one the scans left free.
            self.credit = max(-1.0, self.credit - 1.0)
        return start


class SharedSlot:
    """The next free request instant for one scope, shared by every process.

    Wall-clock seconds, because `time.monotonic()` is not promised to be
    comparable across processes (and restarts from zero at boot).
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        #: The lane's own state, beside the slot file and inside its lock.
        self._lane_path = path.with_name(path.name + ".lane")

    def reserve(self, min_delay: float, now: float, watch: WatchLane | None = None) -> float:
        """Claim the earliest instant at least `min_delay` after the last claim.

        The watch lane (`watch` given) takes an instant a scan left free when
        there is one; a scan leaves one while the watch lane's marker is alive.
        """
        with open(self._path, "a+b") as handle:
            filelock.lock(handle)
            try:
                handle.seek(0)
                slot = _Slot.parse(handle.read().decode(), self._read_lane())
                slot.expire(now)
                start = (
                    slot.claim_scan(min_delay, now)
                    if watch is None
                    else slot.claim_watch(min_delay, now, watch)
                )
                handle.seek(0)
                handle.truncate()
                handle.write(slot.render_slot().encode())
                handle.flush()
                # After the slot file, so that a process killed between the two
                # leaves a lane file whose held instants are all BEFORE the
                # claim that was granted, which is what `expire` keeps.
                self._write_lane(slot.render_lane())
            finally:
                filelock.unlock(handle)
        return start

    def _read_lane(self) -> str:
        try:
            return self._lane_path.read_text()
        except OSError:
            # Absent (no lane has claimed here) or unreadable: no lane state.
            return ""

    def _write_lane(self, text: str) -> None:
        if not text and not self._lane_path.exists():
            # The scan lane alone never creates the file.
            return
        self._lane_path.write_text(text)


def _slot_path(directory: Path, scope: str) -> Path:
    """A readable, collision-free file name for any scope (`workday:host|site`)."""
    readable = re.sub(r"[^A-Za-z0-9._-]+", "_", scope)[:60]
    digest = hashlib.sha256(scope.encode()).hexdigest()[:12]
    return directory / f"{readable}-{digest}.slot"


class RateLimiter:
    """Simple min-delay pacer for one backend system."""

    def __init__(
        self,
        min_delay: float,
        *,
        shared: SharedSlot | None = None,
        watch: WatchLane | None = None,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._min_delay = min_delay
        self._watch = watch
        self._last = float("-inf")
        self._lock = asyncio.Lock()
        self._shared = shared
        self._clock = clock or (time.time if shared is not None else time.monotonic)
        self._sleep = sleep or asyncio.sleep

    async def wait(self) -> None:
        async with self._lock:
            if self._min_delay <= 0:
                return
            now = self._clock()
            if self._shared is not None:
                start = self._shared.reserve(self._min_delay, now, self._watch)
            else:
                start = max(now, self._last + self._min_delay)
            if start > now:
                await self._sleep(start - now)
            self._last = max(start, self._clock())

    def tighten(self, min_delay: float) -> None:
        self._min_delay = max(self._min_delay, min_delay)


class RateLimiterPool:
    """Shares one pacer per backend scope for the lifetime of a run.

    Different backends can make progress concurrently. Consumers hosted by the
    same backend (for example, two Greenhouse boards) share a pacer, so adding
    a consumer cannot multiply that backend's request rate. With shared pacing
    enabled, the same holds across processes.
    """

    def __init__(self, shared_dir: Path | None = None, *, watch: WatchLane | None = None) -> None:
        self._limiters: dict[str, RateLimiter] = {}
        self._shared_dir = shared_dir if shared_dir is not None else _shared_dir
        #: Set for the pool that claims in the watch lane; None is the scan lane.
        self._watch = watch

    def get(self, scope: str, min_delay: float) -> RateLimiter:
        limiter = self._limiters.get(scope)
        if limiter is None:
            shared = (
                SharedSlot(_slot_path(self._shared_dir, scope))
                if self._shared_dir is not None
                else None
            )
            limiter = RateLimiter(min_delay, shared=shared, watch=self._watch)
            self._limiters[scope] = limiter
        else:
            limiter.tighten(min_delay)
        return limiter
