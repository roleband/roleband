"""A pay-band refresh adds what it measures and forgets nothing.

The corpus holds only the postings it still sees. The postings that anchored a
range close, and the range goes on being what the company paid that year, so a
refresh that wrote its own measurement alone would drop ranges it could no
longer see and take their postings back to no level. These tests state what a
refresh may and may not do to the table it rewrites.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from scripts import bench_level_bands
from scripts.bench_level_bands import (
    _corpus,
    band_key,
    band_rows,
    cmd_pay_bands,
    held_rows,
    merge_rows,
    refiled_rows,
)
from tracker.db.models import Job
from tracker.enrich.level_pay import measured_grades, posted_bases
from tracker.levels import pay_grades
from tracker.levels.atlas import pay_bands_text
from tracker.platform import datasets

COLUMNS = ("company", "family", "base_min", "base_max", "year", "band", "anchor", "anchors")


@pytest.fixture
def stored():
    """A stored posting as the corpus hands it to `band_rows`: one US base
    range, posted in the measured year, at a company with no rung table."""

    def build(title: str, *, company: str = "acme",
              base_min: int = 200_000, base_max: int = 300_000,
              pay_text: str | None = None, basis: str = "base",
              department: str | None = None, raw_level: str | None = None, year: int = 2026) -> SimpleNamespace:
        return SimpleNamespace(
            id=abs(hash((company, title, base_min))) % 100_000, company=company, title=title,
            department=department, team=None, raw_level=raw_level, description=None, status="open",
            disclosed_base_min=base_min, disclosed_base_max=base_max,
            disclosed_currency="USD", disclosed_pay_basis=basis, disclosed_pay_period="year",
            posted_at=datetime(year, 6, 1, tzinfo=UTC), first_posted_at=None,
            first_seen=datetime(year, 6, 1, tzinfo=UTC),
            stated_min=base_min, stated_max=base_max,
            source_facts=None, disclosed_source="text", disclosed_snippet=None, description_text=pay_text,
        )

    return build


def row(company="acme", family="software_engineering", base_min=200_000, base_max=300_000,
        year=2026, band="staff", anchor="Staff Engineer", anchors=2) -> dict:
    return dict(zip(COLUMNS, (company, family, base_min, base_max, year, band, anchor, anchors),
                    strict=True))


def test_a_range_the_refresh_could_not_measure_is_kept():
    """The whole point: the postings that anchored it are gone, the range is
    not."""
    held = [row(base_min=180_000, base_max=260_000, band="senior")]

    merged = merge_rows(held, [row()], ())

    assert len(merged) == 2
    assert held[0] in merged


def test_fresh_evidence_wins_on_a_range_both_hold():
    """Not a duplicate, and not the stale reading: one row, the new band."""
    held = [row(band="senior", anchor="Senior Engineer", anchors=2)]

    merged = merge_rows(held, [row(band="staff", anchor="Staff Engineer", anchors=9)], ())

    assert len(merged) == 1
    assert (merged[0]["band"], merged[0]["anchors"]) == ("staff", 9)


def test_another_years_rows_survive_a_one_year_refresh():
    """One run measures one year. A 2026 refresh that dropped 2025 would delete
    a year of measurement nothing can re-measure."""
    held = [row(year=2025, band="principal"), row(year=2024, band="senior")]

    merged = merge_rows(held, [row(year=2026)], ())

    assert sorted(r["year"] for r in merged) == [2024, 2025, 2026]


def test_a_held_row_is_kept_when_the_refresh_measures_nothing():
    """A run against a corpus with no anchored range is not a reason to empty
    the table."""
    held = [row(), row(company="other", base_min=150_000, base_max=190_000)]

    assert merge_rows(held, [], ()) == sorted(held, key=band_key)


def test_the_table_is_written_in_one_order_however_the_rows_arrive():
    """Canonical order, so a refresh diffs as data rather than as a reshuffle."""
    held = [row(company="zeta"), row(company="alpha", base_max=310_000)]
    measured = [row(company="mid-co")]

    merged = merge_rows(held, measured, ())

    assert [r["company"] for r in merged] == ["alpha", "mid-co", "zeta"]
    assert merged == sorted(merged, key=band_key)


def test_a_range_is_matched_on_its_cell_and_both_bounds():
    """A refresh must not treat a revised range as the same row: the company
    moved a bound, and both figures are measured."""
    held = [row(base_max=301_000)]

    merged = merge_rows(held, [row(base_max=300_000)], ())

    assert len(merged) == 2


@pytest.mark.parametrize("field, value", [
    ("company", "other"), ("family", "product_management"),
    ("base_min", 199_000), ("base_max", 299_000), ("year", 2025),
])
def test_every_key_column_separates_two_rows(field, value):
    """Each part of the key identifies a row; none of them may be ignored when
    deciding whether a measurement replaces a held row."""
    merged = merge_rows([row()], [row(**{field: value})], ())

    assert len(merged) == 2


def test_the_held_rows_come_from_the_file_about_to_be_rewritten(tmp_path):
    """A refresh writing into a data checkout starts from that checkout's
    table, not from whatever copy the app happens to hold."""
    target = tmp_path / "pay_bands.csv"
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row(company="checkout-only"))

    assert [r["company"] for r in held_rows(target)] == ["checkout-only"]


def test_the_apps_own_table_answers_when_there_is_no_file_yet(tmp_path):
    """A first build has nothing to rewrite, and still must not start empty:
    the app's committed rows are the table."""
    rows = held_rows(tmp_path / "absent.csv")

    assert rows, "the app's pay bands are not loaded"
    assert all(set(COLUMNS) <= set(r) for r in rows)
    assert len({band_key(r) for r in rows}) == len(rows), "a key is repeated"


# --- a refusal is a result, not an absence ------------------------------------ #


def test_a_range_whose_anchors_now_disagree_is_not_carried():
    """The corpus is not silent about this range, it is contradicting it. The
    bar leaves a disagreeing range out, and a row kept from an earlier refresh
    would put it back."""
    held = [row(band="staff")]

    merged = merge_rows(held, [], [band_key(row())])

    assert merged == []


def test_silence_and_disagreement_are_told_apart():
    """One range has nothing said about it and keeps its row; the other is
    contradicted and loses it. A refresh that treated the two alike would
    either forget the first or assert the second."""
    unseen, contradicted = row(base_min=180_000, base_max=240_000), row(company="other")

    merged = merge_rows([unseen, contradicted], [], [band_key(contradicted)])

    assert merged == [unseen]


def test_a_rejection_does_not_delete_another_years_row():
    """The rejected key carries the year the run measured, so what an earlier year
    measured stays measured: at most it ends."""
    held, key = [row(year=2025, band="principal")], band_key(row(year=2026))

    assert merge_rows(held, [], [key]) == held
    assert merge_rows(held, [], [key], [key]) == [{**held[0], "ended": 2026}]


def test_a_rejection_reaches_no_later_year():
    """Measuring 2026 again says nothing of a range 2027 has measured since."""
    held, key = [row(year=2027)], band_key(row(year=2026))

    assert merge_rows(held, [], [key], [key]) == held


def test_band_rows_names_the_range_its_anchors_disagree_on(stored):
    """End to end, on postings: two titles on one range state different bands,
    so the range is reported, no row is written, and the key that comes back is
    the one `merge_rows` matches a held row against, year included."""
    jobs = [stored("Senior Software Engineer"), stored("Staff Software Engineer")]

    rows, report, rejected = band_rows(jobs, 2026)

    assert rows == []
    assert len(report) == 1 and "disagree" in report[0]
    assert rejected.keys() == {("acme", "software_engineering", 200_000, 300_000, 2026)}


def test_band_rows_rejects_nothing_when_its_anchors_agree(stored):
    """The other side, so the test above is not passing for want of anchors."""
    jobs = [stored("Staff Software Engineer"), stored("Staff Software Engineer, Platform")]

    rows, _, rejected = band_rows(jobs, 2026)

    assert rejected == {}
    assert [r["band"] for r in rows] == ["staff"]


ON_TARGET = "On-target earnings: $200,000 - $300,000 per year."


def test_flight_directors_anchor_no_range(stored):
    """They run a mission's console: the range they share with engineers is no director's."""
    jobs = [stored("Flight Director, Mission Operations", department="Security Engineering") for _ in range(2)]

    measured, _, rejected = band_rows(jobs, 2026)

    assert (measured, rejected) == ([], {})
    jobs = [stored("Director, Mission Operations", department="Security Engineering") for _ in range(2)]
    assert [r["band"] for r in band_rows(jobs, 2026)[0]] == ["director_plus"]


def test_a_range_its_postings_call_on_target_pay_leaves_the_table(stored):
    """Dropping the postings alone would read as silence and carry the old row on."""
    jobs = [stored("Staff Engineer", pay_text=ON_TARGET), stored("Staff Engineer, Core", pay_text=ON_TARGET)]

    measured, _, rejected = band_rows(jobs, 2026)

    assert measured == []
    assert merge_rows([row(), row(base_min=150_000)], measured, rejected) == [row(base_min=150_000)]


def test_a_sellers_base_stated_under_the_on_target_figure_keeps_its_row(stored):
    """The posting states both amounts, each on its own line, and calls this one base."""
    words = "What you can expect\n$400k - $600k (uncapped) OTE\n\n$200k - $300k base\n\nCompensation\n"
    quote = "$200K - $300K USD per year"
    jobs = [stored(title, pay_text=words + quote) for title in ("Sales Director, Mortgage", "Sales Director, Auto")]
    for job in jobs:
        job.disclosed_source, job.disclosed_snippet = "connector", quote
        job.source_facts = {"provider": "ashby", "compensation": {"tiers": [{"components": [
            {"type": "salary", "min": 200_000, "max": 300_000, "source_text": "$200K – $300K"},
            {"type": "commission", "min": 200_000, "max": 300_000, "source_text": "$200K – $300K Commission"}]}]}}

    measured, _, rejected = band_rows(jobs, 2026)

    assert [(r["family"], r["band"], r["anchors"]) for r in measured] == [("sales_business_development", "director_plus", 2)]
    assert rejected == {}


def test_a_range_already_corrected_to_total_pay_leaves_the_table(stored):
    """The scan that corrects a job may run before the refresh does."""
    jobs = [stored("Staff Engineer", basis="total"), stored("Staff Engineer, Core", basis="total")]

    measured, _, rejected = band_rows(jobs, 2026)

    assert merge_rows([row(), row(base_min=150_000)], measured, rejected) == [row(base_min=150_000)]
    assert merge_rows([row()], *(band_rows([*jobs, stored("Staff Engineer, Data")], 2026)[i] for i in (0, 2))) == [row()]


def test_a_range_its_board_names_two_ways_leaves_the_table(stored):
    """Base on one tier and on-target on another: the field is no longer base pay. A
    range nobody names is unread, not contradicted, where only the text states it,
    whether the connector read that text or the scanner did."""
    amount = {"type": "salary", "min": 200_000, "max": 300_000}
    tiers = {"compensation": {"tiers": [
        {"title": "Base Salary", "components": [amount]}, {"title": "OTE", "components": [amount]}]}}

    def mixed(source, facts=None):
        jobs = [stored("Staff Engineer", basis="unclear"), stored("Staff Engineer, Core", basis="unclear")]
        for job in jobs:
            job.disclosed_source, job.source_facts = source, facts
        measured, _, rejected = band_rows(jobs, 2026)
        return merge_rows([row()], measured, rejected)

    assert mixed("connector", tiers) == []
    assert mixed("connector") == [row()]
    assert mixed("text") == [row()]


@pytest.mark.asyncio
@pytest.mark.parametrize("basis,cents,facts,kept", [
    ("unclear", 0, [("Base Salary", 200_000, 300_000), ("OTE", 200_000, 300_000)], False),
    ("unclear", 0, None, True),
    ("base", 0.1, [("OTE", 200_000.1, 300_000.1), ("Base Salary", 210_000, 220_000)], False),
    ("base", 0.1, [("Base Salary", 200_000.1, 300_000.1)], True),
])
async def test_a_refresh_reads_what_the_board_called_a_stored_range(scratch_scope, db_session, basis, cents, facts, kept):
    """From the database: the words behind a range, and its ends to the cent."""
    tiers = [{"title": title, "components": [{"type": "salary", "min": low, "max": high}]} for title, low, high in facts or []]
    db_session.add_all([Job(
        company="acme", req_id=str(n), dedupe_key=f"acme:{n}", title=title, url=f"https://boards.example.test/{n}",
        level_band="staff", level_basis="generic", family="software_engineering", location_groups=[], locations=[], status="open",
        disclosed_base_min=200_000 + cents, disclosed_base_max=300_000 + cents, disclosed_currency="USD",
        disclosed_pay_basis=basis, disclosed_pay_period="year", disclosed_source="connector",
        source_facts={"provider": "ashby", "compensation": {"tiers": tiers}} if facts else None,
        first_seen=datetime(2026, 6, 1, tzinfo=UTC),
    ) for n, title in enumerate(("Staff Software Engineer", "Staff Software Engineer, Platform"))])
    await db_session.commit()

    jobs, _ = await _corpus(pay_words=True)
    measured, _, rejected = band_rows(jobs, 2026)

    assert [r["base_min"] for r in merge_rows([row()], measured, rejected)] == ([200_000] if kept else [])


PER_LEVEL = "Base pay ranges.\n\nI4\n$200,000 - $300,000 USD\n\nI5\n$250,000 - $350,000 USD"


def test_a_range_given_for_one_of_several_levels_anchors_none(stored):
    """The titles say Staff, the posting says I4 and I5: which is Staff, nobody says."""
    jobs = [stored(title, pay_text=PER_LEVEL) for title in ("Staff Engineer", "Staff Engineer, Core")]

    measured, _, rejected = band_rows(jobs, 2026)

    assert measured == []
    assert rejected == {band_key(row()): ("its postings give a range per level", 2)}
    alone = [stored("Staff Engineer, Data"), stored("Staff Engineer, Search")]
    measured, _, rejected = band_rows([*jobs, *alone], 2026)
    assert ([r["anchors"] for r in measured], rejected) == ([2], {})


def test_a_printed_rung_anchors_the_range_the_posting_gives_it(stored):
    """The reader takes the lowest printed rung and the lowest range: one level's."""
    jobs = [stored(title, company="microsoft", raw_level="IC4/IC5", pay_text=PER_LEVEL.replace("I4", "IC4").replace("I5", "IC5"))
            for title in ("Software Engineer", "Software Engineer, Core")]

    assert [(r["band"], r["anchors"]) for r in band_rows(jobs, 2026)[0]] == [("senior", 2)]


def test_a_title_that_names_two_levels_anchors_no_range(stored):
    jobs = [stored("Verification Engineer (Senior to Staff)", department="Software Engineering") for _ in range(2)]

    assert band_rows(jobs, 2026) == ([], [], {})


@pytest.mark.parametrize("anchor,kept", [
    ("Software Engineer (Senior to Staff)", False), ("Senior/Staff Software Engineer", False), ("Staff Software Engineer", True),
    ("Software Engineer (Senior to Staff) [IC4]", True),  # the printed rung states it
])
def test_a_held_row_whose_title_names_two_levels_leaves_the_table(anchor, kept):
    held = row(anchor=anchor)

    assert refiled_rows([held], [], 2026) == ({} if kept else {band_key(held): "its title names two levels"})


def test_one_posting_that_calls_it_on_target_does_not_take_out_a_range_others_call_base(stored):
    jobs = [stored("Staff Engineer", pay_text=ON_TARGET), stored("Staff Engineer, Core")]

    measured, _, rejected = band_rows(jobs, 2026)

    assert merge_rows([row()], measured, rejected) == [row()]


# --- a row whose title is now another family's job ----------------------------- #

NO_FAMILY = "Director, GSOC Operations, Travel Risk & Access Management"


@pytest.mark.parametrize("year", [2025, 2026])
def test_a_row_anchored_by_another_familys_job_leaves_the_table(year):
    """The title alone says it, so no posting is needed and the year does not matter."""
    other = row(family="product_management", band="director_plus", year=year, anchor="Director, Product Marketing")

    refiled = refiled_rows([row(), other], [], 2026)

    assert refiled == {band_key(other): "its title reads marketing_communications"}
    assert merge_rows([row(), other], [], refiled) == [row()]


@pytest.mark.parametrize(("family", "anchor"), [
    ("software_engineering", "Staff Engineer"),
    # A department chose the family, and no posting is left to say it does not.
    ("ml_ai_research", "Staff Software Engineer"),
    ("hardware_engineering", NO_FAMILY),
    ("operations_facilities", "Head of Production, Compute & Comms"),
    # Its pay prices nothing, but its postings are filed here and read their level here.
    ("software_engineering", "Staff Civil Engineer"),
])
def test_a_row_whose_title_does_not_contradict_it_is_kept_in_silence(family, anchor):
    assert refiled_rows([row(family=family, anchor=anchor)], [], 2026) == {}


@pytest.mark.parametrize(("department", "reads"), [
    (None, "no family"), ("Data Science", "data_science"), ("Hardware Engineering", None),
])
def test_a_title_of_no_family_is_settled_by_the_postings_that_carry_it(stored, department, reads):
    held = row(family="hardware_engineering", band="director_plus", anchor=NO_FAMILY)

    refiled = refiled_rows([held], [stored(NO_FAMILY, department=department)], 2026)

    assert refiled == ({band_key(held): f"its postings read {reads}"} if reads else {})


@pytest.mark.parametrize(("department", "kept"), [("Manufacturing", True), (None, False)])
def test_a_head_of_production_is_settled_by_the_postings_department(stored, department, kept):
    """Read alone the title names no family; in a manufacturing department, operations."""
    title = "Head of Production, Maritime"
    held = [row(family="operations_facilities", band="director_plus", anchor=title)]

    assert (refiled_rows(held, [stored(title, department=department)], 2026) == {}) is kept


def test_the_postings_of_one_year_do_not_speak_against_another_years_row(stored):
    held = [row(family="hardware_engineering", anchor=NO_FAMILY, year=2025)]

    assert refiled_rows(held, [stored(NO_FAMILY)], 2026) == {}


def test_one_posting_still_filed_in_the_family_keeps_the_row(stored):
    held = [row(family="hardware_engineering", anchor=NO_FAMILY)]

    assert refiled_rows(held, [stored(NO_FAMILY), stored(NO_FAMILY, department="Hardware Engineering")], 2026) == {}


def test_a_software_title_of_another_department_does_not_speak_against_the_row(stored):
    """Many departments post it at one range; the one the row was measured in may have closed."""
    held = [row(family="ml_ai_research", anchor="Staff Software Engineer")]

    assert refiled_rows(held, [stored("Staff Software Engineer", department="Payments")], 2026) == {}


@pytest.mark.parametrize("posting", [
    {"title": f"{NO_FAMILY}, Asia"}, {"company": "other"}, {"base_min": 199_000}, {"base_max": 301_000},
    {"year": 2025}, {"basis": "total"}, {"pay_text": ON_TARGET},
])
def test_only_the_rows_own_postings_speak_against_it(stored, posting):
    """Another title, company, range, year or kind of pay is silence about this row."""
    held = [row(family="hardware_engineering", anchor=NO_FAMILY)]

    assert refiled_rows(held, [stored(**{"title": NO_FAMILY, **posting})], 2026) == {}


def test_an_anchor_with_a_printed_level_is_matched_to_its_posting(stored):
    held = [row(family="hardware_engineering", anchor=f"{NO_FAMILY} [D2]")]

    assert list(refiled_rows(held, [stored(f"{NO_FAMILY} ", raw_level="D2")], 2026)) == [band_key(held[0])]
    assert refiled_rows(held, [stored(NO_FAMILY, raw_level="D1")], 2026) == {}


def test_a_refresh_writes_the_table_without_contradicted_rows_and_says_why(stored, tmp_path, monkeypatch, capsys):
    """Through the command: each contradicted row goes with its reason, a silent one stays,
    and a range measured afresh in the family replaces a row its old title could not hold."""
    held = [
        row(company="gone", family="product_management", anchor="Director, Product Design", band="director_plus"),
        row(company="silent"),
        row(company="afresh", family="product_management", anchor="Director, Product Design", band="director_plus"),
        row(company="split"),
        row(company="commission"),
    ]
    target = tmp_path / "atlas" / "pay_bands.csv"
    target.parent.mkdir()
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(held)

    async def corpus(*, pay_words: bool) -> tuple[list, list]:
        return [stored("Director, Product Management", company="afresh"),
                stored("Director, Product Management, Payments", company="afresh"),
                stored("Senior Software Engineer", company="split"), stored("Staff Software Engineer", company="split"),
                stored("Staff Engineer", company="commission", basis="total")], []

    monkeypatch.setattr(bench_level_bands, "_corpus", corpus)

    assert cmd_pay_bands(2026, write=True, out=tmp_path) == 0

    assert [(r["company"], r["anchor"]) for r in held_rows(target)] == [
        ("afresh", "Director, Product Management"), ("silent", "Staff Engineer")]
    said = capsys.readouterr().out.splitlines()
    assert [line for line in said if line.startswith("DROPPED")] == [
        "DROPPED ('gone', 'product_management', 200000, 300000, 2026) 'Director, Product Design': "
        "its title reads design_ux",
        "DROPPED ('split', 'software_engineering', 200000, 300000, 2026) 'Staff Engineer': "
        "its anchors disagree {'senior': 1, 'staff': 1}",
        "DROPPED ('commission', 'software_engineering', 200000, 300000, 2026) 'Staff Engineer': "
        "no posting calls the range base pay",
    ]
    assert "1 band rows measured for 2026, 1 carried forward, 3 dropped, 2 in the table" in said


# --- a new year ends an older range --------------------------------------------- #

ENDED_BY = {
    "its anchors disagree": [
        {"title": "Senior Software Engineer"}, {"title": "Senior Software Engineer, Core"},
        {"title": "Staff Software Engineer"}, {"title": "Staff Software Engineer, Core"}],
    "no posting calls the range base pay": [
        {"title": "Senior Software Engineer", "basis": "total"},
        {"title": "Senior Software Engineer, Core", "pay_text": ON_TARGET}],
    "its postings give a range per level": [
        {"title": "Senior Software Engineer", "pay_text": PER_LEVEL},
        {"title": "Senior Software Engineer, Core", "pay_text": PER_LEVEL}],
}
SENIOR_2026 = row(band="senior", anchor="Senior Software Engineer")


@pytest.fixture
def table(tmp_path, monkeypatch):
    """A pay-band file of our own: refreshed through the command, and read back as the
    app reads its own."""
    target = tmp_path / "atlas" / "pay_bands.csv"
    target.parent.mkdir()

    class Table:
        rows: tuple[pay_grades.PayGrade, ...] = ()

        def write(self, rows: list[dict]) -> None:
            target.write_text(pay_bands_text(rows), encoding="utf-8", newline="\n")
            self.load()

        def load(self) -> None:
            with datasets.reading("atlas", target.parent):
                self.rows = pay_grades._load_bands()
            monkeypatch.setattr(pay_grades, "_BY_CELL", pay_grades._by_cell(self.rows))

        def refresh(self, year: int, jobs: list) -> None:
            async def corpus(*, pay_words: bool) -> tuple[list, list]:
                return jobs, []

            monkeypatch.setattr(bench_level_bands, "_corpus", corpus)
            assert cmd_pay_bands(year, write=True, out=tmp_path) == 0
            self.load()

        def band(self, year: int) -> str | None:
            grade = pay_grades.grade_for_pay("acme", "software_engineering", 200_000, 300_000, year)
            return grade.band.value if grade else None

    return Table()


@pytest.mark.parametrize("why", ENDED_BY)
def test_a_new_year_that_refuses_a_range_ends_the_older_row(stored, table, capsys, why):
    """The older row goes on placing its own year's postings, places none from the new
    year on, and prices what it priced: an ended range adds no row to read as pay."""
    table.write([SENIOR_2026])
    assert (table.band(2026), table.band(2027)) == ("senior", "senior")
    priced = posted_bases(measured_grades(table.rows))

    table.refresh(2027, [stored(year=2027, **posting) for posting in ENDED_BY[why]])

    assert [table.band(year) for year in (2025, 2026, 2027, 2028)] == [None, "senior", None, None]
    assert not pay_grades.has_measured_ranges("acme", "software_engineering", 2027)
    assert [(r.year, r.ended) for r in table.rows] == [(2026, 2027)]
    assert posted_bases(measured_grades(table.rows)) == priced
    (said,) = [line for line in capsys.readouterr().out.splitlines() if line.startswith("ENDED")]
    assert said.startswith("ENDED ('acme', 'software_engineering', 200000, 300000, 2026) "
                           f"'Senior Software Engineer' from 2027: {why}")


@pytest.mark.parametrize("postings", [
    [], [{"title": "Staff Software Engineer"}],
    [{"title": "Senior Software Engineer", "basis": "total"}],
    [{"title": "Senior Software Engineer", "pay_text": ON_TARGET}],
    [{"title": "Senior Software Engineer", "pay_text": PER_LEVEL}],
    # Two speak against it as base pay, and one still calls it that.
    [*ENDED_BY["no posting calls the range base pay"], {"title": "Software Engineer"}],
], ids=["silent", "one-anchor", "one-total", "one-on-target", "one-per-level", "one-base"])
def test_a_new_year_with_too_little_evidence_ends_nothing(stored, table, postings):
    """One posting measures no range, so one ends none: its wording may be its own."""
    table.write([SENIOR_2026])

    table.refresh(2027, [stored(year=2027, **posting) for posting in postings])

    assert (table.band(2027), [r.ended for r in table.rows]) == ("senior", [None])


def test_an_ended_range_stays_ended_through_later_refreshes(stored, table):
    """The postings that refused it close too, and its own year may be measured again."""
    table.write([{**SENIOR_2026, "ended": 2027}])

    table.refresh(2027, [])
    assert (table.band(2026), table.band(2027)) == ("senior", None)

    table.refresh(2026, [stored("Staff Software Engineer"), stored("Staff Software Engineer, Core")])
    assert (table.band(2026), table.band(2027)) == ("staff", None)


def test_an_ended_range_measured_again_places_postings_from_that_year(stored, table):
    """Measured in the year it ended, it never ended; in a later one, the years between
    still read no level."""
    agree = ("Staff Software Engineer", "Staff Software Engineer, Core")
    table.write([{**SENIOR_2026, "ended": 2027}])
    table.refresh(2028, [stored(title, year=2028) for title in agree])
    assert [table.band(year) for year in (2026, 2027, 2028)] == ["senior", None, "staff"]

    table.refresh(2027, [stored(title, year=2027) for title in agree])
    assert [table.band(year) for year in (2026, 2027, 2028)] == ["senior", "staff", "staff"]
    assert [r.ended for r in table.rows] == [None, None, None]


def test_a_year_measured_and_then_refused_does_not_hand_back_the_year_before(stored, table):
    """The new year's own row leaves the table, and the older one must not answer for it."""
    table.write([SENIOR_2026, row(year=2027, band="staff")])

    table.refresh(2027, [stored(year=2027, **posting) for posting in ENDED_BY["its anchors disagree"]])

    assert [table.band(year) for year in (2026, 2027)] == ["senior", None]
    assert [(r.year, r.ended) for r in table.rows] == [(2026, 2027)]


def test_only_the_newest_row_before_the_refusal_is_ended(stored, table):
    table.write([row(year=2025, band="principal"), SENIOR_2026])

    table.refresh(2027, [stored(year=2027, **posting) for posting in ENDED_BY["its anchors disagree"]])

    assert [table.band(year) for year in (2025, 2026, 2027)] == ["principal", "senior", None]
    assert [(r.year, r.ended) for r in table.rows] == [(2025, None), (2026, 2027)]


def test_a_row_dropped_for_its_title_ends_no_older_row(table):
    """Its title was another family's, which says nothing of what the range names."""
    table.write([SENIOR_2026, row(year=2027, band="director_plus", anchor="Director, Product Marketing")])

    table.refresh(2027, [])

    assert [(r.year, r.ended) for r in table.rows] == [(2026, None)]
    assert table.band(2027) == "senior"


@pytest.mark.parametrize(("postings", "later", "said"), [
    *[(postings, 1, True) for postings in ENDED_BY.values()],
    *[(postings[:1], 1, False) for postings in ENDED_BY.values()],
    ([{"title": "Senior Software Engineer"}, {"title": "Senior Software Engineer, Ads"}], 1, False),
    ([*ENDED_BY["no posting calls the range base pay"], {"title": "Software Engineer"}], 1, False),
    # Its own year's postings disagree: the row is wrong, not ended.
    (ENDED_BY["its anchors disagree"], 0, False),
], ids=[*ENDED_BY, *(f"{why}: one posting" for why in ENDED_BY), "agree", "one calls it base", "its own year"])
def test_the_rung_table_s_report_names_the_older_row_to_end(stored, monkeypatch, capsys, postings, later, said):
    """`pay_grades` is kept by hand, so the report says which row to write the year in."""
    held = pay_grades.PayGrade("google", "software_engineering", 200_000, 300_000, 2026, "L5", "senior software engineer", 3)
    monkeypatch.setattr(pay_grades, "_BY_CELL", pay_grades._by_cell([held]))
    jobs = [stored(company="google", year=held.year + later, **posting) for posting in postings]

    async def corpus(*, pay_words: bool) -> tuple[list, list]:
        assert pay_words, "without the postings' words no range is ever called on-target"
        return jobs, []

    monkeypatch.setattr(bench_level_bands, "_corpus", corpus)
    assert bench_level_bands.cmd_pay_grades("google", held.year + later) == 0

    line = (f"ENDS ('software_engineering', {held.base_min}, {held.base_max}): its {held.year} row reads {held.rung}; "
            f"write {held.year + 1} in that row's `ended`")
    assert [x for x in capsys.readouterr().out.splitlines() if x.startswith("ENDS")] == ([line] if said else [])


def test_an_end_written_by_hand_in_the_rung_table_is_read(tmp_path, monkeypatch):
    header = "company,family,base_min,base_max,year,rung,anchor,anchors,ended\n"
    (tmp_path / "pay_grades.csv").write_text(
        header + "google,software_engineering,200000,300000,2026,L6,staff software engineer,3,2027\n"
        "google,software_engineering,150000,200000,2026,L5,senior software engineer,3,\n", encoding="utf-8")
    with datasets.reading("atlas", tmp_path):
        rows = pay_grades._load_grades()
    monkeypatch.setattr(pay_grades, "_BY_CELL", pay_grades._by_cell(rows))

    def rung(pay: tuple[int, int], year: int) -> str | None:
        grade = pay_grades.grade_for_pay("google", "software_engineering", *pay, year)
        return grade.rung if grade else None

    assert [rung((200_000, 300_000), year) for year in (2026, 2027)] == ["L6", None]
    assert rung((150_000, 200_000), 2027) == "L5"
