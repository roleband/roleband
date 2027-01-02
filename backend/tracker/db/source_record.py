"""How one source's record is stored in `scrape_source_runs.stats`.

A scan writes one row per company it reads, and most of a record's fields say that
nothing happened: no error, no bound, nothing closed. Such a field is left out of the
stored row, and `OMITS` says which set of them was, so a reader gets back exactly the
record the scan built. A field is left out only when it holds its usual value, type
included, and a row without the mark is whole as it stands.

`whole_record` gives the record back. A query may read one field off the stored column
instead, but there a missing field may mean its usual value, so a field whose presence
says something is never left out: `inventory_rows` says the inventory was written, be it
with no row (`scope/inventory_joint.complete_reads`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import JSON, case, cast, func, literal
from sqlalchemy.dialects.postgresql import JSONB

#: The mark's key. Never a key of `SourceStats`.
OMITS = "omits"

#: Every record that reached persistence holds these.
_SCAN: dict[str, Any] = {
    "absence_missed": 0, "absence_missing_share": 0.0, "absence_open": 0, "absence_second_miss": 0,
    "blocked": False, "bounded": False, "capped": False, "closed": 0, "closure_one_miss": 0,
    "detail_deferred": 0, "drift": [], "errors": [], "inventory_gone": 0,
    "kept": 0, "new": 0, "scanned": 0, "structure": {"read": 0, "headings": 0, "lists": 0},
    "suspended": False, "suspended_seconds": 0.0, "truncated": False, "unattempted": False,
    "uncovered_locations": [],
}
#: Only a record whose listing read ended holds these. One that was never asked, or was
#: cut from outside, has none of them, and reading them as "no" would be a claim.
_LISTING: dict[str, Any] = {
    "board_missing": False, "empty_proven": False, "listing_invalidated": False, "queries": [],
    "records_dropped": 0, "retries": 0, "retry_after_until": None,
}
#: What each value of the mark leaves out. A stored row names its set for good: a field
#: may join only under a new mark, and a mark's set never changes.
OMITTED: dict[str, dict[str, Any]] = {"scan": _SCAN, "listing": _SCAN | _LISTING}


def _usual(value: object, usual: object) -> bool:
    """Equal and of one type: `0`, `0.0` and `False` are three different stored values."""
    return type(value) is type(usual) and value == usual


def stored_record(stats: Mapping[str, Any]) -> dict[str, Any]:
    """`stats` as the row holds it: without the fields at their usual value. A record
    missing one of the fields a mark covers is stored whole, or under the smaller mark."""
    for mark in ("listing", "scan"):
        usual = OMITTED[mark]
        if usual.keys() <= stats.keys():
            kept = {key: value for key, value in stats.items() if key not in usual or not _usual(value, usual[key])}
            return {OMITS: mark, **kept}
    return dict(stats)


def whole_record(column):
    """SQL for the record the scan built, from a stored `stats` column."""
    usual = case(
        *((column[OMITS].astext == mark, cast(literal(fields, JSON), JSONB)) for mark, fields in OMITTED.items()),
        else_=func.jsonb_build_object(),
    )
    return usual.op("||")(column.op("-")(OMITS))
