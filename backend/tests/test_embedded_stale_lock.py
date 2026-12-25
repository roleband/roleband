"""A crash's leftover lock file never keeps the database from starting, and a live server keeps its own.

After a crash, `postmaster.pid` (and the socket's lock file) can name a process number that now belongs to
another program, or be empty or half-written. Postgres refuses to start over either, so the start clears them
first. The same clearing must never touch a running server's lock file: Postgres shuts a live server down within
a minute of losing it. The negative controls attach a second process to a live server whose data path has a
space in it, reached through a link and directly.

A stop is held to the same reading: `pg_ctl stop` signals whatever has the number in the lock file, so a stop over
a crash's leftover signals nobody and says that nothing was running, while a live server it cannot stop is an error.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("pixeltable_pgserver", reason="embedded Postgres wheel not installed")

import psutil  # noqa: E402 - a pgserver dependency, present whenever the wheel is

from tests.embedded_utils import cluster_locale, destroy, psql  # noqa: E402
from tracker.platform.embedded_db import (  # noqa: E402
    EmbeddedDbError,
    EmbeddedServer,
    bundled_bin_dir,
    ensure_server,
    stop_server,
)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the POSIX database start clears a crash's lock files")

BACKEND = Path(__file__).resolve().parents[1]


def _start(pgdata: Path) -> EmbeddedServer:
    return ensure_server(pgdata, database="probe", locale=cluster_locale())


def _postmaster(pgdata: Path) -> int:
    return int((pgdata / "postmaster.pid").read_text().splitlines()[0])


def _socket_lock(lines: list[str]) -> Path:
    """The socket's lock file a postmaster.pid names: its socket directory and port."""
    return Path(lines[4]) / f".s.PGSQL.{lines[3]}.lock"


def _crash_leftovers(server: EmbeddedServer, pid: int) -> None:
    """Stop the server, then put back both its lock files as a crash leaves them, naming `pid`."""
    lines = (server.pgdata / "postmaster.pid").read_text().splitlines()
    socket_lock = _socket_lock(lines)
    socket_lines = socket_lock.read_text().splitlines()
    assert stop_server(server.pgdata)
    assert not socket_lock.exists()
    (server.pgdata / "postmaster.pid").write_text("\n".join([str(pid), *lines[1:]]) + "\n")
    socket_lock.write_text("\n".join([str(pid), *socket_lines[1:]]) + "\n")


def _dead_pid() -> int:
    finished = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                              check=True)
    pid = int(finished.stdout)
    assert not psutil.pid_exists(pid)
    return pid


@pytest.fixture
def server(tmp_path):
    server = _start(tmp_path / "db")
    psql(server, "CREATE TABLE kept(value text); INSERT INTO kept VALUES ('before the crash')")
    try:
        yield server
    finally:
        destroy(server.pgdata)


@pytest.fixture
def sleeper():
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        yield process
    finally:
        process.kill()
        process.wait()


def test_a_lock_naming_a_live_program_of_this_account_is_cleared(server, sleeper):
    _crash_leftovers(server, sleeper.pid)
    restarted = _start(server.pgdata)
    assert psql(restarted, "SELECT value FROM kept") == "before the crash"
    assert _postmaster(server.pgdata) != sleeper.pid
    assert sleeper.poll() is None


def test_a_lock_naming_another_clusters_server_is_cleared_and_that_server_runs_on(server, tmp_path):
    other = _start(tmp_path / "other" / "db")
    try:
        other_pid = _postmaster(other.pgdata)
        other_lock = (other.pgdata / "postmaster.pid").read_text()
        _crash_leftovers(server, other_pid)
        restarted = _start(server.pgdata)
        assert psql(restarted, "SELECT value FROM kept") == "before the crash"
        assert _postmaster(server.pgdata) != other_pid
        assert psql(other, "SELECT 1") == "1"
        assert (other.pgdata / "postmaster.pid").read_text() == other_lock
        assert _socket_lock(other_lock.splitlines()).exists()
    finally:
        destroy(other.pgdata)


@pytest.mark.parametrize("content", ["", "\n", "garbled\n"], ids=["empty", "blank line", "garbled"])
def test_an_unreadable_lock_is_cleared(server, content):
    assert stop_server(server.pgdata)
    (server.pgdata / "postmaster.pid").write_text(content)
    restarted = _start(server.pgdata)
    assert psql(restarted, "SELECT value FROM kept") == "before the crash"


def test_a_lock_half_written_by_a_server_that_died_starting_is_replaced(server):
    lines = (server.pgdata / "postmaster.pid").read_text().splitlines()
    assert stop_server(server.pgdata)
    (server.pgdata / "postmaster.pid").write_text("\n".join([str(_dead_pid()), *lines[1:3]]) + "\n")
    restarted = _start(server.pgdata)
    assert psql(restarted, "SELECT value FROM kept") == "before the crash"


def _kill(server: EmbeddedServer) -> int:
    """Kill the server as a power loss does, leaving its lock file; the process number it had."""
    postmaster = psutil.Process(_postmaster(server.pgdata))
    children = postmaster.children(recursive=True)
    os.kill(postmaster.pid, signal.SIGKILL)
    _gone, alive = psutil.wait_procs([postmaster, *children], timeout=30)
    assert not alive
    assert (server.pgdata / "postmaster.pid").exists()
    return postmaster.pid


def test_a_killed_server_restarts_with_its_data(server):
    killed = _kill(server)
    # The next process to open the database starts it, as after a power loss.
    assert _attach(server.pgdata) == "before the crash"
    assert _postmaster(server.pgdata) != killed


def _attach(pgdata: Path) -> str:
    """Attach a separate process, as the app's API and its jobs each do, and return what it reads."""
    script = (
        "import sys; from pathlib import Path\n"
        "from tracker.platform.embedded_db import ensure_server, run_psql\n"
        "server = ensure_server(Path(sys.argv[1]), database='probe')\n"
        "print(run_psql(server.dsn(), server.bin_dir, 'SELECT value FROM kept'))\n"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(BACKEND), os.environ.get("PYTHONPATH")]))}
    attached = subprocess.run([sys.executable, "-c", script, str(pgdata)], capture_output=True, text=True, env=env,
                              cwd=BACKEND, timeout=120)
    assert attached.returncode == 0, attached.stderr
    return attached.stdout.strip()


def test_a_live_server_keeps_its_lock_when_another_process_attaches(tmp_path):
    real = tmp_path / "Application Support"
    real.mkdir()
    link = tmp_path / "linked"
    link.symlink_to(real, target_is_directory=True)
    server = _start(link / "db")
    try:
        psql(server, "CREATE TABLE kept(value text); INSERT INTO kept VALUES ('live')")
        lock = real / "db" / "postmaster.pid"
        before = (lock.stat().st_ino, lock.read_text())
        socket_lock = _socket_lock(before[1].splitlines())
        socket_before = (socket_lock.stat().st_ino, socket_lock.read_text())
        pid = _postmaster(real / "db")
        for path in (link / "db", real / "db"):
            assert _attach(path) == "live"
            assert (lock.stat().st_ino, lock.read_text()) == before
            assert (socket_lock.stat().st_ino, socket_lock.read_text()) == socket_before
            assert psutil.Process(pid).is_running()
        assert psql(server, "SELECT value FROM kept") == "live"
    finally:
        destroy(real / "db")


@pytest.fixture
def bystander(tmp_path):
    """A harmless program of this account that writes down the signal a stop would send it."""
    ready, signalled = tmp_path / "ready", tmp_path / "signalled"
    script = (
        "import pathlib, signal, sys, time\n"
        "ready, signalled = map(pathlib.Path, sys.argv[1:])\n"
        "for number in (signal.SIGINT, signal.SIGTERM, signal.SIGQUIT):\n"
        "    signal.signal(number, lambda received, frame: (signalled.write_text(str(received)), sys.exit(1)))\n"
        "ready.touch()\n"
        "time.sleep(120)\n"
    )
    process = subprocess.Popen([sys.executable, "-c", script, str(ready), str(signalled)])
    try:
        deadline = time.monotonic() + 30
        while not ready.exists():
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.02)
        yield process, signalled
    finally:
        process.kill()
        process.wait()


def test_a_stop_signals_no_program_that_has_a_crashed_servers_number(server, bystander):
    process, signalled = bystander
    _crash_leftovers(server, process.pid)
    assert stop_server(server.pgdata) is False
    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(timeout=1)
    assert not signalled.exists()
    assert psql(_start(server.pgdata), "SELECT value FROM kept") == "before the crash"


def test_a_stop_leaves_another_clusters_server_running(server, tmp_path):
    other = _start(tmp_path / "other" / "db")
    try:
        _crash_leftovers(server, _postmaster(other.pgdata))
        assert stop_server(server.pgdata) is False
        assert psql(other, "SELECT 1") == "1"
        assert stop_server(other.pgdata) is True
    finally:
        destroy(other.pgdata)


def test_a_stop_after_a_crash_lets_the_same_process_start_the_server_again(server):
    """The process that opened the server holds a handle on it, which must not outlive the crash."""
    killed = _kill(server)
    assert stop_server(server.pgdata) is False
    assert psql(_start(server.pgdata), "SELECT value FROM kept") == "before the crash"
    assert _postmaster(server.pgdata) != killed


def test_a_process_can_start_the_server_again_after_another_process_stopped_it(server):
    """A clean stop leaves no lock file, and the handle on the stopped server must not outlive it either."""
    subprocess.run([str(bundled_bin_dir() / "pg_ctl"), "-D", str(server.pgdata), "-w", "stop"], check=True,
                   stdout=subprocess.DEVNULL, timeout=60)
    assert not (server.pgdata / "postmaster.pid").exists()
    assert stop_server(server.pgdata) is False
    assert psql(_start(server.pgdata), "SELECT value FROM kept") == "before the crash"


def test_a_stop_with_no_lock_file_needs_no_database_wheel(tmp_path):
    script = (
        "import sys; from pathlib import Path\n"
        "sys.modules['pixeltable_pgserver'] = None\n"
        "from tracker.platform.embedded_db import stop_server\n"
        "assert stop_server(Path(sys.argv[1])) is False\n"
    )
    subprocess.run([sys.executable, "-c", script, str(tmp_path / "db")], check=True, cwd=BACKEND, timeout=60)


def test_a_live_server_whose_command_line_cannot_be_read_is_still_found(server, monkeypatch):
    def refused(process):
        raise psutil.AccessDenied(process.pid)

    lock = server.pgdata / "postmaster.pid"
    original = lock.read_text()
    lock.write_text("")
    try:
        with monkeypatch.context() as patched:
            patched.setattr(psutil.Process, "cmdline", refused)
            with pytest.raises(EmbeddedDbError, match="is running on it"):
                stop_server(server.pgdata)
    finally:
        lock.write_text(original)


@pytest.mark.parametrize("content", ["", "garbled\n", "bystander"], ids=["empty", "garbled", "another program"])
def test_a_live_server_its_lock_does_not_name_is_an_error_not_an_absence(server, bystander, content):
    process, signalled = bystander
    lock = server.pgdata / "postmaster.pid"
    original = lock.read_text()
    live = _postmaster(server.pgdata)
    lock.write_text(f"{process.pid}\n" if content == "bystander" else content)
    try:
        with pytest.raises(EmbeddedDbError, match=str(live)):
            stop_server(server.pgdata)
        assert psutil.Process(live).is_running()
        assert not signalled.exists()
    finally:
        lock.write_text(original)
    assert stop_server(server.pgdata) is True


def test_a_server_started_by_hand_with_a_relative_folder_is_stopped(server):
    socket = _socket_lock((server.pgdata / "postmaster.pid").read_text().splitlines()).parent
    assert stop_server(server.pgdata)
    subprocess.run([str(bundled_bin_dir() / "pg_ctl"), "-D", server.pgdata.name, "-w", "-l", os.devnull,
                    "-o", f"-h '' -k '{socket}'", "start"],
                   cwd=server.pgdata.parent, check=True, stdout=subprocess.DEVNULL, timeout=60)
    live = psutil.Process(_postmaster(server.pgdata))
    assert stop_server(server.pgdata) is True
    assert not live.is_running()
