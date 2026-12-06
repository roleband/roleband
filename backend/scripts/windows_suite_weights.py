"""Write `tests/windows-suite-weights.json`: the seconds each test file of the Windows suite lane
takes, which its shards are balanced by (`--shard-weights` in `conftest.py`).

Each argument is one complete CI run: a directory holding the `pytest.xml` of every suite shard,
as `gh run download <run> -p 'windows-test-results-suite-*' -D <dir>` writes them. A file weighs
the sum of its tests' times in a run, and its median over the runs given. The weights add up
whatever reports they are given, so a run is refused when it leaves a suite file untimed (a
shard's report left out, or a file added since the run), times a test twice (one report given
twice, or two runs in one directory), times a file outside the suite lane or gives a time that
is not a finite count of seconds.

Usage (from `backend/`):

    .venv/bin/python -m scripts.windows_suite_weights <run-dir>...
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import statistics
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
WEIGHTS = BACKEND / "tests" / "windows-suite-weights.json"


def suite_files(backend: Path = BACKEND) -> set[str]:
    """The test files the Windows suite lane runs, as pytest names them (`tests/...py`)."""
    script = backend.parent / "deploy" / "check_local.py"
    spec = importlib.util.spec_from_file_location("check_local", script)
    assert spec and spec.loader
    check_local = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, check_local)
    spec.loader.exec_module(check_local)
    selection = check_local.windows_tests(backend, "suite")
    ignored = {arg.removeprefix("--ignore=") for arg in selection if arg.startswith("--ignore=")}
    found = {path.relative_to(backend).as_posix() for path in (backend / "tests").rglob("*.py")
             if path.name.startswith("test_") or path.name.endswith("_test.py")}
    return found - ignored


def file_of_class(classname: str, backend: Path) -> str | None:
    """The file a JUnit class name comes from: `tests.sub.test_x.TestCase` is `tests/sub/test_x.py`."""
    parts = classname.split(".")
    for end in range(len(parts), 0, -1):
        candidate = "/".join(parts[:end]) + ".py"
        if (backend / candidate).is_file():
            return candidate
    return None


def run_seconds(run: Path, backend: Path, files: set[str]) -> tuple[dict[str, float], list[str]]:
    """Seconds per test file in one run's reports, and what keeps them from being one whole run."""
    seconds: dict[str, float] = {}
    seen: set[tuple[str, str]] = set()
    repeated: set[str] = set()
    unknown: set[str] = set()
    untimed: set[str] = set()
    reports = sorted(run.rglob("pytest.xml"))
    for report in reports:
        for case in ET.parse(report).iter("testcase"):  # noqa: S314 - the run's own JUnit reports
            classname, name = case.get("classname", ""), case.get("name", "")
            test_file = file_of_class(classname, backend)
            if test_file is None:
                unknown.add(classname)
                continue
            if (classname, name) in seen:
                repeated.add(test_file)
            seen.add((classname, name))
            taken = _seconds(case.get("time") or "0")
            if taken is None:
                untimed.add(test_file)
                continue
            seconds[test_file] = seconds.get(test_file, 0.0) + taken
    untimed.update(name for name, total in seconds.items() if not math.isfinite(total))
    faults = []
    if not reports:
        faults.append("holds no pytest.xml")
    for fault, names in (
        ("no report times these suite files", files - seconds.keys()),
        ("more than one report times these files", repeated),
        ("these files are outside the suite lane", seconds.keys() - files),
        ("no test file matches these class names", unknown),
        ("a test in these files has a time that is not a finite count of seconds", untimed),
    ):
        if names:
            faults.append(f"{fault}: {_some(names)}")
    return seconds, [f"{run}: {fault}" for fault in faults]


def _seconds(text: str) -> float | None:
    """A JUnit `time` as seconds, or None when it is not a finite count of seconds."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def suite_weights(runs: Sequence[Path], backend: Path, files: set[str]) -> tuple[dict[str, float], list[str]]:
    """Each suite file's median seconds over `runs`, or the faults that refuse them."""
    timed, faults = [], []
    for run in runs:
        seconds, run_faults = run_seconds(run, backend, files)
        timed.append(seconds)
        faults.extend(run_faults)
    if faults or not runs:
        return {}, faults or ["give at least one run"]
    return {name: round(statistics.median(seconds[name] for seconds in timed), 1) for name in sorted(files)}, []


def _some(names: Iterable[str], shown: int = 8) -> str:
    ordered = sorted(names)
    more = f" and {len(ordered) - shown} more" if len(ordered) > shown else ""
    return ", ".join(ordered[:shown]) + more


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path, help="one directory per complete CI run")
    args = parser.parse_args(argv)
    weights, faults = suite_weights(args.runs, BACKEND, suite_files())
    if faults:
        print("\n".join(faults), file=sys.stderr)
        return 1
    WEIGHTS.write_text(json.dumps(weights, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{len(weights)} suite files, {round(sum(weights.values()))} s in all -> {WEIGHTS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
