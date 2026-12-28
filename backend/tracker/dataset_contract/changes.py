"""What moved between two copies of the datasets, table by table.

Rows are matched by their table's key. `as_of` and `note` say when a row was read
and why, so a row that differs only there has not changed. Order is meaning in
three tables (a rung's place is its rank), so there a row that moved counts with the
changed ones.

A table is `over` its limit when more of it was removed or changed than an ordinary
batch of corrections moves. That is a reason for a person to look, not a problem:
it stops a truncated or scrambled file that still keeps every rule.
"""

from __future__ import annotations

import csv
import json
from bisect import bisect_left
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tracker.levels import atlas
from tracker.platform.tables import Table
from tracker.profiles import benefits_builtin

#: Columns about a row's evidence, not what the row says.
UNCOUNTED = frozenset({"as_of", "note"})

#: Ordered tables -> the leading key columns whose rows are ordered among themselves.
_ORDERED: Mapping[str, int] = {atlas.COMPANIES.name: 0, atlas.LADDERS.name: 1, atlas.RUNGS.name: 2}


@dataclass(frozen=True)
class Limit:
    """The larger of a share of the table and a number of rows, so a small table
    can take a few corrections and a large one cannot lose thousands of rows."""

    removed_share: float
    removed_rows: int
    changed_share: float
    changed_rows: int


EDITED = Limit(removed_share=0.05, removed_rows=3, changed_share=0.20, changed_rows=10)
#: Tables a script rebuilds whole: a refreshed source moves many rows at once.
REBUILT = Limit(removed_share=0.20, removed_rows=30, changed_share=0.60, changed_rows=100)
_REBUILT = frozenset({atlas.TITLE_PAY.name, atlas.POSTED_PAY.name, atlas.PAY_BANDS.name, atlas.LEVEL_BASE.name})


@dataclass(frozen=True)
class TableChange:
    file: str
    before: int
    after: int
    added: int
    removed: int
    changed: int
    reordered: int
    over: bool

    @property
    def moved(self) -> bool:
        return self.over or any((self.added, self.removed, self.changed, self.reordered))

    def __str__(self) -> str:
        counts = ((self.added, "added"), (self.removed, "removed"), (self.changed, "changed"),
                  (self.reordered, "reordered"))
        said = ", ".join(f"{n} {what}" for n, what in counts if n) or "nothing moved"
        return f"{self.file}: {said} ({self.before} -> {self.after} rows){'; over the limit' if self.over else ''}"


Rows = dict[Hashable, dict[str, Any]]


def compare(before: Mapping[str, Path], after: Mapping[str, Path]) -> list[TableChange]:
    """Every table's change from one copy to another, each given as dataset -> folder."""
    out = [
        _change(f"atlas/{t.file}", _rows(t, before["atlas"]), _rows(t, after["atlas"]),
                REBUILT if t.name in _REBUILT else EDITED, _ORDERED.get(t.name))
        for t in atlas.TABLES
    ]
    observations = benefits_builtin.OBSERVATIONS
    out.append(_change(f"benefits/{observations.file}", _rows(observations, before["benefits"]),
                       _rows(observations, after["benefits"]), EDITED, None))
    out.append(_change("benefits/taxonomy.json", _taxonomy(before["benefits"]), _taxonomy(after["benefits"]), EDITED, None))
    return out


def _rows(table: Table, folder: Path) -> Rows | None:
    """The table's rows by key, or None where the copy has no such file. Cells are
    compared as they are written, so another version's columns still compare."""
    path = folder / table.file
    if not path.is_file():
        return None
    if table.format == "csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows: Iterable[dict[str, Any]] = list(csv.DictReader(handle))
    else:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {tuple(row.get(k) for k in table.primary_key): row for row in rows}


def _taxonomy(folder: Path) -> Rows | None:
    path = folder / "taxonomy.json"
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {(kind, entry["id"]): entry for kind in ("categories", "benefit_types") for entry in raw.get(kind, ())}


def _said(row: Mapping[str, Any]) -> dict[str, Any]:
    """What a row says. An empty cell says what a missing column does: nothing."""
    return {k: v for k, v in row.items() if k not in UNCOUNTED and v not in (None, "")}


def _change(file: str, before: Rows | None, after: Rows | None, limit: Limit, ordered: int | None) -> TableChange:
    old, new = before or {}, after or {}
    kept = [key for key in new if key in old]
    removed = len(old) - len(kept)
    changed = {key for key in kept if _said(old[key]) != _said(new[key])}
    reordered = _moved_keys(old, kept, ordered) if ordered is not None else set()
    over = (
        (before is not None and after is None)
        or (bool(old) and not new)
        or removed > max(limit.removed_share * len(old), limit.removed_rows)
        or len(changed | reordered) > max(limit.changed_share * len(old), limit.changed_rows)
    )
    return TableChange(file, len(old), len(new), len(new) - len(kept), removed, len(changed), len(reordered), over)


def _moved_keys(old: Rows, kept: list[Any], leading: int) -> set[Hashable]:
    """The fewest rows that explain the new order, within each group of rows that
    are ordered among themselves: moving one rung is one row, not all it passed."""
    place = {key: n for n, key in enumerate(old)}
    groups: dict[Hashable, list[Any]] = {}
    for key in kept:
        groups.setdefault(key[:leading], []).append(key)
    return {key for keys in groups.values() for key in _out_of_order(keys, [place[k] for k in keys])}


def _out_of_order(keys: list[Any], places: list[int]) -> set[Hashable]:
    """The keys outside a longest run of increasing places."""
    tails: list[int] = []
    ends: list[int] = []  # index of the row that ends the best run of each length
    previous: list[int] = []
    for n, place in enumerate(places):
        length = bisect_left(tails, place)
        previous.append(ends[length - 1] if length else -1)
        if length == len(tails):
            tails.append(place)
            ends.append(n)
        else:
            tails[length] = place
            ends[length] = n
    still, n = set(), ends[-1] if ends else -1
    while n >= 0:
        still.add(n)
        n = previous[n]
    return {key for n, key in enumerate(keys) if n not in still}
