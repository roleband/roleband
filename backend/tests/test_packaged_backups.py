"""Packaged backups protect existing archives before publishing and pruning."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from tests.embedded_utils import cluster_locale, destroy, psql
from tracker.platform.embedded_db import ensure_server

#: What a cluster that was silently recreated holds, and an install before its first posting.
NEVER_STORED = "TRUNCATE jobs RESTART IDENTITY"


def _folder(path: Path) -> Path:
    """A backup folder as a person's machine has it: private to the account, as the backup itself requires."""
    if sys.platform == "win32":
        from tracker.platform.windows_private import private_directory

        path.parent.mkdir(parents=True, exist_ok=True)
        private_directory(path)
    else:
        path.mkdir(parents=True)
    return path


def _assert_private(path: Path, mode: int) -> None:
    if sys.platform == "win32":
        from tracker.platform.windows_private import require_private

        require_private(path)
    else:
        assert path.stat().st_mode & 0o777 == mode, path


@pytest.fixture
def server(tmp_path):
    server = ensure_server(tmp_path / "db", database="probe", locale=cluster_locale())
    psql(server, "CREATE TABLE jobs (id serial PRIMARY KEY, title text); INSERT INTO jobs (title) VALUES ('kept posting')")
    try:
        yield server
    finally:
        destroy(server.pgdata)


def test_backup_verifies_publishes_monthly_and_prunes_only_daily(server, tmp_path):
    from tracker.platform.backups import dump_database

    out = _folder(tmp_path / "user home" / ".roleband" / "backups")
    for day in range(1, 16):
        (out / f"roleband_202601{day:02d}_063000.dump").write_bytes(b"prior backup")
    archive = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))
    assert archive.is_file()
    restored = subprocess.run(
        [str(server.tool("pg_restore")), "--file=-", str(archive)], check=True, capture_output=True, text=True,
    ).stdout
    assert "kept posting" in restored
    assert len(list(out.glob("*.dump"))) == 14
    assert not (out / "roleband_20260101_063000.dump").exists()
    assert (out / "monthly" / archive.name).read_bytes() == archive.read_bytes()
    _assert_private(archive, 0o600)
    _assert_private(out / "monthly", 0o700)
    _assert_private(out / "monthly" / archive.name, 0o600)
    if sys.platform != "win32":
        # The folder and the dumps this test made: the backup narrows them. On Windows they are private because the
        # test made them so; a folder that is not is refused (below).
        _assert_private(out, 0o700)
        for dump in out.rglob("*.dump"):
            _assert_private(dump, 0o600)


def test_a_backup_folder_the_backup_creates_is_private_to_the_account(server, tmp_path):
    from tracker.platform.backups import dump_database

    out = tmp_path / "user home" / ".roleband" / "backups"
    archive = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))
    _assert_private(out, 0o700)
    _assert_private(out / "monthly", 0o700)
    _assert_private(archive, 0o600)
    _assert_private(out / "monthly" / archive.name, 0o600)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows private storage requires Windows")
def test_a_backup_folder_other_accounts_can_open_is_refused_before_anything_is_written(server, tmp_path):
    """POSIX narrows such a folder's mode instead, as the first test checks."""
    from tracker.platform.backups import dump_database
    from tracker.platform.windows_private import require_private

    out = tmp_path / "shared" / "backups"
    out.mkdir(parents=True)
    with pytest.raises(PermissionError):
        require_private(out)  # as made: it inherits what the folders above it grant other accounts
    with pytest.raises(PermissionError):
        dump_database(server, out)
    assert list(out.iterdir()) == [], "no archive, partial file or monthly folder"


@pytest.mark.parametrize("failed_tool", ["pg_dump", "pg_restore"])
def test_failed_dump_or_verification_keeps_prior_archives(server, tmp_path, monkeypatch, failed_tool):
    from tracker.platform import backups

    out = _folder(tmp_path / "backups")
    prior = out / "roleband_20260101_063000.dump"
    prior.write_bytes(b"prior good backup")
    run = subprocess.run

    def fail(argv, **kwargs):
        if argv[0] == str(server.tool(failed_tool)):
            return subprocess.CompletedProcess(argv, 1, "", "broken tool")
        return run(argv, **kwargs)

    monkeypatch.setattr(backups.subprocess, "run", fail)
    with pytest.raises(backups.BackupError, match=failed_tool):
        backups.dump_database(server, out)
    assert list(out.rglob("*.dump")) == [prior]
    assert prior.read_bytes() == b"prior good backup"
    assert not list(out.glob("*.partial"))


def test_empty_database_cannot_supersede_a_prior_monthly_backup(server, tmp_path):
    from tracker.platform.backups import BackupError, dump_database

    psql(server, "DELETE FROM jobs")
    out = _folder(tmp_path / "backups")
    monthly = _folder(out / "monthly")
    prior = monthly / "roleband_20260101_063000.dump"
    prior.write_bytes(b"only surviving archive")
    with pytest.raises(BackupError, match="empty"):
        dump_database(server, out)
    assert list(out.rglob("*.dump")) == [prior]


def test_an_install_with_no_posting_yet_is_backed_up_every_night(server, tmp_path):
    from tracker.platform.backups import dump_database

    psql(server, NEVER_STORED)
    out = _folder(tmp_path / "backups")
    first = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))
    second = dump_database(server, out, now=datetime(2026, 2, 2, 6, 30))
    assert sorted(out.glob("*.dump")) == [first, second]
    # The month's copy is kept for good, so it waits for a night that holds postings.
    assert not list((out / "monthly").iterdir())
    psql(server, "INSERT INTO jobs (title) VALUES ('first posting')")
    third = dump_database(server, out, now=datetime(2026, 2, 3, 6, 30))
    assert [path.name for path in (out / "monthly").iterdir()] == [third.name]


def test_an_emptied_database_cannot_supersede_a_backup_that_holds_postings(server, tmp_path):
    from tracker.platform.backups import BackupError, dump_database

    out = _folder(tmp_path / "backups")
    held = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))
    psql(server, NEVER_STORED)
    # A later empty archive beside it hides nothing: one archive that had postings is enough.
    empty = dump_database(server, _folder(tmp_path / "elsewhere"), now=datetime(2026, 2, 2, 6, 30))
    shutil.copyfile(empty, out / empty.name)
    before = {path: path.read_bytes() for path in out.rglob("*.dump")}
    assert held in before
    with pytest.raises(BackupError, match="empty"):
        dump_database(server, out, now=datetime(2026, 2, 3, 6, 30))
    # Cut short, the good archive still says what it was made of.
    for archive in (held, out / "monthly" / held.name):
        archive.write_bytes(archive.read_bytes()[:-40])
        before[archive] = archive.read_bytes()
    with pytest.raises(BackupError, match="empty"):
        dump_database(server, out, now=datetime(2026, 2, 3, 6, 30))
    assert {path: path.read_bytes() for path in out.rglob("*.dump")} == before


def test_the_backup_before_a_migration_takes_an_emptied_database_and_removes_nothing(server, tmp_path):
    from tracker.platform.backups import dump_database

    psql(server, "CREATE TABLE app_settings (key text); INSERT INTO app_settings VALUES ('kept setting')")
    out = _folder(tmp_path / "backups")
    held = dump_database(server, out, now=datetime(2026, 1, 1, 6, 30))
    for day in range(2, 21):
        shutil.copyfile(held, out / f"roleband_202601{day:02d}_063000.dump")
    before = set(out.rglob("*.dump"))
    psql(server, "DELETE FROM jobs")
    archive = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30), before_migration=True)
    assert set(out.rglob("*.dump")) == before | {archive}
    restored = subprocess.run(
        [str(server.tool("pg_restore")), "--file=-", str(archive)], check=True, capture_output=True, text=True,
    ).stdout
    assert "kept setting" in restored


def test_an_archive_that_never_answers_counts_as_one_that_had_postings(server, tmp_path, monkeypatch):
    """The nightly backup is refused as for any other populated archive, and the
    one before a migration still goes through."""
    from tracker.platform import backups

    out = _folder(tmp_path / "backups")
    backups.dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))
    psql(server, NEVER_STORED)
    run = subprocess.run

    def hang(argv, **kwargs):
        if "--table=jobs_id_seq" in argv:
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        return run(argv, **kwargs)

    monkeypatch.setattr(backups.subprocess, "run", hang)
    with pytest.raises(backups.BackupError, match="empty"):
        backups.dump_database(server, out, now=datetime(2026, 2, 2, 6, 30))
    archive = backups.dump_database(server, out, now=datetime(2026, 2, 3, 6, 30), before_migration=True)
    assert archive.exists()


def test_partial_files_of_interrupted_backups_are_cleared_and_a_running_one_is_left(server, tmp_path):
    from tracker.platform.backups import BackupError, dump_database

    out = _folder(tmp_path / "backups")
    monthly = _folder(out / "monthly")
    held = dump_database(server, out, now=datetime(2026, 2, 1, 6, 30))

    def leave() -> list[Path]:
        left = [out / ".backup-dead.partial", monthly / ".backup-dead.partial", out / "roleband_20260101_063000.dump.partial"]
        for path in left:
            path.write_bytes(b"cut off")
            os.utime(path, (time.time() - 86_400,) * 2)
        return left

    running = out / ".backup-running.partial"
    running.write_bytes(b"being written")
    # The Mac app's own copies of the database folder share the directory and are not this module's.
    app_copy = out / "pre-update-1.partial"
    app_copy.mkdir()
    os.utime(app_copy, (time.time() - 86_400,) * 2)
    dead = leave()
    dump_database(server, out, now=datetime(2026, 2, 2, 6, 30))
    assert not [path for path in dead if path.exists()]
    assert running.exists() and app_copy.exists() and held.exists()

    # A night that is refused still gives the disk back.
    psql(server, "DELETE FROM jobs")
    dead = leave()
    with pytest.raises(BackupError, match="empty"):
        dump_database(server, out)
    assert not [path for path in dead if path.exists()]


def test_a_dump_cut_off_in_its_data_is_discarded(server, tmp_path, monkeypatch):
    from tracker.platform import backups

    psql(server, "INSERT INTO jobs (title) SELECT md5(n::text) FROM generate_series(1, 20000) n")
    out = _folder(tmp_path / "backups")
    run = subprocess.run
    cut: list[Path] = []

    def dump_half(argv, **kwargs):
        done = run(argv, **kwargs)
        if argv[0] == str(server.tool("pg_dump")):
            # A disk that filled up: the table of contents, at the head, survives.
            archive = Path(argv[-1])
            archive.write_bytes(archive.read_bytes()[: archive.stat().st_size // 2])
            listed = run([str(server.tool("pg_restore")), "--list", str(archive)], capture_output=True)
            assert listed.returncode == 0, "a check of the contents list alone would pass this archive"
            cut.append(archive)
        return done

    monkeypatch.setattr(backups.subprocess, "run", dump_half)
    with pytest.raises(backups.BackupError, match="pg_restore"):
        backups.dump_database(server, out)
    assert cut and not cut[0].exists()
    assert not list(out.rglob("*.dump"))


def test_a_failed_tool_whose_messages_are_not_utf8_is_reported(tmp_path):
    # A Windows client writes its messages in the console's code page.
    from types import SimpleNamespace

    from tracker.platform import backups

    tool = SimpleNamespace(tool=lambda name: Path(sys.executable))
    with pytest.raises(backups.BackupError, match="pg_dump failed: .*chec"):
        backups._run(tool, "pg_dump", "-c", "import sys; sys.stderr.buffer.write(bytes([0xe9]) + b'chec'); sys.exit(1)")
