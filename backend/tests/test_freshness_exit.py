"""A freshness check that crashes says so, and never passes for a verdict.

Each scheduled freshness check exits 1 for "upstream changed" or "a newer release is
out", which its workflow step reports as a warning on a green run. Python exits 1 on an
uncaught exception too, so a check ends through `scripts.freshness.exit_with`, which
exits `EXIT_CRASHED` with the traceback instead.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts import freshness

BACKEND = Path(__file__).resolve().parents[1]
CHECKS = ("check_vendored_upstream", "check_runtime_python", "check_embedded_postgres")

#: Every HTTP request fails with an error no check handles, so the check's own handling
#: cannot turn the failure into a verdict, and nothing reaches the network.
CRASH = """
import httpx, runpy, sys
def send(*args, **kwargs):
    raise RuntimeError("injected: an error no check handles")
httpx.Client.send = send
sys.argv = ["{name}"]
{run}
"""
#: The check run as its workflow runs it, `python -m scripts.<name>`.
AS_CI = 'runpy.run_module("scripts.{name}", run_name="__main__", alter_sys=True)'
#: The same check ended the way Python ends any script, for the control below.
BARE = 'import importlib; sys.exit(importlib.import_module("scripts.{name}").main())'


def _crash(name: str, run: str) -> subprocess.CompletedProcess:
    source = CRASH.format(name=name, run=run.format(name=name))
    return subprocess.run([sys.executable, "-c", source], cwd=BACKEND, capture_output=True, text=True,
                          timeout=120, check=False)


@pytest.mark.parametrize("name", CHECKS)
def test_a_crashed_check_exits_crashed_with_its_traceback(name):
    done = _crash(name, AS_CI)
    assert done.returncode == freshness.EXIT_CRASHED, done.stdout + done.stderr
    assert "Traceback" in done.stderr
    assert "RuntimeError: injected" in done.stderr


@pytest.mark.parametrize("name", CHECKS)
def test_a_crash_ended_bare_reads_as_an_upstream_change(name):
    """The control for the test above: the same crash without `exit_with` exits 1, the
    code every check gives to a verdict its step reports as a warning."""
    done = _crash(name, BARE)
    assert done.returncode == 1, done.stdout + done.stderr
    assert "RuntimeError: injected" in done.stderr


@pytest.mark.parametrize("code", [0, 1, 2, 3])
def test_a_verdict_passes_through_unchanged(code):
    with pytest.raises(SystemExit) as ended:
        freshness.exit_with(lambda: code)
    assert ended.value.code == code


def test_an_exit_the_check_asks_for_is_not_a_crash():
    """argparse ends a bad command line with SystemExit, which is the check's own answer."""
    def asks_to_exit() -> int:
        raise SystemExit(2)

    with pytest.raises(SystemExit) as ended:
        freshness.exit_with(asks_to_exit)
    assert ended.value.code == 2
