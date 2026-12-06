"""The watch lane in the provider pacer: a check takes the next free instant, a scan
the one after, and the provider's request rate does not change."""

from __future__ import annotations

import heapq
import json
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from tracker import provider_pacing
from tracker.platform.ratelimit import (
    MAX_FREE_INSTANTS,
    MAX_WATCH_SHARE,
    STALE_RESERVATION_SECONDS,
    SharedSlot,
    WatchLane,
)

DELAY = 1.0
T0 = 1_000.0
LANE = WatchLane(share=0.5, demand_seconds=15.0)


def _slot(tmp_path: Path) -> Path:
    return tmp_path / "scope.slot"


def _simulate(
    path: Path,
    *,
    scans: int,
    watch: WatchLane | None,
    watch_claims: int | None = None,
    horizon: float = 120.0,
    latency: float = 0.3,
) -> list[tuple[str, float, float]]:
    """Real slot-file reservations driven by a fake clock, one reader per process.

    Each scan process claims, waits for its instant, sends, and claims again; the
    watch process does the same with the time its request takes in between. Every
    process holds one claim at a time, as `RateLimiter.wait` does, so the queue
    never gets deeper than the number of processes.
    """
    processes = [(f"scan{n}", None, SharedSlot(path)) for n in range(scans)]
    if watch is not None:
        processes.append(("watch", watch, SharedSlot(path)))
    ready = [(T0 + 0.01 * n, n) for n in range(len(processes))]
    heapq.heapify(ready)
    claimed: list[tuple[str, float, float]] = []
    left = watch_claims
    while ready:
        now, n = heapq.heappop(ready)
        name, lane, slot = processes[n]
        if name == "watch":
            if left == 0:
                continue
            left = None if left is None else left - 1
        start = slot.reserve(DELAY, now, lane)
        if start - T0 > horizon:
            continue
        claimed.append(("watch" if lane else "scan", start, now))
        heapq.heappush(ready, (start + (latency if lane else 0.0), n))
    return sorted(claimed, key=lambda claim: claim[1])


def _gaps(claims: list[tuple[str, float, float]]) -> list[float]:
    times = [at for _, at, _ in claims]
    return [b - a for a, b in zip(times, times[1:], strict=False)]


def test_a_check_takes_the_instant_a_scan_would_have_taken(tmp_path):
    """The marker is alive, so the scan that reserved first gets the later instant."""
    path = _slot(tmp_path)
    check, scan = SharedSlot(path), SharedSlot(path)
    first_check = check.reserve(DELAY, T0, LANE)
    scan_start = scan.reserve(DELAY, T0 + 0.1)
    check_start = check.reserve(DELAY, T0 + 0.2, LANE)
    assert first_check == T0
    assert check_start < scan_start, "first come first served would put the check last"
    assert (check_start, scan_start) == (T0 + 1.0, T0 + 2.0)


def test_a_scan_leaves_nothing_when_no_check_is_asking(tmp_path):
    """The negative control: without a marker the lane costs the scan nothing."""
    path = _slot(tmp_path)
    scan = SharedSlot(path)
    starts = [scan.reserve(DELAY, T0) for _ in range(5)]
    assert starts == [T0 + n for n in range(5)]
    assert path.read_text() == repr(T0 + 4), "an idle lane leaves the file as it was"


def test_the_marker_expires_by_itself_when_the_checks_stop(tmp_path):
    """A killed sweep must not hold the scan back past its demand window."""
    path = _slot(tmp_path)
    SharedSlot(path).reserve(DELAY, T0, LANE)
    scan = SharedSlot(path)
    assert scan.reserve(DELAY, T0 + 1) == T0 + 2, "marker alive: the scan leaves one instant"
    later = T0 + LANE.demand_seconds + 1
    assert [scan.reserve(DELAY, later) for _ in range(3)] == [later, later + 1, later + 2]
    assert "until" not in path.read_text(), "the file returns to its plain form"


def test_an_instant_left_free_and_not_taken_is_lost_not_reissued(tmp_path):
    """The rate never rises: a check that comes too late finds the gap gone."""
    path = _slot(tmp_path)
    SharedSlot(path).reserve(DELAY, T0, LANE)
    scan = SharedSlot(path)
    scan.reserve(DELAY, T0 + 0.5)  # leaves T0+1, takes T0+2
    late = SharedSlot(path).reserve(DELAY, T0 + 1.5, LANE)
    assert late == T0 + 3.0, "the free instant has passed; the check queues like anyone"


def test_a_stale_marker_from_a_step_of_the_clock_is_ignored(tmp_path):
    path = _slot(tmp_path)
    path.write_text(f"{T0!r} until={T0 + 10 * STALE_RESERVATION_SECONDS!r} share=0.5 credit=1.0")
    assert SharedSlot(path).reserve(DELAY, T0 + 1) == T0 + 1
    path.write_text(f"{T0!r} held={T0 - 5!r} until={T0 + 5!r} share=0.5 credit=0.0")
    assert SharedSlot(path).reserve(DELAY, T0 + 1, LANE) == T0 + 1, "a past instant is no gap"


def test_a_file_in_the_older_form_or_damaged_is_read_as_before(tmp_path):
    path = _slot(tmp_path)
    path.write_text(repr(T0 + 5))
    assert SharedSlot(path).reserve(DELAY, T0, LANE) == T0 + 6
    path.write_text(f"{T0!r} held=oops until=nan share=0.5")
    assert SharedSlot(path).reserve(DELAY, T0 + 1) == T0 + 1
    path.write_text("junk until=1.0")
    assert SharedSlot(path).reserve(DELAY, T0, LANE) == T0


# Below four scan processes first come first served already gives a check queue
# a quarter or more, so a smaller declared share is tested only where the lane,
# not the queue, decides it.
@pytest.mark.parametrize(("share", "scans"), [(0.5, 1), (0.5, 2), (0.5, 4), (0.25, 4)])
def test_a_long_check_queue_takes_its_share_and_no_more(tmp_path, share, scans):
    """Scan processes against a check queue far longer than the window."""
    claims = _simulate(_slot(tmp_path), scans=scans, watch=WatchLane(share, 15.0))
    watch = sum(1 for lane, _, _ in claims if lane == "watch")
    fraction = watch / len(claims)
    assert fraction > share - 0.1, "the lane works"
    assert fraction <= share + 0.02, "and never past the declared share"
    scan = len(claims) - watch
    assert scan / len(claims) >= 1 - share - 0.02, "the scan keeps the rest"


@pytest.mark.parametrize("asked", [0.99, 1.0, 7.0])
def test_a_declared_share_above_what_the_mechanism_gives_is_held_to_it(tmp_path, asked):
    """The negative control for the cap: asking for everything cannot starve the scan."""
    greedy = _simulate(_slot(tmp_path), scans=4, watch=WatchLane(asked, 15.0))
    watch = sum(1 for lane, _, _ in greedy if lane == "watch")
    assert watch / len(greedy) <= MAX_WATCH_SHARE + 0.02
    scans = sum(1 for lane, _, _ in greedy if lane == "scan")
    assert scans / len(greedy) >= 1 - MAX_WATCH_SHARE - 0.02


def test_the_declared_share_is_one_the_mechanism_honours():
    assert 0 < provider_pacing.WATCH_LANE.share <= MAX_WATCH_SHARE


def test_without_the_lane_a_check_queue_gets_one_share_per_process(tmp_path):
    """What first come first served gives: the baseline the lane improves on."""
    fcfs = _simulate(_slot(tmp_path), scans=3, watch=None)
    assert all(lane == "scan" for lane, _, _ in fcfs)
    (tmp_path / "lane").mkdir()
    claims = _simulate(_slot(tmp_path / "lane"), scans=3, watch=LANE)
    share = sum(1 for lane, _, _ in claims if lane == "watch") / len(claims)
    assert share > 0.4, "with three scan processes first come first served would give a quarter"


@pytest.mark.parametrize("scans", [0, 1, 4])
def test_the_provider_rate_is_the_same_with_the_lane_in_place(tmp_path, scans):
    """Every claim in either lane is a whole delay from every other, and a minute
    holds no more requests than it would without the lane."""
    (tmp_path / "lane").mkdir()
    (tmp_path / "base").mkdir()
    lane = _simulate(_slot(tmp_path / "lane"), scans=scans, watch=LANE)
    base = _simulate(_slot(tmp_path / "base"), scans=max(scans, 1), watch=None)
    assert min(_gaps(lane)) >= DELAY - 1e-9
    for claims in (lane, base):
        window = [at for _, at, _ in claims if T0 + 30 <= at < T0 + 90]
        assert len(window) <= 60 / DELAY
    in_minute = lambda claims: sum(1 for _, at, _ in claims if T0 + 30 <= at < T0 + 90)  # noqa: E731
    assert in_minute(lane) <= in_minute(base)


def test_a_check_waits_at_most_one_scan_instant_once_asking(tmp_path):
    """Priority, as a bound: after its first claim a check is never behind two scans."""
    claims = _simulate(_slot(tmp_path), scans=4, watch=LANE)
    watch = [at for lane, at, _ in claims if lane == "watch"]
    assert [b - a for a, b in zip(watch, watch[1:], strict=False)]
    assert max(b - a for a, b in zip(watch, watch[1:], strict=False)) <= 2 * DELAY + 0.5


def test_the_lane_never_deepens_the_queue(tmp_path):
    """Every process still holds one claim, and the file holds only a few free
    instants: no claim waits longer than the free instants allow beyond the
    queue the processes already make."""
    (tmp_path / "lane").mkdir()
    (tmp_path / "base").mkdir()
    lane = _simulate(_slot(tmp_path / "lane"), scans=4, watch=LANE)
    base = _simulate(_slot(tmp_path / "base"), scans=5, watch=None)
    longest = lambda claims: max(start - asked for _, start, asked in claims)  # noqa: E731
    assert longest(lane) <= longest(base) + MAX_FREE_INSTANTS * DELAY


def test_the_file_holds_no_more_free_instants_than_the_declared_few(tmp_path):
    path = _slot(tmp_path)
    SharedSlot(path).reserve(DELAY, T0, LANE)
    scans = [SharedSlot(path) for _ in range(12)]
    for n, scan in enumerate(scans):
        scan.reserve(DELAY, T0 + 0.01 * n)
        held = [t for t in path.read_text().split() if t.startswith("held=")]
        assert len(held) <= MAX_FREE_INSTANTS


# -- two real processes --------------------------------------------------------- #

_CLAIMER = textwrap.dedent("""
    import json, sys, time
    from pathlib import Path
    from tracker.platform.ratelimit import SharedSlot, WatchLane
    path, lane, count, begin = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4])
    watch = WatchLane(0.5, 15.0) if lane == "watch" else None
    slot, granted = SharedSlot(Path(path)), []
    while time.time() < begin:
        time.sleep(0.001)
    for _ in range(count):
        now = time.time()
        start = slot.reserve(0.05, now, watch)
        granted.append(start)
        time.sleep(max(0.0, start - time.time()))
    print(json.dumps(granted))
""")


def test_real_processes_in_both_lanes_agree_on_what_was_claimed(tmp_path):
    """Three OS processes on one file: no instant claimed twice, none closer than
    the delay, and every process got all it asked for. What is compared is the
    instant each reservation was granted, not when its sleep happened to return."""
    backend = Path(__file__).resolve().parents[1]
    begin = time.time() + 3.0
    plan = [("scan", 20), ("scan", 20), ("watch", 12)]
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", _CLAIMER, str(_slot(tmp_path)), lane, str(count), str(begin)],
            cwd=backend, stdout=subprocess.PIPE, text=True,
        )
        for lane, count in plan
    ]
    granted = [json.loads(p.communicate(timeout=60)[0]) for p in procs]
    assert [len(g) for g in granted] == [count for _, count in plan]
    starts = sorted(t for g in granted for t in g)
    assert len(set(starts)) == len(starts), "an instant was claimed twice"
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    assert min(gaps) >= 0.05 - 1e-6, gaps
