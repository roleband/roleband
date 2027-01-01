"""Posted base ranges that a company pays at one rung.

Google posts a US base range on every posting, and the ranges are per grade:
a few distinct ranges repeat across many postings, and a range's titles agree
on the rung where they name one. A posting whose title names no rung ("Product Manager", "Engineering Manager") is read
by its range instead.

Each row is keyed by (company, taxonomy family, range, year): one range may be
two rungs in two families, and a company revises its ranges from year to year. A
measured range stands for every later year until that same range is measured
again (`standing_ranges`), and for no earlier one: a company that has revised
its ranges posts figures that match almost no row, so an old row goes quiet
rather than wrong. Where a later year's postings say the range names no one level,
its row carries that year as `ended` and places nothing from it on; it still places
the years before, and prices them. Each row names the anchor: a title read by that family's own
rules (`levels.titles`) that states the rung, and how many of the range's
postings anchored it. A row exists only where at least two anchors agree on
four of every five; the dissenting postings are never guessed into agreement.

Every other company that posts repeating ranges has
band-level rows in `atlas/pay_bands.csv`, written by `scripts.bench_level_bands
pay-bands --write`: there is no ladder to name a rung on, so a row names the
band its anchoring titles state instead. The same rule holds: 2+
anchors, four of every five agreeing.

An exact (company, family, range) places a band. So does a range that is a
measured range with ONE bound REVISED and names no other grade: a company moves
one end of a grade's range a little between postings, which is why
$207,000-$300,000 and $207,000-$301,000 are separate measured rows above.
That read takes only ranges measured in the posting's own year: a company that
revises its ranges can open one grade this year at the figure another opened at
before. `REVISED_BOUND` is how far the free bound may have moved, and it is the rule,
not a tuning knob: a bound two grades share identifies neither of them, so a
band floor or cap a company reuses across grades must not hand a posting the
grade of whichever range the tables happen to hold.

Nothing weaker places a band. A range is never placed by its nearness to the
company's other ranges, nor by sitting between two of them, nor by sitting
inside one: each of those predicts the band far less often, and the last two
pull director postings below director.

Pure data, no DB. A pay change never re-annotates the inventory (it has no
pay), so this module and its CSVs are outside `CLASSIFIER_SOURCES`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from tracker.levels.atlas import PAY_BANDS as PAY_BANDS_TABLE
from tracker.levels.atlas import PAY_GRADES as PAY_GRADES_TABLE
from tracker.levels.atlas import read_rows
from tracker.levels.ladder import lineage
from tracker.pay_numbers import Amount
from tracker.schema import LevelBand

PAY_BANDS_CSV = PAY_BANDS_TABLE.path


@dataclass(frozen=True)
class PayGrade:
    company: str
    family: str  # taxonomy family slug
    base_min: int
    base_max: int
    year: int
    rung: str | None  # a code on the family's ladder (or the company row)
    anchor: str  # a title that states the rung or band, as the company's rules read it
    anchors: int  # postings at this range whose title stated it
    #: The band, for a company with no ladder to name a rung on (`pay_bands.csv`).
    band: LevelBand | None = None
    #: The first year whose postings say this range names no one level, or None.
    ended: int | None = None

    def stands_in(self, year: int) -> bool:
        return self.year <= year and (self.ended is None or year < self.ended)


def _ended(row: dict[str, str]) -> int | None:
    return int(row["ended"]) if row["ended"] else None


def _load_grades() -> tuple[PayGrade, ...]:
    return tuple(
        PayGrade(
            row["company"], row["family"], int(row["base_min"]), int(row["base_max"]),
            int(row["year"]), row["rung"], row["anchor"], int(row["anchors"]), ended=_ended(row),
        )
        for row in read_rows(PAY_GRADES_TABLE)
    )


#: Google's per-grade ranges, from `tracker/levels/atlas/pay_grades.csv`.
#: Ranges a thousand dollars apart at the top ($207k-$300k and $207k-$301k)
#: are separate rows: both are posted, each is anchored.
PAY_GRADES: tuple[PayGrade, ...] = _load_grades()


def _load_bands() -> tuple[PayGrade, ...]:
    # Committed beside `pay_grades.csv`, and read the same way: a missing atlas
    # table fails at import rather than silently placing nothing.
    return tuple(
        PayGrade(
            row["company"], row["family"], int(row["base_min"]), int(row["base_max"]),
            int(row["year"]), None, row["anchor"], int(row["anchors"]), LevelBand(row["band"]), _ended(row),
        )
        for row in read_rows(PAY_BANDS_TABLE)
    )


#: Band-level rows for every other company that posts repeating ranges.
PAY_BANDS: tuple[PayGrade, ...] = _load_bands()


def _by_cell(grades: Iterable[PayGrade]) -> dict[tuple[str, str], tuple[PayGrade, ...]]:
    """Every measured row of one company's family, the newest year first."""
    found: dict[tuple[str, str], list[PayGrade]] = defaultdict(list)
    for grade in sorted(grades, key=lambda g: g.year, reverse=True):
        found[(grade.company, grade.family)].append(grade)
    return {key: tuple(rows) for key, rows in found.items()}


_BY_CELL = _by_cell((*PAY_GRADES, *PAY_BANDS))


def _newest_rows(company: str, family: str, year: int) -> dict[tuple[int, int], PayGrade]:
    """Of each range of one company's family, its newest row measured in `year` or
    before, whether it still stands or has ended."""
    newest: dict[tuple[int, int], PayGrade] = {}
    for row in _BY_CELL.get((company, family), ()):
        if row.year <= year:
            newest.setdefault((row.base_min, row.base_max), row)
    return newest


def standing_ranges(company: str, family: str, year: int) -> dict[tuple[int, int], PayGrade]:
    """The measured ranges of one company's family that hold for a posting of
    `year`, by range: of each range, its newest row measured in that year or
    before, unless that row has ended by then. An older row never answers in its place.

    Ranges stand one by one, never as a whole year. A new year is measured a few
    ranges at a time, and its first row says nothing of the company's others.
    """
    return {pay: row for pay, row in _newest_rows(company, family, year).items() if row.stands_in(year)}


def has_measured_ranges(company: str, family: str | None, year: int) -> bool:
    """True when some posted range of this company's family stands in this
    year: a stated range can then name the posting's band."""
    return family is not None and any(standing_ranges(slug, family, year) for slug in lineage(company))


#: How far a grade's free bound may have moved for a range to be that same
#: grade with one end revised. Beyond this the two ranges have only a number in
#: common: a company that opens or caps several grades at one figure would
#: otherwise hand a posting the grade of whichever range the tables hold, and
#: the shared figure is precisely the evidence that the bound names no grade.
REVISED_BOUND = 5_000


def _sharing_rows(rows: tuple[PayGrade, ...], base_min: int, base_max: int) -> list[PayGrade]:
    """The measured rows of one cell that share a bound with this range."""
    return [row for row in rows if row.base_min == base_min or row.base_max == base_max]


def _bound_revised(row: PayGrade, base_min: int, base_max: int) -> bool:
    """Is this measured range this one with a single bound moved a little?"""
    return ((row.base_min == base_min and abs(row.base_max - base_max) <= REVISED_BOUND)
            or (row.base_max == base_max and abs(row.base_min - base_min) <= REVISED_BOUND))


def _shares_a_bound(rows: tuple[PayGrade, ...], base_min: int, base_max: int) -> PayGrade | None:
    """The grade of a range that is a measured range with one bound revised.

    Two conditions, and the second is the one a shared figure defeats:

    1. some measured row is this range with one bound moved by at most
       `REVISED_BOUND`, which is the company revising that grade;
    2. every row sharing either bound names that one grade, however far its own
       free bound sits, because a bound two grades share belongs to both and
       names neither.
    """
    sharing = _sharing_rows(rows, base_min, base_max)
    if not sharing or len({(row.rung, row.band) for row in sharing}) > 1:
        return None
    revised = [row for row in sharing if _bound_revised(row, base_min, base_max)]
    return revised[0] if revised else None


def grade_for_pay(
    company: str, family: str | None, base_min: Amount, base_max: Amount, year: int,
) -> PayGrade | None:
    """The grade of this posted range among those standing in `year`, or None. A
    child company (google-deepmind) reads its parent's ranges when it has none
    of its own.

    The exact range answers first, across the whole lineage, so a measured range
    is never passed over for a bound shared with another. A range that has ended
    answers too, with no grade: neither a parent's row nor a shared bound may name
    the level its own postings do not.
    """
    if family is None:
        return None
    # The measured ranges are kept in whole units.
    base_min, base_max = int(base_min), int(base_max)
    for slug in lineage(company):
        row = _newest_rows(slug, family, year).get((base_min, base_max))
        if row is not None:
            return row if row.stands_in(year) else None
    for slug in lineage(company):
        rows = tuple(row for row in _BY_CELL.get((slug, family), ()) if row.year == year)
        if not _sharing_rows(rows, base_min, base_max):
            continue
        # This company's own ranges name the bound, so its parent's do not
        # answer: one grade owns the bound, or two do and it names neither.
        # Falling through on the refusal would settle a company's own
        # ambiguity from its parent's ladder.
        return _shares_a_bound(rows, base_min, base_max)
    return None
