"""A path-filtered workflow's filter covers every file its own steps read.

A workflow with `paths:` runs only when a changed file matches. When a step reads
a file the filter does not name, a change to that file alone schedules nothing,
and the check never runs: contract-drift diffing `dashboard/openapi.json`
without watching it, or watching neither its own exporter script nor the
dependency manifests that shape the schema.

The inputs are DERIVED from each workflow's steps rather than listed here: the
version files a setup action reads, `-r`/`-c` files, the module a `python -m`
runs and the first-party modules it imports directly, the manifests `npm ci` and
`npm run` read, and the paths `git diff --exit-code` compares. A step that starts
reading a new file fails this test until the filter names it. Cache keys are not
inputs — a stale cache changes speed, not the verdict — and deeper imports are a
workflow's own documented choice (contract-drift watches `backend/tracker/**`).
"""

from __future__ import annotations

import ast
import configparser
import importlib.util
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
EVENTS = ("push", "pull_request")


def glob_regex(pattern: str) -> re.Pattern[str]:
    """GitHub's filter glob: `**` crosses `/`, `*` and `?` do not."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out), re.DOTALL)


def covered(path: str, patterns: list[str]) -> bool:
    if any(p.startswith("!") for p in patterns):
        raise NotImplementedError("negated filters are not used here; teach this test first")
    return any(glob_regex(p).fullmatch(path) for p in patterns)


def path_filters(data: dict) -> dict[str, list[str]]:
    # PyYAML reads the bare key `on` as the boolean True (YAML 1.1).
    on = data.get("on", data.get(True)) or {}
    if not isinstance(on, dict):
        return {}
    return {
        event: list(on[event]["paths"])
        for event in EVENTS
        if isinstance(on.get(event), dict) and "paths" in on[event]
    }


def _join(*parts: str) -> str:
    return posixpath.normpath(posixpath.join(*parts))


def _module_file(wd: str, dotted: str) -> str | None:
    """The repo file a dotted module name resolves to from `wd`, if first-party."""
    base = _join(wd, *dotted.split("."))
    for candidate in (f"{base}.py", f"{base}/__init__.py"):
        if (REPO / candidate).is_file():
            return candidate
    return None


def _direct_imports(module_file: str, wd: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse((REPO / module_file).read_text())):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            # `from a.b import c` may name module a/b/c.py or attribute c of a/b.
            names = [node.module, *(f"{node.module}.{alias.name}" for alias in node.names)]
        found |= {path for name in names if (path := _module_file(wd, name))}
    return found


def command_inputs(tokens: list[str], wd: str) -> set[str]:
    found: set[str] = set()
    for i, token in enumerate(tokens[:-1]):
        nxt = tokens[i + 1]
        if token in ("-r", "-c", "--requirement", "--constraint"):
            found.add(_join(wd, nxt))
        if token == "-m" and (module_file := _module_file(wd, nxt)):
            found.add(module_file)
            found |= _direct_imports(module_file, wd)
    if tokens[:2] == ["npm", "ci"]:
        found |= {_join(wd, "package.json"), _join(wd, "package-lock.json")}
    if tokens[:2] == ["npm", "run"]:
        found.add(_join(wd, "package.json"))
    if tokens[:3] == ["git", "diff", "--exit-code"]:
        found |= {_join(wd, arg) for arg in tokens[3:] if not arg.startswith("-")}
    return found


def step_inputs(name: str, data: dict) -> set[str]:
    inputs = {f".github/workflows/{name}"}
    for job in (data.get("jobs") or {}).values():
        default_wd = ((job.get("defaults") or {}).get("run") or {}).get("working-directory", ".")
        for step in job.get("steps") or []:
            config = step.get("with") or {}
            for key in ("python-version-file", "node-version-file"):
                if key in config:
                    inputs.add(config[key])
            wd = step.get("working-directory", default_wd)
            for line in str(step.get("run") or "").splitlines():
                try:
                    tokens = shlex.split(line, comments=True)
                except ValueError:
                    continue
                inputs |= command_inputs(tokens, wd)
    return {posixpath.normpath(p) for p in inputs}


def uncovered(name: str, data: dict) -> dict[str, list[str]]:
    inputs = step_inputs(name, data)
    return {
        event: sorted(p for p in inputs if not covered(p, patterns))
        for event, patterns in path_filters(data).items()
    }


def _filtered_workflows() -> list[str]:
    return sorted(
        wf.name for wf in WORKFLOWS.glob("*.yml") if path_filters(yaml.safe_load(wf.read_text()))
    )


@pytest.mark.parametrize("name", _filtered_workflows())
def test_every_file_a_step_reads_can_trigger_its_workflow(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    missing = {event: paths for event, paths in uncovered(name, data).items() if paths}
    assert not missing, (
        f"{name}: a change to these files alone would not run the workflow that reads them: "
        f"{missing}. Add them to its `paths:` filter for every event."
    )


def test_contract_drift_inputs_are_derived_not_assumed():
    """The deriver must find the inputs that matter, or the test above is vacuous."""
    data = yaml.safe_load((WORKFLOWS / "contract-drift.yml").read_text())
    inputs = step_inputs("contract-drift.yml", data)
    for expected in (
        "dashboard/openapi.json",
        "dashboard/src/api.gen.ts",
        "backend/scripts/export_openapi.py",
        "backend/tracker/api/app.py",
        "backend/requirements.txt",
        "backend/constraints/linux-x86_64.txt",
        "dashboard/package-lock.json",
        ".python-version",
        ".nvmrc",
    ):
        assert expected in inputs, expected


def test_a_step_reading_an_unwatched_file_is_reported():
    """The control: a filter that forgets what its step reads must be caught."""
    data = {
        True: {"pull_request": {"paths": ["backend/tracker/**"]}},
        "jobs": {"j": {"steps": [{"run": "git diff --exit-code dashboard/openapi.json"}]}},
    }
    assert uncovered("demo.yml", data) == {
        "pull_request": [".github/workflows/demo.yml", "dashboard/openapi.json"]
    }


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("backend/tracker/api/app.py", "backend/**", True),
        ("backend/tracker/api/app.py", "backend/*", False),
        ("backend/requirements.txt", "backend/*", True),
        ("dashboard/openapi.json", "dashboard/src/**", False),
        (".nvmrc", ".nvmrc", True),
    ],
)
def test_github_glob_semantics(path, pattern, expected):
    assert covered(path, [pattern]) is expected



#: The workflows a pull request is judged by. They take no `paths:` filter: a
#: required check from a filtered workflow sits pending forever on a change the
#: filter skips, and a re-cut of the repository must run every one of them.
GATES = ("backend.yml", "contract-drift.yml", "dashboard.yml", "hygiene.yml", "mac-launcher.yml", "windows.yml")


def triggers(data: dict) -> dict:
    on = data.get("on", data.get(True)) or {}
    return on if isinstance(on, dict) else {event: None for event in on}


@pytest.mark.parametrize("name", GATES)
def test_a_gate_workflow_runs_on_every_change(name):
    assert path_filters(yaml.safe_load((WORKFLOWS / name).read_text())) == {}


@pytest.mark.parametrize("name", sorted(wf.name for wf in WORKFLOWS.glob("*.yml")))
def test_every_workflow_can_be_run_by_hand(name):
    assert "workflow_dispatch" in triggers(yaml.safe_load((WORKFLOWS / name).read_text()))


#: The draft state in `github.event`, which every event but a pull request leaves out.
DRAFT = "github.event.pull_request.draft"


def check_name(job_id: str, job: dict, draft: bool | None = False) -> str:
    """The name GitHub gives a job's check run, before any matrix suffix."""
    name = str(job.get("name", job_id))
    return expand(name, {DRAFT: draft}) if DRAFT in name else name


def check_names(data: dict) -> list[str]:
    """The names a workflow's check runs take on a pull request ready for review."""
    return [check_name(job_id, job) for job_id, job in (data.get("jobs") or {}).items()]


def shared_check_names(workflows: dict[str, dict]) -> dict[str, list[str]]:
    owners: dict[str, list[str]] = {}
    for name, data in workflows.items():
        for check in check_names(data):
            owners.setdefault(check, []).append(name)
    return {check: names for check, names in owners.items() if len(names) > 1}


def test_no_two_gate_jobs_report_under_one_check_name():
    # Branch protection requires checks by name, so a name two gates share would let
    # one workflow's result stand in for the other's.
    gates = {name: yaml.safe_load((WORKFLOWS / name).read_text()) for name in GATES}
    assert shared_check_names(gates) == {}


def test_a_check_name_two_gates_share_is_reported():
    """The control for the test above."""
    gates = {
        "a.yml": {"jobs": {"checks": {}}},
        "b.yml": {"jobs": {"checks": {}, "lint": {"name": "b-lint"}}},
        "c.yml": {"jobs": {"build": {"name": "checks"}}},
    }
    assert shared_check_names(gates) == {"checks": ["a.yml", "b.yml", "c.yml"]}


def test_the_trigger_rules_see_a_filter_and_a_missing_manual_run():
    """The controls for the two tests above."""
    filtered = {True: {"push": {"branches": ["main"], "paths": ["docs/**"]}, "pull_request": None}}
    assert path_filters(filtered) == {"push": ["docs/**"]}
    assert "workflow_dispatch" not in triggers(filtered)
    assert "workflow_dispatch" in triggers({True: ["push", "workflow_dispatch"]})


# The Mac workflow is a gate, so it filters inside itself: its `changes` job lists the paths
# each tier watches, and `launcher/macos/Tools/ci_changes.py` decides with GitHub's globs.


def _mac_tiers() -> tuple[dict, list[str], list[str]]:
    data = yaml.safe_load((WORKFLOWS / "mac-launcher.yml").read_text())
    decide = next(step for step in data["jobs"]["changes"]["steps"] if step.get("id") == "decide")
    env = decide["env"]
    return data, _lines(env["NATIVE_PATHS"]), _lines(env["BUNDLE_PATHS"])


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def _job_inputs(data: dict, job: str) -> set[str]:
    return step_inputs("mac-launcher.yml", {"jobs": {job: data["jobs"][job]}})


@pytest.mark.parametrize("job", ["build", "bundle"])
def test_each_mac_tier_watches_every_file_its_steps_read(job):
    data, native, bundle = _mac_tiers()
    watched = native if job == "build" else native + bundle
    missing = sorted(p for p in _job_inputs(data, job) if not covered(p, watched))
    assert not missing, f"mac-launcher `{job}` reads files its tier does not watch: {missing}"


def test_the_mac_tier_inputs_are_derived_not_assumed():
    """The control: the deriver finds what the tiers read, so the test above is not vacuous."""
    data, native, _ = _mac_tiers()
    build, bundle = _job_inputs(data, "build"), _job_inputs(data, "bundle")
    for expected in (".nvmrc", ".python-version", "dashboard/package-lock.json",
                     "launcher/macos/packaging-requirements.txt"):
        assert expected in build and expected in bundle, expected
    assert not covered("launcher/macos/packaging-requirements.txt", [p for p in native if p != "launcher/**"])


def test_the_build_tier_watches_the_backend_files_the_runtime_lock_check_reads():
    """`build` runs the launcher tool tests, and one holds `runtime-lock.txt` to the backend's
    macOS pins. Those reads sit inside Python, out of the step deriver's sight."""
    source = (REPO / "launcher" / "macos" / "Tools" / "bundle.py").read_text()
    body = source.split("def check_runtime_lock(", 1)[1].split("\ndef ", 1)[0]
    read = re.findall(r"root / '(backend/[^']+)'", body)
    assert read, "the runtime lock check reads no backend file"
    _, native, _ = _mac_tiers()
    assert not [path for path in read if not covered(path, native)]


def test_the_build_tier_watches_the_pictures_the_install_guide_copies():
    """Named inside Python too, and one belongs to the dashboard."""
    path = REPO / "launcher" / "macos" / "Tools" / "install_guide.py"
    spec = importlib.util.spec_from_file_location("install_guide", path)
    assert spec and spec.loader
    guide = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guide)
    copied = [source.relative_to(REPO).as_posix() for source in guide.ICON_FILES.values()]
    assert any(source.startswith("dashboard/") for source in copied)
    _, native, _ = _mac_tiers()
    assert not [source for source in copied if not covered(source, native)]


#: A Swift test that names a file off its own source path: `URL(fileURLWithPath: #filePath)`
#: and the chain of path steps after it, which may run over several lines.
SWIFT_FILE_PATH = re.compile(
    r'URL\(fileURLWithPath: #filePath\)((?:\s*\.(?:deletingLastPathComponent\(\)|appendingPathComponent\("[^"]*"\)))+)'
)
SWIFT_PATH_STEP = re.compile(r'\.(?:(deletingLastPathComponent)\(\)|appendingPathComponent\("([^"]*)"\))')


def swift_file_reads(source: str, path: str) -> set[str]:
    """The repository paths the Swift file at `path` names off its own `#filePath`."""
    reads = set()
    for chain in SWIFT_FILE_PATH.finditer(source):
        here = path
        for up, part in SWIFT_PATH_STEP.findall(chain[1]):
            here = posixpath.dirname(here) if up else posixpath.join(here, part)
        reads.add(posixpath.normpath(here))
    return reads


def _swift_test_reads() -> set[str]:
    tests = REPO / "launcher" / "macos" / "Tests"
    return {read for swift in tests.rglob("*.swift")
            for read in swift_file_reads(swift.read_text(encoding="utf-8"), swift.relative_to(REPO).as_posix())}


def test_the_build_tier_watches_the_files_the_swift_tests_read():
    """`build` runs the Swift tests, and some read files outside the package off their own
    `#filePath`: the shared launcher contracts, a backend constant the update helper must
    outwait. Those reads sit inside Swift, out of the step deriver's sight."""
    _, native, _ = _mac_tiers()
    assert sorted(path for path in _swift_test_reads() if not covered(path, native)) == []


def test_the_swift_test_reads_are_derived_not_assumed():
    """The control for the test above: the deriver resolves a chain over several lines, and
    finds the reads the Swift tests are known to make outside the package."""
    source = (
        'let a = URL(fileURLWithPath: #filePath).deletingLastPathComponent()\n'
        '    .appendingPathComponent("../../x/y.py").standardizedFileURL\n'
        'let b = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()\n'
        '    .appendingPathComponent("contracts/c.json")\n'
    )
    assert swift_file_reads(source, "l/m/Tests/T/A.swift") == {"l/m/x/y.py", "l/m/Tests/contracts/c.json"}
    reads = _swift_test_reads()
    assert "backend/tracker/supervisor/prepare.py" in reads
    assert "launcher/contracts/status-cases.json" in reads


def test_the_decision_script_reads_globs_as_this_test_does():
    spec = importlib.util.spec_from_file_location(
        "ci_changes", REPO / "launcher" / "macos" / "Tools" / "ci_changes.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    _, native, bundle = _mac_tiers()
    tracked = subprocess.run(["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True, check=True)
    for path in tracked.stdout.split():
        assert script.matches(path, native + bundle) == covered(path, native + bundle), path


# The backend, contract-drift and dashboard gates filter the same way with one tier each
# (`TIER`, `PATHS`), which only a pull request can skip. Their inputs are what the jobs' steps
# read, plus what the code they run reads outside its own directory: the backend's code names
# repository files off the repository root, the schema exporter imports most of `tracker`, and
# the dashboard reaches files with `../`. The backend suite's own tests that read past backend/
# run on every pull request (tests/repo_wide.py), so only the code they test needs watching.

ROOT_NAMES = {"REPO_ROOT"}
#: Paths the code names that no checkout run reads, each with the reason.
NOT_READ_IN_A_CHECKOUT = {
    ("backend/tracker/platform/paths.py", "dashboard"): "the installed app's layout; a checkout serves dashboard/dist",
}


def _gate_tier(name: str) -> tuple[dict, list[str]]:
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    decide = next(step for step in data["jobs"]["changes"]["steps"] if step.get("id") == "decide")
    return data, _lines(decide["env"]["PATHS"])


def _tracked() -> list[str]:
    out = subprocess.run(["git", "-C", str(REPO), "ls-files"], capture_output=True, text=True, check=True)
    return out.stdout.split()


def tracked_under(paths: set[str], tracked: list[str]) -> set[str]:
    """Each path as the tracked files it names: itself, or every file below a directory."""
    return {f for f in tracked for p in paths if f == p or f.startswith(p.rstrip("/") + "/")}


def _launched(tokens: list[str], wd: str) -> set[str]:
    """What a step hands its tools: a script it runs, a package it installs, what ruff lints."""
    found: set[str] = set()
    if len(tokens) > 1 and tokens[0] in ("python", "python3", "node") and not tokens[1].startswith("-"):
        found.add(_join(wd, tokens[1]))
    if tokens[:3] == ["pip", "install", "-e"]:
        found |= {_join(wd, arg) for arg in tokens[3:]}
    if tokens[:2] == ["ruff", "check"]:
        found |= {_join(wd, arg) for arg in tokens[2:] if not arg.startswith("-")}
    if tokens[:1] == ["swift"] and "--package-path" in tokens[:-1]:
        found |= swift_package_reads(tokens, _join(wd, tokens[tokens.index("--package-path") + 1]))
    return found


def swift_package_reads(tokens: list[str], package: str) -> set[str]:
    """A SwiftPM package's manifest, its lock file and its sources; `swift test` compiles its
    tests as well. Every target of the package lives in one of those two folders, which is
    SwiftPM's default layout and the only one `Package.swift` here uses."""
    reads = {f"{package}/Package.swift", f"{package}/Package.resolved", f"{package}/Sources"}
    if tokens[1:2] == ["test"]:
        reads.add(f"{package}/Tests")
    return reads


def workflow_inputs(name: str, data: dict) -> set[str]:
    inputs = step_inputs(name, data)
    for job in data["jobs"].values():
        default_wd = ((job.get("defaults") or {}).get("run") or {}).get("working-directory", ".")
        for step in job.get("steps") or []:
            wd = step.get("working-directory", default_wd)
            for line in str(step.get("run") or "").splitlines():
                try:
                    inputs |= _launched(shlex.split(line, comments=True), wd)
                except ValueError:
                    continue
    return inputs


def _path_of(node: ast.expr, module: Path, names: dict[str, Path]) -> Path | None:
    """The path an expression names, as far as its constant parts go."""
    if isinstance(node, ast.Name):
        return module if node.id == "__file__" else names.get(node.id)
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "Path" and len(node.args) == 1:
            return _path_of(node.args[0], module, names)
        if isinstance(node.func, ast.Name) and node.func.id == "backend_dir":
            return REPO / "backend"
        if isinstance(node.func, ast.Attribute) and node.func.attr == "resolve":
            return _path_of(node.func.value, module, names)
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        base = _path_of(node.value, module, names)
        return base.parent if base else None
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
            and node.value.attr == "parents" and isinstance(node.slice, ast.Constant)):
        base = _path_of(node.value.value, module, names)
        return base.parents[node.slice.value] if base else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        base = _path_of(node.left, module, names)
        if base and isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
            return base / node.right.value
        return base
    return None


def named_paths(module: Path, source: str) -> set[str]:
    """Repository paths a module builds with `/` from the repository root, outside backend/.

    A chain stops at its first part that is not a constant, so `ROOT / "docs" / name` names
    `docs`, the whole directory. A module-level name only joined onto later is a base, not a read.
    """
    tree = ast.parse(source)
    names = {name: REPO for name in ROOT_NAMES}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if (value := _path_of(node.value, module, names)) is not None:
                names[node.targets[0].id] = value
    divs = [n for n in ast.walk(tree) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div)]
    lefts = {id(n.left) for n in divs}
    bases = {n.left.id for n in divs if isinstance(n.left, ast.Name)}
    base_values = {
        id(n.value) for n in tree.body
        if isinstance(n, ast.Assign) and len(n.targets) == 1
        and isinstance(n.targets[0], ast.Name) and n.targets[0].id in bases
    }
    found: set[str] = set()
    for node in divs:
        if id(node) in lefts or id(node) in base_values:
            continue
        path = _path_of(node, module, names)
        if path and path.is_relative_to(REPO) and not path.is_relative_to(REPO / "backend"):
            found.add(path.relative_to(REPO).as_posix())
    return found


def backend_code_reads(tracked: list[str]) -> set[str]:
    found: set[str] = set()
    for relative in tracked:
        if not relative.startswith("backend/") or relative.startswith("backend/tests/") or not relative.endswith(".py"):
            continue
        module = REPO / relative
        found |= {
            path for path in named_paths(module, module.read_text(encoding="utf-8"))
            if (relative, path) not in NOT_READ_IN_A_CHECKOUT
        }
    return found


#: A `../` path in dashboard source, from the first part past the `../` steps.
RELATIVE = re.compile(r"""["'`](?:\.\./)+([^"'`$\s]+)""")


def reached_from(source: str, tops: set[str]) -> set[str]:
    """Paths outside dashboard/ that a dashboard file names through `../`.

    The base a `../` path starts from is not known here, so any whose first part is a
    top-level entry of the repository other than dashboard/ counts. A path built from bare
    `..` steps names no entry and is not seen.
    """
    return {
        path.rstrip("/") for path in RELATIVE.findall(source)
        if path.split("/", 1)[0] in tops and path.split("/", 1)[0] != "dashboard"
    }


def dashboard_code_reads(tracked: list[str]) -> set[str]:
    tops = {path.split("/", 1)[0] for path in tracked}
    found: set[str] = set()
    for path in tracked:
        if path.startswith("dashboard/") and (REPO / path).suffix in {
            ".ts", ".tsx", ".js", ".mjs", ".mts", ".cjs", ".json", ".jsonc", ".html",
        }:
            found |= reached_from((REPO / path).read_text(encoding="utf-8"), tops)
    return found


def import_closure(module_file: str, wd: str) -> set[str]:
    """The first-party modules running `module_file` imports, with each package's `__init__`."""
    seen: set[str] = set()
    pending = [module_file]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        pending.extend(_direct_imports(current, wd))
        package = posixpath.dirname(current)
        while package != wd and posixpath.dirname(package) != package:
            if (REPO / package / "__init__.py").is_file():
                pending.append(f"{package}/__init__.py")
            package = posixpath.dirname(package)
    return seen


def run_modules(data: dict) -> set[str]:
    """The first-party module files a workflow's steps run with `python -m`, and what they import."""
    found: set[str] = set()
    for job in data["jobs"].values():
        default_wd = ((job.get("defaults") or {}).get("run") or {}).get("working-directory", ".")
        for step in job.get("steps") or []:
            wd = step.get("working-directory", default_wd)
            for line in str(step.get("run") or "").splitlines():
                tokens = shlex.split(line, comments=True)
                for i, token in enumerate(tokens[:-1]):
                    if token == "-m" and (module_file := _module_file(wd, tokens[i + 1])):
                        found |= import_closure(module_file, posixpath.normpath(wd))
    return found


def contract_code_reads(tracked: list[str]) -> set[str]:
    """The exporter's whole import closure, and the paths outside backend/ those modules name."""
    data = yaml.safe_load((WORKFLOWS / "contract-drift.yml").read_text())
    closure = run_modules(data)
    named = {
        path for relative in closure
        for path in named_paths(REPO / relative, (REPO / relative).read_text(encoding="utf-8"))
        if (relative, path) not in NOT_READ_IN_A_CHECKOUT
    }
    return closure | named


#: What the code a tier tests reads outside its own directory. CodeQL's Swift scan only
#: compiles the package its build names, so its steps say all it reads.
CODE_READS = {
    "backend.yml": backend_code_reads,
    "contract-drift.yml": contract_code_reads,
    "dashboard.yml": dashboard_code_reads,
    "windows.yml": backend_code_reads,
}
#: The workflows that pick a single tier in a `changes` job.
TIERED = ("backend.yml", "codeql.yml", "contract-drift.yml", "dashboard.yml", "windows.yml")


def tier_inputs(name: str, tracked: list[str]) -> set[str]:
    data, _ = _gate_tier(name)
    code = CODE_READS[name](tracked) if name in CODE_READS else set()
    return tracked_under(workflow_inputs(name, data) | code, tracked)


def unwatched(inputs: set[str], paths: list[str]) -> list[str]:
    return sorted(p for p in inputs if not covered(p, paths))


@pytest.mark.parametrize("name", TIERED)
def test_each_gate_tier_watches_every_file_it_reads(name):
    _, paths = _gate_tier(name)
    missing = unwatched(tier_inputs(name, _tracked()), paths)
    assert not missing, f"{name}: a pull request changing only these would skip the jobs that read them: {missing}"


def windows_backend_gaps(windows: list[str], backend: list[str], tracked: list[str]) -> list[str]:
    """Tracked files the backend tier watches that the Windows tier does not. The `suite` lane
    runs the backend suite, so what that suite reads is a Windows input too."""
    own = {".github/workflows/backend.yml"}
    return sorted(f for f in tracked if f not in own and covered(f, backend) and not covered(f, windows))


def test_the_windows_tier_watches_what_the_backend_suite_reads():
    tracked = _tracked()
    _, windows = _gate_tier("windows.yml")
    _, backend = _gate_tier("backend.yml")
    assert windows_backend_gaps(windows, backend, tracked) == []


def test_a_windows_tier_missing_a_backend_input_is_reported():
    """The control for the test above."""
    tracked = _tracked()
    _, windows = _gate_tier("windows.yml")
    _, backend = _gate_tier("backend.yml")
    trimmed = [p for p in windows if p not in ("CHANGELOG.md", "dashboard/csp-policy.json")]
    assert windows_backend_gaps(trimmed, backend, tracked) == ["CHANGELOG.md", "dashboard/csp-policy.json"]
    assert ".github/workflows/backend.yml" not in windows_backend_gaps([], backend, tracked)


def test_the_gate_tier_inputs_are_derived_not_assumed():
    """The control: the deriver finds what each tier reads, so the test above is not vacuous."""
    tracked = _tracked()
    backend, dashboard = tier_inputs("backend.yml", tracked), tier_inputs("dashboard.yml", tracked)
    for expected in (".python-version", ".github/workflows/backend.yml", "backend/requirements.txt",
                     "launcher/macos/Tools/ci_changes.py", "launcher/macos/test-transport.py",
                     "sdk/python/pyproject.toml", "robots/python/pyproject.toml",
                     "dashboard/csp-policy.json", "CHANGELOG.md", "docs/sources.md"):
        assert expected in backend, expected
    for expected in (".nvmrc", "dashboard/package-lock.json", "launcher/macos/Tools/ci_changes.py",
                     "backend/tests/fixtures/notification_keys.json", "backend/tracker/skills/catalog.yaml",
                     "launcher/contracts/status-cases.json"):
        assert expected in dashboard, expected
    _, paths = _gate_tier("backend.yml")
    assert unwatched(backend, [p for p in paths if p != "dashboard/csp-policy.json"]) == ["dashboard/csp-policy.json"]


def test_the_contract_tier_inputs_are_derived_not_assumed():
    """The control: the schema's inputs include the exporter's whole import closure, its packages'
    `__init__` files and the files that closure names, so dropping one from PATHS is caught."""
    tracked = _tracked()
    contract = tier_inputs("contract-drift.yml", tracked)
    for expected in ("backend/scripts/export_openapi.py", "backend/scripts/__init__.py", "backend/tracker/__init__.py",
                     "backend/tracker/api/app.py", "backend/requirements.txt", "robots/python/pyproject.toml",
                     "dashboard/openapi.json", "dashboard/src/api.gen.ts", "dashboard/package-lock.json",
                     "CHANGELOG.md", ".nvmrc", "launcher/macos/Tools/ci_changes.py"):
        assert expected in contract, expected
    direct = _direct_imports("backend/scripts/export_openapi.py", "backend") | {"backend/scripts/export_openapi.py"}
    assert len(contract & set(tracked)) > len(direct) + 100, "the closure stops at the exporter's own imports"
    _, paths = _gate_tier("contract-drift.yml")
    assert unwatched(contract, [p for p in paths if p != "CHANGELOG.md"]) == ["CHANGELOG.md"]
    assert unwatched(contract, [p for p in paths if p != "backend/tracker/**"])


@pytest.mark.parametrize(
    "path",
    ["README.md", "docs/testing.md", "docs/images/board-dark.webp", ".coderabbit.yaml", ".greptile/config.json",
     "cubic.yaml"],
)
def test_a_documentation_change_does_not_regenerate_the_schema(path):
    _, paths = _gate_tier("contract-drift.yml")
    assert not covered(path, paths)


def test_the_swift_scan_inputs_are_derived_not_assumed():
    """The control: the package the traced build compiles is an input, so dropping the
    launcher from the Swift tier's paths is caught."""
    tracked = _tracked()
    swift = tier_inputs("codeql.yml", tracked)
    for expected in ("launcher/macos/Package.swift", "launcher/macos/Tools/ci_changes.py",
                     ".github/workflows/codeql.yml"):
        assert expected in swift, expected
    assert any(p.startswith("launcher/macos/Sources/") for p in swift)
    assert "launcher/macos/Package.swift" in unwatched(swift, [".github/workflows/codeql.yml"])


def over_watched(inputs: set[str], paths: list[str], tracked: list[str]) -> list[str]:
    """Tracked files a tier's paths match that none of its jobs reads: a change to one of
    them alone holds a runner for nothing."""
    return sorted(f for f in tracked if covered(f, paths) and f not in inputs)


def test_the_swift_scan_watches_only_what_it_compiles():
    """The scan holds a macOS runner for a whole compile, so a launcher file outside the package
    it builds (a release record, the Windows app, the Swift tests) does not start it."""
    tracked = _tracked()
    _, paths = _gate_tier("codeql.yml")
    assert over_watched(tier_inputs("codeql.yml", tracked), paths, tracked) == []


def test_a_swift_tier_watching_the_whole_launcher_is_reported():
    """The control for the test above."""
    tracked = _tracked()
    found = over_watched(tier_inputs("codeql.yml", tracked), ["launcher/**"], tracked)
    for path in ("launcher/macos/bundle-size.json", "launcher/macos/Tests/LauncherCoreTests",
                 "launcher/windows/RoleBand.App/TrayApp.cs"):
        assert any(f == path or f.startswith(path + "/") for f in found), path
    assert not [f for f in found if f.startswith("launcher/macos/Sources/")]


#: A target's own folder, `path:` as an argument label; Swift allows space before the colon.
TARGET_PATH = re.compile(r"\bpath\s*:")


def test_every_swift_target_sits_in_the_default_layout():
    """`swift_package_reads` names Sources/ and Tests/ only; a target given its own `path:`
    would compile files the Swift scan does not watch."""
    manifest = (REPO / "launcher" / "macos" / "Package.swift").read_text()
    assert not TARGET_PATH.search(manifest)


@pytest.mark.parametrize("argument", ['path: "Core"', 'path : "Core"', 'path:"Core"', 'path\n    : "Core"'])
def test_a_target_with_its_own_folder_is_reported(argument):
    """The control for the test above."""
    assert TARGET_PATH.search(f'.target(name: "Core", {argument})')
    assert not TARGET_PATH.search('.target(name: "Core", resources: [.process("Resources")])')


def test_the_launcher_copy_check_runs_with_the_catalogue_on_linux():
    """The export check needs Node only, so a catalogue change runs it for both native apps in
    the dashboard gate and starts no Mac runner, unless it changes the exported files under launcher/."""
    checks = yaml.safe_load((WORKFLOWS / "dashboard.yml").read_text())["jobs"]["checks"]
    assert checks["runs-on"].startswith("ubuntu-")
    runs = [step.get("run") for step in checks["steps"]]
    assert "node scripts/export-launcher-copy.mjs --check" in runs
    assert "node scripts/export-launcher-copy.mjs --windows --check" in runs
    _, dashboard = _gate_tier("dashboard.yml")
    assert covered("launcher/macos/Sources/LauncherCore/Resources/copy.en.json", dashboard)
    assert covered("launcher/windows/RoleBand.EngineHost/Resources/copy.en.json", dashboard)
    data, native, _ = _mac_tiers()
    assert "export-launcher-copy" not in str(data["jobs"])
    assert not covered("dashboard/src/copy/en/jobs.ftl", native)
    assert covered("launcher/macos/Sources/LauncherCore/Resources/copy.en.json", native)


# CodeQL scans the whole tree for actions, JavaScript/TypeScript and Python on every change,
# so it takes no `paths:` filter either; only its Swift job, which holds a macOS runner for a
# whole compile, waits on the `changes` decision.


def _codeql() -> dict:
    return yaml.safe_load((WORKFLOWS / "codeql.yml").read_text())


def tier_gated_jobs(data: dict) -> list[str]:
    return sorted(job_id for job_id, job in data["jobs"].items() if "changes" in str(job.get("needs", "")))


def test_codeql_scans_every_change_and_waits_on_the_decision_only_for_swift():
    data = _codeql()
    assert path_filters(data) == {}
    assert {"push", "pull_request", "schedule", "workflow_dispatch"} <= set(triggers(data))
    assert tier_gated_jobs(data) == ["swift"]
    assert set(data["jobs"]["changes"]["steps"][-1]["env"]["SKIP_EVENTS"].split()) == {"pull_request", "push"}


#: The CodeQL language that reads a source file, by suffix; workflows are the `actions` language.
CODEQL_LANGUAGES = {
    ".py": "python", ".swift": "swift", ".cs": "csharp",
    **dict.fromkeys((".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"), "javascript-typescript"),
}


def unscanned_languages(data: dict, tracked: list[str]) -> list[str]:
    """Languages the tracked tree is written in that no CodeQL job scans."""
    written = {CODEQL_LANGUAGES[suffix] for path in tracked if (suffix := posixpath.splitext(path)[1]) in CODEQL_LANGUAGES}
    if any(path.startswith(".github/workflows/") for path in tracked):
        written.add("actions")
    scanned: set[str] = set()
    for job in data["jobs"].values():
        for step in job.get("steps") or []:
            if str(step.get("uses", "")).startswith("github/codeql-action/init@"):
                language = str((step.get("with") or {}).get("languages", ""))
                if language == "${{ matrix.language }}":
                    scanned.update((job.get("strategy") or {}).get("matrix", {}).get("language") or [])
                elif "${{" not in language:
                    scanned.update(part.strip() for part in language.split(","))
    return sorted(written - scanned)


def test_codeql_scans_every_language_the_tree_is_written_in():
    """The Windows app's C# ships in the Windows release like the rest, so it is scanned too."""
    assert unscanned_languages(_codeql(), _tracked()) == []


def test_a_language_no_scan_reads_is_reported():
    """The control for the test above."""
    data = _codeql()
    data["jobs"]["analyze"]["strategy"]["matrix"]["language"] = ["actions", "javascript-typescript", "python"]
    assert unscanned_languages(data, _tracked()) == ["csharp"]
    assert unscanned_languages(data, ["a.py", "b.mts"]) == []
    data = _codeql()
    next(step for step in data["jobs"]["analyze"]["steps"]
         if str(step.get("uses", "")).startswith("github/codeql-action/init@"))["with"]["languages"] = "python"
    assert unscanned_languages(data, ["a.py", "b.cs", "c.ts"]) == ["csharp", "javascript-typescript"]


def test_the_linux_scans_read_without_a_build():
    """C# and the rest read the source as it is on Linux; no Windows runner builds the app for a scan."""
    analyze = _codeql()["jobs"]["analyze"]
    assert analyze["runs-on"] == "ubuntu-24.04"
    assert "csharp" in analyze["strategy"]["matrix"]["language"]
    assert _with("github/codeql-action/init@", analyze)["build-mode"] == "none"


def _with(step_uses: str, job: dict) -> dict:
    return next(step.get("with") or {} for step in job["steps"] if str(step.get("uses", "")).startswith(step_uses))


def swift_scan_gaps(scan: dict, build_script: str, launcher: dict) -> list[str]:
    """How the traced Swift build differs from the product the launcher build ships."""
    gaps = []
    if _with("github/codeql-action/init@", scan).get("build-mode") != "manual":
        gaps.append("the scan does not trace its own build")
    shipped = re.search(r"^swift build .*--product (\S+)", build_script, re.M)
    configuration = re.search(r'^CONFIGURATION="\$\{ROLEBAND_LAUNCHER_CONFIGURATION:-(\w+)\}"', build_script, re.M)
    builds = [
        line.strip() for step in scan["steps"] for line in str(step.get("run") or "").splitlines()
        if line.strip().startswith("swift build")
    ]
    if len(builds) != 1:
        gaps.append(f"the scan runs {len(builds)} swift builds")
    else:
        tokens = shlex.split(builds[0])
        for flag, want in (("--product", shipped and shipped[1]), ("--configuration", configuration and configuration[1])):
            got = tokens[tokens.index(flag) + 1] if flag in tokens else None
            if got != want:
                gaps.append(f"{flag} {got}, build-app.sh ships {want}")
    if scan.get("runs-on") != launcher["jobs"]["build"]["runs-on"]:
        gaps.append(f"runs on {scan.get('runs-on')}, the launcher build on {launcher['jobs']['build']['runs-on']}")
    if (scan.get("env") or {}).get("DEVELOPER_DIR") != launcher["env"]["DEVELOPER_DIR"]:
        gaps.append(f"DEVELOPER_DIR {(scan.get('env') or {}).get('DEVELOPER_DIR')}, the launcher build uses {launcher['env']['DEVELOPER_DIR']}")
    return gaps


def test_the_swift_scan_compiles_what_the_launcher_build_ships():
    """A scan of another product or toolchain would pass over the code that ships, or break on
    an Xcode bump that mac-launcher.yml takes and this workflow does not."""
    launcher = yaml.safe_load((WORKFLOWS / "mac-launcher.yml").read_text())
    build_script = (REPO / "launcher" / "macos" / "build-app.sh").read_text()
    assert swift_scan_gaps(_codeql()["jobs"]["swift"], build_script, launcher) == []


def test_a_swift_scan_off_the_shipped_build_is_reported():
    """The control for the test above."""
    launcher = {"env": {"DEVELOPER_DIR": "/Applications/Xcode_16.4.app/Contents/Developer"},
                "jobs": {"build": {"runs-on": "macos-15"}}}
    script = 'CONFIGURATION="${ROLEBAND_LAUNCHER_CONFIGURATION:-release}"\nswift build --configuration "$CONFIGURATION" --product App\n'
    scan = {"runs-on": "macos-14", "env": {"DEVELOPER_DIR": "/Applications/Xcode_16.0.app/Contents/Developer"}, "steps": [
        {"uses": "github/codeql-action/init@" + "a" * 40, "with": {"languages": "swift", "build-mode": "autobuild"}},
        {"run": "swift build --package-path launcher/macos --configuration debug --product AppTests"},
    ]}
    assert swift_scan_gaps(scan, script, launcher) == [
        "the scan does not trace its own build",
        "--product AppTests, build-app.sh ships App",
        "--configuration debug, build-app.sh ships release",
        "runs on macos-14, the launcher build on macos-15",
        "DEVELOPER_DIR /Applications/Xcode_16.0.app/Contents/Developer, the launcher build uses "
        "/Applications/Xcode_16.4.app/Contents/Developer",
    ]


def test_a_second_swift_build_in_one_step_is_counted():
    """The traced build is one command: a second `swift build` line in the same step, or one
    after another command, would trace more than the shipped product."""
    launcher = {"env": {"DEVELOPER_DIR": "x"}, "jobs": {"build": {"runs-on": "macos-15"}}}
    script = 'CONFIGURATION="${ROLEBAND_LAUNCHER_CONFIGURATION:-release}"\nswift build --product App\n'
    init = {"uses": "github/codeql-action/init@" + "a" * 40, "with": {"build-mode": "manual"}}
    scan = {"runs-on": "macos-15", "env": {"DEVELOPER_DIR": "x"}, "steps": [init, {"run": (
        "swift build --configuration release --product App\n"
        "swift build --configuration debug --product AppTests\n"
    )}]}
    assert swift_scan_gaps(scan, script, launcher) == ["the scan runs 2 swift builds"]
    scan["steps"][1]["run"] = "swift --version\nswift build --configuration release --product App\n"
    assert swift_scan_gaps(scan, script, launcher) == []


def test_the_code_readers_see_a_path_built_from_the_root_or_reached_with_dots():
    """The controls for the two code readers."""
    module = REPO / "backend" / "scripts" / "demo.py"
    source = (
        'ROOT = Path(__file__).resolve().parents[2]\n'
        'DOCS = ROOT / "docs"\n'
        'GUIDE = DOCS / "testing.md"\n'
        'POLICY = REPO_ROOT / "dashboard" / "csp-policy.json"\n'
        'def page(name):\n'
        '    return ROOT / "docs" / name\n'
        'LOCAL = Path(__file__).parent / "fixtures" / "x.json"\n'
    )
    assert named_paths(module, source) == {"docs/testing.md", "dashboard/csp-policy.json", "docs"}
    tops = {"backend", "launcher", "dashboard", "docs"}
    source = (
        'import data from "../../../../backend/tests/fixtures/a.json";\n'
        'const tracker = join(src, "../../backend/tracker");\n'
        'import { x } from "../../api/client";\n'
        'import { y } from "../dashboard/src/z";\n'
    )
    assert reached_from(source, tops) == {"backend/tests/fixtures/a.json", "backend/tracker"}


@pytest.mark.parametrize("name", TIERED)
def test_the_gate_decision_reads_globs_as_this_test_does(name):
    spec = importlib.util.spec_from_file_location(
        "ci_changes", REPO / "launcher" / "macos" / "Tools" / "ci_changes.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    _, paths = _gate_tier(name)
    for path in _tracked():
        assert script.matches(path, paths) == covered(path, paths), path


def matrix_jobs_skipped_whole(data: dict) -> list[str]:
    """Matrix jobs whose `if:` depends on a tier or the draft state: skipped whole, they report
    one unsuffixed check."""
    return sorted(
        job_id for job_id, job in (data.get("jobs") or {}).items()
        if "matrix" in (job.get("strategy") or {})
        and any(reason in str(job.get("if", "")) for reason in ("needs.changes.outputs", DRAFT))
    )


#: The matrix jobs a change or a draft may skip whole. Skipped whole, a matrix job reports one
#: check under its bare name in place of one per entry, so only a job whose entries no required
#: check names may skip: `backend` stands for every backend shard, `windows` for every Windows
#: lane and `dashboard` for every `ux` shard (REQUIRED_CHECKS); nothing requires CodeQL's scans.
SKIPPED_WHOLE = {"backend.yml": ["checks"], "codeql.yml": ["analyze"], "dashboard.yml": ["ux"], "windows.yml": ["checks"]}


@pytest.mark.parametrize("name", (*GATES, "codeql.yml"))
def test_only_a_matrix_no_required_check_names_by_entry_is_skipped_whole(name):
    assert matrix_jobs_skipped_whole(yaml.safe_load((WORKFLOWS / name).read_text())) == SKIPPED_WHOLE.get(name, [])


def test_a_matrix_job_skipped_whole_is_reported():
    """The control for the test above."""
    data = {"jobs": {
        "ux": {"if": "needs.changes.outputs.dashboard == 'true'", "strategy": {"matrix": {"shard": [1, 2]}}},
        "steps": {"if": "${{ !cancelled() }}", "strategy": {"matrix": {"shard": [1, 2]}}},
        "scan": {"if": "${{ !github.event.pull_request.draft }}", "strategy": {"matrix": {"language": ["a", "b"]}}},
        "lint": {"if": "needs.changes.outputs.dashboard == 'true'"},
    }}
    assert matrix_jobs_skipped_whole(data) == ["scan", "ux"]


def skipped_whole_name_gaps(data: dict, required: str | None) -> list[str]:
    """How the one check a matrix job skipped whole reports would read badly or pass for another.

    Its name is taken as written: an expression in it is shown unexpanded, and a name equal to
    the required check would let the skipped job report under the check that stands for it.
    """
    gaps = []
    for job_id in matrix_jobs_skipped_whole(data):
        name = str(data["jobs"][job_id].get("name", job_id))
        if "${{" in name:
            gaps.append(f"{job_id}: skipped whole, it reports as {name}")
        if name == required:
            gaps.append(f"{job_id}: skipped whole, it reports as the required {required} check")
    return gaps


@pytest.mark.parametrize("name", sorted(SKIPPED_WHOLE))
def test_a_matrix_job_skipped_whole_reports_under_a_plain_name_of_its_own(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    assert skipped_whole_name_gaps(data, REQUIRED_CHECKS.get(name)) == []


def test_a_skipped_matrix_job_with_a_template_or_the_required_name_is_reported():
    """The control for the test above."""
    data = _windows()
    checks = data["jobs"]["checks"]
    checks["name"] = "windows (${{ matrix.lane }})"
    assert skipped_whole_name_gaps(data, "windows") == ["checks: skipped whole, it reports as windows (${{ matrix.lane }})"]
    checks["name"] = "windows"
    assert skipped_whole_name_gaps(data, "windows") == ["checks: skipped whole, it reports as the required windows check"]


@pytest.mark.parametrize("name", TIERED)
def test_a_failed_decision_runs_the_gate(name):
    """A job after `changes` runs when the decision fails, and reads an empty answer as yes."""
    data = yaml.safe_load((WORKFLOWS / name).read_text())
    for job_id, job in data["jobs"].items():
        if job.get("needs") == "changes":
            assert "!cancelled()" in job["if"], job_id
            assert "== 'true'" not in job["if"], job_id


def evaluate(expression: str, values: Mapping[str, object]) -> object:
    """A GitHub expression of `==`, `!=`, `!`, `&&`, `||` and parentheses over the contexts and
    status functions in `values`. `!` binds to the one context or call after it, as on GitHub."""
    expression = re.sub(r"\$\{\{|\}\}", "", expression)
    # A context missing from `values` raises KeyError, so a new condition fails loudly.
    operand = r"\b[a-z_]+(?:(?:\.[a-z_]+)+\b|\(\))"
    expression = re.sub(rf"!\s*({operand})", r"(not \1)", expression)
    if re.search(r"![^=]", expression):
        raise NotImplementedError("only one context or call is negated here; teach this test first")
    expression = re.sub(operand, lambda found: repr(values[found[0]]), expression)
    return eval(expression.replace("&&", " and ").replace("||", " or "), {"__builtins__": {}})  # noqa: S307 - built from the workflow file only


def expand(template: str, values: Mapping[str, object]) -> str:
    """A workflow string with its one expression written out the way GitHub writes it."""
    value = evaluate(template, values)
    if value is None:
        return ""
    return str(value).lower() if isinstance(value, bool) else str(value)


#: What the backend gate runs for each answer of its `changes` job; an empty answer is a failed decision.
SUITES = {
    ("true", "false"): "whole",
    ("true", "true"): "whole",
    ("false", "true"): "reads_docs",
    ("false", "false"): "repo_wide",
    ("", ""): "whole",
}


def suite_gaps(job: dict, markers: set[str]) -> list[str]:
    """How a backend `checks` job's choice of tests differs from SUITES."""
    gaps = []
    for (backend, docs), want in SUITES.items():
        got = evaluate(job["env"]["SUITE"], {"needs.changes.outputs.backend": backend, "needs.changes.outputs.docs": docs})
        if got != want:
            gaps.append(f"backend {backend or 'unknown'}, docs {docs or 'unknown'}: runs {got}, not {want}")
    steps = {step["if"]: step["run"] for step in job["steps"] if "pytest" in str(step.get("run", ""))}
    if steps.keys() != {"env.SUITE == 'whole'", "env.SUITE != 'whole'"}:
        gaps.append(f"pytest steps run on {sorted(steps)}")
    elif re.search(r"pytest\b.*\s-m\s", steps["env.SUITE == 'whole'"]) or '-m "$SUITE"' not in steps["env.SUITE != 'whole'"]:
        gaps.append("the whole suite is narrowed, or a narrower one is not chosen by SUITE")
    # `-m` with a marker nothing carries selects no test, and the run then fails with no word on why.
    gaps += [f"no test carries the `{name}` marker" for name in set(SUITES.values()) - {"whole"} - markers]
    return gaps


def _markers() -> set[str]:
    ini = configparser.ConfigParser()
    ini.read(REPO / "backend" / "pytest.ini")
    return {line.split(":", 1)[0].strip() for line in ini["pytest"]["markers"].splitlines() if line.strip()}


def test_the_backend_runs_the_tests_a_change_can_break():
    """A backend input runs the whole suite; otherwise the tests that read past backend/, and
    only those that read documentation when nothing else changed."""
    data = yaml.safe_load((WORKFLOWS / "backend.yml").read_text())
    assert suite_gaps(data["jobs"]["checks"], _markers()) == []
    decide = next(step for step in data["jobs"]["changes"]["steps"] if step.get("id") == "decide")
    assert data["jobs"]["changes"]["outputs"]["docs"] == "${{ steps.decide.outputs.docs }}"
    assert _lines(decide["env"]["DOCS_PATHS"]) == ["**.md", "docs/images/**"]


def test_a_backend_choice_off_the_table_is_reported():
    """The control for the test above: docs-only checked first, and a marker pytest.ini lacks."""
    job = {
        "env": {"SUITE": "${{ needs.changes.outputs.docs == 'true' && 'reads_docs' || "
                         "needs.changes.outputs.backend != 'false' && 'whole' || 'repo_wide' }}"},
        "steps": [
            {"if": "env.SUITE == 'whole'", "run": "python -m pytest -q"},
            {"if": "env.SUITE != 'whole'", "run": 'python -m pytest -q -m "$SUITE"'},
        ],
    }
    assert suite_gaps(job, {"repo_wide"}) == [
        "backend true, docs true: runs reads_docs, not whole",
        "no test carries the `reads_docs` marker",
    ]
    job["steps"][0]["run"] = "python -m pytest -q -m repo_wide"
    assert "the whole suite is narrowed, or a narrower one is not chosen by SUITE" in suite_gaps(job, {"repo_wide", "reads_docs"})


def shard_gaps(job: dict) -> list[str]:
    """How a sharded job's matrix and its `--shard INDEX/TOTAL` runs disagree."""
    shards = sorted((job.get("strategy") or {}).get("matrix", {}).get("shard") or [])
    gaps = []
    for step in job.get("steps") or []:
        run = str(step.get("run") or "")
        if "pytest" not in run:
            continue
        found = re.search(r"--shard=\$\{\{ matrix\.shard \}\}/(\d+)\b", run)
        if not found:
            gaps.append(f"{step.get('name')}: runs the whole selection on every shard")
        elif shards != list(range(1, int(found.group(1)) + 1)):
            gaps.append(f"{step.get('name')}: cuts {found.group(1)} shards, the matrix runs {shards}")
    return gaps


def test_the_backend_shards_together_run_the_whole_suite():
    """Too few shards for the cut leaves files unrun with every check green; one
    pytest step without the cut runs the suite on each shard."""
    data = yaml.safe_load((WORKFLOWS / "backend.yml").read_text())
    assert shard_gaps(data["jobs"]["checks"]) == []


def test_a_shard_cut_the_matrix_does_not_match_is_reported():
    job = {
        "strategy": {"matrix": {"shard": [1, 2]}},
        "steps": [
            {"name": "three", "run": "python -m pytest --shard=${{ matrix.shard }}/3"},
            {"name": "whole", "run": "python -m pytest -m repo_wide"},
            {"name": "two", "run": "python -m pytest --shard=${{ matrix.shard }}/2"},
            {"name": "lint", "run": "ruff check tracker"},
        ],
    }
    assert shard_gaps(job) == [
        "three: cuts 3 shards, the matrix runs [1, 2]",
        "whole: runs the whole selection on every shard",
    ]


#: The lanes `deploy/check_local.py windows --windows-lane` runs in CI; `all` is local only.
WINDOWS_LANES = {"checkpoints", "engine", "native", "suite"}


def windows_shard_gaps(job: dict) -> list[str]:
    """How the Windows lanes' matrix and the suite's `--shard INDEX/TOTAL` cut disagree.

    The Windows job runs pytest through `check_local.py`, which takes the shard
    from the matrix entry and the count from SUITE_SHARDS; every lane is one
    `include` entry and the suite has one per shard.
    """
    entries = (job.get("strategy") or {}).get("matrix", {}).get("include") or []
    check = next((s for s in job.get("steps") or [] if "check_local.py windows" in str(s.get("run", ""))), {})
    total = int((check.get("env") or {}).get("SUITE_SHARDS") or 0)
    gaps = []
    lanes = {entry.get("lane") for entry in entries}
    if lanes != WINDOWS_LANES:
        gaps.append(f"runs lanes {sorted(map(str, lanes))}, not {sorted(WINDOWS_LANES)}")
    gaps += [f"the {e['lane']} lane is cut into shards" for e in entries if e.get("lane") != "suite" and "shard" in e]
    shards = sorted(e.get("shard", 0) for e in entries if e.get("lane") == "suite")
    if shards != list(range(1, total + 1)):
        gaps.append(f"cuts the suite into {total} shards, the matrix runs {shards}")
    run = str(check.get("run", ""))
    if "--shard" not in run or "$env:WINDOWS_SHARD/$env:SUITE_SHARDS" not in run:
        gaps.append("runs the whole suite on every shard")
    if (check.get("env") or {}).get("WINDOWS_SHARD") != "${{ matrix.shard }}":
        gaps.append("does not take its shard from the matrix")
    return gaps


def test_the_windows_suite_shards_together_run_the_whole_suite():
    """Too few matrix entries for the cut leaves test files unrun on Windows with
    every check green; a cut the check step does not pass runs the suite on each."""
    data = yaml.safe_load((WORKFLOWS / "windows.yml").read_text())
    assert windows_shard_gaps(data["jobs"]["checks"]) == []


def test_a_windows_cut_the_matrix_does_not_match_is_reported():
    check = {
        "env": {"WINDOWS_LANE": "${{ matrix.lane }}", "WINDOWS_SHARD": "${{ matrix.shard }}", "SUITE_SHARDS": 3},
        "run": "python deploy/check_local.py windows --windows-lane $env:WINDOWS_LANE --output $output",
    }
    job = {
        "strategy": {"matrix": {"include": [
            {"lane": "checkpoints"}, {"lane": "engine", "shard": 1},
            {"lane": "suite", "shard": 1}, {"lane": "suite", "shard": 2},
        ]}},
        "steps": [{"name": "setup", "run": "python -m venv .venv"}, check],
    }
    assert windows_shard_gaps(job) == [
        "runs lanes ['checkpoints', 'engine', 'suite'], not ['checkpoints', 'engine', 'native', 'suite']",
        "the engine lane is cut into shards",
        "cuts the suite into 3 shards, the matrix runs [1, 2]",
        "runs the whole suite on every shard",
    ]


def test_each_windows_runner_uploads_its_own_results():
    """Two runners uploading under one artifact name fail the second upload and
    lose its outcomes; the name follows the output folder the check step names."""
    job = yaml.safe_load((WORKFLOWS / "windows.yml").read_text())["jobs"]["checks"]
    check = next(s for s in job["steps"] if s.get("id") == "check")
    upload = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@"))
    assert upload["with"]["name"] == "windows-test-results-${{ steps.check.outputs.run }}"
    assert '"run=$run" >> $env:GITHUB_OUTPUT' in check["run"]
    assert '$run = "$run-$env:WINDOWS_SHARD"' in check["run"]
    assert "Join-Path \"$env:SystemDrive\\rb\" $run" in check["run"]


#: The checks the ruleset "main takes changes that pass the gates" requires: one job per
#: gate that stands for every other job in its workflow. Changing this map means changing
#: the ruleset in the same breath (docs/testing.md#required-checks).
REQUIRED_CHECKS = {
    "backend.yml": "backend",
    "contract-drift.yml": "regen-diff",
    "dashboard.yml": "dashboard",
    "hygiene.yml": "hygiene",
    "mac-launcher.yml": "mac-launcher",
    "windows.yml": "windows",
}
RESULT = re.compile(r"\$\{\{ needs\.([\w-]+)\.result \}\}")
DECISION = re.compile(r"needs\.changes\.outputs\.\w+")


def _needed(env: dict[str, str], draft: bool | None, decision: str) -> dict[str, str]:
    """The aggregate's `NEEDED_` values when every answer of the `changes` job is `decision`."""
    return {
        key: expand(value, {DRAFT: draft, **dict.fromkeys(DECISION.findall(value), decision)})
        for key, value in env.items() if key.startswith("NEEDED_")
    }


def _aggregate_passes(run: str, env: dict[str, str]) -> bool:
    """Whether the aggregate's Python step exits 0 with `env` as its whole environment."""
    keep = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT")}
    done = subprocess.run([sys.executable, "-c", run], env={**keep, **env}, capture_output=True, text=True, check=False)
    return done.returncode == 0


def aggregate_gaps(data: dict, name: str) -> list[str]:
    """How the one job named `name` can pass while a job beside it did not.

    Its step is run, not read: with every part passed it must pass, and with any one
    part failed, cancelled or skipped it must fail, unless the change did not need
    that part (its `NEEDED_` decision is 'false'). An empty decision is a failed
    `changes` job, which skips a part the change may well have needed.
    """
    jobs = data.get("jobs") or {}
    named = [job_id for job_id, job in jobs.items() if check_name(job_id, job) == name]
    if len(named) != 1:
        return [f"{len(named)} jobs named {name}"]
    result = jobs[named[0]]
    needs = result.get("needs") or []
    needs = [needs] if isinstance(needs, str) else needs
    parts = [job_id for job_id in needs if job_id != "changes"]
    # `changes` is waited on but never read: a failed decision runs every part in full.
    gaps = [f"does not wait on {job_id}" for job_id in jobs if job_id not in (named[0], *needs)]
    if result.get("if") != "${{ always() }}":
        gaps.append(f"runs if {result.get('if')}: skipped, it would count as passed")
    steps = result.get("steps") or []
    if result.get("continue-on-error") or any(s.get("continue-on-error") for s in steps):
        gaps.append("continues on error: a failed test still passes it")
    if any("if" in step for step in steps):
        gaps.append("its step has a condition: skipped, the job would pass")
    if len(steps) != 1 or steps[0].get("shell") != "python":
        return [*gaps, "decides in something other than one Python step"]
    env = {str(k): str(v) for k, v in (steps[0].get("env") or {}).items()}
    reads = {found[1]: key for key, value in env.items() if (found := RESULT.fullmatch(value))}
    decisions = [key for key, value in env.items() if key.startswith("NEEDED_") and DECISION.search(value)]
    gaps += [f"does not read the result of {job_id}" for job_id in parts if job_id not in reads]

    def passes(results: dict[str, str], decision: str) -> bool:
        values = {reads[job_id]: results.get(job_id, "success") for job_id in parts if job_id in reads}
        return _aggregate_passes(steps[0]["run"], {**values, **_needed(env, False, decision)})

    if not all(passes({}, decision) for decision in ("true", "false")):
        gaps.append("fails when every part passed")
    for job_id in parts:
        for outcome, decision, why in (("failure", "false", ""), ("cancelled", "false", ""),
                                       ("skipped", "true", " though the change needed it"),
                                       ("skipped", "", " after a failed decision")):
            if passes({job_id: outcome}, decision):
                gaps.append(f"passes when {job_id} was {outcome}{why}")
        # A part with a decision of its own, or one its `if:` skips by the decision, may be
        # skipped when the change did not need it.
        decided = reads.get(job_id, "").replace("RESULT_", "NEEDED_", 1) in decisions \
            or "needs.changes.outputs" in str(jobs[job_id].get("if", ""))
        if job_id in reads and decided and not passes({job_id: "skipped"}, "false"):
            gaps.append(f"fails when {job_id} was skipped and the change did not need it")
    return gaps


@pytest.mark.parametrize(("workflow", "check"), sorted(REQUIRED_CHECKS.items()))
def test_each_required_check_passes_only_when_every_job_beside_it_did(workflow, check):
    """A required check that a cancelled run skips counts as passed, so each one runs
    `always()`, waits on every job in its workflow and fails unless each of them passed."""
    assert aggregate_gaps(yaml.safe_load((WORKFLOWS / workflow).read_text()), check) == []


def test_every_gate_has_one_required_check_and_it_names_a_job():
    """The required names are real check names: a name no job reports would hold every pull
    request forever, and a gate with none would merge whatever it found."""
    assert set(REQUIRED_CHECKS) == set(GATES)
    for workflow, check in REQUIRED_CHECKS.items():
        assert check_names(yaml.safe_load((WORKFLOWS / workflow).read_text())).count(check) == 1, workflow


def _windows() -> dict:
    return yaml.safe_load((WORKFLOWS / "windows.yml").read_text())


def test_a_required_check_that_can_pass_over_a_job_is_reported():
    """The controls for the two tests above."""
    assert aggregate_gaps({"jobs": {"changes": {}, "checks": {}}}, "windows") == ["0 jobs named windows"]
    data = _windows()
    data["jobs"]["result"]["if"] = "${{ !cancelled() }}"
    data["jobs"]["installer"] = {"name": "windows (installer)"}
    assert aggregate_gaps(data, "windows") == [
        "does not wait on installer",
        "runs if ${{ !cancelled() }}: skipped, it would count as passed",
    ]
    data = _windows()
    data["jobs"]["result"]["steps"] = [{"env": {"LANES": "${{ needs.checks.result }}"}, "run": 'test "$LANES" = success'}]
    assert aggregate_gaps(data, "windows") == ["decides in something other than one Python step"]
    data = _windows()
    data["jobs"]["result"]["steps"][0]["env"] = {}
    assert aggregate_gaps(data, "windows")[0] == "does not read the result of checks"
    data = _windows()
    data["jobs"]["result"]["needs"] = "checks"
    data["jobs"]["result"]["steps"][0]["if"] = "${{ false }}"
    assert aggregate_gaps(data, "windows") == [
        "does not wait on changes",
        "its step has a condition: skipped, the job would pass",
    ]
    tolerant = _windows()
    tolerant["jobs"]["result"]["continue-on-error"] = True
    assert aggregate_gaps(tolerant, "windows") == ["continues on error: a failed test still passes it"]


def test_a_required_check_whose_step_lets_a_part_through_is_reported():
    """The controls for the step itself: a skip taken as a pass, a step that cannot fail and one
    that cannot pass."""
    data = _windows()
    step = data["jobs"]["result"]["steps"][0]
    step["run"] = step["run"].replace('r == "success" or', 'r in ("success", "skipped") or')
    assert aggregate_gaps(data, "windows") == [
        "passes when checks was skipped though the change needed it",
        "passes when checks was skipped after a failed decision",
    ]
    step["run"] = "pass"
    assert aggregate_gaps(data, "windows") == [
        "passes when checks was failure",
        "passes when checks was cancelled",
        "passes when checks was skipped though the change needed it",
        "passes when checks was skipped after a failed decision",
    ]
    step["run"] = "raise SystemExit(1)"
    assert aggregate_gaps(data, "windows") == [
        "fails when every part passed",
        "fails when checks was skipped and the change did not need it",
    ]
    # A part the decision skips whole, read without its decision, fails every change that skips it.
    data = _windows()
    del data["jobs"]["result"]["steps"][0]["env"]["NEEDED_checks"]
    assert aggregate_gaps(data, "windows") == ["fails when checks was skipped and the change did not need it"]
    # A decision-skipped part whose decision read as 'true' must not pass skipped either.
    mac = yaml.safe_load((WORKFLOWS / "mac-launcher.yml").read_text())
    mac_step = mac["jobs"]["result"]["steps"][0]
    mac_step["run"] = mac_step["run"].replace('== "false"', '!= "true"')
    assert aggregate_gaps(mac, "mac-launcher") == [
        "passes when build was skipped after a failed decision",
        "passes when bundle was skipped after a failed decision",
    ]
    # And one that fails a part the change did not need would hold every pull request.
    mac = yaml.safe_load((WORKFLOWS / "mac-launcher.yml").read_text())
    mac_step = mac["jobs"]["result"]["steps"][0]
    mac_step["run"] = mac_step["run"].replace('r == "success" or', 'r == "success" or False and')
    assert aggregate_gaps(mac, "mac-launcher") == [
        "fails when build was skipped and the change did not need it",
        "fails when bundle was skipped and the change did not need it",
    ]


def test_the_dashboard_check_before_its_aggregate_is_reported():
    """The control on the shape the dashboard had: its required job did the work under
    `!cancelled()`, and the `ux` shards stood beside it."""
    data = yaml.safe_load((WORKFLOWS / "dashboard.yml").read_text())
    del data["jobs"]["result"]
    data["jobs"]["checks"]["name"] = "dashboard"
    gaps = aggregate_gaps(data, "dashboard")
    assert gaps[:3] == [
        "does not wait on ux",
        "does not wait on workbench",
        "runs if ${{ !cancelled() && !github.event.pull_request.draft && needs.changes.outputs.dashboard != 'false' }}: "
        "skipped, it would count as passed",
    ]


# A draft pull request starts none of the heavy jobs. GitHub keeps a commit's checks when the
# draft is marked ready, so a required check must not exist on a draft's commit at all: passed
# or skipped, it would let the commit merge in the moments before the full run reports.

#: The workflows whose jobs wait until a pull request is ready; the other gate, hygiene, is short
#: enough to run on a draft, and its check is then a full one.
HEAVY = tuple(sorted({*GATES, "codeql.yml"} - {"hygiene.yml"}))
PULL_REQUEST_TYPES = {"opened", "synchronize", "reopened", "ready_for_review"}
STATUS_FUNCTION = re.compile(r"\b(?:always|cancelled|failure|success)\(\)")


def jobs_run(data: dict, draft: bool | None, decision: str) -> dict[str, str]:
    """Each job's result for one event, when every job that starts succeeds.

    `draft` is None for an event that is not a pull request's, and `decision` is every answer of
    the `changes` job. A job whose `if:` names no status function also waits on its needs passing.
    """
    results: dict[str, str] = {}
    for job_id, job in data["jobs"].items():
        needs = job.get("needs") or []
        needs = [needs] if isinstance(needs, str) else needs
        condition = str(job.get("if", "success()"))
        # An `if:` needs no `${{ }}`, and a skipped `changes` job answers nothing.
        answer = decision if results.get("changes") == "success" else ""
        passed = all(results[need] == "success" for need in needs)
        values = {DRAFT: draft, "always()": True, "cancelled()": False, "success()": passed,
                  **dict.fromkeys(DECISION.findall(condition), answer)}
        runs = bool(evaluate(condition, values)) and (passed or bool(STATUS_FUNCTION.search(condition)))
        results[job_id] = "success" if runs else "skipped"
    return results


def draft_gaps(data: dict, required: str | None) -> list[str]:
    """How a heavy workflow spends runners on a draft, or lets a draft's commit merge unchecked."""
    gaps = []
    types = set((triggers(data).get("pull_request") or {}).get("types") or ())
    if types != PULL_REQUEST_TYPES:
        gaps.append(f"runs on pull request types {sorted(types)}")
    aggregate = [job_id for job_id, job in data["jobs"].items() if required and check_name(job_id, job) == required]
    on_draft = jobs_run(data, True, "true")
    gaps += [f"{job_id} runs on a draft" for job_id, result in on_draft.items() if result != "skipped" and job_id not in aggregate]
    for draft, event in ((False, "a ready pull request"), (None, "a push")):
        ran = jobs_run(data, draft, "true")
        gaps += [f"{job_id} does not run on {event}" for job_id, result in ran.items() if result != "success"]
    for job_id in aggregate:
        job = data["jobs"][job_id]
        if check_name(job_id, job, draft=True) == required:
            gaps.append(f"a draft's commit carries the required {required} check")
        if check_name(job_id, job, draft=None) != required:
            gaps.append(f"a push does not report the {required} check")
        step = job["steps"][0]
        env = {key: str(value) for key, value in step["env"].items()}
        results = {key: on_draft[found[1]] for key, value in env.items() if (found := RESULT.fullmatch(value))}
        if not _aggregate_passes(step["run"], {**results, **_needed(env, True, "")}):
            gaps.append(f"{job_id} fails on a healthy draft")
    return gaps


@pytest.mark.parametrize("name", HEAVY)
def test_a_draft_runs_no_heavy_job_and_reports_no_required_check(name):
    """Marked ready, the pull request runs everything; until then its commit has no required
    check, which holds the merge, and no failed one either."""
    assert draft_gaps(yaml.safe_load((WORKFLOWS / name).read_text()), REQUIRED_CHECKS.get(name)) == []


def test_hygiene_checks_a_draft_in_full():
    """It reports its required check on a draft, so there every job beside it must run too."""
    data = yaml.safe_load((WORKFLOWS / "hygiene.yml").read_text())
    for draft in (True, False, None):
        assert set(jobs_run(data, draft, "").values()) == {"success"}
        assert [check_name(job_id, job, draft) for job_id, job in data["jobs"].items()].count("hygiene") == 1


def test_a_draft_that_could_merge_unchecked_or_burn_a_runner_is_reported():
    """The controls for the two tests above."""
    data = _windows()
    data["jobs"]["result"]["name"] = "windows"
    assert draft_gaps(data, "windows") == ["a draft's commit carries the required windows check"]
    # The name alone moved: the draft then shows a red check, which reads as a broken change.
    data = _windows()
    data["jobs"]["result"]["steps"][0]["env"]["NEEDED_checks"] = "${{ needs.changes.outputs.windows }}"
    assert draft_gaps(data, "windows") == ["result fails on a healthy draft"]
    # A skipped `changes` job answers nothing, and no answer runs the lanes.
    data = _windows()
    data["jobs"]["checks"]["if"] = "${{ !cancelled() && needs.changes.outputs.windows != 'false' }}"
    assert draft_gaps(data, "windows") == ["checks runs on a draft"]
    # GitHub's own list of types leaves out the event that starts the full run.
    data = _windows()
    triggers(data)["pull_request"] = None
    assert draft_gaps(data, "windows") == ["runs on pull request types []"]
    # The condition the wrong way round.
    data = _windows()
    data["jobs"]["checks"]["if"] = "${{ !cancelled() && github.event.pull_request.draft }}"
    assert draft_gaps(data, "windows") == [
        "checks runs on a draft",
        "checks does not run on a ready pull request",
        "checks does not run on a push",
    ]


SUPERSEDED = {
    "group": "${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}",
    "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
}


@pytest.mark.parametrize("name", sorted({*HEAVY, *GATES}))
def test_a_second_push_to_a_pull_request_stops_the_first_ones_run(name):
    """A pull request is one group per workflow, and only its runs are cancelled: a push to main
    or a manual run has a group of its own."""
    assert yaml.safe_load((WORKFLOWS / name).read_text())["concurrency"] == SUPERSEDED


def lock_check_gaps(job: dict) -> list[str]:
    """How the native lane could let a build rewrite a lock file unnoticed."""
    steps = job.get("steps") or []
    check = next((i for i, s in enumerate(steps) if s.get("id") == "check"), None)
    lock = next((i for i, s in enumerate(steps) if "git diff --exit-code" in str(s.get("run", ""))
                 and "packages.lock.json" in str(s.get("run", ""))), None)
    if lock is None:
        return ["no step fails on a rewritten packages.lock.json"]
    gaps = []
    if check is None or lock < check:
        gaps.append("the lock check runs before the lane builds")
    if "matrix.lane == 'native'" not in str(steps[lock].get("if", "")):
        gaps.append("the lock check is not tied to the native lane")
    if steps[lock].get("continue-on-error"):
        gaps.append("the lock check continues on error")
    return gaps


def test_the_native_lane_fails_when_a_build_rewrites_a_lock_file():
    """Restores outside locked mode rewrite a stale lock and pass, and the release build's
    locked restore then fails: a Dependabot SDK or package PR is caught here instead."""
    job = yaml.safe_load((WORKFLOWS / "windows.yml").read_text())["jobs"]["checks"]
    assert lock_check_gaps(job) == []


def test_a_missing_or_misplaced_lock_check_is_reported():
    """The control for the test above."""
    job = yaml.safe_load((WORKFLOWS / "windows.yml").read_text())["jobs"]["checks"]
    steps = job["steps"]
    lock = next(s for s in steps if "packages.lock.json" in str(s.get("run", "")))
    moved = {**job, "steps": [lock, *(s for s in steps if s is not lock)]}
    assert lock_check_gaps(moved) == ["the lock check runs before the lane builds"]
    lock_any_lane = {**job, "steps": [{**s, "if": "always()"} if s is lock else s for s in steps]}
    assert lock_check_gaps(lock_any_lane) == ["the lock check is not tied to the native lane"]
    assert lock_check_gaps({**job, "steps": [s for s in steps if s is not lock]}) == [
        "no step fails on a rewritten packages.lock.json"]


def _local_browser_image() -> str:
    """The image `deploy/check_local.py` runs the browsers in, with `{version}` unfilled."""
    tree = ast.parse((REPO / "deploy" / "check_local.py").read_text())
    for node in tree.body:
        targets = [node.target] if isinstance(node, ast.AnnAssign) else getattr(node, "targets", [])
        if any(isinstance(t, ast.Name) and t.id == "PLAYWRIGHT_IMAGE" for t in targets):
            return ast.literal_eval(node.value)
    raise AssertionError("deploy/check_local.py names no PLAYWRIGHT_IMAGE")


def _locked_playwright() -> str:
    lock = json.loads((REPO / "dashboard" / "package-lock.json").read_text())
    return lock["packages"]["node_modules/@playwright/test"]["version"]


#: Every job that runs a browser, each pinned to the image of the locked Playwright
#: version: the `ux` shards and the `workbench` sweep.
BROWSER_JOBS = ("ux", "workbench")


def browser_image_gaps(data: dict, local_image: str, locked: str, job_id: str = "ux") -> list[str]:
    """How a browser job's browsers can differ from the ones the local Docker run uses."""
    job = (data.get("jobs") or {}).get(job_id) or {}
    gaps = []
    image = str((job.get("container") or {}).get("image", ""))
    name, _, digest = image.partition("@")
    if name != local_image.format(version=locked):
        gaps.append(f"{job_id} runs in {name or 'no container'}, not {local_image.format(version=locked)}")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        gaps.append(f"{job_id} pins no digest: {image or 'no container'}")
    for step in job.get("steps") or []:
        run = str(step.get("run") or "")
        if re.search(r"playwright install|apt-get|ms-playwright", run + str(step.get("with") or "")):
            gaps.append(f"{step.get('name') or run}: installs what the image already holds")
    return gaps


@pytest.mark.parametrize("job_id", BROWSER_JOBS)
def test_the_browser_jobs_run_the_browsers_the_local_run_uses(job_id):
    """Each shard and the workbench sweep run in the Playwright image of the locked
    version, as `check_local.py ux --docker-browsers` does, and install nothing over
    it: a per-job install from the Ubuntu mirror can stall it before any test.
    A Playwright upgrade fails here until every image's tag and digest move with it."""
    data = yaml.safe_load((WORKFLOWS / "dashboard.yml").read_text())
    assert browser_image_gaps(data, _local_browser_image(), _locked_playwright(), job_id) == []


def test_a_ux_shard_off_the_local_image_is_reported():
    """The control for the test above: an older tag, a tag without a digest and a
    reinstall on top each fail it."""
    local = "mcr.microsoft.com/playwright:v{version}-noble"
    data = {"jobs": {"ux": {
        "container": {"image": "mcr.microsoft.com/playwright:v1.50.0-noble"},
        "steps": [{"name": "install playwright system libraries", "run": "npx playwright install-deps chromium"}],
    }}}
    assert browser_image_gaps(data, local, "1.64.1") == [
        "ux runs in mcr.microsoft.com/playwright:v1.50.0-noble, not mcr.microsoft.com/playwright:v1.64.1-noble",
        "ux pins no digest: mcr.microsoft.com/playwright:v1.50.0-noble",
        "install playwright system libraries: installs what the image already holds",
    ]
    pinned = {"jobs": {"ux": {"container": {"image": "mcr.microsoft.com/playwright:v1.64.1-noble@sha256:" + "a" * 64}}}}
    assert browser_image_gaps(pinned, local, "1.64.1") == []


# The Windows release is signed with a certificate no timestamp limits and no one can
# recall, so the signing secrets meet only code that is on main. A run uses the
# workflow file of the ref it starts from: a release's is the tag's, a run by hand's
# is its branch's. The sign job therefore runs only by hand from main, runs main's
# own tools, and refuses a tag main does not hold before any step names a secret.
SIGNING_RUNS = (
    ("release", "refs/tags/v1.2.3", False),
    ("workflow_dispatch", "refs/heads/feature", False),
    ("workflow_dispatch", "refs/tags/v1.2.3", False),
    ("push", "refs/heads/main", False),
    ("workflow_dispatch", "refs/heads/main", True),
)


def runs_when(condition: str, event: str, ref: str) -> bool:
    """A job `if:` for one event and ref with the build done."""
    values = {"github.event_name": event, "github.ref": ref, "needs.build.outputs.identity": "true"}
    return bool(evaluate(condition, values))


def signing_gaps(job: dict) -> list[str]:
    gaps = [
        f"signs on {event} from {ref}" if signs else f"does not sign on {event} from {ref}"
        for event, ref, expected in SIGNING_RUNS
        if (signs := runs_when(str(job.get("if", "true")), event, ref)) is not expected
    ]
    steps = job.get("steps") or []
    gaps += [
        f"checks out {step['with']['ref']}, not the workflow's own commit"
        for step in steps
        if str(step.get("uses", "")).startswith("actions/checkout@") and "ref" in (step.get("with") or {})
    ]
    # A secret named outside the steps, such as the job's `env`, reaches every step.
    job_wide = "secrets." in json.dumps({key: value for key, value in job.items() if key != "steps"})
    secret = 0 if job_wide else next((i for i, step in enumerate(steps) if "secrets." in json.dumps(step)), len(steps))
    ancestry = next(
        (i for i, step in enumerate(steps)
         if "git merge-base --is-ancestor" in str(step.get("run", "")) and "origin/main" in str(step.get("run", ""))),
        None,
    )
    if ancestry is None:
        gaps.append("never checks that main holds the tag")
    elif ancestry >= secret:
        gaps.append("checks that main holds the tag only after a step names a secret")
    return gaps


def test_only_main_signs_a_windows_release_and_only_a_tag_main_holds():
    data = yaml.safe_load((WORKFLOWS / "windows-release.yml").read_text())
    assert signing_gaps(data["jobs"]["sign"]) == []


def test_a_sign_job_a_tag_could_reach_is_reported():
    """The control for the test above: a job a release starts, that checks out and runs
    the tagged commit, with no ancestry check, fails it on each count."""
    secrets = {"name": "sign", "env": {"SIGNING_PFX": "${{ secrets.WINDOWS_SIGNING_PFX }}"}, "run": "python sign.py"}
    ancestry = {"name": "on main", "run": "git merge-base --is-ancestor $env:COMMIT origin/main"}
    tagged = {
        "if": "needs.build.outputs.identity == 'true' && (github.event_name == 'release' || github.ref == 'refs/heads/main')",
        "steps": [{"uses": "actions/checkout@v7", "with": {"ref": "${{ needs.build.outputs.commit }}"}}, secrets],
    }
    assert signing_gaps(tagged) == [
        "signs on release from refs/tags/v1.2.3",
        "signs on push from refs/heads/main",
        "checks out ${{ needs.build.outputs.commit }}, not the workflow's own commit",
        "never checks that main holds the tag",
    ]
    late = {"if": "github.ref == 'refs/heads/main'", "steps": [{"uses": "actions/checkout@v7"}, secrets, ancestry]}
    assert signing_gaps(late) == [
        "signs on push from refs/heads/main",
        "checks that main holds the tag only after a step names a secret",
    ]
    main_only = "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'"
    checkout = {"uses": "actions/checkout@v7"}
    assert signing_gaps({"if": main_only, "steps": [checkout, ancestry, secrets]}) == []
    job_wide = {"if": main_only, "env": secrets["env"], "steps": [checkout, ancestry, {"run": "python sign.py"}]}
    in_ancestry = {"if": main_only, "steps": [checkout, {**ancestry, "env": secrets["env"]}]}
    for job in (job_wide, in_ancestry):
        assert signing_gaps(job) == ["checks that main holds the tag only after a step names a secret"]


def windows_release_gaps(data: dict) -> list[str]:
    """The Windows release starts only by hand: a release event would build from the
    tag's own copy of the workflow a package no step uses, and hold the signing run
    behind it in the tag's queue. Its title names the release it builds."""
    gaps = [f"starts on {event}" for event in triggers(data) if event != "workflow_dispatch"]
    if "inputs.tag" not in str(data.get("run-name", "")):
        gaps.append("its runs are not titled with the tag")
    return gaps


def test_the_windows_release_runs_only_by_hand_and_names_its_tag():
    assert windows_release_gaps(yaml.safe_load((WORKFLOWS / "windows-release.yml").read_text())) == []


def test_a_windows_release_a_publication_starts_is_reported():
    """The control for the test above."""
    published = {True: {"release": {"types": ["published"]}, "workflow_dispatch": None}}
    assert windows_release_gaps(published) == ["starts on release", "its runs are not titled with the tag"]
    titled = {True: ["workflow_dispatch"], "run-name": "RoleBand ${{ inputs.tag }} for Windows"}
    assert windows_release_gaps(titled) == []


#: The .NET types a script may hand a secret to: none of them starts a program.
_IN_PROCESS_TYPE = re.compile(
    r"\[(?:System\.)?(?:Convert|Environment|IO\.File|Text\.Encoding|Security\.Cryptography\.[\w.]+)\]::",
    re.IGNORECASE)
_TYPE_MEMBER = re.compile(r"\[[\w.]+\]::")
_CALL = re.compile(rf"^(?:\$[\w:]+\s*=\s*)?{_TYPE_MEMBER.pattern}\w+(?:\.\w+)*\(")
#: What would still start a program from inside such a call: a command call, a pipeline or a
#: second statement, or a command in parentheses (a subexpression is one) other than a path cmdlet.
_RUNS_MORE = re.compile(r"[;&|]|(?<!\w)\(\s*(?!(?:Join|Split|Resolve)-Path\b)[A-Za-z._\\/~]", re.IGNORECASE)
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\`]|[\\`].)*\"")


def _masked(line: str, *, double: bool = True) -> str:
    """`line` with the text inside its quotes blanked and every position kept. Double-quoted text
    stays when `double` is false: it still expands `$(...)`."""
    def blank(match: re.Match[str]) -> str:
        text = match.group()
        return text if text[0] == '"' and not double else text[0] + " " * (len(text) - 2) + text[-1]
    return _QUOTED.sub(blank, line)


def _uncommented(line: str) -> str:
    comment = re.search(r"(?:^|\s)#", _masked(line))
    return line[:comment.start()] if comment else line


def _logical_lines(script: str) -> list[str]:
    """A script's lines without comments, continuations joined: a trailing backtick or backslash,
    or a parenthesis left open outside quotes."""
    lines: list[str] = []
    pending = ""
    for raw in script.splitlines():
        text = _uncommented(raw).strip()
        pending = f"{pending} {text}" if pending else text
        if pending.endswith(("`", "\\")):
            pending = pending[:-1]
        elif (masked := _masked(pending)).count("(") <= masked.count(")"):
            lines += [pending] if pending else []
            pending = ""
    return [*lines, pending] if pending else lines


def _secret_reference(names: set[str]) -> str:
    """A `${{ }}` expression that reads a secret, the run's token, or one of `names` from `env`."""
    alternatives = "|".join(sorted(map(re.escape, names))) or "(?!)"
    return (r"\$\{\{(?:(?!\}\}).)*?(?:\bsecrets\b|\bgithub\s*(?:\.\s*token\b|\[\s*['\"]token['\"])"
            rf"|\benv\s*(?:\.\s*(?:{alternatives})\b|\[\s*['\"](?:{alternatives})['\"]))")


def _secret_names(*envs: object) -> set[str]:
    """The variables a step sees holding a secret or the run's token, from the outermost `env` in:
    a step's own value replaces its job's, and a job's the workflow's. A value may name an outer
    variable as `env.NAME`."""
    names: set[str] = set()
    for env in envs:
        if isinstance(env, dict):
            outer = re.compile(_secret_reference(names), re.IGNORECASE)
            for name, value in env.items():
                if outer.search(str(value)):
                    names.add(name)
                else:
                    names.discard(name)
    return names


def _secret_reads(names: set[str]) -> re.Pattern[str]:
    """A script's read of one of `names`: `$X` or `${X}`, PowerShell's `env:` drive, .NET's
    GetEnvironmentVariable, or printenv."""
    alternatives = "|".join(sorted(map(re.escape, names))) or "(?!)"
    return re.compile(rf"\$\{{?(?:{alternatives})\b|\benv:[\\/]?(?:{alternatives})\b"
                      rf"|GetEnvironmentVariable\(\s*['\"](?:{alternatives})['\"]|\bprintenv\s+(?:{alternatives})\b",
                      re.IGNORECASE)


def _in_process(line: str) -> bool:
    """Whether the whole of `line` is one call on a .NET type that starts no program, with no
    other type's member and nothing that starts a program among its arguments."""
    call = _CALL.match(line)
    if call is None or _RUNS_MORE.search(_masked(line, double=False)) or any(
            not _IN_PROCESS_TYPE.match(member.group()) for member in _TYPE_MEMBER.finditer(line)):
        return False
    masked, depth = _masked(line), 0
    for index in range(call.end() - 1, len(masked)):
        depth += {"(": 1, ")": -1}.get(masked[index], 0)
        if depth == 0:
            return index == len(line) - 1
    return False


def secret_argument_gaps(data: dict) -> list[str]:
    """Where a step's script could hand a secret's value to another program as an argument.

    A process's arguments are readable by other processes on the machine and can reach logs
    that masking misses. So a script reads a secret only inside one call on a .NET type that
    starts no program, and a program that needs a secret is given the variable's name to read
    from its own environment. Any other line that reads a secret is reported, since a command
    line cannot be told apart from a harmless line by its shape, and so is a secret written into
    the script text with `${{ }}`. The check reads bash and PowerShell, and it follows a
    secret's own value, not a value a script derives from it."""
    gaps = []
    for job_name, job in (data.get("jobs") or {}).items():
        for step in job.get("steps") or []:
            names = _secret_names(data.get("env"), job.get("env"), step.get("env"))
            written, read = re.compile(_secret_reference(names), re.IGNORECASE), _secret_reads(names)
            where, script = f"{job_name}/{step.get('name', '?')}", str(step.get("run", ""))
            gaps += [f"{where} writes a secret into its script: {line.strip()}"
                     for line in script.splitlines() if written.search(line)]
            gaps += [f"{where} reads a secret outside a .NET call: {line}"
                     for line in _logical_lines(script) if read.search(line) and not _in_process(line)]
    return gaps


@pytest.mark.parametrize("name", sorted(wf.name for wf in WORKFLOWS.glob("*.yml")))
def test_no_workflow_hands_a_secret_to_a_program_as_an_argument(name):
    assert secret_argument_gaps(yaml.safe_load((WORKFLOWS / name).read_text())) == []


def test_a_secret_on_a_command_line_is_reported():
    """The control for the test above: each way a value reaches an argument is reported once, and
    the in-process forms the release uses are not."""
    leaks = [
        "& (Join-Path $kits 'signtool.exe') sign /f $file /p $env:PASSPHRASE $package",
        "python tool.py check `\n  --passphrase ${env:PASSPHRASE}",
        "security create-keychain -p \"$PASSPHRASE\" build.keychain",
        "openssl pkcs12 -in signing.p12 -passin pass:$PASSPHRASE",
        "cd tools && python sign.py $PASSPHRASE",
        "$typed = $env:passphrase",
        "& signtool sign (\n  [Convert]::ToString($env:PASSPHRASE))",
        "& tool @(\n  '-p', $env:PASSPHRASE\n)",
        "[Diagnostics.Process]::Start('signtool', \"/p $env:PASSPHRASE\")",
        "& tool ([Environment]::GetEnvironmentVariable('PASSPHRASE'))",
        "gh api --token $env:TOKEN repos/x",
        "gh secret set KEY --body ${{ secrets.OTHER }}",
        "python sign.py \"${{ secrets['OTHER'] }}\"",
        "gh api --token ${{ github['token'] }} repos/x",
        "python sign.py --passphrase '${{ env.PASSPHRASE }}'",
        "[IO.File]::WriteAllText('key.pem', $env:PFX); & tool $env:PASSPHRASE",
        "$bytes = [Convert]::FromBase64String($env:PFX) && python sign.py $env:PASSPHRASE",
        "[IO.File]::WriteAllText('note.txt', '(')\npython sign.py $env:PASSPHRASE",
        "[IO.File]::WriteAllText('key.txt', (signtool sign /p $env:PASSPHRASE))",
        "[IO.File]::WriteAllText('key.txt', [string](signtool sign /p $env:PASSPHRASE))",
        "[IO.File]::WriteAllText('key.txt', (.\\signtool.exe sign /p $env:PASSPHRASE))",
        "[IO.File]::WriteAllText('key.txt', (Start-Process signtool -ArgumentList $env:PASSPHRASE))",
        "[IO.File]::WriteAllText('key.txt', [Diagnostics.Process]::Start('signtool', \"/p $env:PASSPHRASE\"))",
        "[IO.File]::WriteAllText('key.txt', \"$(tool $env:PASSPHRASE)\")",
        "[Environment]::GetEnvironmentVariable('PASSPHRASE').ForEach({ signtool sign /p $_ })",
        "[Convert]::FromBase64String($env:PFX) | python decode.py",
        "echo ok; python sign.py $PASSPHRASE | tee log",
        "printf '%s' \"$(python sign.py \"$PASSPHRASE\")\" | cat",
        "python sign.py <<< \"\" --passphrase \"$PASSPHRASE\"",
        "python sign.py $(printenv PASSPHRASE)",
        "Get-Item Env:PASSPHRASE | ForEach-Object { tool $_.Value }",
    ]
    safe = [
        "$bytes = [Convert]::FromBase64String($env:PFX)",
        "$certificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new(\n"
        "  [Convert]::FromBase64String($env:PFX), $env:PASSPHRASE, $flags)",
        "[IO.File]::WriteAllText((Join-Path $folder 'key.pem'), $env:PFX)",
        "[IO.File]::WriteAllText('notes (a;b).txt', $env:PFX)",
        "$text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($env:PFX))",
        "$bytes = [Convert]::FromBase64String($env:PFX)  # the archive (base64\nWrite-Host done",
        "# signtool finds $env:PASSPHRASE in its own environment",
        "python tool.py check --passphrase-env PASSPHRASE",
        "& signtool.exe sign /sha1 $certificate.Thumbprint $package",
    ]
    env = {"PASSPHRASE": "${{ secrets.PASSPHRASE }}", "PFX": "${{secrets['PFX']}}", "TOKEN": "${{ github.token }}"}
    def gaps(run: str, **levels: dict) -> list[str]:
        workflow = {"env": levels.get("workflow"), "jobs": {"sign": {
            "env": levels.get("job"), "steps": [{"name": "sign", "env": levels.get("step"), "run": run}]}}}
        return secret_argument_gaps(workflow)
    for line in leaks:
        assert len(gaps(line, step=env)) == 1, line
    for line in safe:
        assert gaps(line, step=env) == [], line
    command = "python sign.py $env:PASSPHRASE"
    for level in ("workflow", "job"):
        assert len(gaps(command, **{level: env})) == 1, level
    assert gaps(command, step={"PASSPHRASE": "not a secret"}) == []
    assert gaps(command, workflow=env, step={"PASSPHRASE": "public"}) == [], "a step's own value wins"
    for copied in ("${{ env.PASSPHRASE }}", "${{ env['PASSPHRASE'] }}", "${{ toJSON(secrets) }}"):
        assert len(gaps("python sign.py $COPY", workflow=env, step={"COPY": copied})) == 1, copied


def provenance_gaps(job: dict) -> list[str]:
    """Checks in the provenance job that an earlier check's failure would skip. Each one is a
    separate notice, so a broken pin in one must not hide what the others would report."""
    steps = job.get("steps") or []
    checks = [step for step in steps if str(step.get("name", "")).startswith("check ")]
    gaps = [] if len(checks) == 3 else [f"{len(checks)} checks, not 3"]
    install = next((step.get("id") for step in steps if "pip install" in str(step.get("run", ""))), None)
    for step in checks[1:]:
        condition = str(step.get("if", ""))
        if "!cancelled()" not in condition or f"steps.{install}.outcome == 'success'" not in condition:
            gaps.append(f"{step['name']} runs only if every check before it passed, or without its install")
    return gaps


def test_each_provenance_check_runs_after_another_failed():
    data = yaml.safe_load((WORKFLOWS / "vendored-provenance.yml").read_text())
    assert provenance_gaps(data["jobs"]["check"]) == []


def test_a_provenance_check_skipped_by_an_earlier_failure_is_reported():
    """The control for the test above."""
    job = yaml.safe_load((WORKFLOWS / "vendored-provenance.yml").read_text())["jobs"]["check"]
    for step in job["steps"]:
        step.pop("if", None)
    assert provenance_gaps(job) == [
        "check the bundled Python runs only if every check before it passed, or without its install",
        "check the embedded Postgres runs only if every check before it passed, or without its install",
    ]


#: What a provenance check step makes of each exit code of its checker: the step's own exit
#: code and the one annotation it writes. 0 to 3 are the checkers' verdicts; 70 is a crashed
#: checker (`scripts/freshness.py`); the rest stand for anything else, such as a killed one.
PROVENANCE_EXITS = {
    0: (0, "notice"), 1: (0, "warning"), 2: (1, "error"), 3: (0, "notice"),
    70: (1, "error"), 4: (1, "error"), 127: (1, "error"), 137: (1, "error"),
}


def provenance_step_gaps(step: dict, scratch: Path) -> list[str]:
    """How a provenance check step misreads its checker. Each exit code is replayed through
    the step's own script, in the runner's default `bash -e`, with `python` standing in for
    the checker: it prints a report line, an error line on stderr, and exits with the code."""
    gaps = []
    for code, (step_exit, level) in PROVENANCE_EXITS.items():
        summary = scratch / f"summary-{code}"
        summary.write_text("")
        checker = f'python() {{ echo "report"; echo "Traceback: from the checker" >&2; return {code}; }}\n'
        done = subprocess.run(["bash", "-e", "-c", checker + step["run"]], cwd=scratch,
                              env={"PATH": os.environ["PATH"], "GITHUB_STEP_SUMMARY": str(summary)},
                              capture_output=True, text=True, timeout=30, check=False)
        levels = re.findall(r"^::(notice|warning|error)::", done.stdout, re.MULTILINE)
        if (done.returncode, levels) != (step_exit, [level]):
            gaps.append(f"{step['name']}: exit {code} ends the step {done.returncode} with {levels}")
        elif "Traceback: from the checker" not in summary.read_text():
            gaps.append(f"{step['name']}: exit {code} leaves the checker's stderr out of the summary")
    return gaps


@pytest.mark.skipif(sys.platform == "win32", reason="a workflow step's shell runs on Linux runners")
def test_each_provenance_check_step_reads_every_exit_code(tmp_path):
    job = yaml.safe_load((WORKFLOWS / "vendored-provenance.yml").read_text())["jobs"]["check"]
    steps = [step for step in job["steps"] if str(step.get("name", "")).startswith("check ")]
    assert len(steps) == 3
    assert [gap for step in steps for gap in provenance_step_gaps(step, tmp_path)] == []


@pytest.mark.skipif(sys.platform == "win32", reason="a workflow step's shell runs on Linux runners")
def test_a_provenance_step_that_misreads_its_checker_is_reported(tmp_path):
    """The control for the test above: no default branch, and stderr left out of the summary."""
    step = {"name": "check x", "run": (
        "set +e\n"
        "python -m scripts.x | tee x.txt\n"
        "code=${PIPESTATUS[0]}\n"
        'cat x.txt >> "$GITHUB_STEP_SUMMARY"\n'
        "case $code in\n"
        '  0) echo "::notice::current" ;;\n'
        '  1) echo "::warning::behind" ;;\n'
        '  2) echo "::error::broken"; exit 1 ;;\n'
        '  3) echo "::notice::unknown" ;;\n'
        "esac\n"
        "exit 0\n"
    )}
    assert provenance_step_gaps(step, tmp_path) == [
        "check x: exit 0 leaves the checker's stderr out of the summary",
        "check x: exit 1 leaves the checker's stderr out of the summary",
        "check x: exit 2 leaves the checker's stderr out of the summary",
        "check x: exit 3 leaves the checker's stderr out of the summary",
        "check x: exit 70 ends the step 0 with []",
        "check x: exit 4 ends the step 0 with []",
        "check x: exit 127 ends the step 0 with []",
        "check x: exit 137 ends the step 0 with []",
    ]
