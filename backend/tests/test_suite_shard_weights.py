"""`scripts.windows_suite_weights` weighs each Windows suite file from whole CI runs only: the
weights add up every report given, so a run with a shard left out, a report given twice or
another lane's report would skew the split the runners use."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import windows_suite_weights as weights_script
from scripts.windows_suite_weights import file_of_class, run_seconds, suite_files, suite_weights

FILES = {"tests/test_alpha.py", "tests/test_beta.py", "tests/contracts/test_gamma.py"}


@pytest.fixture
def backend(tmp_path: Path) -> Path:
    root = tmp_path / "backend"
    for name in [*FILES, "tests/test_windows_engine.py"]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("")
    return root


def _report(directory: Path, cases: list[tuple[str, str, float | str]]) -> None:
    directory.mkdir(parents=True)
    rows = "".join(f'<testcase classname="{classname}" name="{name}" time="{seconds}"/>'
                   for classname, name, seconds in cases)
    (directory / "pytest.xml").write_text(f'<testsuites><testsuite name="pytest">{rows}</testsuite></testsuites>')


def _run(root: Path, scale: float = 1.0) -> Path:
    """One CI run, two suite shards, as `gh run download` lays them out."""
    _report(root / "windows-test-results-suite-1", [
        ("tests.test_alpha", "test_one", 2.0 * scale),
        ("tests.test_alpha.TestNested", "test_two", 1.0 * scale),
    ])
    _report(root / "windows-test-results-suite-2", [
        ("tests.test_beta", "test_one[a]", 0.5 * scale),
        ("tests.test_beta", "test_one[b]", 0.5 * scale),
        ("tests.contracts.test_gamma", "test_one", 4.0 * scale),
    ])
    return root


def test_a_class_name_is_traced_to_its_file_through_folders_and_classes(backend):
    assert file_of_class("tests.contracts.test_gamma", backend) == "tests/contracts/test_gamma.py"
    assert file_of_class("tests.test_alpha.TestNested", backend) == "tests/test_alpha.py"
    assert file_of_class("tests.test_gone", backend) is None


def test_whole_runs_give_each_file_its_median_seconds(backend, tmp_path):
    runs = [_run(tmp_path / "fast", 1.0), _run(tmp_path / "slow", 3.0), _run(tmp_path / "middle", 2.0)]
    weights, faults = suite_weights(runs, backend, FILES)
    assert faults == []
    assert weights == {"tests/contracts/test_gamma.py": 8.0, "tests/test_alpha.py": 6.0, "tests/test_beta.py": 2.0}


def test_a_run_missing_a_shard_report_is_refused(backend, tmp_path):
    run = _run(tmp_path / "run")
    (run / "windows-test-results-suite-2" / "pytest.xml").unlink()
    weights, faults = suite_weights([run], backend, FILES)
    assert weights == {}
    assert faults == [f"{run}: no report times these suite files: tests/contracts/test_gamma.py, tests/test_beta.py"]


def test_a_report_given_twice_or_two_runs_in_one_folder_are_refused(backend, tmp_path):
    run = _run(tmp_path / "run")
    _report(run / "again", [("tests.test_beta", "test_one[b]", 0.5)])
    _, faults = suite_weights([run], backend, FILES)
    assert faults == [f"{run}: more than one report times these files: tests/test_beta.py"]


def test_another_lanes_report_or_an_unknown_test_is_refused(backend, tmp_path):
    run = _run(tmp_path / "run")
    _report(run / "windows-test-results-engine", [("tests.test_windows_engine", "test_one", 9.0),
                                                  ("tests.test_renamed", "test_one", 1.0)])
    _, faults = run_seconds(run, backend, FILES)
    assert faults == [f"{run}: these files are outside the suite lane: tests/test_windows_engine.py",
                      f"{run}: no test file matches these class names: tests.test_renamed"]


@pytest.mark.parametrize("time", ["nan", "inf", "-1.5", "slow"])
def test_a_time_that_is_not_a_finite_count_of_seconds_is_refused(backend, tmp_path, time):
    run = _run(tmp_path / "run")
    _report(run / "windows-test-results-suite-3", [("tests.test_alpha", "test_three", time)])
    weights, faults = suite_weights([run], backend, FILES)
    assert weights == {}
    assert faults == [f"{run}: a test in these files has a time that is not a finite count of seconds: tests/test_alpha.py"]


def test_finite_times_whose_sum_overflows_are_refused_even_when_the_median_would_hide_it(backend, tmp_path):
    runs = [_run(tmp_path / "fast", 1.0), _run(tmp_path / "middle", 2.0), _run(tmp_path / "huge")]
    _report(runs[2] / "windows-test-results-suite-3", [("tests.test_alpha", "test_three", 1e308),
                                                       ("tests.test_alpha", "test_four", 1e308)])
    weights, faults = suite_weights(runs, backend, FILES)
    assert weights == {}
    assert faults == [
        f"{runs[2]}: a test in these files has a time that is not a finite count of seconds: tests/test_alpha.py"]


def test_no_run_or_an_empty_folder_writes_nothing(backend, tmp_path):
    assert suite_weights([], backend, FILES) == ({}, ["give at least one run"])
    empty = tmp_path / "empty"
    empty.mkdir()
    _, faults = suite_weights([empty], backend, FILES)
    assert faults[0] == f"{empty}: holds no pytest.xml"


def test_a_refused_run_leaves_the_weights_file_as_it_was(backend, tmp_path, monkeypatch, capsys):
    weights_file = tmp_path / "weights.json"
    weights_file.write_text('{"tests/test_alpha.py": 1.0}\n')
    monkeypatch.setattr(weights_script, "BACKEND", backend)
    monkeypatch.setattr(weights_script, "WEIGHTS", weights_file)
    monkeypatch.setattr(weights_script, "suite_files", lambda: FILES)
    run = _run(tmp_path / "run")
    (run / "windows-test-results-suite-1" / "pytest.xml").unlink()
    assert weights_script.main([str(run)]) == 1
    assert "no report times these suite files: tests/test_alpha.py" in capsys.readouterr().err
    assert weights_file.read_text() == '{"tests/test_alpha.py": 1.0}\n'
    assert weights_script.main([str(_run(tmp_path / "whole"))]) == 0
    assert json.loads(weights_file.read_text()) == {
        "tests/contracts/test_gamma.py": 4.0, "tests/test_alpha.py": 3.0, "tests/test_beta.py": 1.0}


def test_the_suite_is_the_backend_tests_the_other_windows_lanes_leave():
    files = suite_files()
    assert "tests/test_suite_shard_weights.py" in files
    assert any(name.startswith("tests/contracts/") for name in files)
    assert not any(Path(name).name.startswith(("test_windows_", "test_supervisor_")) for name in files)
    assert "tests/test_skip_policy.py" not in files
