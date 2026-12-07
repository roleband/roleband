"""Real Windows private publication and TLS handshakes with atomic identity snapshots."""

from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows private storage requires Windows")

HOST = "roleband-trial-" + "b" * 32 + ".localhost"


@pytest.fixture
def store(tmp_path):
    from tracker.platform.windows_tls import Store

    return Store(tmp_path / "private TLS 東京", HOST)


def test_missing_identity_is_not_created_by_a_read_or_renewal(store):
    from tracker.platform.local_tls import IdentityUnavailable

    with pytest.raises(IdentityUnavailable, match="identity_missing"):
        store.load()
    with pytest.raises(FileNotFoundError):
        store.refresh(datetime.now(UTC))
    assert not store.directory.exists()


def test_only_explicit_setup_creates_and_never_replaces_even_corrupt_state(store):
    from tracker.platform import windows_fs

    store.create(datetime.now(UTC))
    windows_fs.publish(store.record, b"corrupt")
    with pytest.raises(FileExistsError):
        store.create(datetime.now(UTC))
    assert windows_fs.read_private(store.record, 32) == b"corrupt"


def test_a_refresh_before_renewal_is_due_does_not_write(store):
    now = datetime.now(UTC)
    identity = store.create(now)
    before = store.record.stat().st_mtime_ns
    assert store.refresh(now).leaf_fingerprint == identity.leaf_fingerprint
    assert store.record.stat().st_mtime_ns == before


@pytest.mark.parametrize("change", ["future", "duplicate", "foreign_account", "wrong_host", "missing_key", "oversized"])
def test_invalid_records_are_preserved_for_explicit_repair(store, change):
    from tracker.platform import windows_fs
    from tracker.platform.local_tls import IdentityUnavailable

    store.create(datetime.now(UTC))
    value = json.loads(windows_fs.read_private(store.record, 32768))
    if change == "future":
        value["format"] = 2
    elif change == "foreign_account":
        value["account_sid"] = "S-1-5-21-1-2-3-1001"
    elif change == "wrong_host":
        value["hostname"] = "roleband.localhost"
    elif change == "missing_key":
        del value["material"]["issuer_key"]
    payload = (b" " * 32769 if change == "oversized" else b'{"format":1,"format":1}'
               if change == "duplicate" else json.dumps(value).encode())
    windows_fs.publish(store.record, payload)
    with pytest.raises(IdentityUnavailable):
        store.refresh(datetime.now(UTC))
    assert windows_fs.read_private(store.record, 65536) == payload


def test_private_acl_covers_every_committed_key_before_reading_it(store):
    from tracker.platform.windows_private import require_private

    store.create(datetime.now(UTC))
    for path in (store.directory, store.record, store.directory / "identity.lock"):
        require_private(path)


def test_an_unsafe_acl_is_a_refusal_and_never_repaired_while_reading(store):
    from tracker.platform.windows_private import PrivatePathError
    from tracker.platform.windows_tls import ServingIdentity

    store.create(datetime.now(UTC))
    before = store.record.read_bytes()
    subprocess.run(["icacls", str(store.record), "/grant", "*S-1-1-0:(R)"], check=True, capture_output=True)
    try:
        for operation in (store.load, lambda: store.refresh(datetime.now(UTC)),
                          lambda: ServingIdentity(store, datetime.now(UTC))):
            with pytest.raises(PrivatePathError):
                operation()
        assert store.record.read_bytes() == before
    finally:
        subprocess.run(["icacls", str(store.record), "/remove:g", "*S-1-1-0"], check=True, capture_output=True)


def test_a_junction_cannot_redirect_identity_storage(tmp_path):
    from tracker.platform.windows_fs import ReparsePointError
    from tracker.platform.windows_tls import Store

    target, link = tmp_path / "target", tmp_path / "junction"
    target.mkdir()
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                   check=True, capture_output=True)
    try:
        with pytest.raises(ReparsePointError):
            Store(link / "tls", HOST)
        assert not list(target.iterdir())
    finally:
        os.rmdir(link)


@contextmanager
def deny_replacement(path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel.CloseHandle(handle)


def test_windows_refusing_replacement_preserves_the_previous_identity(store):
    from tracker.platform import windows_fs

    now = datetime.now(UTC)
    original = store.create(now - timedelta(days=80))
    before = windows_fs.read_private(store.record, 32768)
    with deny_replacement(store.record):
        with pytest.raises(OSError):
            store.refresh(now)
    assert windows_fs.read_private(store.record, 32768) == before
    assert store.load().leaf_fingerprint == original.leaf_fingerprint
    assert store.refresh(now).leaf_fingerprint != original.leaf_fingerprint


def test_another_writer_is_a_bounded_refusal(store):
    from tracker.platform.filelock import LockHeld
    from tracker.platform.windows_leases import lease

    now = datetime.now(UTC)
    original = store.create(now - timedelta(days=80))
    with lease(store.directory / "identity.lock"):
        with pytest.raises(LockHeld):
            store.refresh(now)
    assert store.load().leaf_fingerprint == original.leaf_fingerprint
    assert store.refresh(now).issuer_fingerprint == original.issuer_fingerprint


def test_disk_full_during_publication_preserves_the_committed_key_pair(store, monkeypatch):
    from tracker.platform import windows_fs

    now = datetime.now(UTC)
    original = store.create(now - timedelta(days=80))
    before = windows_fs.read_private(store.record, 32768)

    def full(_source, _destination):
        raise OSError(errno.ENOSPC, "Injected storage exhaustion")

    with monkeypatch.context() as failed:
        failed.setattr(windows_fs, "_replace", full)
        with pytest.raises(OSError) as error:
            store.refresh(now)
        assert error.value.errno == errno.ENOSPC
    assert windows_fs.read_private(store.record, 32768) == before
    assert store.load().leaf_fingerprint == original.leaf_fingerprint
    assert set(path.name for path in store.directory.iterdir()) == {"identity.json", "identity.lock"}
    assert store.refresh(now).leaf_fingerprint != original.leaf_fingerprint


def test_an_orphan_staging_file_is_never_promoted_to_authority(store):
    from tracker.platform import windows_fs
    from tracker.platform.local_tls import IdentityUnavailable

    original = store.create(datetime.now(UTC))
    staging = store.directory / (".identity-" + "a" * 32)
    windows_fs.publish(staging, windows_fs.read_private(store.record, 32768))
    store.record.unlink()
    with pytest.raises(IdentityUnavailable, match="identity_missing"):
        store.load()
    assert staging.exists() and original.issuer_fingerprint


@pytest.mark.parametrize("strict", [False, True])
def test_renewal_changes_the_served_key_at_the_same_port_for_fresh_clients(store, strict):
    from cryptography.hazmat.primitives import serialization

    from tracker.platform.windows_tls import ServingIdentity

    now = datetime.now(UTC)
    original = store.create(now - timedelta(days=80))
    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(5)
    peer_errors = []

    def exchange():
        context = ServingIdentity(store, now).context

        def answer():
            try:
                tcp, _ = listener.accept()
                tcp.settimeout(5)
                with context.wrap_socket(tcp, server_side=True) as stream:
                    stream.sendall(b"!")
            except BaseException as error:
                peer_errors.append(error)

        thread = threading.Thread(target=answer)
        thread.start()
        try:
            client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            client.load_verify_locations(cadata=original.issuer.public_bytes(serialization.Encoding.PEM).decode())
            if strict:
                client.verify_flags |= ssl.VERIFY_X509_STRICT
            with socket.create_connection(listener.getsockname(), timeout=5) as tcp:
                with client.wrap_socket(tcp, server_hostname=HOST) as stream:
                    assert stream.recv(1) == b"!"
                    return hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest()
        finally:
            thread.join(timeout=6)
            assert not thread.is_alive() and not peer_errors

    try:
        assert exchange() == original.leaf_fingerprint
        renewed = store.refresh(now)
        assert renewed.issuer_fingerprint == original.issuer_fingerprint
        assert renewed.leaf_fingerprint != original.leaf_fingerprint
        assert exchange() == renewed.leaf_fingerprint
        assert not list(store.directory.glob(".server-*"))
    finally:
        listener.close()


@pytest.mark.parametrize("boundary", ["before", "after"])
@pytest.mark.parametrize("operation", ["create", "refresh"])
def test_process_death_cannot_publish_half_a_certificate_and_key(store, tmp_path, boundary, operation):
    from tracker.platform import windows_fs
    from tracker.platform.local_tls import Identity, IdentityUnavailable
    from tracker.platform.windows_tls import prepare

    now = datetime.now(UTC)
    original = store.create(now - timedelta(days=80)) if operation == "refresh" else None
    ready = tmp_path / "ready"
    driver = Path(__file__).with_name("fixtures") / "tls_publication_driver.py"
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "ROLEBAND_STATE_DIR": str(tmp_path / "state"), "PYTHONPATH": str(backend),
           "__PYVENV_LAUNCHER__": sys.executable,
           "ROLEBAND_PGDATA": str(tmp_path / "db"), "ROLEBAND_CACHE_DIR": str(tmp_path / "cache"),
           "ROLEBAND_PLUGINS_DIR": str(tmp_path / "plugins"), "ROLEBAND_DATABASE_URL": "", "PYTHONUTF8": "1"}
    process = subprocess.Popen([sys._base_executable, str(driver), str(store.directory), HOST, str(ready), boundary, operation],
                               cwd=backend, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists(), process.communicate(timeout=1)
        process.kill()
        process.wait(timeout=5)
        if operation == "create":
            # Creation commits by renaming its directory into place. Killed before that, with its record complete
            # or not, it leaves no identity, and the next start creates one.
            with pytest.raises(IdentityUnavailable, match="identity_missing"):
                store.load()
            assert not store.directory.exists()
            replacement = prepare(store, now)
            assert replacement.issuer_fingerprint != ready.read_text(encoding="ascii")
            return
        current = store.load()
        assert current.issuer_fingerprint == ready.read_text(encoding="ascii")
        if original is not None:
            assert current.issuer_fingerprint == original.issuer_fingerprint
            assert (current.leaf_fingerprint == original.leaf_fingerprint) == (boundary == "before")
        Identity.from_material(HOST, current.material()).require_current(now)
        assert windows_fs.read_private(store.record, 32768)
        assert store.refresh(now).issuer_fingerprint == current.issuer_fingerprint
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


def test_an_engine_creates_its_identity_on_the_first_start_only(store):
    from tracker.platform.local_tls import IdentityUnavailable
    from tracker.platform.windows_tls import prepare

    now = datetime.now(UTC)
    first = prepare(store, now)
    assert prepare(store, now + timedelta(days=1)).issuer_fingerprint == first.issuer_fingerprint
    renewed = prepare(store, now + timedelta(days=61))
    assert (renewed.issuer_fingerprint, renewed.leaf_fingerprint != first.leaf_fingerprint) == (first.issuer_fingerprint, True)
    # A record gone from a directory that held one is repair: a new issuer would not be the one the browser trusts.
    store.record.unlink()
    with pytest.raises(IdentityUnavailable, match="identity_missing"):
        prepare(store, now + timedelta(days=62))
    assert not store.record.exists()


@pytest.mark.parametrize("failing", ["record", "directory"])
def test_a_first_creation_that_fails_is_created_again_by_the_next_start(store, monkeypatch, failing):
    """No issuer was committed, so nothing can trust one: the next start creates the identity instead of asking for a
    repair, which stays the answer for a record lost after a creation committed."""
    from tracker.platform import windows_fs
    from tracker.platform.windows_tls import prepare

    now = datetime.now(UTC)

    def full(*_args):
        raise OSError(errno.ENOSPC, "Injected storage exhaustion")

    with monkeypatch.context() as failed:
        failed.setattr(windows_fs, "_replace" if failing == "record" else "move", full)
        with pytest.raises(OSError):
            prepare(store, now)
    assert not store.directory.exists()
    assert not list(store.directory.parent.iterdir()), "no uncommitted key is left behind"
    created = prepare(store, now)
    assert store.load().issuer_fingerprint == created.issuer_fingerprint


def served_leaf(context):
    """The SHA-256 of the leaf a fresh handshake on `context` presents."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    listener.settimeout(5)

    def answer():
        try:
            tcp, _ = listener.accept()
            with context.wrap_socket(tcp, server_side=True) as stream:
                stream.recv(1)
        except (OSError, ssl.SSLError):
            pass

    thread = threading.Thread(target=answer)
    thread.start()
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.minimum_version = ssl.TLSVersion.TLSv1_2
    client.check_hostname, client.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection(listener.getsockname(), timeout=5) as tcp, \
                client.wrap_socket(tcp, server_hostname=HOST) as stream:
            return hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest()
    finally:
        thread.join(5)
        listener.close()


def test_a_serving_context_takes_a_renewed_leaf_without_a_new_server(store, tmp_path):
    from tracker.platform import windows_fs
    from tracker.platform.local_tls import IdentityUnavailable
    from tracker.platform.windows_tls import ServingIdentity, Store

    now = datetime.now(UTC)
    first = store.create(now)
    serving = ServingIdentity(store, now)
    assert served_leaf(serving.context) == first.leaf_fingerprint
    assert serving.reload(now) is False
    later = now + timedelta(days=61)
    serving.refresh(later)
    renewed = store.load()
    assert serving.reload(later) is True
    assert served_leaf(serving.context) == renewed.leaf_fingerprint != first.leaf_fingerprint
    # Clients pin the issuer, so a record naming another is refused and the served leaf stays.
    other = Store(tmp_path / "other", HOST)
    other.create(now)
    windows_fs.publish(store.record, windows_fs.read_private(other.record, 32768))
    with pytest.raises(IdentityUnavailable, match="issuer_changed"):
        serving.reload(later)
    assert served_leaf(serving.context) == renewed.leaf_fingerprint
