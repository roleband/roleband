"""Saved ports use real exclusive sockets and private atomic publication."""

from __future__ import annotations

import errno
import json
import select
import socket
import sys
import uuid
from dataclasses import replace

import pytest

from tracker.platform.browser_port import BLOCKED, PortConflict, PortError, ReadyProof

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows state discovery requires Windows")
MARKER, WORKSPACE = "a" * 32, "ws_" + "b" * 32


@pytest.fixture
def tmp_path(tmp_path):
    return tmp_path / "private state"


def pair():
    from tracker.platform.windows_ports import listener_pair

    # Keep suggestions away from Windows' dynamic client ports while other tests connect to PostgreSQL.
    for _ in range(100):
        try:
            return listener_pair(20000 + uuid.uuid4().int % 28000)
        except OSError as error:
            if error.winerror not in {10013, 10048}:
                raise
    raise RuntimeError("No synthetic test port could be reserved")


def free_port():
    sockets = pair()
    port = sockets[0].getsockname()[1]
    for item in sockets:
        item.close()
    return port


def proof(session):
    return ReadyProof(MARKER, session.active_id, session.listeners[0].getsockname()[1], WORKSPACE)


def test_readiness_publication_native_acceptance_and_ack_are_distinct(tmp_path):
    from tracker.platform.windows_ports import PortSession, read_record

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        assert read_record(tmp_path)["selected"] is None
        with pytest.raises(PortError, match="Readiness"):
            session.commit(proof(session))
        session.published(proof(session))
        assert read_record(tmp_path)["selected"] is None
        session.commit(proof(session))
        assert read_record(tmp_path)["selected"] == port
        assert session.phase == "committed"
        session.commit(proof(session))
        session.acknowledge(proof(session))
        assert session.phase == "acknowledged"
    with PortSession(tmp_path, "c" * 32, WORKSPACE) as resumed:
        assert resumed.begin() == port
        assert resumed.selected == port


@pytest.mark.parametrize("phase", ["bound", "published", "committed", "acknowledged"])
def test_restart_uses_only_the_last_committed_selection(tmp_path, phase):
    from tracker.platform.windows_ports import PortSession

    with PortSession(tmp_path, MARKER, WORKSPACE) as initial:
        original = initial.begin(preferred=free_port())
        initial.published(proof(initial))
        initial.commit(proof(initial))
    replacement = free_port()
    with PortSession(tmp_path, MARKER, WORKSPACE) as attempt:
        attempt.begin(requested=replacement)
        if phase != "bound":
            attempt.published(proof(attempt))
        if phase in {"committed", "acknowledged"}:
            attempt.commit(proof(attempt))
        if phase == "acknowledged":
            attempt.acknowledge(proof(attempt))
    with PortSession(tmp_path, "c" * 32, WORKSPACE) as recovered:
        assert recovered.begin() == (replacement if phase in {"committed", "acknowledged"} else original)


@pytest.mark.parametrize("field", ["marker", "workspace_id", "attempt_id", "port"])
def test_stale_native_acceptance_cannot_commit(tmp_path, field):
    from tracker.platform.windows_ports import PortSession

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        session.begin(preferred=free_port())
        correct = proof(session)
        session.published(correct)
        bad = replace(correct, **{field: free_port() if field == "port" else "d" * 32})
        with pytest.raises(PortError):
            session.commit(bad)
        assert session.selected is None
        session.commit(correct)


@pytest.mark.parametrize("family,address", [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1"), (socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")])
def test_occupied_saved_port_does_not_move_and_is_retried_after_release(tmp_path, family, address):
    from tracker.platform.windows_ports import PortSession, read_record

    with PortSession(tmp_path, MARKER, WORKSPACE) as initial:
        port = initial.begin(preferred=free_port())
        initial.published(proof(initial))
        initial.commit(proof(initial))
    with socket.socket(family) as foreign, PortSession(tmp_path, MARKER, WORKSPACE) as session:
        option = socket.SO_REUSEADDR if address in {"0.0.0.0", "::"} else socket.SO_EXCLUSIVEADDRUSE
        foreign.setsockopt(socket.SOL_SOCKET, option, 1)
        foreign.bind((address, port))
        foreign.listen()
        with pytest.raises(PortConflict) as error:
            session.begin()
        assert error.value.port == port
        assert session.selected == port
        assert read_record(tmp_path)["attempt"] is None
        foreign.close()
        assert session.begin() == port


@pytest.mark.parametrize("race_address", ["127.0.0.1", "0.0.0.0"])
def test_first_use_searches_and_suggested_replacement_is_rechecked(tmp_path, race_address):
    from tracker.platform.windows_ports import PortSession

    held = pair()
    try:
        occupied = held[0].getsockname()[1]
        with PortSession(tmp_path, MARKER, WORKSPACE) as session:
            assert session.begin(preferred=occupied) != occupied
            session.published(proof(session))
            session.commit(proof(session))
            selected = session.selected
        with socket.socket() as foreign, PortSession(tmp_path, MARKER, WORKSPACE) as session:
            foreign.bind(("127.0.0.1", selected))
            with pytest.raises(PortConflict) as error:
                session.begin()
            suggested = error.value.suggestion
            assert suggested is not None
            with socket.socket() as raced:
                raced.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                raced.bind((race_address, suggested))
                raced.listen()
                with pytest.raises(PortConflict):
                    session.begin(requested=suggested)
                assert session.selected == selected
    finally:
        for item in held:
            item.close()


@pytest.mark.parametrize("family,wildcard,loopback", [(socket.AF_INET, "0.0.0.0", "127.0.0.1"), (socket.AF_INET6, "::", "::1")])
def test_first_use_leaves_an_existing_wildcard_server_serving_its_loopback(tmp_path, family, wildcard, loopback):
    from tracker.platform.windows_ports import PortSession

    with socket.socket(family) as existing:
        existing.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            existing.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        existing.bind((wildcard, free_port()))
        existing.listen()
        port = existing.getsockname()[1]
        with PortSession(tmp_path, MARKER, WORKSPACE) as session:
            assert session.begin(preferred=port) != port
            with socket.socket(family) as client:
                client.settimeout(2)
                existing.settimeout(2)
                client.connect((loopback, port))
                accepted, _ = existing.accept()
                with accepted:
                    accepted.sendall(b"original")
                    assert client.recv(8) == b"original"


def test_retained_pair_refuses_competing_and_reusing_bindings(tmp_path):
    from tracker.platform.windows_ports import PortSession

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        for family, address in [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]:
            with socket.socket(family) as foreign:
                foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with pytest.raises(OSError):
                    foreign.bind((address, port))


@pytest.mark.parametrize("family,address,wildcard,index", [(socket.AF_INET, "127.0.0.1", "0.0.0.0", 0), (socket.AF_INET6, "::1", "::", 1)])
def test_loopback_connections_belong_to_the_supervisor_before_api_handover(tmp_path, family, address, wildcard, index):
    from tracker.platform.windows_ports import PortSession

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        owner = session.listeners[index]
        assert owner.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 1
        with socket.socket(family) as foreign, socket.socket(family) as client:
            foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if family == socket.AF_INET6:
                foreign.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            foreign.bind((wildcard, port))
            foreign.listen()
            client.settimeout(2)
            client.connect((address, port))
            readable, _, _ = select.select([owner, foreign], [], [], 2)
            assert readable == [owner], "A coexisting wildcard must never receive the engine's loopback connection"
            accepted, _ = owner.accept()
            with accepted:
                accepted.sendall(b"owned")
                assert client.recv(5) == b"owned"


def test_a_foreign_edit_is_refused_and_preserved(tmp_path):
    from tracker.platform.windows_fs import publish, read_private
    from tracker.platform.windows_ports import PortSession, record_path

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        session.begin(preferred=free_port())
        publish(record_path(tmp_path), b"corrupt")
        with pytest.raises(PortError, match="changed"):
            session.published(proof(session))
        assert read_private(record_path(tmp_path), 8192) == b"corrupt"


def test_another_workspaces_saved_port_is_kept_aside_and_this_workspace_starts_fresh(tmp_path):
    from tracker.platform.windows_fs import read_private
    from tracker.platform.windows_ports import (
        PortSession,
        foreign_record_path,
        read_record,
        record_path,
    )

    with PortSession(tmp_path, MARKER, WORKSPACE) as previous:
        theirs = previous.begin(preferred=free_port())
        previous.published(proof(previous))
        previous.commit(proof(previous))
    payload = read_private(record_path(tmp_path), 8192)
    restored = "ws_" + "c" * 32
    with PortSession(tmp_path, MARKER, restored) as session:
        assert session.selected is None
        assert read_private(foreign_record_path(tmp_path, WORKSPACE), 8192) == payload
        assert read_private(record_path(tmp_path), 8192) == payload, "nothing is replaced before a port is bound"
        # A first use searches from the preferred port, as it would with no record at all.
        with socket.socket() as foreign:
            foreign.bind(("127.0.0.1", theirs))
            ours = session.begin(preferred=theirs)
        assert ours != theirs
        live = ReadyProof(MARKER, session.active_id, ours, restored)
        session.published(live)
        session.commit(live)
    record = read_record(tmp_path)
    assert (record["workspace_id"], record["selected"]) == (restored, ours)
    assert read_private(foreign_record_path(tmp_path, WORKSPACE), 8192) == payload


@pytest.mark.parametrize("port", [True, 0, 80, 1023, 65536, *sorted(BLOCKED)])
def test_unusable_ports_are_never_bound_or_written(tmp_path, port):
    from tracker.platform.windows_ports import PortSession, record_path

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        with pytest.raises(PortError):
            session.begin(requested=port)
    assert not record_path(tmp_path).exists()


def test_readiness_comes_from_the_serving_port_and_actual_workspace(tmp_path, monkeypatch):
    from tracker.platform.browser_port import SESSION_ENV, decorate_health
    from tracker.platform.windows_ports import PortSession

    monkeypatch.setenv(SESSION_ENV, MARKER)
    body = {"preparation": {"database": "ready", "service": "ready"}}
    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        for endpoint, workspace in [(port + 1, WORKSPACE), (port, None), (port, "ws_" + "c" * 32)]:
            answer = decorate_health(body, tmp_path, endpoint, workspace)
            assert answer["browser_port"]["ready"] is False
            assert answer["preparation"]["service"] == "starting"
        answer = decorate_health(body, tmp_path, port, WORKSPACE)
        assert answer["browser_port"]["ready"] is True
        assert answer["preparation"]["service"] == "starting"
        session.published(ReadyProof.read(answer["browser_port"]))
        session.commit(ReadyProof.read(answer["browser_port"]))
        assert decorate_health(body, tmp_path, port, WORKSPACE)["preparation"]["service"] == "ready"
        assert body["preparation"]["service"] == "ready"


def test_future_or_repeated_fields_are_not_repaired(tmp_path):
    from tracker.platform.windows_fs import publish, read_private
    from tracker.platform.windows_ports import PortSession, record_path

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        session.begin(preferred=free_port())
    path = record_path(tmp_path)
    record = json.loads(read_private(path, 8192))
    record["format"] = 2
    for payload in [json.dumps(record).encode(), b'{"format":1,"format":1}']:
        publish(path, payload)
        with pytest.raises(PortError):
            with PortSession(tmp_path, MARKER, WORKSPACE):
                pass
        assert read_private(path, 8192) == payload


@pytest.mark.parametrize("after_rename", [False, True])
def test_failed_commit_recovers_from_the_complete_published_snapshot(tmp_path, monkeypatch, after_rename):
    from tracker.platform import windows_ports

    with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as first:
        original = first.begin(preferred=free_port())
        first.published(proof(first))
        first.commit(proof(first))
    replacement = free_port()
    with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as moving:
        moving.begin(requested=replacement)
        moving.published(proof(moving))
        publish = windows_ports.publish

        def interrupted(path, content):
            if after_rename:
                publish(path, content)
            raise OSError(errno.ENOSPC, "synthetic publication failure")

        with monkeypatch.context() as fault:
            fault.setattr(windows_ports, "publish", interrupted)
            if after_rename:
                # The snapshot landed, so the session keeps going from it.
                moving.commit(proof(moving))
            else:
                with pytest.raises(OSError):
                    moving.commit(proof(moving))
        assert moving.phase == ("committed" if after_rename else "published")
        assert moving.selected == (replacement if after_rename else original)
        if after_rename:
            moving.acknowledge(proof(moving))
            assert moving.phase == "acknowledged"
    with windows_ports.PortSession(tmp_path, "c" * 32, WORKSPACE) as resumed:
        assert resumed.begin() == (replacement if after_rename else original)


def test_a_failed_publication_is_retried_by_the_same_session(tmp_path, monkeypatch):
    from tracker.platform import windows_ports

    with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        with monkeypatch.context() as fault:
            fault.setattr(windows_ports, "publish", lambda *_: (_ for _ in ()).throw(PermissionError(13, "held")))
            with pytest.raises(PermissionError):
                session.published(proof(session))
        session.published(proof(session))
        session.commit(proof(session))
        assert windows_ports.read_record(tmp_path)["selected"] == port


def test_adoption_survives_a_failed_record_write_and_commits_on_the_next_acceptance(tmp_path, monkeypatch):
    import asyncio

    from tracker.platform import windows_ports
    from tracker.supervisor import ports

    async def exercise():
        with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
            port = session.begin(preferred=free_port())
            monkeypatch.setattr(ports, "_ready", lambda live: proof(live))
            publish, failures = windows_ports.publish, []

            def flaky(path, content):
                # Every phase's first write is refused, as a scanner holding the file would.
                phase = json.loads(content)["attempt"]["phase"]
                if phase not in failures:
                    failures.append(phase)
                    raise PermissionError(13, "synthetic sharing violation")
                publish(path, content)

            monkeypatch.setattr(windows_ports, "publish", flaky)
            commands, stop = asyncio.Queue(), asyncio.Event()
            task = asyncio.create_task(ports.adopt_port(session, commands, stop))

            async def until(phase):
                for _ in range(200):
                    if task.done():
                        task.result()
                        pytest.fail("adoption ended while the engine runs")
                    if session.phase == phase:
                        return
                    await asyncio.sleep(0.02)
                pytest.fail(f"never reached {phase}")

            await until("published")
            accept = {"command": "accept-port", "marker": MARKER, "workspace_id": WORKSPACE,
                      "attempt_id": session.active_id, "candidate": port, "ready": True}
            await commands.put(accept)
            await commands.put(accept)
            await until("committed")
            await commands.put({**accept, "command": "acknowledge-port"})
            await commands.put({**accept, "command": "acknowledge-port"})
            await until("acknowledged")
            stop.set()
            await asyncio.wait_for(task, 2)
            assert failures == ["published", "committed", "acknowledged"]
            assert windows_ports.read_record(tmp_path)["selected"] == port

    asyncio.run(exercise())


def test_preparation_health_answers_before_this_sessions_first_adoption_write(tmp_path, monkeypatch):
    from tracker.platform.browser_port import SESSION_ENV
    from tracker.platform.windows_ports import PortSession
    from tracker.supervisor import prepare

    monkeypatch.setattr(prepare, "DATA_DIR", tmp_path)
    monkeypatch.setenv(SESSION_ENV, "c" * 32)
    assert "browser_port" not in prepare.health(port=free_port())
    with PortSession(tmp_path, MARKER, WORKSPACE) as previous:
        previous.begin(preferred=free_port())
    assert "browser_port" not in prepare.health(port=free_port())
    monkeypatch.setenv(SESSION_ENV, MARKER)
    assert prepare.health(port=free_port())["browser_port"]["marker"] == MARKER
