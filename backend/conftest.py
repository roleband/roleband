"""Test-run settings pytest needs before it imports the test tree.

`pytest.ini` asks xdist for `-n auto`, which xdist resolves at startup, before
`tests/conftest.py` is loaded; only a conftest at the rootdir is read that early.
`--shard` is here too, because an option has to be registered by then.
"""

from __future__ import annotations

import asyncio
import faulthandler
import hashlib
import json
import math
import os
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

# The suite holds the data the app ships, whatever data the developer's shell or the
# engine that started this run reads. Test modules load the datasets as they are
# imported, so this comes before the first of them.
os.environ.pop("ROLEBAND_DATASET_DIR", None)

# Importing NumPy makes its OpenBLAS commit a buffer of about 30 MB per CPU, in
# every worker and every process a test starts. Windows charges all of it to the
# machine's commit limit, so on a PC with many cores a run can end in MemoryError
# over memory no test uses. The workers inherit this; a value the caller set wins.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

#: The fewest workers a run gets: what a four-CPU CI runner can give.
MIN_WORKERS = 4
#: The most workers a run gets; past it the workers contend more than they gain.
MAX_WORKERS = 10
#: Memory set aside per worker: each imports the app and holds its own scratch
#: database's connections, and the rest of the machine keeps the remainder.
GIB_PER_WORKER = 3
#: Cores left to the rest of the machine (Postgres included) during a run.
SPARE_CPUS = 4


def worker_budget(cpus: int, memory_gib: float) -> int:
    """Workers for `-n auto` on a machine with `cpus` cores and `memory_gib` of RAM."""
    return max(MIN_WORKERS, min(MAX_WORKERS, cpus - SPARE_CPUS, int(memory_gib // GIB_PER_WORKER)))


def _windows_memory_bytes() -> int:
    """Physical memory as `GlobalMemoryStatusEx` reports it; Windows has no `os.sysconf`.

    The standard library only: this file is loaded before the test tree, and
    copied alone into a scratch folder by the shard tests, so it cannot import `tracker`.
    """
    import ctypes
    from ctypes import wintypes

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatusEx()
    # The call fails unless the struct states its own size.
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatusEx)]
    kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    return status.ullTotalPhys


def _memory_gib() -> float:
    """Physical memory in GiB, or 0.0 when the platform will not say."""
    try:
        if sys.platform == "win32":
            return _windows_memory_bytes() / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (AttributeError, OSError, ValueError):
        return 0.0


def pytest_xdist_auto_num_workers(config) -> int | None:  # noqa: ARG001 - pytest hook signature
    # An explicit PYTEST_XDIST_AUTO_NUM_WORKERS is xdist's own setting; its
    # default hook reads it once this one declines.
    if os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS"):
        return None
    return worker_budget(os.cpu_count() or 1, _memory_gib())


def shard_of(test_file: str, total: int) -> int:
    """The shard, 1 to `total`, that runs every test in `test_file`.

    A file stays whole on one shard, so its module fixtures are built once. The
    hash is of the path alone, so every machine and every xdist worker agrees,
    and a new file moves no other file to a different shard.
    """
    digest = hashlib.sha256(test_file.encode()).digest()
    return int.from_bytes(digest[:8], "big") % total + 1


def weighted_shards(seconds: Mapping[str, float], total: int) -> dict[str, int]:
    """The shard, 1 to `total`, of each test file `seconds` times, for shards of about equal time.

    Each file goes whole, heaviest first, to the shard with the least time so far; ties break
    by name and by shard number, so every machine and every xdist worker agrees. The weights
    alone decide it: a file they do not name keeps `shard_of`, and moves no named file, while a
    refresh of the weights may move many.
    """
    load = [0.0] * total
    placed = {}
    for test_file in sorted(seconds, key=lambda name: (-seconds[name], name)):
        lightest = min(range(total), key=lambda shard: (load[shard], shard))
        load[lightest] += seconds[test_file]
        placed[test_file] = lightest + 1
    return placed


def _is_seconds(value: object) -> bool:
    """A finite count of seconds, not below zero. JSON reads `1e309` as infinity and `true` as an int."""
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _shard_weights(path: str) -> dict[str, float]:
    try:
        seconds = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise pytest.UsageError(f"--shard-weights cannot read {path}: {error}") from None
    if not isinstance(seconds, dict) or not all(
        isinstance(name, str) and _is_seconds(value) for name, value in seconds.items()
    ):
        raise pytest.UsageError(f"--shard-weights takes a JSON object of test file to seconds, not {path}")
    return seconds


def _parse_shard(value: str) -> tuple[int, int]:
    index, sep, total = value.partition("/")
    if not (sep and index.isdigit() and total.isdigit() and 1 <= int(index) <= int(total)):
        raise pytest.UsageError(f"--shard takes INDEX/TOTAL with 1 <= INDEX <= TOTAL, not {value!r}")
    return int(index), int(total)


def pytest_addoption(parser) -> None:
    parser.addoption(
        "--shard",
        metavar="INDEX/TOTAL",
        help="run only the test files that fall to shard INDEX of TOTAL; the TOTAL shards together run the whole selection",
    )
    parser.addoption(
        "--shard-weights",
        metavar="PATH",
        help="with --shard, place the test files PATH times (JSON, seconds per file) for shards of equal time; "
        "a file it does not name keeps its path hash",
    )
    parser.addoption(
        "--stall-seconds",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="a test still running after SECONDS prints its name, every thread, what each asyncio task awaits "
        "and the database's sessions, and runs on (0, the default: never)",
    )
    parser.addoption(
        "--hang-seconds",
        type=float,
        default=0.0,
        metavar="SECONDS",
        help="a test still running after SECONDS prints every thread and ends its process, so the run fails "
        "naming it instead of waiting for ever (0, the default: never)",
    )


class _StallHooks:
    @pytest.hookspec
    def pytest_stall_report(self, item) -> list[str]:  # type: ignore[empty-body]
        """Lines a stalled `item`'s report adds; called from the watchdog's thread."""


def pytest_addhooks(pluginmanager) -> None:
    pluginmanager.add_hookspecs(_StallHooks)


def _awaited_chain(task: asyncio.Task) -> list[str]:
    """Where `task` waits: its repr, which names the future it waits for, then each coroutine it
    awaits, outermost first.

    `Task.get_stack` stops at the outermost frame of a suspended coroutine, which names the test and
    never the call it waits in.
    """
    lines = [repr(task)]
    awaited: object = task.get_coro()
    while awaited is not None:
        frame = getattr(awaited, "cr_frame", None) or getattr(awaited, "gi_frame", None)
        if frame is not None:
            lines.append(f'  File "{frame.f_code.co_filename}", line {frame.f_lineno}, in {frame.f_code.co_name}')
        following = getattr(awaited, "cr_await", None) or getattr(awaited, "gi_yieldfrom", None)
        if following is None and frame is None:
            lines.append(f"  awaiting {type(awaited).__name__}")
        awaited = following
    return lines


def _main_loop() -> asyncio.AbstractEventLoop | None:
    """The event loop the main thread is running, found on its stack: the loop is thread-local."""
    frame = sys._current_frames().get(threading.main_thread().ident or -1)
    while frame is not None:
        candidate = frame.f_locals.get("self")
        if isinstance(candidate, asyncio.AbstractEventLoop):
            return candidate
        frame = frame.f_back
    return None


def _stderr_fileno() -> int:
    """The descriptor of the terminal pytest reports to, as pytest's own faulthandler finds it.

    `sys.stderr` first: an xdist worker on Windows points descriptor 2 at NUL and keeps the
    real stderr on a descriptor of its own (execnet's `init_popen_io`).
    """
    try:
        fileno = sys.stderr.fileno()
        if fileno != -1:
            return fileno
    except (AttributeError, ValueError):
        pass
    assert sys.__stderr__ is not None
    return sys.__stderr__.fileno()


class HangWatchdog:
    """Reports a test that runs past `stall` seconds, and ends the process of one past `hang`.

    A thread waiting on a socket or a future shows only the event loop's poll in a thread dump:
    the report adds the test's name and the coroutine chain each task awaits. Ending the process
    is the only way out of a wait that never returns; under xdist it fails the test as crashed,
    by name, and `--max-worker-restart=0` then ends the run.

    The hang limit is faulthandler's own watchdog, a native thread that needs neither the GIL
    nor the report: a C call that holds the GIL for ever stops every Python thread, the report's
    included. The report's timer reports only while its own test is still the one running.
    """

    def __init__(self, config, stall: float, hang: float) -> None:
        self.config = config
        self.stall = stall
        self.hang = hang
        # Duplicated now: by the time a test runs, the descriptor it came from is captured.
        self.fd = os.dup(_stderr_fileno())
        self.lock = threading.Lock()
        self.running: object = None

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):  # noqa: ARG002 - pytest hook signature
        started = time.monotonic()
        with self.lock:
            self.running = item
        timer = None
        if self.stall > 0:
            timer = threading.Timer(self.stall, self.report, (item, started))
            timer.daemon = True
            timer.start()
        if self.hang > 0:
            faulthandler.dump_traceback_later(self.hang, exit=True, file=self.fd)
        try:
            return (yield)
        finally:
            if self.hang > 0:
                faulthandler.cancel_dump_traceback_later()
            if timer is not None:
                timer.cancel()
            with self.lock:
                self.running = None

    def report(self, item, started: float) -> None:
        with self.lock:
            if self.running is not item:
                return
            elapsed = time.monotonic() - started
            ending = f"; its process ends at {self.hang:g}s" if self.hang > 0 else ""
            self.write(f"\n+++ {item.nodeid} has run for {elapsed:.0f}s{ending} +++\n")
            faulthandler.dump_traceback(self.fd, all_threads=True)
        lines: list[str] = []
        loop = _main_loop()
        if loop is not None:
            try:
                tasks = list(asyncio.all_tasks(loop))
            except RuntimeError as error:
                lines.append(f"asyncio tasks unreadable: {error}")
            else:
                lines.append(f"{len(tasks)} asyncio task(s) on the main thread's loop:")
                for task in tasks:
                    lines.extend(_awaited_chain(task))
        try:
            for extra in self.config.hook.pytest_stall_report(item=item):
                lines.extend(extra or [])
        except Exception as error:  # noqa: BLE001 - a report must never stop the watchdog
            lines.append(f"stall report failed: {error!r}")
        self.write("\n".join(lines) + "\n+++\n")

    def write(self, text: str) -> None:
        os.write(self.fd, text.encode("utf-8", "replace"))


def pytest_configure(config) -> None:
    stall, hang = config.getoption("--stall-seconds"), config.getoption("--hang-seconds")
    if not all(math.isfinite(value) and value >= 0 for value in (stall, hang)):
        raise pytest.UsageError("--stall-seconds and --hang-seconds take a count of seconds, 0 for never")
    # Under xdist each worker loads its own; the controller runs no test, so its own never arms.
    if stall or hang:
        config.pluginmanager.register(HangWatchdog(config, stall, hang), "roleband-hang-watchdog")
    if config.getoption("--shard"):
        _parse_shard(config.getoption("--shard"))
    if config.getoption("--shard-weights"):
        if not config.getoption("--shard"):
            raise pytest.UsageError("--shard-weights places files only with --shard")
        _shard_weights(config.getoption("--shard-weights"))


#: How many tests the run selected before `--shard` cut it.
_SELECTED = pytest.StashKey[int]()


# Last, so `-m` and `-k` have already deselected: a shard cuts the selection.
@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items) -> None:
    value = config.getoption("--shard")
    if not value:
        return
    index, total = _parse_shard(value)
    weights = config.getoption("--shard-weights")
    placed = weighted_shards(_shard_weights(weights), total) if weights else {}
    config.stash[_SELECTED] = len(items)
    if hasattr(config, "workeroutput"):
        config.workeroutput["shard_selected"] = len(items)
    kept, dropped = [], []
    for item in items:
        test_file = item.nodeid.split("::", 1)[0]
        shard = placed[test_file] if test_file in placed else shard_of(test_file, total)
        (kept if shard == index else dropped).append(item)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error) -> None:  # noqa: ARG001 - xdist hook signature
    """Under xdist the workers collect; the controller learns their selection here."""
    selected = getattr(node, "workeroutput", {}).get("shard_selected", 0)
    node.config.stash[_SELECTED] = max(node.config.stash.get(_SELECTED, 0), selected)


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ARG001 - pytest hook signature
    """A shard that none of the selection falls to has passed, and the run that
    selected nothing at all still says so."""
    if session.exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED and session.config.stash.get(_SELECTED, 0):
        session.exitstatus = pytest.ExitCode.OK
