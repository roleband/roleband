"""A backup carries the CVs, letters and background documents the database names, and a
restore puts back the ones that are missing without touching one that is there."""

from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from scripts.db_uri import _with_database
from tests.embedded_utils import account_folder
from tracker.agents import role_documents
from tracker.db.models import Job
from tracker.picks import background
from tracker.platform import backup_files, backups
from tracker.platform.backup_files import NamedFile, copy_files, named_files, restore_files
from tracker.platform.embedded_db import run_psql

CV = b"%PDF-1.7\n% Robin Castellan, tailored\n%%EOF\n"
SENT = b"%PDF-1.7\n% Robin Castellan, as sent\n%%EOF\n"
BACKGROUND = b"Robin Castellan. Ten years of product work.\n"


def _store(folder: Path, content: bytes, *, token: str = "01234567", suffix: str = ".pdf") -> Path:
    """A file as the engine stores one: named by its content."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{hashlib.sha256(content).hexdigest()[:16]}-{token}{suffix}"
    path.write_bytes(content)
    return path


def _named(path: Path, content: bytes, folder: str = "role-documents") -> NamedFile:
    return NamedFile(folder, path.name, hashlib.sha256(content).hexdigest())


@pytest.fixture
def state(tmp_path) -> Path:
    return account_folder(tmp_path / "state")


@pytest.fixture
def copies(state) -> Path:
    return state / "backups" / "files"


def test_the_folders_copied_are_the_ones_the_engine_stores_in():
    assert background.documents_dir().name == backup_files.DOCUMENTS
    assert role_documents.role_documents_dir().name == backup_files.ROLE_DOCUMENTS


def test_both_folders_and_what_the_sweep_holds_are_copied_for_this_account_only(state, copies):
    kept = _store(state / "role-documents", CV)
    held = _store(state / "role-documents" / role_documents.HELD, SENT, token="aaaaaaaa")
    document = _store(state / "documents", BACKGROUND, suffix=".txt")

    done = copy_files(state, state / "backups")

    assert done.failed == {}
    assert (copies / "role-documents" / kept.name).read_bytes() == CV
    assert (copies / "role-documents" / held.name).read_bytes() == SENT
    assert (copies / "documents" / document.name).read_bytes() == BACKGROUND
    made = [copies, copies / "documents", copies / "role-documents", *copies.rglob("*.*")]
    for path in made:
        if sys.platform == "win32":
            from tracker.platform.windows_private import require_private

            require_private(path)
        else:
            assert path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600), path


def test_a_copy_outlives_the_file_and_is_not_written_again(state, copies):
    kept = _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    copy = copies / "role-documents" / kept.name
    os.utime(copy, (1_000_000_000,) * 2)
    copy_files(state, state / "backups")
    assert copy.stat().st_mtime == 1_000_000_000, "a good copy is left as it is"
    kept.unlink()
    copy_files(state, state / "backups")
    assert copy.read_bytes() == CV, "a discarded file keeps its copy"


def test_a_copy_that_lost_its_content_is_made_again_from_the_file(state, copies):
    kept = _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    copy = copies / "role-documents" / kept.name
    copy.write_bytes(CV[:10])
    assert copy_files(state, state / "backups").failed == {}
    assert copy.read_bytes() == CV


def test_a_damaged_file_is_reported_and_never_takes_the_place_of_its_good_copy(state, copies):
    kept = _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    kept.write_bytes(CV[:10])
    other = _store(state / "role-documents", SENT, token="aaaaaaaa")
    other.write_bytes(b"")
    done = copy_files(state, state / "backups")
    assert (copies / "role-documents" / kept.name).read_bytes() == CV
    assert done.verified == frozenset()
    assert set(done.failed) == {f"role-documents/{kept.name}", f"role-documents/{other.name}"}
    assert "its copy is good" in done.failed[f"role-documents/{kept.name}"]
    assert "no good copy" in done.failed[f"role-documents/{other.name}"]
    assert not (copies / "role-documents" / other.name).exists()


def test_only_files_the_engine_named_are_copied(state, copies):
    folder = state / "role-documents"
    kept = _store(folder, CV)
    (folder / "notes.pdf").write_bytes(b"the person's own")
    (folder / f".file-{'0' * 16}.partial").write_bytes(b"cut off")
    (folder / "aaaaaaaaaaaaaaaa-bbbbbbbb.txt").mkdir()
    assert copy_files(state, state / "backups").failed == {}
    assert [path.name for path in (copies / "role-documents").iterdir()] == [kept.name]


def test_a_link_is_not_followed(state, copies, symlinks):
    outside = _store(state / "elsewhere", CV)
    _store(state / "role-documents", SENT)
    (state / "role-documents" / outside.name).symlink_to(outside)
    copy_files(state, state / "backups")
    assert not (copies / "role-documents" / outside.name).exists()


def test_a_copy_that_fails_part_way_leaves_nothing_and_is_named(state, copies, monkeypatch):
    kept = _store(state / "role-documents", CV)
    other = _store(state / "role-documents", SENT, token="aaaaaaaa")
    sync = os.fsync
    calls = []

    def full(descriptor: int) -> None:
        calls.append(descriptor)
        if len(calls) == 1:
            raise OSError(28, "No space left on device")
        sync(descriptor)

    monkeypatch.setattr(backup_files.os, "fsync", full)
    done = copy_files(state, state / "backups")
    (failed,) = done.failed
    assert "No space left" in done.failed[failed]
    (copied,) = done.verified
    assert {failed, copied} == {f"role-documents/{kept.name}", f"role-documents/{other.name}"}
    assert [path.name for path in (copies / "role-documents").iterdir()] == [copied.split("/")[1]]


def test_a_partial_file_a_stopped_run_left_is_cleared_and_a_running_one_is_not(state, copies):
    _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    dead, running = (copies / "role-documents" / f".file-{digit * 16}.partial" for digit in "01")
    for path in (dead, running):
        path.write_bytes(b"cut off")
    os.utime(dead, (time.time() - 86_400,) * 2)
    copy_files(state, state / "backups")
    assert not dead.exists() and running.exists()


@pytest.mark.parametrize("folder", ["role-documents", "backups/files/role-documents"])
def test_a_partial_file_is_cleared_once_the_person_has_discarded_every_file(state, folder):
    """A stopped restore leaves one in the data folder, a stopped backup beside the copies."""
    kept = _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    dead, running = (state / folder / f".file-{digit * 16}.partial" for digit in "01")
    for path in (dead, running):
        path.write_bytes(CV)
    os.utime(dead, (time.time() - 86_400,) * 2)
    kept.unlink()
    assert copy_files(state, state / "backups").failed == {}
    assert not dead.exists() and running.exists()


def test_a_missing_file_comes_back_with_the_same_bytes(state):
    kept = _store(state / "role-documents", CV)
    document = _store(state / "documents", BACKGROUND, suffix=".txt")
    copy_files(state, state / "backups")
    named = [_named(kept, CV), _named(document, BACKGROUND, "documents")]
    kept.unlink()
    document.unlink()
    document.parent.rmdir()

    looked = restore_files(state, state / "backups", named, check=True)
    assert len(looked.restored) == 2 and not kept.exists() and not document.parent.exists(), "a check writes nothing"

    done = restore_files(state, state / "backups", named)
    assert (done.present, len(done.restored), done.missing, done.failed) == (0, 2, [], {})
    assert kept.read_bytes() == CV and document.read_bytes() == BACKGROUND
    if sys.platform != "win32":
        assert kept.stat().st_mode & 0o777 == 0o600


def test_a_restore_never_writes_over_or_removes_a_file_that_is_there(state):
    kept = _store(state / "role-documents", CV)
    held = _store(state / "role-documents" / role_documents.HELD, SENT, token="aaaaaaaa")
    copy_files(state, state / "backups")
    kept.write_bytes(b"whatever it holds now")
    unnamed = _store(state / "role-documents", b"kept after that backup", token="bbbbbbbb")

    done = restore_files(state, state / "backups", [_named(kept, CV), _named(held, SENT)])

    assert (done.present, done.restored, done.missing) == (1, [], [])
    assert list(done.failed) == [f"role-documents/{kept.name}"], "a damaged file is told, never counted as in place"
    assert "its copy is good" in done.failed[f"role-documents/{kept.name}"]
    assert kept.read_bytes() == b"whatever it holds now"
    assert unnamed.exists()
    assert not (state / "role-documents" / held.name).exists(), "its row finds the held file"


def test_a_file_with_no_copy_a_damaged_copy_and_a_foreign_name_are_each_told(state, copies):
    gone = _store(state / "role-documents", CV)
    gone.unlink()
    damaged = _store(state / "role-documents", SENT, token="aaaaaaaa")
    copy_files(state, state / "backups")
    damaged.unlink()
    # The name's own 16 digits still match; the row's whole hash does not.
    (copies / "role-documents" / damaged.name).write_bytes(b"other bytes")
    (state / "backups" / "secret.pdf").write_bytes(CV)

    done = restore_files(state, state / "backups", [
        _named(gone, CV), _named(damaged, SENT), NamedFile("role-documents", "../../secret.pdf", hashlib.sha256(CV).hexdigest()),
    ])

    assert done.missing == [f"role-documents/{gone.name}"]
    assert set(done.failed) == {f"role-documents/{damaged.name}", "role-documents/../../secret.pdf"}
    assert list((state / "role-documents").iterdir()) == []


@pytest.mark.parametrize("check", [False, True])
def test_a_copy_is_held_to_the_whole_hash_of_its_row_not_to_its_name(state, check):
    kept = _store(state / "role-documents", CV)
    copy_files(state, state / "backups")
    kept.unlink()
    whole = hashlib.sha256(CV).hexdigest()
    other = NamedFile("role-documents", kept.name, whole[:-1] + ("0" if whole[-1] != "0" else "1"))

    done = restore_files(state, state / "backups", [other], check=check)

    assert done.failed == {f"role-documents/{kept.name}": "its copy is damaged"} and done.restored == []
    assert not kept.exists()


@pytest.mark.parametrize("held", [False, True])
def test_a_check_opens_the_copy_of_a_file_that_is_in_place(state, copies, held):
    """A restore needs no copy of these; a drill that skipped them would pass with no copy left whole."""
    live = state / "role-documents" / (role_documents.HELD if held else "")
    whole, damaged, gone = (
        _store(live, content, token=digit * 8) for content, digit in ((CV, "0"), (SENT, "1"), (BACKGROUND, "2"))
    )
    copy_files(state, state / "backups")
    (copies / "role-documents" / damaged.name).write_bytes(SENT[:10])
    (copies / "role-documents" / gone.name).unlink()
    named = [_named(whole, CV), _named(damaged, SENT), _named(gone, BACKGROUND)]

    looked = restore_files(state, state / "backups", named, check=True)
    assert (looked.present, looked.restored) == (1, [])
    assert looked.failed == {f"role-documents/{damaged.name}": "its copy is damaged"}
    assert looked.missing == [f"role-documents/{gone.name}"]

    done = restore_files(state, state / "backups", named)
    assert (done.present, done.restored, done.missing, done.failed) == (3, [], [], {})


def _earlier_dump(state: Path, size: int = 1000) -> None:
    backup_files.private_folder(state / "backups")
    (state / "backups" / "roleband_20260930_063000.dump").write_bytes(b"d" * size)


def _dump_that(monkeypatch, during=lambda: None) -> None:
    """`dump_database` as a stand-in that runs `during` while the dump is made."""

    def dump(server, directory, **_kwargs):
        during()
        archive = directory / "roleband_20261001_063000.dump"
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(b"dump")
        return archive

    monkeypatch.setattr(backups, "dump_database", dump)


def test_a_file_discarded_or_kept_while_the_dump_is_made_has_a_copy(state, copies, monkeypatch):
    discarded = _store(state / "role-documents", CV)
    _earlier_dump(state)

    def meanwhile() -> None:
        discarded.unlink()
        _store(state / "role-documents", SENT, token="aaaaaaaa")

    _dump_that(monkeypatch, meanwhile)
    done = backups.back_up(None, state)
    assert done.failed == {}
    assert sorted(path.read_bytes() for path in (copies / "role-documents").iterdir()) == sorted([CV, SENT])


@pytest.mark.parametrize(("earlier", "free", "first"), [
    (1000, 3000 + len(CV) + 1, True),
    (1000, 3000 + len(CV), False),
    (None, 10**12, False),
], ids=["room for both", "room for the dump alone", "no dump to go by"])
def test_copies_never_take_the_room_the_dump_needs(state, copies, monkeypatch, earlier, free, first):
    kept = _store(state / "role-documents", CV)
    if earlier:
        _earlier_dump(state, earlier)
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _path: SimpleNamespace(free=free))
    copied_before: list[bool] = []
    copy = copies / "role-documents" / kept.name
    _dump_that(monkeypatch, lambda: copied_before.append(copy.exists()))

    done = backups.back_up(None, state)

    assert copied_before == [first]
    assert (done.files, done.failed) == (1, {}) and copy.read_bytes() == CV


def test_a_copy_that_lost_its_content_counts_as_room_to_keep_for_the_dump(state, copies, monkeypatch):
    kept = _store(state / "role-documents", b"x" * 5000)
    copy_files(state, state / "backups")
    copy = copies / "role-documents" / kept.name
    copy.write_bytes(b"")
    _earlier_dump(state, 1000)
    monkeypatch.setattr(backups.shutil, "disk_usage", lambda _path: SimpleNamespace(free=5000))
    size_at_dump: list[int] = []
    _dump_that(monkeypatch, lambda: size_at_dump.append(copy.stat().st_size))

    done = backups.back_up(None, state)

    assert size_at_dump == [0], "the copy is made again only once the dump has its room"
    assert done.failed == {} and copy.read_bytes() == kept.read_bytes()


def test_a_folder_that_fails_only_once_is_not_reported(state, monkeypatch):
    _store(state / "role-documents", CV)
    monkeypatch.setattr(backups, "_room_for_both", lambda *_: True)
    real, calls = backup_files._stored, []

    def flaky(folder: Path):
        calls.append(folder)
        if len(calls) == 2:
            raise PermissionError("in use")
        return real(folder)

    monkeypatch.setattr(backup_files, "_stored", flaky)
    _dump_that(monkeypatch)
    done = backups.back_up(None, state)
    assert (done.files, done.failed) == (1, {})


def test_a_file_that_cannot_be_copied_costs_no_dump(state, monkeypatch):
    damaged = _store(state / "role-documents", CV)
    damaged.write_bytes(b"")
    _dump_that(monkeypatch)
    done = backups.back_up(None, state)
    assert done.archive.exists()
    assert list(done.failed) == [f"role-documents/{damaged.name}"]


def test_a_file_damaged_after_it_was_copied_is_told_by_the_next_backup(state, monkeypatch):
    kept = _store(state / "role-documents", CV)
    _dump_that(monkeypatch)
    assert backups.back_up(None, state).failed == {}
    kept.write_bytes(CV[:10])
    done = backups.back_up(None, state)
    assert done.files == 0 and list(done.failed) == [f"role-documents/{kept.name}"]


@pytest.mark.asyncio
async def test_a_restored_backup_reads_every_file_its_rows_name(api_client, db_session, state, tmp_path, monkeypatch):
    """Kept through the real routes, dumped by the real tools, restored into another
    database and a data folder that lost its files."""
    from tracker.config import get_settings
    from tracker.platform.embedded_db import ExternalServer

    folder = state / "role-documents"
    monkeypatch.setattr(role_documents, "role_documents_dir", lambda: folder)
    now = datetime.now(UTC)
    jobs = [
        Job(company="ardenfold", req_id=f"b{n}", dedupe_key=f"ardenfold:b{n}", title=f"Product Lead {n}",
            url=f"https://careers.example.test/b{n}", status="open", level_band="lead", first_seen=now,
            last_seen=now, in_scope=True)
        for n in (1, 2)
    ]
    db_session.add_all(jobs)
    await background.store_document(
        db_session, filename="cv.txt", content=BACKGROUND, now=now, directory=state / "documents",
    )
    await db_session.commit()
    drafts = []
    for job, content in zip(jobs, (SENT, CV), strict=True):
        assert (await api_client.put(f"/api/jobs/{job.id}/pursuit", json={"stage": "researching"})).status_code == 200
        kept = await api_client.post(f"/api/jobs/{job.id}/pursuit/documents", json={
            "kind": "cv", "filename": "cv.pdf", "content_base64": base64.b64encode(content).decode(), "replaces": None,
        })
        assert kept.status_code == 200, kept.text
        drafts.append(kept.json()["documents"]["drafts"][0]["id"])
    assert (await api_client.put(f"/api/jobs/{jobs[0].id}/pursuit", json={"stage": "applied"})).status_code == 200

    live = db_session.bind.url.database
    main = get_settings().database_server()
    server = ExternalServer(_with_database(main.dsn(), live))
    done = backups.back_up(server, state)
    assert (done.files, done.failed) == (3, {})

    discarded = await api_client.delete(f"/api/jobs/{jobs[1].id}/pursuit/documents/{drafts[1]}")
    assert discarded.status_code in (200, 204), discarded.text
    assert len(list(folder.glob("*.pdf"))) == 1
    for path in (*folder.glob("*.pdf"), *(state / "documents").iterdir()):
        path.unlink()

    scratch = f"{live}_files"
    admin = _with_database(main.dsn(), "postgres")
    run_psql(admin, server.bin_dir, f'CREATE DATABASE "{scratch}"')
    try:
        restored = _with_database(main.dsn(), scratch)
        subprocess.run(
            [str(server.tool("pg_restore")), "--no-owner", "--dbname", restored, str(done.archive)],
            check=True, capture_output=True,
        )
        named = named_files(restored, server.bin_dir)
        result = restore_files(state, state / "backups", named)
        assert (result.present, len(result.restored), result.missing, result.failed) == (0, 3, [], {})
        assert sorted(path.read_bytes() for path in folder.glob("*.pdf")) == sorted([CV, SENT])
        assert [path.read_bytes() for path in (state / "documents").iterdir()] == [BACKGROUND]

        # The restored database's own sweep keeps them all, long past the grace a new file has.
        later = now + timedelta(days=2)
        engine = create_async_engine(db_session.bind.url.set(database=scratch))
        try:
            async with AsyncSession(engine) as session:
                assert await role_documents.sweep_unnamed(session, now=later) == role_documents.Swept(0, 0, 0)
        finally:
            await engine.dispose()
    finally:
        run_psql(admin, server.bin_dir, f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)')

    # A database that no longer names the discarded CV does not bring it back.
    for path in folder.glob("*.pdf"):
        path.unlink()
    assert len(restore_files(state, state / "backups", named_files(server.dsn(), server.bin_dir)).restored) == 1
    assert [path.read_bytes() for path in folder.glob("*.pdf")] == [SENT]

    # What an installed app's owner does by hand, with no command: the role reads the file again.
    (kept_file,) = folder.glob("*.pdf")
    route = f"/api/jobs/{jobs[0].id}/pursuit/documents/{drafts[0]}"
    kept_file.unlink()
    assert (await api_client.get(route)).status_code == 404
    shutil.copy2(state / "backups" / "files" / "role-documents" / kept_file.name, folder)
    assert (await api_client.get(route)).content == SENT


@pytest.mark.asyncio
async def test_a_document_marked_removed_is_not_asked_for(db_session, tmp_path):
    from sqlalchemy import select

    from tracker.config import get_settings
    from tracker.db.models import CandidateDocument

    now = datetime.now(UTC)
    await background.store_document(
        db_session, filename="cv.txt", content=BACKGROUND, now=now, directory=tmp_path / "documents",
    )
    await db_session.commit()
    main = get_settings().database_server()
    dsn = _with_database(main.dsn(), db_session.bind.url.database)
    row = await db_session.scalar(select(CandidateDocument))
    assert named_files(dsn, main.bin_dir) == [NamedFile("documents", row.stored_name, row.sha256)]

    row.removed_at = now
    await db_session.commit()
    assert named_files(dsn, main.bin_dir) == []


@pytest.mark.asyncio
async def test_a_dump_older_than_the_tables_names_no_file(db_session):
    from tracker.config import get_settings

    main = get_settings().database_server()
    assert named_files(_with_database(main.dsn(), "postgres"), main.bin_dir) == []


@pytest.mark.asyncio
async def test_the_command_puts_a_file_back_and_exits_by_what_it_could_do(db_session, state, capsys, monkeypatch):
    """What a person runs by hand, on Windows as elsewhere."""
    from scripts import restore_files as command

    now = datetime.now(UTC)
    await background.store_document(
        db_session, filename="cv.txt", content=BACKGROUND, now=now, directory=state / "documents",
    )
    await db_session.commit()
    (kept,) = (state / "documents").iterdir()
    copy_files(state, state / "backups")
    kept.unlink()
    monkeypatch.setattr(command, "DATA_DIR", state)
    at = ["--database", db_session.bind.url.database, "--backups", str(state / "backups")]

    assert command.main([*at, "--check"]) == 0
    assert "1 to put back" in capsys.readouterr().out and not kept.exists()
    assert command.main(at) == 0
    assert "1 put back" in capsys.readouterr().out and kept.read_bytes() == BACKGROUND

    kept.unlink()
    copy = state / "backups" / "files" / "documents" / kept.name
    copy.write_bytes(b"rotten")
    assert command.main(at) == 1
    assert "its copy is damaged" in capsys.readouterr().err
    copy.unlink()
    assert command.main(at) == 0
    assert f"no copy of documents/{kept.name}" in capsys.readouterr().err

    # With the file in place, a restore has nothing to do and a check still wants its copy.
    kept.write_bytes(BACKGROUND)
    assert command.main(at) == 0
    capsys.readouterr()
    assert command.main([*at, "--check"]) == 1
    assert f"no copy of documents/{kept.name}" in capsys.readouterr().err
    copy.write_bytes(BACKGROUND)
    assert command.main([*at, "--check"]) == 0
    kept.write_bytes(b"rotten")
    capsys.readouterr()
    assert command.main(at) == 1
    assert "left as it is; its copy is good" in capsys.readouterr().err and kept.read_bytes() == b"rotten"
