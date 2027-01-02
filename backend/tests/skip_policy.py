"""Which skips are honest, and a switch that turns every other one into a failure.

A skip is invisible in a green run: a whole file of tests can skip in CI while
the run reports green, and a guard that greps one file's output protects that
file and nothing else.

This inverts the default where it matters. With `ROLEBAND_REQUIRE_INTEGRATION=1`
(set by `.github/workflows/backend.yml`) a skip is a FAILURE unless its reason
belongs to a category named below. Locally the variable is unset and nothing
changes: a laptop with no database still runs the pure suite.

Fail closed: an unknown reason is required. A new skip has to be added here, by
reason, to be allowed in CI -- which is the review this list exists to force.
"""

from __future__ import annotations

import os
import re
import sys

import pytest

ENV_FLAG = "ROLEBAND_REQUIRE_INTEGRATION"

#: Reasons that stay skips even when integration is required, each with why.
OPTIONAL_SKIPS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"Windows state discovery requires Windows"),
        "native known-folder, credential ACL and packaged HTTP tests require Windows",
    ),
    (
        re.compile(r"Windows process control requires Windows"),
        "native Job Object, console and process-handle tests require Windows",
    ),
    (
        re.compile(r"Windows embedded database requires Windows"),
        "native account ACL and TCP ownership tests require Windows",
    ),
    (
        re.compile(r"Windows private storage requires Windows"),
        "native owner and access-list checks require Windows",
    ),
    (
        re.compile(r"Windows (restart|recovery|restore|migration|update|memory reader) requires Windows"),
        "native postmaster restart, recovery-drill, checkpoint-promotion and memory tests require Windows",
    ),
    (
        re.compile(r"POSIX process groups and signals"),
        "the Windows lane runs the supervisor suites; their process-group and signal "
        "cases run in the backend lane on Linux",
    ),
    (
        re.compile(r"embedding model not available offline"),
        "model weights are provisioned separately and never in CI (tests/test_embed.py)",
    ),
    (
        re.compile(r"[a-z0-9_-]+ serves no robots file"),
        "a parametrized case with nothing to verify for that source (tests/test_source_review.py)",
    ),
    (
        re.compile(r"[a-z0-9_-]+ genuinely covers [a-z0-9_-]+"),
        "a parametrized case whose premise does not hold for that adapter "
        "(tests/contracts/test_location_coverage.py)",
    ),
    (
        re.compile(r"caffeinate is macOS's"),
        "caffeinate is a macOS command and CI runs on Linux; the supervisor's "
        "other tests cover the launch without it (tests/test_supervisor_runner.py)",
    ),
    (
        re.compile(r"unprivileged macOS initdb"),
        "only an ordinary macOS account initializes the database this way; Linux and Windows CI "
        "initialize theirs in the tests beside it (tests/test_embedded_teardown.py)",
    ),
    (
        re.compile(r"zsh is not installed"),
        "the PATH line `roleband connect` writes, read by the Mac's own shell; a Linux runner has no zsh, and "
        "bash reads the same line in the cases beside it (tests/test_command_shim.py)",
    ),
)


#: Reasons that may stay skips on Windows only, where the backend lane on Linux runs what they skip.
WINDOWS_SKIPS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"macOS and POSIX tooling runs on the Mac"),
        "deploy/*.sh, setup.sh, launchd registration and the shell restore drill; the Windows app ships none of them",
    ),
    (
        re.compile(r"a workflow step's shell runs on Linux runners"),
        "replays of a workflow step's bash script; those jobs run on Linux, and the Linux lane runs these "
        "tests (tests/test_ci_workflow_triggers.py)",
    ),
    (
        re.compile(r"a pseudo-terminal is POSIX"),
        "the client's terminal detection; Python has no pty module on Windows, and the "
        "Linux lane runs it (tests/test_cli.py)",
    ),
    (
        re.compile(r"Windows renames without replacing, with no hard link"),
        "`--output` on a file system without hard links; Windows places a new file with a rename that refuses "
        "an existing one and never links (tests/test_cli_commands.py)",
    ),
    (
        re.compile(r"Windows folders carry no POSIX mode"),
        "who may read the alerts folder on a shared Mac; on Windows it takes the state folder's own access "
        "(tests/test_osnotify.py)",
    ),
    (
        re.compile(r"macOS bundle state redirects through HOME"),
        "the Mac app bundle's state; the Windows package keeps its own (tests/test_windows_state.py)",
    ),
    (
        re.compile(r"connect sets up Mac hosts"),
        "`roleband connect` writes the agent host settings measured on the Mac; the Linux lane runs these "
        "tests (tests/test_cli_connect.py)",
    ),
    (
        re.compile(r"the shim is a POSIX script for the Mac app"),
        "the `roleband` command the Mac app writes into ~/.local/bin; the Linux lane runs these tests "
        "(tests/test_command_shim.py)",
    ),
    (
        re.compile(r"the app context is written by the Mac app"),
        "the `app` context the Mac app writes for the `roleband` command, with POSIX file modes and "
        "links; the Linux lane runs these tests (tests/test_cli_app_context.py)",
    ),
    (
        re.compile(r"the bench runs POSIX shell commands"),
        "the agent bench gives a host a POSIX shell script as `roleband` and reads POSIX command "
        "lines, and refuses Windows; the Linux lane runs these tests (tests/test_bench_agent_hosts.py)",
    ),
    (
        re.compile(r"a mode change cannot deny listing a folder on Windows"),
        "the document sweep's unreadable folder; `chmod` on Windows sets only the read-only flag, so the "
        "folder still lists; the Linux lane runs it (tests/test_role_documents_db.py)",
    ),
    (
        re.compile(r"this Windows cannot make a folder tell case apart"),
        "a case-sensitive folder is an optional Windows feature; the Linux lane runs the same comparison on a disk "
        "that tells case apart (tests/test_installed_data_paths.py)",
    ),
    (
        re.compile(r"preflight\.sh needs git and shasum"),
        "the Mac's unattended-run preflight script",
    ),
    (
        re.compile(r"gitleaks is not installed"),
        "the release export's secret-scan configuration is the same on every platform",
    ),
    (
        re.compile(r"MiniLM ONNX artifacts not provisioned locally"),
        "golden embeddings need the provisioned model, which only the Linux lane caches",
    ),
    (
        re.compile(r"the POSIX database start clears a crash's lock files"),
        "Windows starts its database natively and handles its own stale lock file (tracker/platform/windows_db.py)",
    ),
    (
        re.compile(r"the holder record is POSIX's; Windows' runner stops its own clusters"),
        "Windows starts its database natively and keeps no holder record; its runner stops the clusters it starts",
    ),
    (
        re.compile(r"on Windows the checkpoint takes the dump's place \(test_windows_migration\.py\)"),
        "the dump the Mac app takes before a migration; Windows takes a verified checkpoint instead, and the "
        "Linux lane runs this test (tests/test_upgrade_rehearsal.py)",
    ),
    (
        re.compile(r"named pipes are POSIX"),
        "`--file` refusing a named pipe at once; Windows has no `os.mkfifo`, and the Linux lane runs it "
        "(tests/test_cli_file_input.py)",
    ),
    (
        re.compile(r"no zoneinfo file for [A-Za-z_/+-]+ on this machine"),
        "Windows has no system zoneinfo files; the tzdata package answers instead",
    ),
)


def enforced() -> bool:
    return os.environ.get(ENV_FLAG) == "1"


def is_optional(reason: str, *, windows: bool = sys.platform == "win32") -> bool:
    """True when `reason` is a known, allowed skip. Unknown reasons are required."""
    allowed = OPTIONAL_SKIPS + WINDOWS_SKIPS if windows else OPTIONAL_SKIPS
    return any(pattern.fullmatch(reason.strip()) for pattern, _why in allowed)


def skip_reason(longrepr: object) -> str:
    """The reason pytest recorded for a skip, without its `Skipped: ` prefix."""
    text = longrepr[2] if isinstance(longrepr, tuple) and len(longrepr) == 3 else str(longrepr)
    return str(text).removeprefix("Skipped: ").strip()


def _refuse(report, where: str) -> None:
    reason = skip_reason(report.longrepr)
    if is_optional(reason):
        return
    report.outcome = "failed"
    report.longrepr = (
        f"{where} skipped with {ENV_FLAG}=1, and this reason is not an allowed skip: "
        f"{reason!r}. Make the environment provide what the test needs, or add the "
        "reason to OPTIONAL_SKIPS in tests/skip_policy.py with why it may stay a skip."
    )


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):  # noqa: ARG001 - pytest hook signature
    report = yield
    # `wasxfail` is an expected failure, not a skip anyone chose.
    if enforced() and report.skipped and not hasattr(report, "wasxfail"):
        _refuse(report, report.nodeid)
    return report


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):  # noqa: ARG001 - pytest hook signature
    # A module-level `importorskip` skips the whole file at COLLECTION, where no
    # runtest report is ever made.
    report = yield
    if enforced() and report.skipped:
        _refuse(report, report.nodeid)
    return report
