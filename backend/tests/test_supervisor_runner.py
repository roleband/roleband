"""Supervised processes start, end, survive and stop the way the supervisor needs.

Real processes, fake jobs: a job that exits with a code, one that sleeps, one that
ignores SIGTERM, one that starts a grandchild, one that floods its log. The runner
is the subject, so nothing in it is mocked; the processes live under `tmp_path`
and every one is gone when its test ends.
"""

from __future__ import annotations

import asyncio
import errno
import os
import signal
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.conftest import allow_windows_process_control, posix_processes
from tracker.platform.paths import REPO_ROOT
from tracker.supervisor import child, logs, runner
from tracker.supervisor.registry import JobSpec, OnRequest, Power

#: Captured at import, before `no_escape` replaces them. The fixture below hands
#: them back to these tests only: starting and signalling processes is the
#: behaviour under test, and every process is one this file started.
REAL_POPEN = subprocess.Popen
REAL_KILL = os.kill
REAL_KILLPG = getattr(os, "killpg", None)  # absent on Windows

pytestmark = pytest.mark.usefixtures("no_escape")


@pytest.fixture(autouse=True)
def real_processes(no_escape, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", REAL_POPEN)
    monkeypatch.setattr(os, "kill", REAL_KILL)
    if REAL_KILLPG is not None:
        monkeypatch.setattr(os, "killpg", REAL_KILLPG)
    allow_windows_process_control(monkeypatch)


def _job(code: str, **fields) -> JobSpec:
    return JobSpec(
        "fake",
        ("{python}", "-c", code),
        OnRequest(),
        power=Power.NONE,
        uses_database=False,
        **fields,
    )


def _launch(job: JobSpec, run_id: int, data_dir: Path, **kwargs) -> runner.Launched:
    return runner.launch(job, run_id, repo_root=REPO_ROOT, data_dir=data_dir, **kwargs)


def _wait(launched: runner.Launched, timeout: float = 20) -> int:
    assert launched.process is not None
    return launched.process.wait(timeout=timeout)


def _wait_for(predicate, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("condition not met in time")


def _gone(pid: int) -> bool:
    try:
        REAL_KILL(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_a_job_s_exit_code_and_output_reach_its_result_file_and_its_log(tmp_path):
    launched = _launch(_job("print('read 3 boards'); raise SystemExit(3)"), 41, tmp_path)
    assert _wait(launched) == 3

    result = child.read_result(runner.result_path(tmp_path, 41))
    assert result is not None and result["exit_code"] == 3
    assert "read 3 boards" in launched.log_path.read_text()


def test_a_job_appends_to_its_log_and_records_where_its_output_begins(tmp_path):
    job = _job("print('second run')")
    first = _launch(_job("print('first run')"), 1, tmp_path)
    _wait(first)
    size = first.log_path.stat().st_size
    second = _launch(job, 2, tmp_path)
    _wait(second)

    assert second.log_offset == size
    # The offset counts bytes; a text read would fold Windows line endings.
    data = second.log_path.read_bytes()
    assert data.index(b"first run") < data.index(b"second run"), "a log is appended to, never replaced"
    assert data[second.log_offset :].strip() == b"second run"


@posix_processes
def test_a_job_runs_as_the_leader_of_its_own_session(tmp_path):
    launched = _launch(_job("import time; time.sleep(30)"), 7, tmp_path)
    try:
        assert launched.pgid == launched.pid
        assert os.getpgid(launched.pid) == launched.pid
        assert os.getpgid(launched.pid) != os.getpgrp(), "a job must not share the supervisor's group"
    finally:
        REAL_KILLPG(launched.pgid, signal.SIGKILL)
        _wait(launched)


def test_a_job_gets_its_run_id_and_loads_this_checkout_s_code(tmp_path):
    code = (
        "import os, tracker; "
        "print(os.environ['ROLEBAND_JOB_RUN']); print(tracker.__file__)"
    )
    # The supervisor's own environment need not name this checkout: under
    # launchd it does not.
    bare = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    launched = _launch(_job(code, cwd="dashboard"), 99, tmp_path, env=bare)
    assert _wait(launched) == 0
    run_id, module = launched.log_path.read_text().split()[-2:]
    assert run_id == "99"
    assert module == str(REPO_ROOT / "backend" / "tracker" / "__init__.py"), (
        "a job started outside backend/ must still import this checkout"
    )


@posix_processes
def test_a_job_outlives_the_process_that_started_it_and_still_reports_its_end(tmp_path):
    """A supervisor that dies mid-run must not take the run with it, and its
    successor must be able to prove the orphan is the run and read how it ended."""
    marker = tmp_path / "go"
    launcher = tmp_path / "launcher.py"
    launcher.write_text(
        "import sys, time\n"
        "from pathlib import Path\n"
        "from tracker.platform.paths import REPO_ROOT\n"
        "from tracker.supervisor import runner\n"
        "from tracker.supervisor.registry import JobSpec, OnRequest, Power\n"
        f"job = JobSpec('fake', ('{{python}}', '-c', \"import time, pathlib\\nwhile not pathlib.Path({str(marker)!r}).exists(): time.sleep(0.05)\\nraise SystemExit(5)\"), OnRequest(), power=Power.NONE, uses_database=False)\n"
        f"launched = runner.launch(job, 123, repo_root=REPO_ROOT, data_dir=Path({str(tmp_path)!r}))\n"
        "print(launched.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    env = runner.child_env(None, 0, REPO_ROOT)
    supervisor = REAL_POPEN(
        [sys.executable, str(launcher)], stdout=subprocess.PIPE, text=True, env=env
    )
    pid = int(supervisor.stdout.readline())
    began = runner.started_at(pid)
    REAL_KILL(supervisor.pid, signal.SIGKILL)
    supervisor.wait(timeout=10)

    try:
        assert not _gone(pid), "the job died with the process that started it"
        assert runner.is_run(pid, 123, began)
        assert runner.find_run(123) == pid
        assert not runner.is_run(pid, 12, began), "run 12 must not claim run 123's process"
        assert not runner.is_run(pid, 123, began + timedelta(seconds=30)), "a recycled PID is not the run"
    finally:
        marker.touch()
    _wait_for(lambda: _gone(pid))
    _wait_for(lambda: child.read_result(runner.result_path(tmp_path, 123)) is not None)
    assert child.read_result(runner.result_path(tmp_path, 123))["exit_code"] == 5


@posix_processes
def test_stopping_a_job_terminates_it_and_its_result_says_how_it_ended(tmp_path):
    launched = _launch(_job("import time; print('ready', flush=True); time.sleep(60)"), 8, tmp_path)
    _wait_for(lambda: "ready" in launched.log_path.read_text())
    outcome = asyncio.run(runner.stop_group(launched.pgid, 5, reap=launched.process.poll))

    assert outcome == "terminated"
    result = child.read_result(runner.result_path(tmp_path, 8))
    assert result["exit_code"] == -signal.SIGTERM
    assert result["signalled"] == [signal.SIGTERM]


def test_a_stop_during_startup_ends_the_run_and_leaves_nothing_running(tmp_path):
    """A cancel that lands before the job printed a line: the group is gone,
    whether the trampoline got as far as starting the command or not."""
    flag = tmp_path / "started"
    code = f"import pathlib, time; pathlib.Path({str(flag)!r}).touch(); time.sleep(60)"
    launched = _launch(_job(code), 15, tmp_path)
    outcome = asyncio.run(runner.stop_group(launched.pgid, 5, reap=launched.process.poll))

    assert outcome in {"terminated", "killed"}
    assert launched.process.returncode is not None and launched.process.returncode != 0
    assert not runner.group_alive(launched.pgid)
    time.sleep(0.3)
    assert not runner.group_alive(launched.pgid), "nothing the run started may linger"


class _Exiting:
    """A stopped job the process check no longer finds, `lag` reads before the
    system hands over its exit code."""

    def __init__(self, monkeypatch, platform: str, *, running: bool, lag: float) -> None:
        self.running, self.lag, self.code = running, lag, None
        monkeypatch.setattr(sys, "platform", platform)
        monkeypatch.setattr(runner, "awake_seconds", time.monotonic)  # the real one reads this machine's clock
        monkeypatch.setattr(runner, "group_alive", lambda _pgid: self.running)
        monkeypatch.setattr(runner, "signal_group", self.stop)
        monkeypatch.setitem(sys.modules, "tracker.platform.windows_process", SimpleNamespace(
            owned_process=lambda _pid, **_identity: SimpleNamespace(create_time=lambda: 1.0) if self.running else None,
            request_interrupt=self.stop, terminate=self.stop,
        ))

    def stop(self, *_args) -> bool:
        self.running = False
        return True

    def poll(self) -> int | None:
        if not self.running:
            self.lag -= 1
            if self.lag < 0:
                self.code = -15
        return self.code


@pytest.mark.parametrize("platform", ["win32", "darwin"])
@pytest.mark.parametrize(("running", "outcome"), [(True, "terminated"), (False, "gone")])
def test_a_stop_returns_only_once_the_exit_code_is_collected(monkeypatch, platform, running, outcome):
    job = _Exiting(monkeypatch, platform, running=running, lag=3)
    assert asyncio.run(runner.stop_group(4242, 5, reap=job.poll, poll_seconds=0)) == outcome
    assert job.code == -15, "the job was reported stopped before its exit code could be read"


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_a_stop_does_not_wait_for_ever_for_an_exit_code(monkeypatch, platform):
    job = _Exiting(monkeypatch, platform, running=True, lag=float("inf"))
    stop = runner.stop_group(4242, 5, reap=job.poll, poll_seconds=0)
    assert asyncio.run(asyncio.wait_for(stop, 30)) == "terminated"


@posix_processes
def test_a_job_that_ignores_sigterm_is_killed_after_its_grace(tmp_path):
    code = (
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "print('ready', flush=True); time.sleep(60)"
    )
    launched = _launch(_job(code), 9, tmp_path)
    _wait_for(lambda: "ready" in launched.log_path.read_text())
    started = time.monotonic()
    outcome = asyncio.run(runner.stop_group(launched.pgid, 0.5, reap=launched.process.poll))

    assert outcome == "killed"
    assert time.monotonic() - started >= 0.5, "SIGKILL must wait out the grace"
    assert launched.process.poll() is not None


@posix_processes
def test_stopping_a_job_reaches_the_processes_it_started(tmp_path):
    code = (
        "import subprocess, sys, time; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        "print(p.pid, flush=True); time.sleep(60)"
    )
    launched = _launch(_job(code), 10, tmp_path)
    _wait_for(lambda: launched.log_path.read_text().strip().isdigit())
    grandchild = int(launched.log_path.read_text().split()[-1])
    assert not _gone(grandchild)

    asyncio.run(runner.stop_group(launched.pgid, 5, reap=launched.process.poll))
    _wait_for(lambda: _gone(grandchild) or _zombie(grandchild))
    assert not runner.group_alive(launched.pgid)


def _zombie(pid: int) -> bool:
    found = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return found.stdout.strip().startswith("Z")


def test_stopping_a_group_that_already_ended_reports_it_gone(tmp_path):
    launched = _launch(_job("pass"), 11, tmp_path)
    _wait(launched)
    assert asyncio.run(runner.stop_group(launched.pgid, 1, reap=launched.process.poll)) == "gone"


def _refused(pgid: int, signum: int) -> None:
    raise PermissionError(1, "Operation not permitted")


@posix_processes
def test_stopping_a_job_that_exited_but_is_not_yet_reaped_reports_it_gone(tmp_path, monkeypatch):
    """macOS answers EPERM to every signal sent to a group whose members have
    all exited but not been reaped; a job that ends as it is stopped meets that.
    The refusal is forced so Linux, which accepts the signal, takes the same path."""
    launched = _launch(_job("pass"), 16, tmp_path)
    _wait_for(lambda: _zombie(launched.pid))
    monkeypatch.setattr(os, "killpg", _refused)
    try:
        assert runner.signal_group(launched.pgid, signal.SIGTERM) is False
        assert runner.group_alive(launched.pgid) is False
        assert asyncio.run(runner.stop_group(launched.pgid, 0)) == "gone"
    finally:
        _wait(launched)


@posix_processes
def test_a_refused_signal_to_a_running_job_is_reported_not_swallowed(tmp_path, monkeypatch):
    launched = _launch(_job("import time; print('ready', flush=True); time.sleep(60)"), 17, tmp_path)
    _wait_for(lambda: "ready" in launched.log_path.read_text())
    monkeypatch.setattr(os, "killpg", _refused)
    try:
        assert runner.group_alive(launched.pgid) is True
        with pytest.raises(PermissionError):
            runner.signal_group(launched.pgid, signal.SIGTERM)
        with pytest.raises(PermissionError):
            asyncio.run(runner.stop_group(launched.pgid, 0, reap=launched.process.poll))
    finally:
        monkeypatch.setattr(os, "killpg", REAL_KILLPG)
        asyncio.run(runner.stop_group(launched.pgid, 5, reap=launched.process.poll))
    assert launched.process.poll() is not None


def test_a_command_that_cannot_start_leaves_a_result_not_a_mystery(tmp_path):
    job = JobSpec("missing", ("/nonexistent/tool",), OnRequest(), power=Power.NONE, uses_database=False)
    launched = _launch(job, 12, tmp_path)
    assert _wait(launched) == 127
    assert child.read_result(runner.result_path(tmp_path, 12))["exit_code"] == 127


def test_a_flood_of_output_on_both_streams_never_blocks_the_job(tmp_path):
    """No pipe to fill: the job writes straight to its file."""
    code = (
        "import sys; chunk = 'x' * 1023 + '\\n'\n"
        "for _ in range(6 * 1024):\n"
        "    sys.stdout.write(chunk); sys.stderr.write(chunk)\n"
    )
    launched = _launch(_job(code), 13, tmp_path)
    assert _wait(launched, timeout=60) == 0
    assert launched.log_path.stat().st_size >= 12 * 1024 * 1024


@pytest.mark.skipif(sys.platform != "darwin", reason="caffeinate is macOS's")
def test_a_caffeinated_job_holds_the_machine_awake_only_while_it_runs(tmp_path):
    launched = _launch(_job("import time; time.sleep(1.5)", caffeinate=True), 14, tmp_path)
    _wait_for(lambda: _caffeinate_for(launched.pid))
    assert _wait(launched) == 0
    _wait_for(lambda: not _caffeinate_for(launched.pid))


def _caffeinate_for(pid: int) -> bool:
    out = subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True).stdout
    return any(
        line.split() and Path(line.split()[0]).name == "caffeinate" and f"-w {pid}" in line
        for line in out.splitlines()
    )


# --- log rotation ------------------------------------------------------------------


def test_a_log_over_its_limit_is_copied_aside_and_emptied(tmp_path):
    log = tmp_path / "scan.log"
    log.write_bytes(b"a" * 2048)
    assert logs.rotate(log, limit=1024)
    assert log.stat().st_size == 0
    assert logs.rotated(log).read_bytes() == b"a" * 2048
    assert not logs.rotate(log, limit=1024), "an empty log is not rotated again"


def test_rotating_twice_keeps_one_copy_so_a_log_is_bounded_by_twice_its_limit(tmp_path):
    log = tmp_path / "scan.log"
    log.write_bytes(b"1" * 2048)
    logs.rotate(log, limit=1024)
    log.write_bytes(b"2" * 2048)
    logs.rotate(log, limit=1024)
    assert logs.rotated(log).read_bytes() == b"2" * 2048
    assert sorted(p.name for p in tmp_path.iterdir()) == ["scan.log", "scan.log.1"]


def _disk_full(source, target, **_kwargs):
    """`shutil.copyfile` on a disk that fills up part way."""
    with open(target, "wb") as stream:
        stream.write(b"half a copy")
    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(target))


def test_a_log_that_cannot_be_copied_aside_is_left_whole_said_once_and_rotated_later(tmp_path, monkeypatch, caplog):
    log = tmp_path / "scan.log"
    log.write_bytes(b"a" * 2048)
    with monkeypatch.context() as full, caplog.at_level("WARNING"):
        full.setattr(logs.shutil, "copyfile", _disk_full)
        assert not logs.rotate(log, limit=1024)
        assert not logs.rotate(log, limit=1024)
    assert log.read_bytes() == b"a" * 2048
    assert not logs.rotated(log).exists(), "half a copy would hold the space the disk is short of"
    assert len([line for line in caplog.messages if "scan.log" in line]) == 1, "a turn every second must not fill the log"
    assert logs.rotate(log, limit=1024), "space is back"
    assert logs.rotated(log).read_bytes() == b"a" * 2048


def test_a_log_that_cannot_be_looked_at_never_ends_the_loop_that_asks(tmp_path, monkeypatch):
    def refuse(self, **_kwargs):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(self))

    monkeypatch.setattr(Path, "stat", refuse)
    assert not logs.rotate(tmp_path / "scan.log", limit=1024)


def test_a_stream_that_cannot_be_trimmed_never_stops_the_supervisor_from_starting(tmp_path, monkeypatch):
    stream = tmp_path / "launchd.log"
    stream.write_bytes(b"x" * 4096)

    def refuse(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr("builtins.open", refuse)
    assert not logs.trim(stream, keep=64)


def test_a_running_writer_keeps_appending_at_the_new_end_after_rotation(tmp_path):
    """The child's descriptor is append-mode: after the truncate its next write
    lands at offset 0, not past a hole of zero bytes."""
    log = tmp_path / "logs" / "job.log"
    fd = logs.open_append(log)
    try:
        os.write(fd, b"before\n" * 400)
        assert logs.rotate(log, limit=100)
        os.write(fd, b"after\n")
    finally:
        os.close(fd)
    assert log.read_bytes() == b"after\n"


def test_a_child_holding_the_log_keeps_appending_at_the_new_end_after_rotation(tmp_path):
    """The descriptor a detached job inherits: its writes land at the end, never
    over earlier output, and after rotation at the start of the emptied file."""
    log, go = tmp_path / "logs" / "job.log", tmp_path / "go"
    fd = logs.open_append(log)
    os.write(fd, b"earlier run\n")
    code = (
        "import pathlib, sys, time\n"
        "sys.stdout.buffer.write(b'before\\n' * 400); sys.stdout.flush()\n"
        f"while not pathlib.Path({str(go)!r}).exists(): time.sleep(0.02)\n"
        "sys.stdout.buffer.write(b'after\\n'); sys.stdout.flush()\n"
    )
    try:
        writer = REAL_POPEN([sys.executable, "-c", code], stdout=fd)
    finally:
        os.close(fd)
    try:
        _wait_for(lambda: log.stat().st_size >= len(b"earlier run\n") + 2800)
        assert log.read_bytes() == b"earlier run\n" + b"before\n" * 400
        assert logs.rotate(log, limit=100)
        go.touch()
        assert writer.wait(timeout=20) == 0
    finally:
        if writer.poll() is None:
            writer.kill()
    assert logs.rotated(log).read_bytes() == b"earlier run\n" + b"before\n" * 400
    assert log.read_bytes() == b"after\n"


def test_trimming_the_launchd_stream_keeps_its_tail(tmp_path):
    stream = tmp_path / "launchd.log"
    stream.write_bytes(b"old\n" * 1000 + b"crash before logging started\n")
    assert logs.trim(stream, keep=64)
    kept = stream.read_bytes()
    assert len(kept) == 64
    assert kept.endswith(b"crash before logging started\n")
    assert not logs.trim(stream, keep=64)


def test_a_log_is_readable_by_its_owner_only(tmp_path):
    log = tmp_path / "deep" / "job.log"
    fd = logs.open_append(log)
    os.close(fd)
    if sys.platform == "win32":
        from tracker.platform.windows_private import require_private

        require_private(log.parent)
        require_private(log)
    else:
        assert log.stat().st_mode & 0o777 == 0o600


def test_the_copy_names_only_log_files_the_supervisor_writes(tmp_path):
    """A message that sends the user to a log file nobody writes any more is a
    dead end: every `data/...log` the English copy names is one of the files
    the supervisor's layout has (a job's, its own, the API's, or the alerts)."""
    import re

    from tracker.supervisor import registry

    written = {f"data/logs/{job.name}.log" for job in registry.JOBS}
    written |= {f"data/{p.relative_to(tmp_path)}" for p in logs.shared(tmp_path, tmp_path / "pg")[:2]}
    written |= {"data/logs/api.log", "data/logs/launchd.log"}
    log_path = re.compile(r"data/[A-Za-z0-9_./-]+\.log")
    assert log_path.findall("Check data/logs/backup.log") == ["data/logs/backup.log"], "the scan still matches a path"
    catalog = [ftl.read_text() for ftl in (REPO_ROOT / "dashboard" / "src" / "copy" / "en").glob("*.ftl")]
    assert catalog, "the English catalog was found"
    named = {path for text in catalog for path in log_path.findall(text)}
    assert named <= written, sorted(named - written)
