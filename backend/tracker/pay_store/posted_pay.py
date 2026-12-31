"""Stored US posted base ranges, keeping title context for reading at use time.

A single employer posting is pay evidence. It does not establish an exact
range -> level mapping; that still needs two independent anchors (`levels.pay_grades`).
No stored band, vendor input or inferred pay. Pure rows in, cells out.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

from tracker.pay_disclosure import (
    FieldWords,
    PayBasis,
    basis_of_field,
    defines_band_by_role,
    derive_pay_basis,
    is_another_levels_range,
)
from tracker.pay_numbers import Amount
from tracker.pay_period import effective_period
from tracker.taxonomy.locations import pay_country
from tracker.taxonomy.roles import sells

#: How far an end of a range may lie from the tier's, as a share of it, for the text
#: to be rounding that tier ("$250K" for $249,999).
_ROUNDING = 0.005


@dataclass
class Built:
    rows: list[dict]
    dropped: Counter[str]


def _salary_words(source_facts: Mapping | None) -> list[FieldWords]:
    """The employer's words around each salary amount in the stored tiers."""
    compensation = (source_facts or {}).get("compensation") or {}
    return [
        FieldWords((part.get("source_text"), tier.get("title")), tier.get("additional_information"),
                   (part.get("min"), part.get("max")))
        for tier in compensation.get("tiers") or []
        for part in tier.get("components") or []
        if part.get("type") == "salary"
    ]


def states_salary_tiers(source_facts: Mapping | None) -> bool:
    """Did the board state its pay in fields of its own, rather than in the text?"""
    return bool(_salary_words(source_facts))


def _tiers_stating(
    words: list[FieldWords], bounds: tuple[Amount | None, Amount | None], *, summary: bool,
) -> list[FieldWords]:
    """The tiers a band speaks of, whatever another one holds. A board's own `summary`
    is drawn from every tier inside it. A band read from text speaks of the tier that
    states it, else the ones it rounds, else the ones it shares money with (it may
    split a tier; the span of every tier shares money with each). All, where none does."""
    def ends(amounts: Iterable[Amount | None]) -> tuple[float, float] | None:
        stated = [float(a) for a in amounts if a is not None]
        return (min(stated), max(stated)) if stated else None

    band = ends(bounds)
    ranges = [(tier, own) for tier in words if (own := ends(tier.amounts))]
    if band is None:
        return words
    inside = [tier for tier, own in ranges if summary and band[0] <= own[0] and own[1] <= band[1]]
    stating = [tier for tier, own in ranges if own == band]
    rounded = [tier for tier, own in ranges
               if all(abs(a - b) <= _ROUNDING * b for a, b in zip(own, band, strict=True))]
    sharing = [tier for tier, own in ranges if own[0] < band[1] and band[0] < own[1]]
    return inside or stating or rounded or sharing or words


def said_base(row: Mapping, bounds: tuple[Amount | None, Amount | None]) -> bool:
    """Whether the employer's words still leave a band stored as base pay so: the
    stored basis is as old as the posting's last read, and its words are kept."""
    text = row.get("description_text") or ""
    may_sell = sells(row.get("family"), row.get("title")) is not False
    facts = row.get("source_facts")
    if words := _salary_words(facts):
        # The Ashby reader writes its own quote from the field into the stored text
        # ("Base salary range: $180K - $220K"), which is not the employer's word.
        if (facts or {}).get("provider") == "ashby" and row.get("disclosed_source") == "connector":
            text = text.replace(row.get("disclosed_snippet") or "\0", " ")
        words = _tiers_stating(words, bounds, summary=row.get("disclosed_source") == "connector")
        # Where they say nothing, a role that may sell may be stating on-target
        # earnings, as for any unmarked range.
        unmarked = PayBasis.unclear if may_sell else PayBasis.base
        return basis_of_field(words, bounds, text, unmarked=unmarked) is PayBasis.base
    if may_sell and defines_band_by_role(text):
        return False
    return derive_pay_basis(text, [b for b in bounds if b is not None]) is not PayBasis.total


def build(postings: Iterable[Mapping], companies: frozenset[str] | set[str], as_of: str) -> Built:
    """One cell per title/context/year/exact range, deduplicated by posting id.

    Both annual USD base bounds and exclusively US locations are required. Captured
    title, department, team and printed code let the current reader decide
    family and band without feeding the range into its own classification.
    """
    cells: Counter[tuple] = Counter()
    dropped: Counter[str] = Counter()
    seen: set[tuple[str, str]] = set()
    for row in postings:
        identity = (row["company"], str(row.get("req_id") or row["id"]))
        if identity in seen:
            continue
        seen.add(identity)
        if row["company"] not in companies:
            dropped["company not covered"] += 1
            continue
        if pay_country(row.get("location_groups")) != "US":
            dropped["not exclusively US locations"] += 1
            continue
        if (row.get("disclosed_currency") != "USD" or row.get("disclosed_pay_basis") != "base"
                or row.get("disclosed_pay_period") != "year"):
            dropped["not annual USD base"] += 1
            continue
        low, high = row.get("disclosed_base_min"), row.get("disclosed_base_max")
        if not isinstance(low, (int, float)) or not isinstance(high, (int, float)) or not 0 < low <= high:
            dropped["no valid complete range"] += 1
            continue
        stated = low, high
        low, high = int(low), int(high)  # the dataset keeps whole units
        if effective_period("year", low, high, "USD") != "year":
            dropped["not annual USD base"] += 1
            continue
        if not said_base(row, stated):
            dropped["not said to be base pay"] += 1
            continue
        # A printed rung is read with its own range: the lowest of each.
        if not row.get("raw_level") and is_another_levels_range(row.get("description_text"), row.get("title") or "", stated):
            dropped["a range for another level"] += 1
            continue
        dates = [row.get(k) for k in ("first_posted_at", "posted_at", "first_seen")]
        years = [d.year for d in dates if isinstance(d, (datetime, date))]
        if not years:
            dropped["no year"] += 1
            continue
        # Same earliest posting/seen year used by level_date.
        title = " ".join((row.get("title") or "").split())
        if not title:
            dropped["no title"] += 1
            continue
        key = (row["company"], title, row.get("department") or "", row.get("team") or "",
               row.get("raw_level") or "", min(years), low, high)
        cells[key] += 1
    columns = ("company", "title", "department", "team", "raw_level", "year", "base_min", "base_max")
    return Built([{**dict(zip(columns, key, strict=True)), "n": cells[key], "as_of": as_of}
                  for key in sorted(cells)], dropped)
