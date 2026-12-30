"""The rules a copy of the datasets keeps: to be published, and to be read.

**Publishing is strict.** The files are exactly what the app's writers produce,
name no outside pay source, name only companies the app knows, carry phrase rows
only for reviewed companies, and hold the base pay their own evidence gives.

**Reading is not.** Data is published for every released version at once, so an
older one meets tables, columns and companies it does not know. It refuses only
what it cannot read correctly: another major schema, a missing table or column, a
row its loaders reject. A row for a company it does not name is never looked up,
so it is counted, not refused. The reviewed list and the evidence rule stay out of
reading for the same reason: both depend on the version of the code that asks.

Both end by starting a process on the copy (`on_data`), since the levels are built
when their module is imported and this process has built its own.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from tracker.company_discovery import named_companies, posted_pay_companies
from tracker.levels import atlas
from tracker.platform import datasets, vendor_names
from tracker.platform.paths import BACKEND_DIR
from tracker.profiles import benefits_builtin

#: Companies whose own phrases for a rung were reviewed, and what the evidence
#: names. A `rung_titles` row places every posting it meets, so a company's first
#: row comes with its entry here.
REVIEWED: Mapping[str, str] = {
    "amazon": "Sr. Manager is L7 and Applied Science Manager is L6 in Amazon's own posted ranges",
    "cadence": "Lead is filed at wage level II and paid beside Engineer II",
}

#: Each dataset's table shapes in this code. An edition states its own, and another
#: major version is refused before its files are read.
SCHEMAS: Mapping[str, str] = {atlas.DATASET: atlas.SCHEMA_VERSION, benefits_builtin.DATASET: benefits_builtin.SCHEMA_VERSION}

_URL = re.compile(r"https?://|www\.", re.I)
#: A company's own address may begin with `www.`: some sites answer nowhere else.
OWN_SITE = re.compile(r"(?<=,)www\.[a-z0-9.-]+(?=,)")
#: The one dataset file that links: its card points to the licence.
_MAY_LINK = {(benefits_builtin.DATASET, "README.md")}

#: Long enough to build every level and pay row on a slow machine.
PROCESS_SECONDS = 180


class Unfinished(Exception):
    """The process on a copy was stopped or ran out of time, which says nothing about the copy."""


@dataclass(frozen=True)
class Reading:
    """Whether this version can read a copy, and what it would pass over."""

    problems: list[str] = field(default_factory=list)
    #: file -> rows for a company this version does not name.
    unknown_company_rows: dict[str, int] = field(default_factory=dict)


def _folders(root: Path | None) -> dict[str, Path]:
    """Each dataset's folder under `root`, or this process's own."""
    return {name: root / name if root else datasets.folder(name) for name in datasets.SHIPPED}


def _missing(folders: Mapping[str, Path]) -> list[str]:
    return [f"{name}/: missing" for name, folder in folders.items() if not folder.is_dir()]


def publish_problems(root: Path | None = None) -> list[str]:
    """Every rule the copy at `root` (or this process's own) breaks, one line
    each, naming the file and, where there is one, the line."""
    folders = _folders(root)
    if out := _missing(folders):
        return out
    out = [f"atlas/{p}" for p in atlas.problems(folders["atlas"])]
    out += [f"benefits/{p}" for p in benefits_builtin.problems(folders["benefits"], set(named_companies()))]
    if out:
        return out  # the rules below read rows, so the files must hold first
    out = _outside_names(folders) + _unknown_companies(folders["atlas"]) + _unreviewed_phrases(folders["atlas"])
    return out or _ask("evidence", root)


def read(root: Path | None = None) -> Reading:
    """Whether this version of the code can read the copy at `root`."""
    folders = _folders(root)
    if out := _missing(folders):
        return Reading(out)
    out = [f"atlas/{p}" for p in atlas.read_problems(folders["atlas"])]
    found, unnamed = benefits_builtin.read_problems(folders["benefits"], set(named_companies()))
    out += [f"benefits/{p}" for p in found]
    if out:
        return Reading(out)
    unknown = {f"atlas/{file}": len(lines) for file, lines in _unnamed_lines(folders["atlas"]).items()}
    if unnamed:
        unknown[f"benefits/{benefits_builtin.OBSERVATIONS.file}"] = unnamed
    return Reading(_ask("load", root), unknown)


# --------------------------------------------------------------------------- #
# Publishing rules across files
# --------------------------------------------------------------------------- #


def _outside_names(folders: Mapping[str, Path]) -> list[str]:
    out = []
    for name, folder in folders.items():
        for path in sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")):
            where = f"{name}/{path.name}"
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if vendor_names.IN_DATA.search(line):
                    # Not quoted: the message would print the name the file must not hold.
                    out.append(f"{where}:{number}: names an outside pay source")
                if (name, path.name) == (atlas.DATASET, atlas.IDENTITY.file):
                    line = OWN_SITE.sub("", line, count=1)
                if (name, path.name) not in _MAY_LINK and _URL.search(line):
                    out.append(f"{where}:{number}: holds a URL")
    return out


def _unnamed_lines(directory: Path) -> dict[str, list[tuple[int, str]]]:
    """file -> (line, company) of each atlas row whose company this code does not know."""
    listed, named = posted_pay_companies(), named_companies()
    out: dict[str, list[tuple[int, str]]] = {}
    with datasets.reading(atlas.DATASET, directory):
        for table in atlas.TABLES:
            # Filings are built for the companies the app names, not the whole directory.
            known = named if table is atlas.TITLE_PAY else listed
            column = "slug" if table is atlas.COMPANIES else "company"
            lines = [(n, row[column]) for n, row in enumerate(atlas.read_rows(table), start=2) if row[column] not in known]
            if lines:
                out[table.file] = lines
    return out


def _unknown_companies(directory: Path) -> list[str]:
    return [f"atlas/{file}:{line}: company {company!r} is not one the app knows"
            for file, lines in _unnamed_lines(directory).items() for line, company in lines]


def _unreviewed_phrases(directory: Path) -> list[str]:
    with datasets.reading(atlas.DATASET, directory):
        rows = atlas.load_rung_titles()
    return [f"atlas/{atlas.RUNG_TITLES.file}: {company!r} has phrases and no entry in REVIEWED (dataset_contract/rules.py)"
            for company in sorted({row.company for row in rows} - set(REVIEWED))]


# --------------------------------------------------------------------------- #
# A process on the copy
# --------------------------------------------------------------------------- #


def _ask(question: str, root: Path | None) -> list[str]:
    """The problems a process finds that reads `root` as its own data. Raises `Unfinished`."""
    from tracker.dataset_contract import on_data

    if root is None:
        return on_data.QUESTIONS[question]()
    env = {**os.environ, datasets.DATASET_DIR_ENV: str(root.resolve()), "PYTHONUTF8": "1"}
    try:
        result = subprocess.run([sys.executable, "-m", on_data.__name__, question], cwd=BACKEND_DIR, env=env,  # noqa: S603
                                capture_output=True, text=True, encoding="utf-8", timeout=PROCESS_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise Unfinished(f"the app did not finish reading it in {PROCESS_SECONDS} seconds") from error
    # Python ends an uncaught error with 1. Any other code is a process something else ended.
    if result.returncode not in (0, 1):
        raise Unfinished(f"the app was stopped while reading it (exit {result.returncode})")
    if result.returncode != 0:
        said = result.stderr.strip().splitlines()
        return [f"the app does not start on it: {said[-1] if said else f'exit {result.returncode}'}"]
    return list(json.loads(result.stdout.splitlines()[-1]))
