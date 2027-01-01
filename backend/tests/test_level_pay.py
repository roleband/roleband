"""Our per-level base pay, in shadow (`tracker.enrich.level_pay`).

Contracts:
- A filed title is read at use time by the posting reader: a title that states
  no level ("Software Engineer") or one we cannot place ("Engineering Manager")
  answers no band, with filed-only atlas-code/wage-I/flat-rung exceptions, the last
  two for plain titles alone, never a rank or someone who leads people;
  a product title files under product management.
- An engineer of another discipline, filed or posted, prices that discipline's family
  where the reader names one and no family where it does not, never software or
  infrastructure. A filed one, which has no department to correct it, prices no
  marketing or legal either.
- A measured range prices its row's family unless its anchor title names another
  family's job, or an engineer the reader can only call software or infrastructure.
- A filed company and title are classified once, however many state and year
  cells carry them.
- The filed figure is the filings-weighted median of the latest year's cells;
  an older year never moves it. Outside the range the company posts now, on three
  postings or more, it gives way to the range however many filings made it.
- A posted figure takes the range most anchoring postings carry, and a rung
  code reads its band through the company's ladder.
- A year with fewer than five postings joins the years before it, newest first, until
  five are behind the figure: it neither replaces them nor hides their count from the
  filings they refute. On a tie a newest year with half the postings decides.
- The two sources of posted ranges hold the same postings, so one answers for a year.
- A company is answered only with a figure at two bands of one family.
- The bench compares the stored row the job page reads (its family and
  band), and names a ladder whose higher band pays less.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from scripts.bench_level_pay import agreements, coverage, figure, inversions, job_baselines
from tracker.enrich import level_pay
from tracker.enrich.estimated_pay import EstimatedPay
from tracker.enrich.level_mapper import read_level
from tracker.enrich.level_pay import (
    FiledBase,
    LevelBase,
    PostedBase,
    filed_bases,
    posted_bases,
    weighted_median,
)
from tracker.levels.pay_grades import PayGrade
from tracker.schema import UNPLACED_BASES, LevelBand, RawJob

SWE, PM, HW = "software_engineering", "product_management", "hardware_engineering"


def _cell(title: str, year: int, n: int, p50: int, *, company: str = "google", state: str = "CA") -> dict[str, str]:
    return {"company": company, "title": title, "state": state, "year": str(year), "n": str(n), "base_p50": str(p50)}


def test_weighted_median_is_a_held_value_at_half_the_weight():
    assert weighted_median([(10, 200_000), (2, 300_000)]) == 200_000
    assert weighted_median([(1, 200_000), (9, 300_000)]) == 300_000
    # an exact tie takes the lower middle, a value some cell holds
    assert weighted_median([(1, 100), (1, 300)]) == 100
    with pytest.raises(ValueError):
        weighted_median([])


def test_a_filed_title_answers_only_where_the_reader_places_it():
    found = filed_bases([
        _cell("senior software engineer", 2026, 10, 230_000),
        _cell("staff software engineer", 2026, 4, 280_000),
        _cell("senior product manager", 2026, 3, 250_000),
        _cell("software engineer", 2026, 500, 150_000),  # states no level
        _cell("engineering manager", 2026, 50, 260_000),  # a role word we cannot place
    ])
    assert set(found) == {
        ("google", SWE, LevelBand.SENIOR), ("google", SWE, LevelBand.STAFF), ("google", PM, LevelBand.SENIOR),
    }
    assert found[("google", SWE, LevelBand.STAFF)] == FiledBase(year=2026, filings=4, titles=1, base=280_000)


@pytest.mark.parametrize("title", [
    "sr. process engineer",
    "senior manufacturing equipment engineer",
    "sr manufacturing controls dev engineer",
    "senior semiconductor process engineer - wet process",
    "senior process development engineer",
    "senior ellipsometry rpa process engineer",  # a wafer measurement, not automation
    "senior civil engineer",
    "senior structural engineer",
    "sr. chemical process engineer",
    "senior industrial engineer",
    "senior communications integration engineer",
    "sr. compliance test engineer",
    "senior mfg engineer",
    "senior materials integration engineer",
    "senior chemical engineer",
    "senior aerospace engineer",
    "senior rfic validation engineer",
    "senior tooling engineer",
    "sr engineer, process",  # a bare "engineer": the next part says of what
    "senior engineer - wet process",
    "distinguished engineer, process",
    "fellow engineer, process",
    "senior front end process engineer",  # half of a chip line, not a web page
    "senior back-end manufacturing engineer",
    "senior web handling process engineer",  # a roll of film
    "senior geotechnical engineer",
    "senior supplier quality engineer",
    "senior equipment engineer",
    "senior fire protection engineer",
    "senior field service engineer",
    "senior facilities reliability engineer",  # no server is what it keeps running
    "senior manufacturing systems engineer",
])
def test_a_filed_engineer_of_a_discipline_we_cannot_place_prices_nothing(title):
    assert filed_bases([_cell(title, 2026, 5, 120_000, company="spacex")]) == {}


@pytest.mark.parametrize("title", [
    "senior materials engineer",
    "senior thermal engineer",
    "senior structures engineer",
    "senior antenna engineer",
    "senior rfic engineer",
    "sr. wifi & rf compliance test engineer",
    "sr. tooling designer",
    "senior mechanical integration engineer",
    "senior thermal integration engineer",
    "senior propulsion valves engineer",
    "senior antenna integration engineer",
    "senior rf integration engineer",
])
def test_a_filed_physical_engineer_prices_hardware(title):
    assert set(filed_bases([_cell(title, 2026, 1, 160_000, company="spacex")])) == {
        ("spacex", HW, LevelBand.SENIOR)}


@pytest.mark.parametrize("title", [
    "senior software engineer",
    "senior rf software engineer",
    "senior manufacturing software engineer",
    "senior software development engineer, manufacturing",
    "senior software engineer - process automation",
    "senior robotic process automation engineer",
    "senior sw process engineer",
    "senior swe manufacturing engineer",
    "senior sde manufacturing engineer",
    "senior developer tooling engineer",
    "senior full stack manufacturing engineer",
    "senior backend manufacturing engineer",
    "senior frontend manufacturing engineer",
    "senior manufacturing frontend engineer",
    "senior manufacturing front-end engineer",
    "senior manufacturing back end engineer",
    "senior manufacturing web engineer",
    "senior manufacturing ios engineer",
    "senior manufacturing android engineer",
    "senior cloud manufacturing engineer",
    "senior ai tooling engineer",
    "senior ml manufacturing engineer",
    "senior ai engineer, manufacturing",  # the discipline is the team's
    "senior backend engineer, compliance",
    "senior engineer",
    "senior database engineer",
    "senior quality engineer",
    "senior software engineer, facilities",
    "senior production engineer",
])
def test_a_filed_software_title_still_prices_software(title):
    assert set(filed_bases([_cell(title, 2026, 1, 190_000, company="spacex")])) == {
        ("spacex", SWE, LevelBand.SENIOR)}


@pytest.mark.parametrize("title", ["distinguished engineer, software", "fellow engineer, software"])
def test_a_filed_software_engineer_above_staff_still_prices_software(title):
    assert {family for _, family, _ in filed_bases(
        [_cell(title, 2026, 1, 300_000, company="spacex")])} == {SWE}


@pytest.mark.parametrize(("title", "family"), [
    ("senior communications manager", "marketing_communications"),
    ("senior compliance manager", "legal_policy"),
    ("senior compliance analyst, engineering", "legal_policy"),
])
def test_a_filed_role_of_the_business_itself_keeps_its_family(title, family):
    assert level_pay._filed_family("spacex", title) == family


def test_a_posted_compliance_engineer_prices_no_software():
    """A posting keeps the family its words name, so its range never joins software's."""
    row = {"company": "sharkninja", "title": "Senior Safety & Compliance Engineer", "department": "15300 - Compliance",
           "team": "", "raw_level": "Senior", "year": "2026", "base_min": "92000", "base_max": "140000", "n": "1"}
    assert [g.family for g in level_pay.posted_title_grades([row])] == ["legal_policy"]


def _posting(title: str, *, department: str = "") -> dict[str, str]:
    return {"company": "spacex", "title": title, "department": department, "team": "", "raw_level": "",
            "year": "2026", "base_min": "100000", "base_max": "140000", "n": "1"}


@pytest.mark.parametrize("title", [
    "Senior Manufacturing Engineer", "Sr. Process Engineer", "Senior Staff Geotechnical Engineer",
    "Senior Supplier Quality Engineer", "Senior Manufacturing Systems Engineer",
    # The product is physical, and running it is not designing it.
    "Senior Spacecraft Operations Engineer", "Senior Quality Engineer, Battery Manufacturing",
])
def test_a_posted_engineer_of_a_discipline_we_cannot_place_prices_nothing(title):
    assert level_pay.posted_title_grades([_posting(title)]) == []


@pytest.mark.parametrize(("title", "family"), [
    ("Senior Manufacturing Software Engineer", SWE),
    ("Senior Software Engineer, Manufacturing", SWE),
    ("Senior Site Reliability Engineer, Facilities", "infrastructure_sre"),
    # The work is named, whatever plant it is for.
    ("Senior Manufacturing Network Engineer", "infrastructure_sre"),
    ("Senior Manufacturing Site Reliability Engineer", "infrastructure_sre"),
    ("Senior Manufacturing DevOps Engineer", "infrastructure_sre"),
    ("Senior Hardware Design Engineer", HW),
    ("Sr. System Development Engineer, AWS EC2 Manufacturing Infrastructure", SWE),
])
def test_an_engineer_the_reader_can_place_prices_the_family_posted_or_filed(title, family):
    assert [g.family for g in level_pay.posted_title_grades([_posting(title)])] == [family]
    assert {f for _, f, _ in filed_bases([_cell(title.lower(), 2026, 1, 160_000, company="spacex")])} == {family}


def _measured(anchor: str, family: str, *, company: str = "co", band: LevelBand = LevelBand.STAFF) -> PayGrade:
    return PayGrade(company, family, 150_000, 200_000, 2026, None, anchor, 5, band)


@pytest.mark.parametrize(("anchor", "family"), [
    ("Director, Head of Product Marketing", PM),
    ("Director of Product Design", PM),
    ("Principal Counsel, IP \u2014 IP Special Deals & Analytics", "data_science"),
    ("Principal Analog Design Engineer", SWE),
    ("Principal Mechanical Systems Engineer, IPT Lead", "infrastructure_sre"),
    # An engineer of a discipline the reader cannot place, as for a posting.
    ("Staff Civil Engineer", SWE),
    ("Staff Engineer, Manufacturing Equipment Design", SWE),
    ("Critical Environment Industrial Control Systems Engineer [IC3]", "infrastructure_sre"),
])
def test_a_measured_range_anchored_by_another_job_prices_nothing(anchor, family):
    assert level_pay.measured_grades([_measured(anchor, family)]) == []


@pytest.mark.parametrize(("anchor", "family"), [
    ("Director, Product Management", PM),
    # The department says which engineering a plain software title does.
    ("staff software engineer", "ml_ai_research"),
    ("Staff Software Engineer, Detection & Response", "security_engineering"),
    ("Staff Manufacturing Software Engineer", SWE),
    ("Staff Site Reliability Engineer, Facilities", "infrastructure_sre"),
    # The title alone names no family; the department did.
    ("Head of Production, Maritime", "operations_facilities"),
    # Read alone it is infrastructure; in a manufacturing department, operations.
    ("Head of Production, Compute & Comms", "operations_facilities"),
    # A plant engineer a department filed in hardware is hardware's own.
    ("Staff Manufacturing Engineer", HW),
])
def test_a_measured_range_its_anchor_can_stand_for_prices_the_family(anchor, family):
    row = _measured(anchor, family)
    assert level_pay.measured_grades([row]) == [row]


def test_a_level_priced_only_by_another_jobs_range_has_no_figure(monkeypatch):
    """Through the function every reader asks: the misfiled range neither prices a level
    alone nor moves the figure of the ranges beside it."""
    monkeypatch.setattr(level_pay, "read_rows", lambda table: [])
    monkeypatch.setattr(level_pay, "PAY_GRADES", (_measured("Staff Product Designer", SWE, company="ladder"),))
    monkeypatch.setattr(level_pay, "PAY_BANDS", (
        _measured("Staff Civil Engineer", SWE, company="alone"),
        _measured("Staff Civil Engineer", SWE, company="beside"),
        replace(_measured("Staff Software Engineer", SWE, company="beside"), base_min=200_000, base_max=260_000),
    ))
    found = level_pay.level_bases.__wrapped__()
    assert {key: base.base for key, base in found.items()} == {("beside", SWE, LevelBand.STAFF): 230_000}


def test_an_assistant_never_prices_the_job_of_the_person_assisted():
    """The range is the assistant's, so it stays out of product leadership's figure."""
    director = {**_posting("Director of Product Management"), "base_min": "238300", "base_max": "327025"}
    assistant = {**_posting("Senior Executive Assistant to SVP of Product (SASE)"), "base_max": "163000"}
    placed = {(g.family, g.band) for g in level_pay.posted_title_grades([director, assistant])}
    assert placed == {(PM, LevelBand.DIRECTOR_PLUS), ("business_operations_strategy", LevelBand.SENIOR)}


def test_a_materials_filing_does_not_move_the_software_figure():
    software = _cell("principal software engineer", 2025, 3, 242_500, company="spacex")
    materials = _cell("principal materials engineer", 2026, 1, 180_000, company="spacex")
    found = filed_bases([software, materials])
    assert found[("spacex", SWE, LevelBand.PRINCIPAL)].base == 242_500


def test_a_posting_of_a_discipline_we_cannot_place_keeps_its_family():
    """It prices nothing, and still needs a family to be found by."""
    job = RawJob(company="spacex", req_id="1", title="Sr. Process Engineer", url="")
    assert level_pay.classify_family(job) == SWE


def test_the_filed_figure_weights_filings_and_reads_only_the_latest_year():
    found = filed_bases([
        _cell("senior software engineer", 2026, 10, 230_000, state="CA"),
        _cell("senior software engineer", 2026, 2, 300_000, state="WA"),
        _cell("sr. software engineer", 2026, 1, 310_000, state="NY"),
        _cell("senior software engineer", 2025, 900, 100_000),  # history
    ])
    assert found[("google", SWE, LevelBand.SENIOR)] == FiledBase(year=2026, filings=13, titles=2, base=230_000)


def test_a_company_reads_its_own_vocabulary():
    found = filed_bases([_cell("software development engineer ii", 2026, 7, 175_000, company="amazon")])
    assert found == {("amazon", SWE, LevelBand.MID): FiledBase(2026, 7, 1, 175_000)}


def test_a_filed_title_can_name_an_existing_atlas_code_the_posting_reader_does_not():
    """Dropbox has no title profile: its postings read no code in a title, and
    a filed title that starts with one of its ladder codes is placed by that
    code, in the family whose ladder holds it, never for a dual title."""
    found = filed_bases([
        _cell("ic5 software engineer", 2026, 7, 250_000, company="dropbox"),
        _cell("ic5 software engineer", 2026, 3, 220_000, company="dropbox"),
        _cell("ic4 software engineer", 2026, 5, 180_000, company="dropbox"),
        _cell("ic5 and ic6 software engineer", 2026, 99, 999_000, company="dropbox"),
        _cell("ic5 product manager", 2026, 99, 999_000, company="dropbox"),
        _cell("ic5 software engineer", 2026, 99, 999_000, company="google"),
        _cell("manager software engineering", 2026, 99, 999_000, company="dropbox"),
    ])
    assert found == {
        ("dropbox", SWE, LevelBand.STAFF): FiledBase(2026, 10, 1, 250_000),
        ("dropbox", SWE, LevelBand.SENIOR): FiledBase(2026, 5, 1, 180_000),
    }
    raw = RawJob(company="dropbox", req_id="", title="ic5 software engineer", url="")
    assert read_level(raw, SWE).basis in UNPLACED_BASES


def test_a_filed_title_reads_a_printed_code_as_the_posting_does():
    """AMD prints its rung in titles, so a filing reads it through the same
    profile as a posting, a dual title at its lower rung."""
    found = filed_bases([
        _cell("pmts software development engineer", 2026, 7, 250_000, company="amd"),
        _cell("pmts and smts software development engineer", 2026, 3, 230_000, company="amd"),
        _cell("mts software development engineer", 2026, 5, 180_000, company="amd"),
    ])
    assert found == {
        ("amd", SWE, LevelBand.PRINCIPAL): FiledBase(2026, 10, 2, 250_000),
        ("amd", SWE, LevelBand.STAFF): FiledBase(2026, 5, 1, 180_000),
    }
    raw = RawJob(company="amd", req_id="", title="pmts software development engineer", url="")
    assert read_level(raw, SWE).band is LevelBand.PRINCIPAL


def _grade(lo: int, hi: int, anchors: int, *, year: int = 2026, rung: str | None = "L6",
           band: LevelBand | None = None) -> PayGrade:
    return PayGrade("google", SWE, lo, hi, year, rung, "staff software engineer", anchors, band)


def test_the_posted_figure_is_the_range_most_postings_carry():
    found = posted_bases([
        _grade(207_000, 301_000, 79),
        _grade(188_000, 274_000, 2),
        _grade(180_000, 270_000, 2),
        _grade(256_000, 279_000, 2),
        _grade(150_000, 200_000, 500, year=2025),  # history
    ])
    # unweighted, the three thin ranges would make it $188k-$274k
    assert found == {("google", SWE, LevelBand.STAFF): PostedBase(2026, 4, 207_000, 301_000, 85)}
    assert found[("google", SWE, LevelBand.STAFF)].mid == 254_000


STAFF = ("google", SWE, LevelBand.STAFF)


@pytest.mark.parametrize("new", [1, 4])
def test_a_year_that_has_just_begun_does_not_replace_the_one_before_it(new):
    found = posted_bases([_grade(200_000, 300_000, 12, year=2026), _grade(300_000, 400_000, new, year=2027)])
    assert found == {STAFF: PostedBase(2026, 2, 200_000, 300_000, 12 + new)}


def test_five_postings_price_the_level_without_the_years_before():
    """The control: a new pay scale does take over once enough postings state it."""
    found = posted_bases([
        _grade(200_000, 300_000, 500, year=2026),
        _grade(300_000, 400_000, 3, year=2027), _grade(310_000, 410_000, 2, year=2027),
    ])
    assert found == {STAFF: PostedBase(2027, 2, 300_000, 400_000, 5)}


def test_older_years_are_read_newest_first_and_only_until_there_are_five():
    found = posted_bases([
        _grade(100_000, 150_000, 500, year=2024),
        _grade(200_000, 300_000, 3, year=2026),
        _grade(300_000, 400_000, 2, year=2027),
    ])
    assert found == {STAFF: PostedBase(2026, 2, 200_000, 300_000, 5)}


@pytest.mark.parametrize(("older", "newer"), [
    ((200_000, 300_000), (240_000, 360_000)),
    ((240_000, 360_000), (200_000, 300_000)),
])
def test_as_many_postings_of_two_years_take_the_newer_ones_range(older, newer):
    found = posted_bases([_grade(*older, 1, year=2026), _grade(*newer, 1, year=2027)])
    assert found == {STAFF: PostedBase(2026, 2, *newer, 2)}


def test_one_new_posting_does_not_settle_a_tie_among_the_older_ones():
    before = [_grade(200_000, 300_000, 3, year=2026), _grade(240_000, 360_000, 2, year=2026)]
    assert posted_bases(before)[STAFF].base_min == 200_000
    assert posted_bases([*before, _grade(300_000, 400_000, 1, year=2027)])[STAFF].base_min == 200_000


def test_a_tie_never_puts_the_lower_end_above_the_upper_one():
    """Each end has its own two middles, and the newer year may state one of each."""
    found = posted_bases([
        _grade(100_000, 110_000, 1, year=2026), _grade(210_000, 400_000, 1, year=2026),
        _grade(200_000, 300_000, 1, year=2027), _grade(50_000, 150_000, 1, year=2027),
    ])[STAFF]
    assert (found.base_min, found.base_max) == (100_000, 150_000)


def test_a_tie_within_one_year_keeps_the_lower_middle():
    found = posted_bases([_grade(200_000, 300_000, 1), _grade(240_000, 360_000, 1)])
    assert found[STAFF] == PostedBase(2026, 2, 200_000, 300_000, 2)


def _level_from(monkeypatch, *, filed=(), direct=(), measured=()) -> LevelBase:
    """The one level these rows price, through the function every reader asks."""
    tables = {level_pay.TITLE_PAY: list(filed), level_pay.POSTED_PAY: list(direct)}
    monkeypatch.setattr(level_pay, "read_rows", lambda table: tables.get(table, []))
    monkeypatch.setattr(level_pay, "PAY_GRADES", ())
    monkeypatch.setattr(level_pay, "PAY_BANDS", tuple(measured))
    [base] = level_pay.level_bases.__wrapped__().values()
    return base


def _stated(low: int, high: int, n: int, year: int) -> dict[str, str]:
    return {**_posting("Staff Software Engineer"), "company": "google", "year": str(year),
            "base_min": str(low), "base_max": str(high), "n": str(n)}


def _band(low: int, high: int, n: int, year: int) -> PayGrade:
    return _grade(low, high, n, year=year, rung=None, band=LevelBand.STAFF)


def test_one_posting_of_a_new_year_does_not_bring_back_the_filings_the_range_refutes(monkeypatch):
    filed = [_cell("staff software engineer", 2026, 40, 160_000)]
    before = [_stated(200_000, 300_000, 3, 2026)]
    assert _level_from(monkeypatch, filed=filed, direct=before).base == 250_000
    after = [*before, _stated(210_000, 310_000, 1, 2027)]
    assert _level_from(monkeypatch, filed=filed, direct=after).base == 250_000


@pytest.mark.parametrize(("older", "new", "base"), [
    (9, 1, 160_000), (9, 2, 160_000), (1, 2, 160_000),
    (9, 3, 250_000), (9, 4, 250_000), (9, 5, 250_000),
])
def test_only_postings_no_older_than_the_filings_refute_them(monkeypatch, older, new, base):
    """Three of them do, however many older ones the range is read with; two never do."""
    filed = [_cell("staff software engineer", 2027, 40, 160_000)]
    direct = [_stated(200_000, 300_000, older, 2026), _stated(200_000, 300_000, new, 2027)]
    assert _level_from(monkeypatch, filed=filed, direct=direct).base == base


@pytest.mark.parametrize(("older", "new", "filed", "base"), [
    (_stated(100_000, 200_000, 9, 2026), _stated(200_000, 300_000, 3, 2027), 160_000, 250_000),
    (_stated(200_000, 300_000, 9, 2026), _stated(100_000, 200_000, 4, 2027), 220_000, 150_000),
])
def test_the_range_that_refutes_the_filings_prices_the_level(monkeypatch, older, new, filed, base):
    """Not the one read with the older postings, which can lie further from what is posted now."""
    found = _level_from(monkeypatch, filed=[_cell("staff software engineer", 2027, 40, filed)], direct=[older, new])
    assert found.base == base
    assert figure(found) == (base, int(new["n"]))


def test_filings_inside_the_new_range_stand_though_the_older_postings_say_less(monkeypatch):
    found = _level_from(monkeypatch, filed=[_cell("staff software engineer", 2027, 40, 330_000)],
                        direct=[_stated(200_000, 300_000, 9, 2026), _stated(300_000, 400_000, 4, 2027)])
    assert found.posted is not None and (found.posted.base_min, found.posted.base_max) == (200_000, 300_000)
    assert found.base == 330_000


@pytest.mark.parametrize("new_year_is", ["direct", "measured"])
def test_a_thin_new_year_in_one_source_does_not_replace_the_other_sources_year(monkeypatch, new_year_is):
    old, new = (200_000, 300_000, 12, 2026), (300_000, 400_000, 2, 2027)
    rows = ({"direct": [_stated(*new)], "measured": [_band(*old)]} if new_year_is == "direct"
            else {"direct": [_stated(*old)], "measured": [_band(*new)]})
    assert _level_from(monkeypatch, **rows).posted == PostedBase(2026, 2, 200_000, 300_000, 14)


def test_postings_both_sources_hold_are_counted_once(monkeypatch):
    """The measured range's anchors are among the stated postings of its year."""
    found = _level_from(monkeypatch, direct=[_stated(200_000, 300_000, 3, 2026)],
                        measured=[_band(300_000, 400_000, 4, 2026)])
    assert found.posted == PostedBase(2026, 1, 200_000, 300_000, 3)


def test_a_posted_band_row_needs_no_ladder():
    found = posted_bases([_grade(120_000, 160_000, 3, rung=None, band=LevelBand.MID)])
    assert set(found) == {("google", SWE, LevelBand.MID)}


def _base(company: str, family: str, band: LevelBand, pay: int | None, *, n: int = 3,
          posted: tuple[int, int] | None = None) -> tuple[tuple[str, str, LevelBand], LevelBase]:
    filed = FiledBase(2026, n, 1, pay) if pay is not None else None
    post = PostedBase(2026, 1, *posted) if posted else None
    return (company, family, band), LevelBase(company, family, band, filed, post)


def test_a_company_is_answered_by_two_bands_of_one_family(monkeypatch):
    shadow = dict([
        _base("ladder-co", SWE, LevelBand.SENIOR, 200_000),
        _base("ladder-co", SWE, LevelBand.STAFF, 250_000),
        _base("scattered-co", SWE, LevelBand.SENIOR, 200_000),
        _base("scattered-co", PM, LevelBand.STAFF, 250_000),
    ])
    monkeypatch.setattr(level_pay, "level_bases", lambda: shadow)
    assert level_pay.answers("ladder-co")
    assert not level_pay.answers("scattered-co")
    assert not level_pay.answers("absent-co")


@pytest.mark.parametrize(("filings", "base", "count"), [
    (1, 250_000, 1),
    (4, 250_000, 1),
    (5, 170_000, 5),
    (40, 170_000, 40),
])
def test_a_filed_figure_leads_the_posted_range_from_five_filings(filings, base, count):
    """The count behind the figure is the winning evidence's own."""
    _, both = _base("co", SWE, LevelBand.SENIOR, 170_000, n=filings, posted=(200_000, 300_000))
    assert both.base == base
    assert figure(both) == (base, count)


def _filed_beside_a_range(filed: int, *, filings: int = 12, postings: int = 3, posted_year: int = 2026) -> LevelBase:
    return LevelBase("co", SWE, LevelBand.SENIOR, FiledBase(2026, filings, 1, filed),
                     PostedBase(posted_year, 1, 200_000, 300_000, postings))


@pytest.mark.parametrize(("filed", "base"), [
    (199_999, 250_000),
    (200_000, 200_000),  # an end of the range is inside it
    (240_000, 240_000),
    (300_000, 300_000),
    (300_001, 250_000),
])
def test_a_filed_figure_outside_the_range_the_company_posts_yields_to_it(filed, base):
    assert _filed_beside_a_range(filed).base == base


@pytest.mark.parametrize("filings", [5, 354])
def test_no_number_of_filings_keeps_a_figure_the_company_no_longer_posts(filings):
    assert _filed_beside_a_range(160_000, filings=filings).base == 250_000


@pytest.mark.parametrize("postings", [1, 2])
def test_a_range_on_fewer_than_three_postings_does_not_overrule_enough_filings(postings):
    assert _filed_beside_a_range(160_000, postings=postings).base == 160_000


def test_a_range_older_than_the_filings_does_not_overrule_them():
    """It says what the level paid before the filings were made, not after."""
    assert _filed_beside_a_range(160_000, posted_year=2025).base == 160_000


def test_filings_below_what_the_postings_state_do_not_price_the_level():
    """From the rows themselves: twelve filings, and three postings at two ranges above them."""
    filed = filed_bases([_cell("senior hardware engineer", 2025, 12, 161_550, company="amazon")])
    rows = [{**_posting("Senior Hardware Engineer"), "company": "amazon", "raw_level": "",
             "base_min": low, "base_max": high} for low, high in (
                ("183000", "247600"), ("183000", "247600"), ("213000", "287500"))]
    posted = posted_bases(level_pay.posted_title_grades(rows))
    [key] = filed
    assert key == ("amazon", HW, LevelBand.SENIOR) and set(posted) == {key}
    both = LevelBase(*key, filed=filed[key], posted=posted[key])
    assert both.base == (183_000 + 247_600) // 2
    assert figure(both) == (both.base, 3)


def test_a_few_filings_yield_to_an_older_range_and_never_to_an_estimate_beside_it():
    """The range answers for the level whatever its year; an estimate only fills a gap."""
    key, filed = _base("co", SWE, LevelBand.SENIOR, 170_000, n=4)
    assert filed.filed.year > 2020
    assert LevelBase(*key, filed=filed.filed, posted=PostedBase(2020, 1, 200_000, 300_000),
                     estimated=EstimatedPay("5", 230_000, None, None)).base == 250_000


def test_one_filing_still_prices_a_level_the_company_posts_no_range_for():
    """It leads a collected estimate too, whatever its count."""
    key, filed = _base("co", SWE, LevelBand.SENIOR, 170_000, n=1)
    assert filed.base == 170_000
    assert LevelBase(*key, filed=filed.filed, posted=None,
                     estimated=EstimatedPay("5", 230_000, None, None)).base == 170_000


def test_the_filings_that_count_are_the_latest_years():
    """Older filings are history, so they do not lift a thin year over the limit."""
    filed = filed_bases([
        _cell("senior software engineer", 2026, 1, 170_000),
        _cell("senior software engineer", 2025, 40, 160_000),
    ])[("google", SWE, LevelBand.SENIOR)]
    assert LevelBase("google", SWE, LevelBand.SENIOR, filed, PostedBase(2026, 1, 200_000, 300_000)).base == 250_000


def test_the_shipped_atlas_prices_google_engineering_in_band_order():
    shadow = level_pay.level_bases()
    pay = [shadow[("google", SWE, band)].filed for band in (LevelBand.SENIOR, LevelBand.STAFF, LevelBand.PRINCIPAL)]
    assert all(p is not None for p in pay)
    senior, staff, principal = (p.base for p in pay if p is not None)
    assert senior < staff < principal
    assert pay[0] is not None and pay[0].filings >= 100


def test_agreement_reads_the_stored_row_of_the_jobs_family_and_band():
    shadow = dict([
        _base("google", SWE, LevelBand.SENIOR, 230_000),
        _base("google", PM, LevelBand.SENIOR, 250_000),
        _base("google", "ml_ai_research", LevelBand.SENIOR, 240_000),  # no stored row for this family
        _base("google", SWE, LevelBand.STAFF, None, posted=(200_000, 300_000)),
        _base("unnamed-co", SWE, LevelBand.SENIOR, 100_000),
    ])
    # Keyed as readers key stored rows: by our taxonomy (`reference_pay.as_taxonomy`).
    baselines = {
        ("google", SWE, "senior"): {"base_amount": 200_000},
        ("google", PM, "senior"): {"base_amount": 250_000},
        ("google", SWE, "staff"): {"base_amount": 250_000},
        ("unnamed-co", SWE, "senior"): {"base_amount": 100_000},
    }
    found = {a.key: a for a in agreements(shadow, baselines, {"google"})}
    assert set(found) == {("google", SWE, LevelBand.SENIOR), ("google", PM, LevelBand.SENIOR),
                          ("google", SWE, LevelBand.STAFF)}
    assert found[("google", SWE, LevelBand.SENIOR)].ratio == pytest.approx(1.15)
    assert found[("google", SWE, LevelBand.STAFF)].ours == 250_000  # the posted middle, no filing


def test_inversions_name_a_higher_band_that_pays_less():
    shadow = dict([
        _base("co", SWE, LevelBand.MID, 150_000),
        _base("co", SWE, LevelBand.SENIOR, 200_000),
        _base("co", SWE, LevelBand.STAFF, 180_000),
        _base("co", PM, LevelBand.SENIOR, 300_000),  # another family is not compared
    ])
    assert inversions(shadow) == [(("co", SWE, LevelBand.SENIOR), ("co", SWE, LevelBand.STAFF))]


def test_coverage_counts_the_levels_a_company_posts_at():
    shadow = dict([_base("co", SWE, LevelBand.SENIOR, 200_000)])
    live = [("co", SWE, "senior", 40), ("co", SWE, "staff", 10), ("other", SWE, "senior", 99)]
    table = coverage(shadow, live, {"co"})
    keys, answered, postings, priced, missing = table["co"]
    assert (keys, answered, postings, priced) == (2, 1, 50, 40)
    assert dict(missing) == {"software_engineering/staff": 10}
    assert "other" not in table


def test_the_bench_uses_the_jobs_us_pay_screen_before_selecting_rungs():
    from types import SimpleNamespace

    def row(company, band, base):
        return SimpleNamespace(company_slug=company, family="software-engineer", band=band,
                               level_label=band, base_amount=base, bonus_amount=0, stock_amount=0)

    selected = job_baselines([
        row("accenture", "mid", 30_000), row("accenture", "senior", 80_000),
        row("google", "senior", 200_000),
    ])
    # Half a family's rows below the floor removes its higher rungs too.
    assert set(selected) == {("google", "software-engineer", "senior")}


# --- plain filed titles ------------------------------------------- #

def _filed(company, title, i=0, ii=0, iii=0, iv=0):
    return {"company": company, "title": title, "level_i": str(i), "level_ii": str(ii),
            "level_iii": str(iii), "level_iv": str(iv)}


def test_a_plain_title_at_a_flat_firm_reads_its_one_rung():
    # Jane Street's ladder is an entry hire plus one plain rung: "Software Engineer" is that rung.
    assert level_pay._place_filing(_filed("jane-street", "Software Engineer", ii=20, iii=6)) == (
        "software_engineering", LevelBand.MID)


def test_a_plain_title_filed_at_wage_level_i_reads_entry_anywhere():
    # A sufficiently dominant wage-level-I cell places a plain filed title at Entry.
    assert level_pay._place_filing(_filed("palantir", "Software Engineer", i=50, ii=3)) == (
        "software_engineering", LevelBand.ENTRY)


def test_wage_levels_ii_to_iv_place_nothing_outside_a_flat_firm():
    # A plain title at a firm with multiple non-entry rungs remains unplaced.
    assert level_pay._place_filing(_filed("anthropic", "Software Engineer", ii=65, iii=47, iv=78)) is None
    # Below the level I share, a mostly-entry cell does not read entry either.
    assert level_pay._place_filing(_filed("palantir", "Software Engineer", i=8, ii=2)) is None


@pytest.mark.parametrize("title", [
    "manager, ios mobile software engineering",
    "engineering manager",
    "sales manager",
    "sr. manager, field engineering",
    "data science senior manager",
    "validation/verification engineering, sr engineer",
    "lead customer service engineer",
    "data analyst lead - customer experience advanced analytics",
    "manager, product management",
    "mgr ii, support engineer-ext",
    "head, data science",
    "supervisor, software engineering",
    "team leader, software engineering",
])
@pytest.mark.parametrize("company", ["fortinet", "jane-street"])  # several rungs, and one
def test_a_title_that_ranks_the_person_or_leads_people_is_not_plain(company, title):
    """The wage level is the job's floor in law, not its rung: it says nothing of a manager,
    and neither does the one rung of a flat firm."""
    assert level_pay._place_filing(_filed(company, title, i=1)) is None


@pytest.mark.parametrize(("title", "family"), [
    ("software engineer, customer support tech", SWE),
    ("member of technical staff", "ml_ai_research"),
    ("active directory engineer", SWE),
    # "Manager" names the work here, and a first job can have it.
    ("product manager", PM),
    ("technical program manager", "technical_program_management"),
    ("product marketing manager, training", "marketing_communications"),
    ("strategic account manager", "sales_business_development"),
])
def test_a_plain_title_whose_manager_leads_no_one_still_reads_entry(title, family):
    assert level_pay._place_filing(_filed("fortinet", title, i=1)) == (family, LevelBand.ENTRY)


def test_a_managers_filing_does_not_price_the_entry_level():
    """One filed manager is no evidence of what a first job pays."""
    manager = {**_cell("manager, ios mobile software engineering", 2024, 1, 185_000, company="fortinet"),
               "level_i": "1"}
    engineer = {**_cell("software engineer", 2024, 1, 105_000, company="fortinet"), "level_i": "1"}
    assert filed_bases([manager]) == {}
    assert filed_bases([manager, engineer])[("fortinet", SWE, LevelBand.ENTRY)].base == 105_000


def test_a_title_the_reader_places_keeps_its_band_whatever_the_wage_level():
    assert level_pay._place_filing(_filed("google", "Senior Software Engineer", i=10)) == (
        "software_engineering", LevelBand.SENIOR)


def test_a_filed_title_is_classified_once_however_many_cells_carry_it(monkeypatch):
    # One cell per company x title x state x year: a pair recurs, and the reader and
    # the filing-only rules both need its family.
    real = level_pay.classify_family
    calls = []
    monkeypatch.setattr(level_pay, "classify_family", lambda job: calls.append((job.company, job.title)) or real(job))
    level_pay._filed_family.cache_clear()
    level_pay._read_title.cache_clear()
    pairs = {  # placed by the reader; wage level I; a flat firm's one rung; unplaced
        ("google", "Senior Software Engineer"): {"i": 10},
        ("palantir", "Software Engineer"): {"i": 50, "ii": 3},
        ("jane-street", "Software Engineer"): {"ii": 20, "iii": 6},
        ("anthropic", "Software Engineer"): {"ii": 65, "iii": 47, "iv": 78},
    }
    rows = [
        {**_cell(title, year, 4, 150_000, company=company, state=state), **_filed(company, title, **levels)}
        for (company, title), levels in pairs.items() for state in ("CA", "NY", "WA") for year in (2024, 2025)
    ]

    found = filed_bases(rows)

    assert sorted(calls) == sorted(pairs)
    assert set(found) == {
        ("google", SWE, LevelBand.SENIOR), ("palantir", SWE, LevelBand.ENTRY), ("jane-street", SWE, LevelBand.MID),
    }
    assert all(base.year == 2025 and base.filings == 12 for base in found.values())


def test_postings_never_read_the_filing_rules():
    # The same plain title as a posting stays unplaced at a flat firm: the rule is the filings'.
    job = RawJob(company="jane-street", req_id="1", title="Software Engineer", url="")
    assert read_level(job, "software_engineering").basis in UNPLACED_BASES
