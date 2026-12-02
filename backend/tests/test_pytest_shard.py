"""`--shard INDEX/TOTAL` splits a run by test file, and the shards together run the
whole selection exactly once: CI runs the suite as two shards and merges nothing, so
a test that falls to no shard, or to both, would go unseen or run twice."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("backend_root_conftest_shard", BACKEND / "conftest.py")
assert spec and spec.loader
root_conftest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(root_conftest)

FILES = [f"test_{name}.py" for name in ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta")]


@pytest.mark.parametrize("total", [1, 2, 3, 4])
def test_every_file_falls_to_one_shard_in_range_and_the_shards_share_the_files(total):
    paths = [f"tests/test_module_{n}.py" for n in range(400)]
    shards = Counter(root_conftest.shard_of(path, total) for path in paths)
    assert set(shards) == set(range(1, total + 1))
    # No shard carries much more than its share.
    assert max(shards.values()) < 1.25 * len(paths) / total


def test_a_file_keeps_its_shard_from_one_process_to_the_next():
    """Python's own `hash()` of a string changes per process; xdist workers and the
    two CI runners are separate processes and must all agree."""
    probe = "import sys; sys.path.insert(0, sys.argv[1]); import conftest; print(conftest.shard_of('tests/test_alpha.py', 7))"
    seen = {
        subprocess.run(
            [sys.executable, "-c", probe, str(BACKEND)],
            env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, timeout=60, check=True,
        ).stdout.strip()
        for seed in ("1", "2", "3")
    }
    assert seen == {str(root_conftest.shard_of("tests/test_alpha.py", 7))}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A throwaway project with the real root conftest and a few test files, each
    test marked `odd` or not, so a run is quick and touches nothing of the suite."""
    shutil.copy(BACKEND / "conftest.py", tmp_path / "conftest.py")
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    odd: an odd-numbered test\n")
    tests = tmp_path / "tests"
    tests.mkdir()
    for name in FILES:
        (tests / name).write_text(
            "import pytest\n"
            + "".join(
                ("@pytest.mark.odd\n" if n % 2 else "") + f"def test_{n}():\n    pass\n"
                for n in range(3)
            )
        )
    return tmp_path


def _run(project: Path, *args: str) -> tuple[subprocess.CompletedProcess[str], set[str]]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    report = project / f"report-{len(list(project.glob('report-*')))}.xml"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", f"--junitxml={report}", *args],
        cwd=project, env=env, capture_output=True, text=True, timeout=120,
    )
    ran = set()
    if report.exists():
        for case in ET.parse(report).iter("testcase"):
            ran.add(f"{case.get('classname').replace('.', '/')}.py::{case.get('name')}")
    return done, ran


@pytest.mark.parametrize("workers", ["0", "2"])
def test_the_shards_run_the_whole_selection_once_with_every_file_whole(project, workers):
    whole, everything = _run(project, "-n", workers)
    assert whole.returncode == 0, whole.stdout + whole.stderr
    assert len(everything) == 3 * len(FILES)

    shards = {}
    for index in (1, 2, 3):
        done, ran = _run(project, "-n", workers, f"--shard={index}/3")
        # Under xdist a worker that cut a different shard fails collection outright.
        assert done.returncode == 0, done.stdout + done.stderr
        shards[index] = ran

    assert set().union(*shards.values()) == everything
    assert sum(len(ran) for ran in shards.values()) == len(everything)
    assert sum(1 for ran in shards.values() if ran) >= 2
    for index, ran in shards.items():
        files = {nodeid.split("::")[0] for nodeid in ran}
        assert all(root_conftest.shard_of(path, 3) == index for path in files)
        # A file is run whole by its shard, never part here and part there.
        assert all(sum(nodeid.startswith(path + "::") for nodeid in ran) == 3 for path in files)


def test_a_shard_of_a_marker_selection_is_that_shard_of_the_selection(project):
    """CI shards the `-m repo_wide` run too: each shard runs its own files' marked tests."""
    _, marked = _run(project, "-n", "0", "-m", "odd")
    first = _run(project, "-n", "0", "-m", "odd", "--shard=1/2")[1]
    second = _run(project, "-n", "0", "-m", "odd", "--shard=2/2")[1]
    assert marked and first | second == marked
    assert not first & second
    assert all(nodeid.endswith("::test_1") for nodeid in marked)


@pytest.mark.parametrize("workers", ["0", "2"])
def test_a_shard_with_none_of_the_selection_passes_and_an_empty_selection_does_not(project, workers):
    """A narrow selection can leave a shard nothing to run, and CI fails a step on
    pytest's "no tests collected"; a selection that is empty before the cut is a
    mistake either way and keeps that status."""
    target = "tests/test_alpha.py"
    owner = root_conftest.shard_of(target, 2)
    for index in (1, 2):
        done, ran = _run(project, "-n", workers, f"--shard={index}/2", target)
        assert done.returncode == 0, done.stdout + done.stderr
        assert len(ran) == (3 if index == owner else 0)
    done, ran = _run(project, "-n", workers, "-m", "not odd and odd", f"--shard={owner}/2")
    assert done.returncode == 5, done.stdout + done.stderr
    assert not ran


def test_weighted_shards_put_each_file_heaviest_first_on_the_lightest_shard_whatever_the_order():
    seconds = {"tests/test_a.py": 9, "tests/test_b.py": 5, "tests/test_c.py": 4, "tests/test_d.py": 3, "tests/test_e.py": 3}
    placed = root_conftest.weighted_shards(seconds, 2)
    assert placed == {"tests/test_a.py": 1, "tests/test_b.py": 2, "tests/test_c.py": 2,
                      "tests/test_d.py": 1, "tests/test_e.py": 2}
    assert root_conftest.weighted_shards(dict(reversed(seconds.items())), 2) == placed
    loads = [sum(value for name, value in seconds.items() if placed[name] == shard) for shard in (1, 2)]
    assert loads == [12, 12]


@pytest.mark.parametrize("workers", ["0", "2"])
def test_weights_place_the_files_they_name_and_the_rest_keep_their_hash(project, workers):
    """A heavy file alone fills its shard, the light ones it names fill the other, and a file the
    weights do not name goes where its path hash sends it; together the shards still run all once."""
    named = [f"tests/{name}" for name in FILES[:6]]
    weights = {named[0]: 100.0, **{name: 1.0 for name in named[1:]}}
    (project / "weights.json").write_text(json.dumps(weights))
    _, everything = _run(project, "-n", workers)
    shards = {}
    for index in (1, 2):
        done, ran = _run(project, "-n", workers, f"--shard={index}/2", "--shard-weights=weights.json")
        assert done.returncode == 0, done.stdout + done.stderr
        shards[index] = {nodeid.split("::")[0] for nodeid in ran}
    assert set().union(*shards.values()) == {nodeid.split("::")[0] for nodeid in everything}
    assert not shards[1] & shards[2]
    unnamed = {f"tests/{name}" for name in FILES[6:]}
    assert shards[1] - unnamed == {named[0]}
    assert shards[2] - unnamed == set(named[1:])
    for path in unnamed:
        assert path in shards[root_conftest.shard_of(path, 2)]


@pytest.mark.parametrize(("args", "said"), [
    (["--shard-weights=weights.json"], "--shard-weights places files only with --shard"),
    (["--shard=1/2", "--shard-weights=missing.json"], "--shard-weights cannot read missing.json"),
    (["--shard=1/2", "--shard-weights=weights.json"], "--shard-weights takes a JSON object of test file to seconds"),
])
def test_unusable_weights_are_refused_before_anything_runs(project, args, said):
    (project / "weights.json").write_text(json.dumps({"tests/test_alpha.py": "slow"}))
    done, ran = _run(project, "-n", "0", *args)
    assert done.returncode == 4, done.stdout + done.stderr
    assert said in done.stderr
    assert not ran


@pytest.mark.parametrize("text", ['{"tests/test_alpha.py": 1e309}', '{"tests/test_alpha.py": NaN}',
                                  '{"tests/test_alpha.py": -1}', '{"tests/test_alpha.py": true}', '["tests/test_alpha.py"]'])
def test_weights_that_are_not_finite_seconds_are_refused(tmp_path, text):
    weights = tmp_path / "weights.json"
    weights.write_text(text)
    with pytest.raises(pytest.UsageError, match="takes a JSON object of test file to seconds"):
        root_conftest._shard_weights(str(weights))


def test_whole_and_fractional_seconds_and_zero_are_weights(tmp_path):
    weights = tmp_path / "weights.json"
    weights.write_text('{"tests/test_alpha.py": 0, "tests/test_beta.py": 2.5, "tests/test_gamma.py": 7}')
    assert root_conftest._shard_weights(str(weights)) == {
        "tests/test_alpha.py": 0, "tests/test_beta.py": 2.5, "tests/test_gamma.py": 7}


@pytest.mark.parametrize("value", ["0/2", "3/2", "2", "a/b", "1/0", "/2"])
def test_a_shard_outside_its_count_is_refused_before_anything_runs(project, value):
    done, ran = _run(project, "-n", "0", f"--shard={value}")
    assert done.returncode == 4, done.stdout + done.stderr
    assert "--shard takes INDEX/TOTAL" in done.stderr
    assert not ran
