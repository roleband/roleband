"""Whether this version can read an edition, and how far it moved, asked in a process of its own.

    python -m tracker.dataset_editions.examine <edition> [--against <edition> | --against-shipped]

Prints one JSON line. Reading megabytes of new data in the engine would let one bad file stop
it; here a crash or a hang ends this process and nothing else.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

from tracker.dataset_editions.store import NotExamined
from tracker.platform.datasets import DATASET_DIR_ENV, SHIPPED
from tracker.platform.paths import BACKEND_DIR

#: Longer than the contract's own process may take, so that one reports first.
SECONDS = 300


@dataclass(frozen=True)
class Report:
    #: Why this version cannot read it.
    problems: tuple[str, ...] = ()
    #: Each table that moved further than its limit, with its counts.
    over: tuple[str, ...] = ()


def contract(edition: Path) -> tuple[str, ...]:
    return run(edition, []).problems


def against(edition: Path, current: Path | None) -> Report:
    """`edition` read by this version, and compared with `current` (None: the shipped copy)."""
    return run(edition, ["--against", str(current.resolve())] if current is not None else ["--against-shipped"])


def run(edition: Path, comparison: list[str]) -> Report:
    # The app's own copy answers for this version, whatever data the asking process reads.
    env = {name: value for name, value in os.environ.items() if name != DATASET_DIR_ENV}
    env["PYTHONUTF8"] = "1"
    try:
        result = subprocess.run([sys.executable, "-m", __name__, str(edition.resolve()), *comparison],  # noqa: S603
                                cwd=BACKEND_DIR, env=env, capture_output=True, text=True, encoding="utf-8", timeout=SECONDS)
    except subprocess.TimeoutExpired as error:
        raise NotExamined(f"no answer in {SECONDS} seconds") from error
    try:
        if result.returncode != 0:
            raise ValueError((result.stderr.strip().splitlines() or [f"exit {result.returncode}"])[-1])
        found = json.loads(result.stdout.splitlines()[-1])
        return Report(tuple(found["problems"]), tuple(found["over"]))
    except (ValueError, LookupError, TypeError) as error:
        raise NotExamined(str(error)) from error


def _examine(edition: Path, current: Mapping[str, Path] | None) -> Report:
    from tracker.dataset_contract import changes, rules

    if problems := rules.read(edition).problems:
        return Report(tuple(problems[:20]))
    if current is None:
        return Report()
    moved = changes.compare(current, {name: edition / name for name in SHIPPED})
    return Report(over=tuple(str(change) for change in moved if change.over))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("edition", type=Path)
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--against", type=Path)
    which.add_argument("--against-shipped", action="store_true")
    args = parser.parse_args(argv)
    current = SHIPPED if args.against_shipped else (
        {name: args.against / name for name in SHIPPED} if args.against is not None else None)
    print(json.dumps(asdict(_examine(args.edition, current))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
