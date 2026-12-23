"""The backend is type-checked by default, and the exceptions only get fewer.

`[tool.mypy]` checks every module under `tracker/` but the ones its `exclude`
names: those that do not pass yet. mypy follows imports by default, so checking
one module would report the errors of the excluded ones it imports;
`follow_imports = silent` keeps the report to the checked set.

Five claims, because the first one alone can pass for the wrong reason:

1. the checked set type-checks clean;
2. it is every module but the excluded ones, so a new module is in it;
3. nothing in it was made green by muting rather than fixing;
4. the excluded list may shrink and may not grow;
5. it is clean for every platform the app runs on, not only the one it runs on now.

Never add `ignore_errors` or widen a return to `Any` to get this green. Muting
is the one change that looks identical to fixing from outside.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
_PYPROJECT = _BACKEND / "pyproject.toml"

#: The modules `exclude` names, the same list twice: a module added to `exclude`
#: fails by name, and one whose types are fixed leaves both, so it cannot slip
#: back in.
NOT_YET: frozenset[str] = frozenset(
    {
        "tracker/analytics/comp_package.py",
        "tracker/analytics/comp_stats.py",
        "tracker/analytics/demand.py",
        "tracker/analytics/pay_table.py",
        "tracker/analytics/stock_trajectory.py",
        "tracker/api/routers/intelligence.py",
        "tracker/api/routers/jobs.py",
        "tracker/api/routers/lineage.py",
        "tracker/api/routers/notifications.py",
        "tracker/api/routers/offers.py",
        "tracker/api/routers/ops.py",
        "tracker/api/routers/plugins.py",
        "tracker/api/routers/profile.py",
        "tracker/api/routers/settings.py",
        "tracker/api/routers/statistics.py",
        "tracker/api/serializers/jobs.py",
        "tracker/cloud_llm/client.py",
        "tracker/connectors/detail/__init__.py",
        "tracker/connectors/detail/apple.py",
        "tracker/connectors/detail/ashby.py",
        "tracker/connectors/detail/base.py",
        "tracker/connectors/detail/netflix.py",
        "tracker/connectors/extract/payload.py",
        "tracker/connectors/recipes/compiler.py",
        "tracker/connectors/recipes/runner.py",
        "tracker/connectors/recipes/transforms.py",
        "tracker/connectors/sdk/context.py",
        "tracker/db/inventory_store.py",
        "tracker/db/models.py",
        "tracker/db/queries/companies.py",
        "tracker/db/queries/jobs.py",
        "tracker/db/queries/runs.py",
        "tracker/db/queries/scope.py",
        "tracker/db/queries/skills.py",
        "tracker/db/recipe_store.py",
        "tracker/db/repo.py",
        "tracker/enrich/classify.py",
        "tracker/enrich/enricher.py",
        "tracker/intelligence/apple_fm.py",
        "tracker/intelligence/duplicate_review.py",
        "tracker/intelligence/extract.py",
        "tracker/intelligence/providers/cloud.py",
        "tracker/intelligence/providers/local.py",
        "tracker/intelligence/relevance_review.py",
        "tracker/intelligence/schema.py",
        "tracker/intelligence/structured.py",
        "tracker/intelligence/telemetry.py",
        "tracker/intelligence/truncate.py",
        "tracker/intelligence_runtime/disclosed_comp.py",
        "tracker/intelligence_runtime/routing.py",
        "tracker/intelligence_runtime/selftest.py",
        "tracker/lineage/backfill.py",
        "tracker/lineage/counts.py",
        "tracker/lineage/detect.py",
        "tracker/lineage/review.py",
        "tracker/lineage/twins.py",
        "tracker/local_llm/client.py",
        "tracker/notifications/pursuit_due.py",
        "tracker/notifications/store.py",
        "tracker/platform/drift.py",
        "tracker/platform/embedded_db.py",
        "tracker/platform/filelock.py",
        "tracker/platform/http.py",
        "tracker/platform/locks.py",
        "tracker/platform/util.py",
        "tracker/profiles/store.py",
        "tracker/scope/catalog.py",
        "tracker/scope/promotion.py",
        "tracker/search/best_match.py",
        "tracker/search/fit.py",
        "tracker/search/retrieval.py",
        "tracker/semantic/backfill.py",
        "tracker/semantic/embed.py",
        "tracker/semantic/encoder.py",
        "tracker/settings_store.py",
        "tracker/skills/analytics.py",
        "tracker/skills/backfill.py",
        "tracker/skills/catalog.py",
        "tracker/skills/extract.py",
        "tracker/skills/sync.py",
        "tracker/workflows/backfill_disclosed_comp.py",
        "tracker/workflows/collection.py",
        "tracker/workflows/directory_sweep.py",
        "tracker/workflows/discover_roles.py",
        "tracker/workflows/pipeline.py",
        "tracker/workflows/posting_pages.py",
        "tracker/workflows/profile_inference_pass.py",
        "tracker/workflows/relevance_pass.py",
        "tracker/workflows/run_persistence.py",
        "tracker/workflows/scheduler.py",
        "tracker/workflows/tuning_pass.py",
        "tracker/workflows/watchdog.py",
    }
)


#: Every platform the app runs on. mypy checks one at a time: the host's, unless
#: `--platform` names another. Code behind a gate for a platform it is not
#: checking is unreachable, which means read and not checked.
_PLATFORMS: tuple[str, ...] = ("win32", "darwin", "linux")

#: The platforms the run on this machine says nothing about.
_ELSEWHERE: tuple[str, ...] = tuple(p for p in _PLATFORMS if p != sys.platform)


def _config() -> dict:
    return tomllib.loads(_PYPROJECT.read_text())["tool"]["mypy"]


def _excluded() -> list[str]:
    """The paths `exclude` names: each pattern is one literal path, anchored."""
    return [pattern.removeprefix("^").removesuffix("$").replace("\\.", ".") for pattern in _config()["exclude"]]


def _to_check() -> set[str]:
    """Every module on disk under `files`, less the excluded ones."""
    found: set[str] = set()
    for entry in _config()["files"]:
        path = _BACKEND / entry
        modules = [path] if path.is_file() else path.rglob("*.py")
        found |= {module.relative_to(_BACKEND, walk_up=True).as_posix() for module in modules}
    return found - set(_excluded())


def _checked(run: subprocess.CompletedProcess) -> int:
    assert "no issues found in" in run.stdout, run.stdout[-2000:]
    return int(run.stdout.split("no issues found in")[1].split()[0])


def _run_mypy(*args: str, cwd: Path = _BACKEND) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "mypy", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def _platform_cache(platform: str) -> Path:
    """A cache directory of its own, per platform.

    mypy keys a cache to the options that wrote it, so a host run and a platform
    run sharing one directory invalidate each other and both pay the cold cost
    every time. `.mypy_cache` is ignored, children included.
    """

    return _BACKEND / ".mypy_cache" / f"platform-{platform}"


# --------------------------------------------------------------------------- #
# 1-2. It passes, and it checked something
# --------------------------------------------------------------------------- #


def test_the_checked_set_type_checks_clean():
    run = _run_mypy()
    assert run.returncode == 0, (
        "the type check does not pass:\n"
        + (run.stdout or run.stderr)[-3000:]
        + "\n\nFix the types. Do not add `ignore_errors` or return `Any` — a test below "
        "fails on both, because muting looks identical to fixing from outside."
    )


def test_it_checked_every_module_but_the_excluded_ones():
    """A config naming nothing reports success just as loudly, and one that
    lists modules by hand misses the next one written.

    mypy prints how many files it checked: as many as are on disk, less the
    excluded ones, so a new module is checked without being named anywhere.
    """

    to_check = _to_check()
    assert _checked(_run_mypy()) == len(to_check)
    assert "tracker/schema.py" in to_check


def test_mypy_reports_a_planted_error(tmp_path):
    """The control: the runner is wired up and would fail if there were a fault.

    Without this, every assertion above is satisfied by a mypy that cannot run —
    a missing plugin, a bad interpreter, an exit code nobody reads.
    """

    planted = tmp_path / "planted.py"
    planted.write_text("def f() -> int:\n    return 'not an int'\n")
    run = _run_mypy("--follow-imports=silent", "--no-incremental", str(planted), cwd=tmp_path)
    assert run.returncode != 0, f"mypy accepted a str returned from `-> int`: {run.stdout}"
    assert "return-value" in run.stdout or "Incompatible return" in run.stdout, run.stdout[-1000:]


# --------------------------------------------------------------------------- #
# 3. Green by fixing, not by muting
# --------------------------------------------------------------------------- #


def test_no_blanket_ignore_errors_on_our_own_modules():
    config = _config()
    assert "ignore_errors" not in config, (
        "`ignore_errors` at the top of [tool.mypy] mutes the whole check. A module that "
        "cannot pass is named in `exclude`, where it is at least visible."
    )
    muted = [
        module
        for override in config.get("overrides", [])
        if override.get("ignore_errors")
        for module in (
            override["module"] if isinstance(override["module"], list) else [override["module"]]
        )
        if module.startswith("tracker")
    ]
    assert not muted, (
        f"these of our own modules are muted with `ignore_errors`: {muted}. An override may "
        "silence a third-party package that ships no stubs; it may not silence us."
    )


def test_overrides_only_silence_third_party_imports():
    """`ignore_missing_imports` is for packages without stubs, not for our code."""

    stray = [
        module
        for override in _config().get("overrides", [])
        if override.get("ignore_missing_imports")
        for module in (
            override["module"] if isinstance(override["module"], list) else [override["module"]]
        )
        if module.startswith("tracker")
    ]
    assert not stray, f"`ignore_missing_imports` names our own modules: {stray}"


# --------------------------------------------------------------------------- #
# 4. The excluded list may shrink and may not grow
# --------------------------------------------------------------------------- #


def test_no_module_joins_the_excluded_ones():
    added = sorted(set(_excluded()) - NOT_YET)
    assert not added, (
        f"these modules left the type check: {added}. Fix their types instead; if an "
        "excluded module was moved or split, name its new path in NOT_YET in the same change."
    )
    fixed = sorted(NOT_YET - set(_excluded()))
    assert not fixed, f"these modules are checked now: {fixed}. Take them out of NOT_YET too."


def test_each_exclusion_is_one_module_that_exists():
    """A pattern that matches a folder, or part of a name, would take modules
    nobody named out of the check."""

    for pattern, path in zip(_config()["exclude"], _excluded(), strict=True):
        assert pattern == "^" + path.replace(".", "\\.") + "$", f"{pattern} is not one literal path"
        assert (_BACKEND / path).is_file(), f"`exclude` names {path}, which is not there: take its line out"


def test_the_whole_app_is_checked_and_every_named_path_exists():
    files = _config()["files"]
    assert "tracker" in files
    missing = sorted(p for p in files if not (_BACKEND / p).exists())
    assert not missing, f"[tool.mypy] files names paths that do not exist: {missing}"


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("follow_imports", "silent"),
        # Any version, as long as one is named.
        ("python_version", None),
        ("check_untyped_defs", True),
        ("disallow_incomplete_defs", True),
        ("warn_unused_ignores", True),
    ],
)
def test_the_settings_the_check_depends_on_are_pinned(setting, value):
    """`follow_imports = silent` is load-bearing, not tidiness.

    Dropping it fails with the errors of every excluded module a checked one
    imports.

    The completeness flags fail quietly the other way: without them a
    parameter left unannotated is `Any`, and so is everything its body does
    with it, and a function with no annotations at all is not checked.
    """

    configured = _config().get(setting)
    if value is None:
        assert configured is not None, f"[tool.mypy] names no {setting}"
    else:
        assert configured == value, f"[tool.mypy] {setting} is {configured!r}, not {value!r}"


# --------------------------------------------------------------------------- #
# 5. Clean for every platform, not only the one this runs on
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("platform", _ELSEWHERE)
def test_the_checked_set_type_checks_clean_for_every_platform(platform):
    """A body gated to another platform is unreachable here, so nothing checks it.

    The Windows modules in the set open with `if sys.platform != "win32": raise
    ImportError(...)`. Off Windows mypy reads them, checks nothing inside, and
    still counts them among the files it checked, so every claim above holds
    while a half-annotated def sits in a body no run has looked at and the error
    waits for the Windows lane.

    An annotation is resolved even where the code around it is unreachable, so a
    name belonging to one platform cannot appear in one: `ctypes.WinDLL` is not a
    name off Windows, while its base class `ctypes.CDLL` is a name everywhere.
    """

    run = _run_mypy(f"--platform={platform}", f"--cache-dir={_platform_cache(platform)}")
    assert run.returncode == 0, (
        f"the type check does not pass for {platform}:\n"
        + (run.stdout or run.stderr)[-3000:]
        + f"\n\nAnnotate the gated code for {platform} as well. An annotation that names a "
        "type only that platform has fails everywhere else, so name one every platform "
        "has: `ctypes.CDLL` where the value is a `ctypes.WinDLL`."
    )
    assert _checked(run) == len(_to_check()), f"the run for {platform} did not read every module"


def test_a_gate_hides_a_fault_the_platform_run_finds(tmp_path):
    """The control: the gate really does hide a fault, and `--platform` really finds it.

    Without this, the runs above are satisfied by a flag mypy ignores, or by a
    gate it stopped reading as a platform test, and they would pass on a set
    nothing had checked.
    """

    elsewhere = _ELSEWHERE[0]
    planted = tmp_path / "gated.py"
    planted.write_text(
        "import sys\n\n"
        f'if sys.platform != "{elsewhere}":\n'
        '    raise ImportError("another platform only")\n\n\n'
        "def gone(handle, timeout: int) -> bool:\n"
        "    return bool(handle) and timeout > 0\n"
    )
    flags = ("--follow-imports=silent", "--no-incremental", "--disallow-incomplete-defs")

    here = _run_mypy(*flags, str(planted), cwd=tmp_path)
    assert here.returncode == 0, (
        "mypy reported a fault in a body this platform cannot reach, so the gate hides "
        f"nothing and the runs above prove nothing: {here.stdout}"
    )

    there = _run_mypy(*flags, f"--platform={elsewhere}", str(planted), cwd=tmp_path)
    assert there.returncode != 0, (
        f"`--platform={elsewhere}` accepted a half-annotated def behind a {elsewhere} "
        f"gate, so a platform run finds nothing the host run misses: {there.stdout}"
    )
    assert "no-untyped-def" in there.stdout, there.stdout[-1000:]
