"""Check the published datasets: the level atlas and the benefits dataset.

One command for a person, an agent or a data repository's CI. Each problem is
one line naming the file and, where there is one, the line and column; the
exit code is 1 when there is any.

    0  every file keeps its statement
    1  a problem, printed one per line

Usage (from `backend/`):

    .venv/bin/python -m scripts.check_datasets                 # the app's copy
    .venv/bin/python -m scripts.check_datasets --root ../../roleband-data
    .venv/bin/python -m scripts.check_datasets --root ../../roleband-data --against          # and what changed since the app's copy
    .venv/bin/python -m scripts.check_datasets --root ../../roleband-data --against main~1   # since a commit or tag of the checkout
    .venv/bin/python -m scripts.check_datasets --root ../../roleband-data --reader           # can this version read it

`--root` checks a data checkout laid out as the data repository is: the
atlas in `atlas/`, the benefits dataset in `benefits/`. The rules are the
app's (`tracker/dataset_contract/`): the tables it states, the rules its loaders
keep, and the company slugs it names, so a data change is checked against the
code that will read it.

`--against` adds a report of each table's added, removed, changed and reordered
rows, and says which table moved past its limit. It is a report: a table over its
limit does not change the exit code.

`--reader` asks the narrower question an installed app asks of data published after
it: would this version refuse it, and which rows would it pass over.
"""

from __future__ import annotations

import argparse
import io
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from tracker.dataset_contract import changes, rules
from tracker.platform import datasets

#: `--against` with no value.
APP_COPY = ""


def check(root: Path | None = None) -> list[str]:
    """Every problem, each prefixed with its dataset's folder."""
    return rules.publish_problems(root)


@contextmanager
def _earlier(against: str, root: Path | None) -> Iterator[dict[str, Path]]:
    """The copy `against` names, as dataset -> folder: the app's own, a folder, or
    a commit or tag of the checkout at `root`."""
    if against == APP_COPY:
        yield dict(datasets.SHIPPED)
        return
    if Path(against).is_dir():
        yield {name: Path(against) / name for name in datasets.SHIPPED}
        return
    if root is None:
        raise SystemExit(f"{against}: not a folder; a commit or tag needs --root <the data checkout>")
    archive = subprocess.run(["git", "-C", str(root), "archive", "--format=tar", "--end-of-options", against,  # noqa: S603, S607
                              *datasets.SHIPPED], capture_output=True)
    if archive.returncode != 0:
        raise SystemExit(f"{root}: {against}: {archive.stderr.decode(errors='replace').strip()}")
    with tempfile.TemporaryDirectory() as scratch:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(scratch, filter="data")
        yield {name: Path(scratch) / name for name in datasets.SHIPPED}


def report(against: str, root: Path | None) -> list[changes.TableChange]:
    """Each table's change since the copy `against` names."""
    now = {name: root / name if root else datasets.folder(name) for name in datasets.SHIPPED}
    with _earlier(against, root) as before:
        return changes.compare(before, now)


def _read(root: Path | None) -> int:
    reading = rules.read(root)
    for line in reading.problems:
        print(line)
    for file, rows in reading.unknown_company_rows.items():
        print(f"{file}: {rows} rows are for a company this version does not name; it passes over them", file=sys.stderr)
    print(f"check_datasets: this version {'refuses' if reading.problems else 'reads'} {root or 'its own copy'}", file=sys.stderr)
    return 1 if reading.problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, help="a data checkout with atlas/ and benefits/")
    parser.add_argument("--against", nargs="?", const=APP_COPY, metavar="COPY",
                        help="report what changed since a folder, a commit or tag of --root, or (no value) the app's copy")
    parser.add_argument("--reader", action="store_true", help="ask only whether this version of the app can read it")
    args = parser.parse_args(argv)
    try:
        if args.reader:
            return _read(args.root)
        found = check(args.root)
    except rules.Unfinished as error:
        raise SystemExit(f"check_datasets: {error}") from error
    for line in found:
        print(line)
    where = args.root or "the app's copy"
    print(f"check_datasets: {where}: {len(found)} problem{'s' if len(found) != 1 else ''}", file=sys.stderr)
    # Rows that break their statement cannot be matched to earlier ones.
    if args.against is not None and not found:
        moved = [change for change in report(args.against, args.root) if change.moved]
        for change in moved:
            print(change)
        if not moved:
            print("nothing changed")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
