"""One process reads each dataset from one folder, and a fingerprint names a file, not its place.

- **One root.** `ROLEBAND_DATASET_DIR` moves every reader at once: the levels
  built at import, the benefits and the fingerprints. A folder that cannot
  answer for every dataset is refused, never filled in from the shipped copy.
- **A check of another copy stays its own.** `datasets.reading` is seen by the
  thread that asked, so a check beside a running reader never feeds it.
- **The same data is the same fingerprint** in any folder and on any platform,
  so taking a copy with the shipped bytes re-derives nothing.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from tracker.enrich.builtin_pay import BUILD_SOURCES, build_fingerprint
from tracker.enrich.inventory import CLASSIFIER_SOURCES, classifier_fingerprint
from tracker.levels import atlas
from tracker.platform import datasets
from tracker.platform.datasets import DATASET_DIR_ENV, DataFile
from tracker.platform.source_fingerprint import source_fingerprint
from tracker.plugins.reestimate import ESTIMATE_SOURCES, builtin_fingerprint
from tracker.profiles import benefits_builtin

BACKEND = Path(__file__).resolve().parents[1]
TRACKER = BACKEND / "tracker"


@pytest.fixture
def root(tmp_path) -> Path:
    """Today's data, laid out as the data repository is."""
    out = tmp_path / "data"
    for name, folder in datasets.SHIPPED.items():
        shutil.copytree(folder, out / name)
    return out


_ASK = """
import json
from tracker.enrich.builtin_pay import build_fingerprint
from tracker.enrich.inventory import classifier_fingerprint
from tracker.levels.companies import COMPANIES
from tracker.plugins.reestimate import builtin_fingerprint
from tracker.profiles.benefits_builtin import builtin_cells
rung = next(r for l in COMPANIES["google"].ladders for r in l.rungs if r.code == "L5")
print(json.dumps({
    "google L5": rung.seed_median_usd,
    "lyft benefits": len(builtin_cells("lyft")),
    "fingerprints": [classifier_fingerprint(), build_fingerprint(), builtin_fingerprint()],
}))
"""


def _ask(root: Path | str | None) -> subprocess.CompletedProcess[str]:
    """What a process started on `root` reads: levels are built at import, so
    only a new process can show the root reaching them."""
    env = {k: v for k, v in os.environ.items() if k != DATASET_DIR_ENV}
    if root is not None:
        env[DATASET_DIR_ENV] = str(root)
    return subprocess.run([sys.executable, "-c", _ASK], cwd=BACKEND, env=env, capture_output=True,  # noqa: S603
                          text=True, encoding="utf-8", timeout=120)


def _answer(root: Path | None) -> dict:
    result = _ask(root)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.splitlines()[-1])


# --------------------------------------------------------------------------- #
# One root
# --------------------------------------------------------------------------- #


def test_a_process_reads_everything_from_the_folder_it_was_started_on(root):
    shipped = _answer(None)
    assert _answer(root) == shipped, "the same bytes elsewhere read, and fingerprint, the same"

    rungs = root / "atlas" / "rungs.csv"
    text = rungs.read_text(encoding="utf-8")
    old = f"google,company,L5,senior,,,false,{shipped['google L5']},"
    assert text.count(old) == 1
    rungs.write_text(text.replace(old, "google,company,L5,senior,,,false,123456,"), encoding="utf-8", newline="")
    observations = root / "benefits" / "observations.jsonl"
    kept = [line for line in observations.read_text(encoding="utf-8").splitlines(keepends=True)
            if json.loads(line)["company"] != "lyft"]
    observations.write_text("".join(kept), encoding="utf-8", newline="")

    changed = _answer(root)
    assert shipped["lyft benefits"] > 0
    assert (changed["google L5"], changed["lyft benefits"]) == (123456, 0)
    moved = [a != b for a, b in zip(changed["fingerprints"], shipped["fingerprints"], strict=True)]
    assert moved == [True, True, True], "a rung is read by the levels, our pay and the estimate"


def test_a_folder_without_every_dataset_is_refused(root):
    shutil.rmtree(root / "benefits")
    result = _ask(root)
    assert result.returncode != 0
    assert "DatasetRootError" in result.stderr and "has no benefits/" in result.stderr


def test_a_relative_folder_is_refused():
    result = _ask("data")
    assert result.returncode != 0
    assert f"{DATASET_DIR_ENV} must be absolute: data" in result.stderr


def test_the_suite_reads_the_shipped_copy_whatever_its_shell_says(tmp_path):
    """The guard is the rootdir conftest's, which each run and worker loads
    before the first test module."""
    shutil.copy2(BACKEND / "conftest.py", tmp_path / "conftest.py")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_env.py").write_text(
        f"import os\nSEEN = os.environ.get({DATASET_DIR_ENV!r})\n\ndef test_it():\n    assert SEEN is None\n",
        encoding="utf-8")
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=tmp_path,  # noqa: S603
                            env={**os.environ, DATASET_DIR_ENV: str(tmp_path)}, capture_output=True, text=True,
                            timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


# --------------------------------------------------------------------------- #
# Reading another copy
# --------------------------------------------------------------------------- #


def test_another_thread_keeps_the_process_s_own_folder(root):
    shipped = datasets.folder("atlas")
    seen: list[Path] = []
    with datasets.reading("atlas", root / "atlas"):
        assert atlas.RUNGS.path == root / "atlas" / "rungs.csv"
        assert datasets.folder("benefits") == datasets.SHIPPED["benefits"], "only the named dataset moves"
        thread = threading.Thread(target=lambda: seen.append(datasets.folder("atlas")))
        thread.start()
        thread.join()
    assert seen == [shipped]
    assert datasets.folder("atlas") == shipped


def test_what_a_check_reads_is_never_kept_for_the_app(root):
    """The check reads each file first, before the app has: a result kept for
    the process, not the folder, would answer from the copy after the block."""
    observations = root / "benefits" / "observations.jsonl"
    observations.write_text("", encoding="utf-8")
    taxonomy = root / "benefits" / "taxonomy.json"
    raw = json.loads(taxonomy.read_text(encoding="utf-8"))
    raw["benefit_types"][0]["aliases"] = ["Moon base"]
    taxonomy.write_text(json.dumps(raw), encoding="utf-8")
    (root / "atlas" / "level_base.csv").write_text(",".join(atlas.LEVEL_BASE.columns) + "\n", encoding="utf-8")
    for kept in (benefits_builtin._cells, benefits_builtin._taxonomy, atlas._level_base):
        kept.cache_clear()

    with datasets.reading("benefits", root / "benefits"), datasets.reading("atlas", root / "atlas"):
        assert benefits_builtin.builtin_cells("lyft") == ()
        assert benefits_builtin.classify("moon base") == raw["benefit_types"][0]["id"]
        assert atlas.load_level_base() == {}
    assert benefits_builtin.builtin_cells("lyft")
    assert benefits_builtin.classify("moon base") is None
    assert atlas.load_level_base()


def test_a_failed_read_gives_the_folder_back(root):
    with pytest.raises(RuntimeError), datasets.reading("atlas", root / "atlas"):
        raise RuntimeError
    assert datasets.folder("atlas") == datasets.SHIPPED["atlas"]


def test_a_dataset_the_app_does_not_have_cannot_be_read(root):
    with pytest.raises(KeyError), datasets.reading("atlsa", root / "atlas"):
        pass


# --------------------------------------------------------------------------- #
# Fingerprints
# --------------------------------------------------------------------------- #


def test_a_fingerprint_names_code_by_slashes_and_data_by_dataset(tmp_path):
    """Spelled out, so a platform's own separator or a folder's own path in it
    fails here on that platform."""
    package = tmp_path / "package"
    (package / "enrich" / "deep").mkdir(parents=True)
    (package / "enrich" / "__pycache__").mkdir()
    # `B` sorts before `a` by name; Windows would order the paths the other way.
    files = {"enrich/B.py": b"b", "enrich/a.py": b"a", "enrich/deep/c.json": b"{}"}
    for name, content in {**files, "enrich/notes.txt": b"x", "enrich/__pycache__/a.py": b"x"}.items():
        (package / name).write_bytes(content)
    (tmp_path / "atlas").mkdir()
    (tmp_path / "atlas" / "rungs.csv").write_bytes(b"code\n")

    expected = hashlib.sha256(b"seed")
    for name, content in {**files, "dataset:atlas/rungs.csv": b"code\n"}.items():
        expected.update(f"\n{name}\n{len(content)}\n".encode() + content)
    with datasets.reading("atlas", tmp_path / "atlas"):
        found = source_fingerprint(("enrich", DataFile("atlas", "rungs.csv")), package, seed="seed")
    assert found == expected.hexdigest()


@pytest.mark.parametrize("source", ["levels/gone.py", DataFile("atlas", "gone.csv")])
def test_a_source_that_does_not_exist_is_an_error(source):
    with pytest.raises(FileNotFoundError):
        source_fingerprint((source,), TRACKER)


def _package_paths(source: str) -> list[str]:
    """String constants in a module that name a dataset file by its place in the package."""
    places = tuple(f"{folder.relative_to(TRACKER).as_posix()}/" for folder in datasets.SHIPPED.values())
    return [node.value for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(places)]


def test_no_module_names_a_dataset_file_by_its_place_in_the_package():
    """A path in the package is the shipped copy's, so a list that names one
    would hash or read it whatever data the process is on."""
    assert _package_paths('X_SOURCES = ("levels/pay.py", "levels/atlas/rungs.csv")') == ["levels/atlas/rungs.csv"]
    found = {path.relative_to(TRACKER).as_posix(): names for path in sorted(TRACKER.rglob("*.py"))
             if (names := _package_paths(path.read_text(encoding="utf-8")))}
    assert found == {}


@pytest.mark.parametrize("sources", [CLASSIFIER_SOURCES, BUILD_SOURCES, ESTIMATE_SOURCES],
                         ids=["classifier", "our pay", "estimate"])
def test_no_folder_of_code_brings_a_dataset_in_with_it(sources):
    folders = [TRACKER / s for s in sources if isinstance(s, str) and (TRACKER / s).is_dir()]
    assert [(f, d) for f in folders for d in datasets.SHIPPED.values() if d.is_relative_to(f)] == []


def test_the_three_fingerprints_are_told_apart():
    assert len({classifier_fingerprint(), build_fingerprint(), builtin_fingerprint()}) == 3
