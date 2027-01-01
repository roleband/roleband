"""What published data must keep, what an installed version must accept, and how far data may move.

- **Published data keeps every rule**, so a break is caught in the data
  repository, before an app pins the copy.
- **An installed version reads data newer than itself.** A column, table, field
  or company it does not know is passed over; what it cannot read correctly it
  refuses, by name.
- **A change is counted by row.** An ordinary correction is under its table's
  limit; a truncated or scrambled file that keeps every rule is over it.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import check_datasets
from tests import vendor_names
from tracker.dataset_contract import changes, rules
from tracker.levels import atlas
from tracker.platform import datasets, tables
from tracker.profiles.benefits_builtin import OBSERVATIONS


@pytest.fixture
def root(tmp_path) -> Path:
    """Today's data, laid out as the data repository is."""
    out = tmp_path / "data"
    for name, folder in datasets.SHIPPED.items():
        shutil.copytree(folder, out / name)
    return out


def _table(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8", newline="")


def _records(root: Path) -> list[dict]:
    return [json.loads(line) for line in (root / "benefits" / "observations.jsonl").read_text(encoding="utf-8").splitlines()]


def _write_records(root: Path, records: list[dict]) -> None:
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    (root / "benefits" / "observations.jsonl").write_text(text, encoding="utf-8", newline="")


# --------------------------------------------------------------------------- #
# Published
# --------------------------------------------------------------------------- #


def test_base_pay_its_own_evidence_does_not_give_is_refused(root):
    """The copy's evidence, computed by a process on the copy: this process's own
    data still gives the old figure."""
    path = root / "atlas" / "level_base.csv"
    rows = _table(path)
    rows[0]["base_usd"] = str(int(rows[0]["base_usd"]) + 1)
    _write(path, rows)
    assert rules.publish_problems(root) == [
        "atlas/level_base.csv: not what the pay files give (rebuild it with scripts.build_level_base)"]


@pytest.mark.parametrize("kind", ["content", "identifier"])
def test_an_outside_pay_source_in_either_dataset_is_refused_without_repeating_it(root, kind):
    companies = root / "atlas" / "companies.csv"
    rows = _table(companies)
    rows[1]["note"] = vendor_names.planted(kind)
    _write(companies, rows)
    records = _records(root)
    records[2]["terms"] = vendor_names.planted(kind)
    _write_records(root, records)
    found = rules.publish_problems(root)
    assert found == ["atlas/companies.csv:3: names an outside pay source",
                     "benefits/observations.jsonl:3: names an outside pay source"]
    assert not any(vendor_names.CONTENT.search(p) or vendor_names.IDENTIFIER.search(p) for p in found)


def test_a_url_in_a_data_file_is_refused(root):
    path = root / "atlas" / "rungs.csv"
    rows = _table(path)
    rows[0]["note"] = "see https://example.test/ladder"
    _write(path, rows)
    assert rules.publish_problems(root) == ["atlas/rungs.csv:2: holds a URL"]


@pytest.mark.parametrize(("column", "cell", "refused"), [
    ("website", "www.example.test", False),
    ("website", "https://example.test", True),
    ("note", "read on www.example.test today", True),
])
def test_only_a_companys_own_site_may_begin_with_www(root, column, cell, refused):
    path = root / "atlas" / "company_identity.csv"
    rows = _table(path)
    rows[0][column] = cell
    _write(path, rows)
    assert rules.publish_problems(root) == (["atlas/company_identity.csv:2: holds a URL"] if refused else [])


def test_a_company_the_app_does_not_know_is_refused_by_line(root):
    path = root / "atlas" / "company_identity.csv"
    rows = _table(path)
    rows.append({**dict.fromkeys(rows[0], ""), **{k: rows[0][k] for k in ("as_of", "basis") if k in rows[0]},
                 "company": "no-such-company"})
    _write(path, rows)
    assert rules.publish_problems(root) == [
        f"atlas/company_identity.csv:{len(rows) + 1}: company 'no-such-company' is not one the app knows"]


def test_a_first_phrase_for_a_company_nobody_reviewed_is_refused(root):
    path = root / "atlas" / "rung_titles.csv"
    rows = _table(path)
    rows.append({**rows[0], "company": "apple", "family": "engineering_management", "code": "M2",
                 "phrase": "senior manager", "match": "prefix"})
    _write(path, rows)
    assert rules.publish_problems(root) == [
        "atlas/rung_titles.csv: 'apple' has phrases and no entry in REVIEWED (dataset_contract/rules.py)"]


@pytest.mark.parametrize("file", ["pay_grades.csv", "pay_bands.csv"])
@pytest.mark.parametrize(("years", "refused"), [(0, True), (1, False)])
def test_a_range_that_ends_in_the_year_it_was_measured_is_refused_by_line(root, file, years, refused):
    """A range ended in its own year places nothing at all, which no refresh writes."""
    path = root / "atlas" / file
    rows = _table(path)
    measured = int(rows[1]["year"])
    rows[1]["ended"] = str(measured + years)
    _write(path, rows)
    assert rules.publish_problems(root) == (
        [f"atlas/{file}:3 ended: {measured} is not after the row's year, {measured}"] if refused else [])


# --------------------------------------------------------------------------- #
# Read by an older version
# --------------------------------------------------------------------------- #


def _later(root: Path) -> None:
    """Data a later version might publish: a column, a table, a field, a file
    and a company this one has never heard of."""
    rungs = root / "atlas" / "rungs.csv"
    _write(rungs, [{"company": r["company"], "scope": "global", **r} for r in _table(rungs)])  # beside the first column
    (root / "atlas" / "perks.csv").write_text("company,perk\ngoogle,lunch\n", encoding="utf-8")
    descriptor = root / "atlas" / "datapackage.json"
    stated = json.loads(descriptor.read_text(encoding="utf-8"))
    major = int(stated["schema_version"].split(".")[0])
    descriptor.write_text(json.dumps({**stated, "schema_version": f"{major}.9.0"}), encoding="utf-8")
    companies = root / "atlas" / "companies.csv"
    rows = _table(companies)
    _write(companies, [*rows, {**rows[0], "slug": "founded-next-year"}])
    records = _records(root)
    extra = {**records[0], "company": "founded-next-year", "observation_id": "next-year-1"}
    _write_records(root, [{**r, "confidence": "high"} for r in [*records, extra]])


def test_data_a_later_version_published_is_read_and_its_new_company_counted(root):
    _later(root)
    assert rules.read(root) == rules.Reading([], {"atlas/companies.csv": 1, "benefits/observations.jsonl": 1})
    with datasets.reading("atlas", root / "atlas"):
        later = atlas.load_companies()
    assert later.pop("founded-next-year").ladders == ()
    assert later == atlas.load_companies(), "what this version knows reads the same"
    # The control: none of it could be published against this version.
    strict = rules.publish_problems(root)
    assert "atlas/perks.csv: not an atlas file" in strict
    assert any("unknown fields ['confidence']" in p for p in strict)


def test_a_field_a_later_version_added_is_dropped_from_a_json_row_as_from_a_csv_one(root):
    _later(root)
    path = root / "benefits" / "observations.jsonl"
    rows = tables.read(OBSERVATIONS, path, extra=True)
    assert rows and not any("confidence" in row for row in rows)
    with pytest.raises(tables.TableError, match="confidence"):
        tables.read(OBSERVATIONS, path)


def _schema(root: Path, version: object) -> None:
    path = root / "atlas" / "datapackage.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "schema_version": version}), encoding="utf-8")


def _drop_column(root: Path) -> None:
    path = root / "atlas" / "rungs.csv"
    _write(path, [{k: v for k, v in r.items() if k != "band"} for r in _table(path)])


def _unknown_band(root: Path) -> None:
    path = root / "atlas" / "rungs.csv"
    rows = _table(path)
    rows[0]["band"] = "galactic"
    _write(path, rows)


def _orphan_type(root: Path) -> None:
    records = _records(root)
    records[0]["benefit_type"] = "moon_base"
    _write_records(root, records)


def _fact(name: str, value: str):
    """Give the first company that states `name` a value nothing can read."""
    def spoil(root: Path) -> None:
        path = root / "atlas" / "company_facts.csv"
        rows = _table(path)
        next(r for r in rows if r["fact"] == name and r["value"] != atlas.VALUE_UNKNOWN)["value"] = value
        _write(path, rows)
    return spoil


@pytest.mark.parametrize(("spoil", "says"), [
    (lambda r: _schema(r, "5.0.0"), "atlas/datapackage.json: schema 5.0.0, this version reads 4.x"),
    (lambda r: (r / "atlas" / "datapackage.json").write_text("{}", encoding="utf-8"), "states no schema_version"),
    (lambda r: (r / "atlas" / "printed.csv").unlink(), "atlas/printed.csv: missing"),
    (lambda r: (r / "benefits" / "taxonomy.json").unlink(), "benefits/taxonomy.json: missing"),
    (lambda r: shutil.rmtree(r / "benefits"), "benefits/: missing"),
    (_drop_column, "atlas/rungs.csv: columns"),
    (_unknown_band, "atlas/rungs.csv:2 band: 'galactic' not in"),
    (_orphan_type, "benefits/observations.jsonl:1: benefit_type 'moon_base' is not in taxonomy.json"),
    (_fact("base_cap_usd", "a lot"), "base_cap_usd 'a lot' cannot be read"),
    (_fact("annual_refresh", "yes"), "annual_refresh 'yes' cannot be read"),  # never quietly false
    (_fact("verified", "last spring"), "verified 'last spring' cannot be read"),
], ids=["schema", "no schema", "table", "taxonomy", "dataset", "column", "value", "benefit type",
        "amount", "yes or no", "date"])
def test_data_this_version_would_read_wrongly_is_refused(root, spoil, says):
    spoil(root)
    reading = rules.read(root)
    assert len(reading.problems) == 1 and says in reading.problems[0]


def test_data_the_app_cannot_start_on_is_a_problem_not_a_crash(root):
    _unknown_band(root)
    (problem,) = rules._ask("load", root)
    assert problem.startswith("the app does not start on it: ") and "'galactic' not in" in problem


# --------------------------------------------------------------------------- #
# How far it moved
# --------------------------------------------------------------------------- #


def _changes(root: Path) -> dict[str, changes.TableChange]:
    after = {name: root / name for name in datasets.SHIPPED}
    return {c.file: c for c in changes.compare(datasets.SHIPPED, after) if c.moved}


def test_the_same_data_moved_nothing_and_neither_do_evidence_dates_or_an_empty_new_column(root):
    assert _changes(root) == {}
    path = root / "atlas" / "rungs.csv"
    _write(path, [{**r, "as_of": "2027-01-01", "note": "read again", "scope": ""} for r in _table(path)])
    assert _changes(root) == {}


def test_a_correction_an_addition_and_a_removal_are_each_counted_once(root):
    path = root / "atlas" / "rungs.csv"
    rows = _table(path)
    rows[0]["seed_median_usd"] = "1"
    del rows[5]
    last = [r for r in rows if r["company"] == rows[-1]["company"]][-1]
    rows.append({**last, "code": "NEW9"})
    _write(path, rows)
    change = _changes(root)["atlas/rungs.csv"]
    assert (change.added, change.removed, change.changed, change.reordered, change.over) == (1, 1, 1, 0, False)


def test_moving_one_rung_is_one_row_and_moving_a_company_is_none(root):
    path = root / "atlas" / "rungs.csv"
    rows = _table(path)
    ladder = [r for r in rows if (r["company"], r["family"]) == ("google", "company")]
    assert len(ladder) > 3
    rest = [r for r in rows if r not in ladder]
    _write(path, [*rest, *ladder])  # a ladder's place in the file says nothing about its rungs
    assert _changes(root) == {}
    _write(path, [*rest, *ladder[1:], ladder[0]])  # the lowest rung is now the highest
    change = _changes(root)["atlas/rungs.csv"]
    assert (change.reordered, change.changed, change.over) == (1, 0, False)


def test_order_is_not_counted_where_it_means_nothing(root):
    path = root / "atlas" / "posted_pay.csv"
    _write(path, _table(path)[::-1])
    assert _changes(root) == {}


def test_a_reversed_file_that_keeps_every_cell_is_over_the_limit(root):
    path = root / "atlas" / "rungs.csv"
    _write(path, _table(path)[::-1])
    change = _changes(root)["atlas/rungs.csv"]
    assert change.over and change.changed == change.removed == 0


@pytest.mark.parametrize(("file", "kept", "over"), [
    ("atlas/rungs.csv", 0.96, False),
    ("atlas/rungs.csv", 0.90, True),
    ("atlas/title_pay.csv", 0.85, False),  # rebuilt whole from its source
    ("atlas/title_pay.csv", 0.75, True),
    ("atlas/printed.csv", 0.0, True),
])
def test_a_table_that_lost_too_many_rows_is_over_its_limit(root, file, kept, over):
    path = root / file
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:1 + round((len(lines) - 1) * kept)]), encoding="utf-8", newline="")
    assert _changes(root)[file].over is over


def test_a_small_table_takes_a_few_corrections_and_an_empty_one_its_first_rows(root):
    path = root / "atlas" / "rung_titles.csv"
    rows = _table(path)
    assert len(rows) < 20
    _write(path, rows[:-3])
    (root / "atlas" / "estimated_pay.csv").write_text(
        "company,family,rung,base_usd,equity_usd,cash_bonus_usd\n"
        + "".join(f"anthropic,software_engineering,Rung {n},300000,,\n" for n in range(50)), encoding="utf-8")
    found = _changes(root)
    assert (found["atlas/rung_titles.csv"].removed, found["atlas/rung_titles.csv"].over) == (3, False)
    assert (found["atlas/estimated_pay.csv"].added, found["atlas/estimated_pay.csv"].over) == (50, False)
    _write(path, rows[:-4])
    assert _changes(root)["atlas/rung_titles.csv"].over


@pytest.mark.parametrize("file", ["atlas/pay_grades.csv", "benefits/observations.jsonl", "benefits/taxonomy.json"])
def test_a_table_that_is_gone_is_over_the_limit(root, file):
    (root / file).unlink()
    change = _changes(root)[file]
    assert change.over and change.after == 0


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.test",  # noqa: S603, S607
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def test_the_report_reads_an_earlier_commit_of_the_checkout(root):
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "one")
    path = root / "atlas" / "printed.csv"
    rows = _table(path)
    _write(path, rows[:-1])
    (moved,) = [c for c in check_datasets.report("HEAD", root) if c.moved]
    assert str(moved) == f"atlas/printed.csv: 1 removed ({len(rows)} -> {len(rows) - 1} rows)"
    with pytest.raises(SystemExit, match="no-such-tag"):
        check_datasets.report("no-such-tag", root)
    with pytest.raises(SystemExit):
        check_datasets.report("--output=planted", root)
    assert not (root / "planted").exists(), "a name is never read as an option"


def test_a_table_over_its_limit_is_reported_and_fails_nothing(root, capsys, monkeypatch):
    monkeypatch.setattr(rules, "publish_problems", lambda root: [])
    path = root / "atlas" / "pay_bands.csv"
    rows = _table(path)
    _write(path, rows[: len(rows) // 2])
    assert check_datasets.main(["--root", str(root), "--against"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"atlas/pay_bands.csv: {len(rows) - len(rows) // 2} removed ({len(rows)} -> {len(rows) // 2} rows); over the limit"]


@pytest.mark.parametrize("ended", [subprocess.TimeoutExpired("python", 180), -9, 0xC0000005])
def test_a_process_that_was_stopped_is_no_verdict_on_the_data(root, monkeypatch, ended):
    """Neither a rule the copy breaks nor a copy this version can read."""

    def run(command, **_options):
        if isinstance(ended, Exception):
            raise ended
        return subprocess.CompletedProcess(command, ended, "", "")

    monkeypatch.setattr(rules.subprocess, "run", run)
    with pytest.raises(rules.Unfinished):
        rules.read(root)
    with pytest.raises(SystemExit, match="while reading it|did not finish"):
        check_datasets.main(["--root", str(root), "--reader"])


def test_the_reader_s_question_has_its_own_exit_code(root, capsys):
    _later(root)
    assert check_datasets.main(["--root", str(root), "--reader"]) == 0
    assert "1 rows are for a company this version does not name" in capsys.readouterr().err
    _schema(root, "5.0.0")
    assert check_datasets.main(["--root", str(root), "--reader"]) == 1
