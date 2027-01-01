"""Base pay per company x family x band from our own dataset.

Our per-level pay, for every named company at every level it posts at. This
module is that computation; the built-in pay builder (`enrich.builtin_pay`)
serves it. `scripts.bench_level_pay` compares it with any provider's stored
per-level baseline and lists what it cannot answer, and
`scripts.atlas_completeness` scores it as the `level_base` section.

Three kinds of evidence, kept apart because they measure different things:

- **filed**: government filings (`atlas/title_pay.csv`), one cell per company x
  title x state x year. The title is read HERE, at use time, by the same reader
  a posting goes through (`classify_family`, `read_level`), so a reader change
  needs no rebuild. A title the reader
  cannot place (basis `none` or `unmapped`: "Software Engineer", "Engineering
  Manager") answers no band, exactly as it passes no level gate, with these
  filing-only rules: an exact code at the title head names a rung of the
  applicable family ladder, without changing posting readings; a plain title, which
  ranks nobody and leads nobody, reads entry where 90%+ of the cell's filings are at
  wage level I, and else the one rung of a flat firm (an entry hire plus one rung). A
  filed engineer of communications or compliance has no family and prices nothing.
  Postings never read these rules. The figure is the median of the cells' medians
  weighted by filings, over the latest filing year the key has; an older year is
  history. A filing states the offered base FROM, which sits at or below the posted
  range's middle.
- **posted**: ranges the company posts at one rung or band (`pay_grades.csv`,
  `pay_bands.csv`), newest year first, going back a year at a time until
  `POSTINGS_TO_LEAVE_OLDER_YEARS` postings are behind the figure, so a year that has
  just begun joins the one before it instead of replacing it. Each end is the median of
  the ranges' ends weighted by their anchoring postings, so the range most
  postings carry decides over a range a few postings carry, and on an exact tie a
  newest year with at least half the postings decides. A range whose
  anchor title names another family's job is left out (`measured_grades`).
  Direct stored US annual USD base cells (`posted_pay.csv`) retain title,
  department, team and printed code, read at use time without the range.
  Confirmed independently stated levels price pay even with one
  posting; unplaced/dual titles price nothing. Direct evidence replaces the
  same key's mapping anchors of the same year to avoid counting postings twice; another
  year's anchors are other postings, and stay. Range-to-level mapping stays under
  the two-anchor rule (`levels.pay_grades`). Each figure carries ranges and posting count.
- **estimated**: estimated pay points (`estimated_pay.csv`). The atlas alone places
  each original rung label, in its family ladder. Filed or posted evidence wins;
  estimated base fills remaining keys. Annualised equity and estimated cash bonus
  remain separate points. The collected points carry no sample counts and do
  not tell a zero component from a missing one, so neither is invented. No company policy
  is inferred; cash at a no-annual-bonus firm may be sign-on and cannot price annual bonus.

A filed figure leads a posted one only from `FILINGS_TO_LEAD_POSTED` filings up, and
only inside the range that `POSTINGS_TO_REFUTE_FILED` postings or more, no older than
the filings, state (`LevelBase.evidence`). No n floor otherwise: thin evidence still prices a key
nothing better answers, and every figure carries its count. No fallback to another family
or parent company, and no live source lookup: a key with no captured
evidence is absent.

Filed or posted, an engineer of a discipline the reader can only call software or
infrastructure ("Process Engineer", "Supplier Quality Engineer") prices nothing.

Pure: reads the atlas files; cached per process.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache

from tracker.enrich.classify import classify_family, department_can_overrule
from tracker.enrich.estimated_pay import EstimatedPay, estimated_bases
from tracker.enrich.level_mapper import read_level, title_states_band
from tracker.enrich.track import classify_track, manager_phrase
from tracker.levels.atlas import ESTIMATED_PAY, POSTED_PAY, TITLE_PAY, read_rows
from tracker.levels.ladder import band_for, reading_ladder
from tracker.levels.pay_grades import PAY_BANDS, PAY_GRADES, PayGrade
from tracker.levels.vocabulary import has_word, rung_word_band
from tracker.schema import UNPLACED_BASES, LevelBand, RawJob, RoleTrack
from tracker.taxonomy.roles import HARDWARE_DISCIPLINE, SOFTWARE_WORD, engineer_parts

Key = tuple[str, str, LevelBand]  # company, taxonomy family, band


@dataclass(frozen=True)
class FiledBase:
    year: int  # the latest filing year the key has; the figure reads only it
    filings: int
    titles: int  # distinct filed titles behind the figure
    base: int  # filings-weighted median of the cells' median offered base


@dataclass(frozen=True)
class PostedBase:
    year: int  # the oldest year behind the figure
    ranges: int  # distinct posted ranges behind the figure
    base_min: int  # anchor-weighted median of the ranges' lower ends
    base_max: int  # anchor-weighted median of the ranges' upper ends
    postings: int = 0  # distinct posting evidence, not the number of different ranges
    newer: PostedBase | None = field(default=None, compare=False)  # the figure without its oldest year

    @property
    def mid(self) -> int:
        return (self.base_min + self.base_max) // 2

    def no_older_than(self, year: int) -> PostedBase | None:
        """What the postings of this year and later state, without the older ones."""
        if self.year >= year:
            return self
        return self.newer.no_older_than(year) if self.newer is not None else None


#: Filings a filed figure needs to lead the company's own posted range. A few filings
#: are a few people's offers, perhaps years old; the range is what the company says the
#: level pays.
FILINGS_TO_LEAD_POSTED = 5
#: Postings a range needs to say what the company pays now, against enough filings.
POSTINGS_TO_REFUTE_FILED = 3
#: Postings that price a level without the years before them. Ranges move little from one
#: year to the next, and one posting often states another range than its level's usual one,
#: so below this an older year tells more about the level than it misleads.
POSTINGS_TO_LEAVE_OLDER_YEARS = 5


@dataclass(frozen=True)
class LevelBase:
    company: str
    family: str
    band: LevelBand
    filed: FiledBase | None
    posted: PostedBase | None
    estimated: EstimatedPay | None = None

    def _filed_or_posted(self, filed: FiledBase, posted: PostedBase) -> FiledBase | PostedBase:
        """The filings lead when there are enough of them and nothing the company posts
        since says the level no longer pays that: an offer below the range's lower end, or
        above its upper one, is one the company would not make today. The range that says
        so answers in their place, without the older postings."""
        if filed.filings < FILINGS_TO_LEAD_POSTED:
            return posted
        since = posted.no_older_than(filed.year)
        if (since is None or since.postings < POSTINGS_TO_REFUTE_FILED
                or since.base_min <= filed.base <= since.base_max):
            return filed
        return since

    @property
    def evidence(self) -> FiledBase | PostedBase | EstimatedPay:
        """The one kind of evidence that prices this key: enough filings the company's
        postings do not refute, else the posted range, else the filings there are, else
        the estimated point."""
        if self.filed is not None and self.posted is not None:
            return self._filed_or_posted(self.filed, self.posted)
        if self.posted is not None:
            return self.posted
        if self.filed is not None:
            return self.filed
        if self.estimated is not None:
            return self.estimated
        raise ValueError("no base evidence")

    @property
    def base(self) -> int:
        """The offer, the range's middle or the estimated point; never mixed."""
        found = self.evidence
        return found.mid if isinstance(found, PostedBase) else found.base


def weighted_median(points: Iterable[tuple[int, int]]) -> int:
    """The value at half the total weight of (weight, value) points: the lower
    middle on an exact tie, so the answer is always a value some cell holds."""
    ordered = sorted(points, key=lambda p: p[1])
    total = sum(w for w, _ in ordered)
    if total <= 0:
        raise ValueError("no weight")
    seen = 0
    for weight, value in ordered:
        seen += weight
        if seen * 2 >= total:
            return value
    raise AssertionError("unreachable")


#: A plain filed title reads entry when this share of its filings are at wage level I.
#: On filings whose titles state a level, level I tracks entry closely; levels II-IV
#: agree with the title's band too rarely to clear the evidence bar, so they place nothing.
WAGE_LEVEL_I_SHARE = 0.9
_WAGE_LEVELS = ("level_i", "level_ii", "level_iii", "level_iv")


#: Engineering disciplines that are not software, and that the reader does not file as
#: hardware: those that run a plant, a site or a supplier, and those that name an office
#: job as often. The reader files an engineer it knows no better about under software or
#: infrastructure, and one who works on communications or compliance under marketing or
#: legal.
_OTHER_DISCIPLINE = re.compile(
    r"\b(?:process|manufacturing|mfg|materials?|chemical|civil|structur(?:al|es)|mechanical|thermal"
    r"|aerospace|propulsion|antenna|rf|rfic|tooling|industrial|communications|compliance"
    r"|geotechnical|environmental|transportation|roadway|highway|construction|commissioning|facilit(?:y|ies)"
    r"|maintenance|equipment|supplier|field service|nuclear|welding|fire protection|hvac|piping"
    r"|industriali[sz]ation|turbomachinery|mechanisms?|powertrain|aerodynamics?|aerothermal|fluids?"
    r"|metrology|lithography|etch)\b", re.I)
#: The families the word "engineer" alone files into.
_ENGINEER_FAMILIES = frozenset({"software_engineering", "infrastructure_sre"})
#: Infrastructure work by its own name, whatever plant it is for ("Manufacturing Network
#: Engineer"). A "systems" or "reliability" engineer names a kind of work alone.
_NAMED_INFRASTRUCTURE = re.compile(r"\b(?:network|site reliability|sre|\w*devops)\b", re.I)
#: The families whose own words an engineer's subject can say.
_SUBJECT_FAMILIES = frozenset({"marketing_communications", "legal_policy"})


def _engineers_another_discipline(title: str) -> bool:
    """What the engineer of this title works on names a discipline other than software: one
    the reader does not file as hardware, or one it does, where the work keeps the engineer
    out of it ("Spacecraft Operations Engineer")."""
    return any(
        _OTHER_DISCIPLINE.search(part) or HARDWARE_DISCIPLINE.search(part) for part in engineer_parts(title)
    )


def _only_the_word_engineer(family: str | None, title: str) -> bool:
    """The reader called an engineer of another discipline software or infrastructure for
    want of a better family. The posting stays in view there; its pay is no evidence of
    what the family pays."""
    return (family in _ENGINEER_FAMILIES and not SOFTWARE_WORD.search(title)
            and not any(_NAMED_INFRASTRUCTURE.search(part) for part in engineer_parts(title))
            and _engineers_another_discipline(title))


@cache
def _filed_family(company: str, title: str) -> str | None:
    """The family a filed title classifies into, or None for an engineer of another
    discipline the reader can only call software, infrastructure, marketing or legal. A
    filing carries no department or team, so company and title are the whole input, and
    nothing corrects a marketing or legal reading of the engineer's subject; the same pair
    recurs across states and years, and both the reader and the filing-only rules ask for
    it."""
    family = classify_family(RawJob(company=company, req_id="", title=title, url=""))
    if _only_the_word_engineer(family, title) or (
            family in _SUBJECT_FAMILIES and _engineers_another_discipline(title)):
        return None
    return family


@cache
def _read_title(company: str, title: str) -> tuple[str, LevelBand] | None:
    """(family, band) the reader places this filed title at, or None."""
    family = _filed_family(company, title)
    if family is None:
        return None
    reading = read_level(RawJob(company=company, req_id="", title=title, url=""), family)
    if reading.basis in UNPLACED_BASES:
        return None
    return family, reading.band


@cache
def _flat_rung(company: str, family: str) -> LevelBand | None:
    """The one rung of a flat ladder (an optional entry hire plus exactly one other rung),
    which a plain title is by definition."""
    ladder = reading_ladder(company, family)
    if ladder is None:
        return None
    above = [r for r in ladder.rungs if r.band not in (LevelBand.INTERN, LevelBand.ENTRY)]
    return above[0].band if len(above) == 1 else None


def _is_plain(title: str, family: str) -> bool:
    """A title that ranks nobody and leads nobody ("Software Engineer", "Product Marketing
    Manager"). The title reader leaves "Engineering Manager" unplaced too, but because it
    cannot say which rung that is, not because the title is silent."""
    text = f" {title.lower()} "
    return (classify_track(title, family) is not RoleTrack.MANAGEMENT
            # "Manager, Product Management" leads product managers.
            and manager_phrase(title) != ""
            and rung_word_band(text) is None
            and not has_word(text, ("lead", "leader", "head", "supervisor", "mgr")))


def _place_filing(row: dict[str, str]) -> tuple[str, LevelBand] | None:
    """(family, band) for one filed cell: the title reader first. A literal atlas code at
    the head reads its applicable family rung. A plain title the reader cannot place
    ("Software Engineer") reads entry when its filings are at wage level I, else the flat
    ladder's one rung; one that is not plain (`_is_plain`) prices nothing. Filings only:
    postings never read this."""
    placed = _read_title(row["company"], row["title"])
    if placed is not None:
        return placed
    family = _filed_family(row["company"], row["title"])
    if family is None:
        return None
    # Filed titles can start with a literal atlas code (PMTS software ...),
    # even when the posting reader has no calibrated title profile for it.
    # Codes only: a role/rank word such as Manager is not an acronym. The
    # applicable family ladder owns the band; no source band or word guess.
    parts = row["title"].split()
    ladder = reading_ladder(row["company"], family)
    dual = len(parts) > 1 and parts[1].casefold() in {"and", "or", "/", "&", "+"}
    if parts and ladder is not None and not dual:
        for rung in ladder.rungs:
            if rung.code.isupper() and parts[0].casefold() == rung.code.casefold():
                return family, rung.band
    if not _is_plain(row["title"], family):
        return None
    levels = [int(row.get(k) or 0) for k in _WAGE_LEVELS]
    if sum(levels) and levels[0] >= WAGE_LEVEL_I_SHARE * sum(levels):
        return family, LevelBand.ENTRY
    flat = _flat_rung(row["company"], family)
    return (family, flat) if flat is not None else None


def filed_bases(rows: Iterable[dict[str, str]]) -> dict[Key, FiledBase]:
    """`title_pay.csv` rows -> the filed figure per key."""
    cells: dict[Key, list[tuple[int, str, int, int]]] = defaultdict(list)
    for row in rows:
        placed = _place_filing(row)
        if placed is None:
            continue
        family, band = placed
        cells[(row["company"], family, band)].append(
            (int(row["year"]), row["title"], int(row["n"]), int(row["base_p50"]))
        )
    found: dict[Key, FiledBase] = {}
    for key, points in cells.items():
        year = max(p[0] for p in points)
        latest = [p for p in points if p[0] == year]
        found[key] = FiledBase(
            year=year,
            filings=sum(p[2] for p in latest),
            titles=len({p[1] for p in latest}),
            base=weighted_median((p[2], p[3]) for p in latest),
        )
    return found


def _grade_band(grade: PayGrade) -> LevelBand | None:
    if grade.band is not None:
        return grade.band
    if grade.rung is None:
        return None
    return band_for(grade.company, grade.rung, reading_ladder(grade.company, grade.family))


def titled_elsewhere(company: str, title: str, family: str) -> str | None:
    """The family a title names when that is a specific one other than `family`, else
    None. Such a title decides its family whatever the department. Plain software, a
    title that names no family, and one a department can overrule do not."""
    if department_can_overrule(title):
        return None
    named = classify_family(RawJob(company=company, req_id="", title=title, url=""))
    return None if named in (None, "software_engineering", family) else named


def measured_grades(grades: Iterable[PayGrade]) -> list[PayGrade]:
    """The measured ranges that price the family they are stored under.

    A row keeps one anchor title and the family its postings had when it was measured,
    not their department. A range anchored by another family's job (`titled_elsewhere`)
    is that job's pay, and prices nothing here. An anchor that does not settle the family
    does not contradict the row, which holds no department: the stored family stands. An
    engineer of a discipline the reader can only call software or infrastructure prices
    nothing there, as in every other source.
    """
    return [grade for grade in grades
            if titled_elsewhere(grade.company, grade.anchor, grade.family) is None
            and not _only_the_word_engineer(grade.family, grade.anchor)]


def _posted_figure(read: list[PayGrade], newer: PostedBase | None) -> PostedBase:
    """The figure of these ranges. A newest year with at least half the postings weighs a
    hair more, too little to matter but on an exact tie. Both ends read the same weights,
    so the lower one never passes the upper."""
    newest, total = max(g.year for g in read), sum(g.anchors for g in read)
    leans = 2 * sum(g.anchors for g in read if g.year == newest) >= total
    weighed = [(g.anchors * (total + 1 + (leans and g.year == newest)), g) for g in read]
    return PostedBase(
        year=min(g.year for g in read),
        ranges=len({(g.base_min, g.base_max) for g in read}),
        base_min=weighted_median((weight, g.base_min) for weight, g in weighed),
        base_max=weighted_median((weight, g.base_max) for weight, g in weighed),
        postings=total,
        newer=newer,
    )


def posted_bases(*sources: Iterable[PayGrade]) -> dict[Key, PostedBase]:
    """Posted ranges -> the posted figure per key. The sources hold the same postings,
    the one to trust first: a later one answers only for a key's years no earlier one has."""
    ranges: dict[Key, dict[int, list[PayGrade]]] = defaultdict(dict)
    for source in sources:
        held: dict[tuple[Key, int], list[PayGrade]] = defaultdict(list)
        for grade in source:
            band = _grade_band(grade)
            if band is not None:
                held[(grade.company, grade.family, band), grade.year].append(grade)
        for (key, year), grades in held.items():
            ranges[key].setdefault(year, grades)
    found: dict[Key, PostedBase] = {}
    for key, years in ranges.items():
        read: list[PayGrade] = []
        figure: PostedBase | None = None
        for year in sorted(years, reverse=True):
            read += years[year]
            figure = found[key] = _posted_figure(read, newer=figure)
            if figure.postings >= POSTINGS_TO_LEAVE_OLDER_YEARS:
                break
    return found


def posted_title_grades(rows: Iterable[dict[str, str]]) -> list[PayGrade]:
    """Independently stated titles price pay, including single postings.

    Re-read title context without a range. Dual levels, role-word guesses,
    unconfirmed titles, pay-derived readings and an engineer of a discipline the
    reader cannot place price nothing. The existing
    range mappings are not changed by these cells.
    """
    grades = []
    for row in rows:
        raw = RawJob(company=row["company"], req_id="", title=row["title"], url="",
                     department=row["department"] or None, team=row["team"] or None,
                     raw_level=row["raw_level"] or None)
        family = classify_family(raw)
        reading = read_level(raw, family)
        if (family is None or _only_the_word_engineer(family, raw.title)
                or not title_states_band(raw.title, reading, raw.raw_level, raw.company)):
            continue
        grades.append(PayGrade(raw.company, family, int(row["base_min"]), int(row["base_max"]),
                               int(row["year"]), None, raw.title, int(row["n"]), reading.band))
    return grades


@cache
def level_bases() -> dict[Key, LevelBase]:
    """Every key our dataset answers: filed, posted or estimated."""
    filed = filed_bases(read_rows(TITLE_PAY))
    # The direct corpus contains the mapping table's anchors too, so the first answers
    # for a year both hold rather than count the same postings twice.
    posted = posted_bases(posted_title_grades(read_rows(POSTED_PAY)),
                          measured_grades((*PAY_GRADES, *PAY_BANDS)))
    estimated = estimated_bases(read_rows(ESTIMATED_PAY))
    return {
        key: LevelBase(*key, filed=filed.get(key), posted=posted.get(key), estimated=estimated.get(key))
        for key in sorted(filed.keys() | posted.keys() | estimated.keys(), key=lambda k: (k[0], k[1], k[2].value))
    }


def level_base(company: str, family: str, band: LevelBand) -> LevelBase | None:
    return level_bases().get((company, family, band))


def answers(company: str) -> bool:
    """Does our dataset price this company's levels: a figure at two or more
    bands of one family? One band alone is a point, not a ladder of pay."""
    bands: dict[str, set[LevelBand]] = defaultdict(set)
    for slug, family, band in level_bases():
        if slug == company:
            bands[family].add(band)
    return any(len(found) >= 2 for found in bands.values())
