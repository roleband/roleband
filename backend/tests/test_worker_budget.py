"""`-n auto` gives a run as many workers as the machine can spare, within bounds,
and an explicit count, as preflight sets, always wins."""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("backend_root_conftest", BACKEND / "conftest.py")
assert spec and spec.loader
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)


@pytest.mark.parametrize(
    ("cpus", "memory_gib", "workers"),
    [
        (4, 16, 4),     # a hosted CI runner: what it always had
        (14, 48, 10),   # a large workstation: capped
        (64, 256, 10),  # a very large one: still capped
        (12, 24, 8),    # cores and memory both bind
        (16, 12, 4),    # memory binds below the floor: the floor
        (8, 16, 4),     # a laptop: never fewer than before
        (2, 0, 4),      # memory unknown: the floor
    ],
)
def test_the_budget_leaves_room_and_never_drops_below_the_old_default(cpus, memory_gib, workers):
    assert budget.worker_budget(cpus, memory_gib) == workers


def test_the_memory_of_the_machine_running_the_suite_is_read():
    # Every lane runs on a real computer, Windows included: an unread memory
    # would pin `-n auto` to the floor however large the machine is.
    assert budget._memory_gib() > 1


def test_the_machine_running_the_suite_gets_more_than_the_floor_exactly_when_it_has_room(monkeypatch):
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)
    cpus, memory_gib = os.cpu_count() or 1, budget._memory_gib()
    room = budget.MIN_WORKERS + 1
    has_room = cpus >= room + budget.SPARE_CPUS and memory_gib >= budget.GIB_PER_WORKER * room
    workers = budget.pytest_xdist_auto_num_workers(config=None)
    assert (workers > budget.MIN_WORKERS) == has_room, (cpus, memory_gib, workers)


def test_an_explicit_count_is_left_to_xdist(monkeypatch):
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "4")
    assert budget.pytest_xdist_auto_num_workers(config=None) is None
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS")
    assert budget.pytest_xdist_auto_num_workers(config=None) == budget.worker_budget(
        os.cpu_count() or 1, budget._memory_gib()
    )


@pytest.mark.parametrize(("callers", "seen"), [(None, "1"), ("3", "3")])
def test_workers_and_what_they_start_run_blas_on_one_thread_unless_the_caller_says_otherwise(tmp_path, callers, seen):
    shutil.copy(BACKEND / "conftest.py", tmp_path / "conftest.py")
    (tmp_path / "test_threads.py").write_text(
        "import os, subprocess, sys\n\n"
        "def test_threads():\n"
        "    assert os.environ['PYTEST_XDIST_WORKER']\n"
        "    show = \"import os; print(os.environ['OPENBLAS_NUM_THREADS'])\"\n"
        "    child = subprocess.run([sys.executable, '-c', show], capture_output=True, text=True, check=True)\n"
        f"    assert child.stdout.strip() == {seen!r}\n"
    )
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("PYTEST_") and key != "OPENBLAS_NUM_THREADS"}
    if callers:
        env["OPENBLAS_NUM_THREADS"] = callers
    done = subprocess.run([sys.executable, "-m", "pytest", "-n", "1", "-p", "no:cacheprovider", "test_threads.py"],
                          cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_run_started_like_preflight_uses_the_pinned_count():
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    env["PYTEST_XDIST_AUTO_NUM_WORKERS"] = "3"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
         f"{Path(__file__).name}::test_the_budget_leaves_room_and_never_drops_below_the_old_default"],
        cwd=BACKEND / "tests", env=env, capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert re.search(r"\b3 workers\b", done.stdout), done.stdout
