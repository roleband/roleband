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
    from tracker.platform.windows_ports import loopback_listeners

    # Keep suggestions away from Windows' dynamic client ports while other tests connect to PostgreSQL.
    for _ in range(100):
        try:
            return loopback_listeners(20000 + uuid.uuid4().int % 28000)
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


def served(answer):
    """The port state as the API's response model takes it: a key it does not name fails every health read."""
    from tracker.api.schemas.ops import BrowserPortStatus

    return BrowserPortStatus.model_validate(answer["browser_port"])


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


@pytest.fixture
def no_ipv6_loopback(monkeypatch):
    """A system whose IPv6 stack has no loopback: binding `::1` answers as Windows does there."""

    class Absent(socket.socket):
        def bind(self, address):
            if self.family == socket.AF_INET6:
                raise OSError(errno.EADDRNOTAVAIL, "The requested address is not valid in its context", None, 10049)
            return super().bind(address)

    monkeypatch.setattr(socket, "socket", Absent)


def test_without_an_ipv6_loopback_the_engine_owns_ipv4_alone(tmp_path, no_ipv6_loopback):
    from tracker.platform.windows_ports import (
        PortSession,
        check_listeners,
        ipv6_loopback,
        read_record,
    )

    assert not ipv6_loopback()
    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        port = session.begin(preferred=free_port())
        assert [(item.family, item.getsockname()) for item in session.listeners] == [(socket.AF_INET, ("127.0.0.1", port))]
        check_listeners(session.listeners, port)
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            pass
        session.published(proof(session))
        session.commit(proof(session))
        assert read_record(tmp_path)["selected"] == port


def test_a_lone_ipv4_listener_is_refused_where_the_ipv6_loopback_exists():
    from tracker.platform.windows_ports import check_listeners, ipv6_loopback

    if not ipv6_loopback():
        pytest.skip("this check needs a system with an IPv6 loopback")
    listeners = pair()
    port = listeners[0].getsockname()[1]
    try:
        check_listeners(listeners, port)
        with pytest.raises(ValueError, match="loopbacks"):
            check_listeners(listeners[:1], port)
        with pytest.raises(ValueError, match="loopbacks"):
            check_listeners(listeners[::-1], port)
    finally:
        for item in listeners:
            item.close()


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
    from tracker.platform.browser_port import PORT_SESSION_ENV, decorate_health
    from tracker.platform.windows_ports import PortSession

    monkeypatch.setenv(PORT_SESSION_ENV, MARKER)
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
        assert served(answer).refused is None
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


def test_a_first_use_searches_from_the_port_the_host_names_and_a_saved_port_outranks_it(tmp_path):
    import asyncio

    from tracker.platform.browser_port import PREFERRED
    from tracker.platform.windows_ports import PortSession
    from tracker.supervisor.ports import select_port

    async def serve(preferred):
        with PortSession(tmp_path, MARKER, WORKSPACE) as session:
            port = await select_port(session, asyncio.Queue(), asyncio.Event(), preferred=preferred)
            session.published(proof(session))
            session.commit(proof(session))
            return port

    named = free_port()
    assert named != PREFERRED
    assert asyncio.run(serve(named)) == named, "the copy's own port, not the policy's GitHub default"
    held = pair()
    while held[0].getsockname()[1] == named:
        # Holding the saved port itself would leave the resumed session waiting for it, not test the copy's port.
        for item in held:
            item.close()
        held = pair()
    try:
        busy = held[0].getsockname()[1]
        assert asyncio.run(serve(busy)) == named, "a saved selection keeps the person's address, whatever holds the copy's port"
    finally:
        for item in held:
            item.close()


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
    from tracker.platform.browser_port import PORT_SESSION_ENV
    from tracker.platform.windows_ports import PortSession
    from tracker.supervisor import prepare

    monkeypatch.setattr(prepare, "DATA_DIR", tmp_path)
    monkeypatch.setenv(PORT_SESSION_ENV, "c" * 32)
    assert "browser_port" not in prepare.health(port=free_port())
    with PortSession(tmp_path, MARKER, WORKSPACE) as previous:
        previous.begin(preferred=free_port())
    assert "browser_port" not in prepare.health(port=free_port())
    monkeypatch.setenv(PORT_SESSION_ENV, MARKER)
    assert prepare.health(port=free_port())["browser_port"]["marker"] == MARKER


def settled(session, port):
    session.begin(requested=port)
    session.published(proof(session))
    session.commit(proof(session))
    session.acknowledge(proof(session))
    return session.listeners


def taken(port):
    """Whether this port is held, as an ordinary socket of another program would find it."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return True
        return False


@pytest.mark.parametrize("accepted", [True, False])
def test_a_serving_port_moves_only_when_the_new_port_commits(tmp_path, accepted):
    from tracker.platform.windows_ports import PortSession, read_record

    old, new = free_port(), free_port()
    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        serving = settled(session, old)
        assert session.move(new, "e" * 32) == new
        assert session.moving and session.phase == "bound"
        assert [item.getsockname()[1] for item in session.listeners] == [new] * len(serving)
        record = read_record(tmp_path)
        assert (record["selected"], record["attempt"]["previous"], record["attempt"]["candidate"]) == (old, old, new)
        assert taken(old) and taken(new), "the engine keeps the port it moves from until the new one commits"
        session.published(proof(session))
        if accepted:
            session.commit(proof(session))
            assert not session.moving and read_record(tmp_path)["selected"] == new
            assert not taken(old) and taken(new)
            assert all(item.fileno() == -1 for item in serving)
    with PortSession(tmp_path, "c" * 32, WORKSPACE) as restarted:
        # A restart trusts the committed selection alone, never the unaccepted move.
        assert restarted.begin() == (new if accepted else old)


def test_a_move_starts_only_from_a_committed_serving_port(tmp_path):
    from tracker.platform.windows_ports import PortSession

    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        with pytest.raises(PortError, match="committed"):
            session.move(free_port(), "e" * 32)
        old = session.begin(preferred=free_port())
        with pytest.raises(PortError, match="committed"):
            session.move(free_port(), "e" * 32)
        session.published(proof(session))
        session.commit(proof(session))
        with pytest.raises(PortError, match="already serves"):
            session.move(old, "e" * 32)
        with pytest.raises(PortError, match="usable"):
            session.move(sorted(BLOCKED)[-1], "e" * 32)
        session.move(free_port(), "e" * 32)
        with pytest.raises(PortError, match="committed"):
            session.move(free_port(), "f" * 32)


def test_a_busy_move_leaves_the_engine_serving_and_answers_that_request(tmp_path, monkeypatch):
    from tracker.platform.browser_port import PORT_SESSION_ENV, decorate_health
    from tracker.platform.windows_fs import read_private
    from tracker.platform.windows_ports import PortSession, read_refusal, record_path

    monkeypatch.setenv(PORT_SESSION_ENV, MARKER)
    old = free_port()
    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        serving = settled(session, old)
        before = read_private(record_path(tmp_path), 8192)
        foreign = socket.socket()
        foreign.bind(("127.0.0.1", 0))
        busy = foreign.getsockname()[1]
        try:
            with pytest.raises(PortConflict) as conflict:
                session.move(busy, "e" * 32)
        finally:
            foreign.close()
        assert conflict.value.port == busy and conflict.value.suggestion not in {None, old, busy}
        assert read_private(record_path(tmp_path), 8192) == before, "a refused move writes nothing durable"
        assert session.listeners == serving and not session.moving and session.phase == "acknowledged"
        assert read_refusal(tmp_path, MARKER) == {"request": "e" * 32, "port": busy,
                                                   "suggested": conflict.value.suggestion, "reason": "busy"}
        assert read_refusal(tmp_path, "c" * 32) is None, "another engine session's refusal answers nothing"
        answer = decorate_health({"preparation": {"database": "ready", "service": "ready"}}, tmp_path, old, WORKSPACE)
        assert answer["browser_port"]["refused"]["request"] == "e" * 32
        assert answer["browser_port"]["ready"] and answer["preparation"]["service"] == "ready"
        assert served(answer).refused is not None and served(answer).refused.reason == "busy"


def test_a_damaged_refusal_answers_nothing(tmp_path):
    from tracker.platform.windows_fs import publish
    from tracker.platform.windows_ports import PortSession, read_refusal, refusal_path

    with PortSession(tmp_path, MARKER, WORKSPACE):
        pass
    valid = {"format": 1, "marker": MARKER, "request": "e" * 32, "port": free_port(), "suggested": None, "reason": "failed"}
    for damaged in [b"{", json.dumps({**valid, "reason": "other"}).encode(), json.dumps({**valid, "port": 80}).encode(),
                    json.dumps({**valid, "extra": 1}).encode(), b'{"format":1,"format":1}',
                    json.dumps({**valid, "reason": []}).encode(), json.dumps({**valid, "request": None}).encode()]:
        publish(refusal_path(tmp_path), damaged)
        assert read_refusal(tmp_path, MARKER) is None
    publish(refusal_path(tmp_path), json.dumps(valid).encode())
    assert read_refusal(tmp_path, MARKER)["reason"] == "failed"


def test_an_abandoned_move_returns_to_the_port_it_left(tmp_path):
    from tracker.platform.windows_ports import PortSession, read_record

    old, new = free_port(), free_port()
    with PortSession(tmp_path, MARKER, WORKSPACE) as session:
        serving = settled(session, old)
        settled_record = read_record(tmp_path)
        session.move(new, "e" * 32)
        moved = proof(session)
        session.published(moved)
        session.abandon_move()
        assert read_record(tmp_path) == settled_record
        assert session.listeners == serving and session.phase == "acknowledged" and not session.moving
        assert taken(old) and not taken(new)
        with pytest.raises(PortError):
            session.commit(moved)
        # The engine can move again from where it returned to.
        session.move(new, "f" * 32)
        session.published(proof(session))
        session.commit(proof(session))
        assert read_record(tmp_path)["selected"] == new


class MovingApi:
    """The API service's side of a move: which address it was told to serve next."""

    def __init__(self):
        self.moves = []

    def move(self, port, listeners):
        self.moves.append((port, listeners))


def test_the_adoption_task_moves_a_serving_engine_and_lets_the_old_port_go_after_acceptance(tmp_path, monkeypatch):
    import asyncio

    from tracker.platform import windows_ports
    from tracker.supervisor import ports

    old, new = free_port(), free_port()

    async def exercise():
        with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
            serving = settled(session, old)
            monkeypatch.setattr(ports, "_ready", lambda live: proof(live))
            api, commands, stop = MovingApi(), asyncio.Queue(), asyncio.Event()
            task = asyncio.create_task(ports.adopt_port(session, commands, stop, api))
            request = {"command": "move-port", "marker": MARKER, "port": new, "request": "e" * 32}
            for ignored in [{**request, "marker": "c" * 32}, {**request, "request": "short"}, {**request, "port": 80}]:
                await commands.put(ignored)
            await commands.put(request)
            for _ in range(200):
                if session.phase == "published":
                    break
                await asyncio.sleep(0.02)
            assert session.phase == "published"
            assert api.moves == [(new, session.listeners)], "only the valid request moves the API"
            assert windows_ports.read_refusal(tmp_path, MARKER) is None
            assert taken(old)
            await commands.put({"command": "accept-port", "marker": MARKER, "workspace_id": WORKSPACE,
                                "attempt_id": session.active_id, "candidate": new, "ready": True})
            for _ in range(200):
                if session.phase == "committed":
                    break
                await asyncio.sleep(0.02)
            assert session.phase == "committed" and windows_ports.read_record(tmp_path)["selected"] == new
            assert not taken(old) and all(item.fileno() == -1 for item in serving)
            stop.set()
            await asyncio.wait_for(task, 2)

    asyncio.run(exercise())


def test_an_unaccepted_move_returns_the_api_to_its_port_and_says_it_failed(tmp_path, monkeypatch):
    import asyncio

    from tracker.platform import windows_ports
    from tracker.supervisor import ports

    old, new = free_port(), free_port()
    monkeypatch.setattr(ports, "MOVE_SECONDS", 0.3)

    async def exercise():
        with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
            serving = settled(session, old)
            # The new API never proves itself ready, as one that cannot start would.
            monkeypatch.setattr(ports, "_ready", lambda live: (_ for _ in ()).throw(ConnectionRefusedError()))
            api, commands, stop = MovingApi(), asyncio.Queue(), asyncio.Event()
            task = asyncio.create_task(ports.adopt_port(session, commands, stop, api))
            await commands.put({"command": "move-port", "marker": MARKER, "port": new, "request": "e" * 32})
            for _ in range(200):
                if len(api.moves) == 2:
                    break
                await asyncio.sleep(0.02)
            assert [port for port, _ in api.moves] == [new, old]
            assert api.moves[1][1] == serving and session.listeners == serving and not session.moving
            assert windows_ports.read_record(tmp_path)["selected"] == old
            assert windows_ports.read_refusal(tmp_path, MARKER) == {"request": "e" * 32, "port": new,
                                                                     "suggested": None, "reason": "failed"}
            assert taken(old) and not taken(new)
            stop.set()
            await asyncio.wait_for(task, 2)

    asyncio.run(exercise())


@pytest.mark.parametrize("live", ["another-attempt", "another-candidate", "not-ready"])
@pytest.mark.parametrize("when", ["start", "move"])
def test_an_acceptance_the_live_endpoint_no_longer_proves_commits_nothing(tmp_path, monkeypatch, when, live):
    """The native host accepts what it read a moment ago; the engine commits only if a fresh authenticated answer
    still proves that attempt and port ready."""
    import asyncio

    from tracker.platform import windows_ports
    from tracker.supervisor import ports

    old, new = free_port(), free_port()

    async def exercise():
        with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
            api, commands, stop = MovingApi(), asyncio.Queue(), asyncio.Event()
            if when == "start":
                session.begin(requested=new)
            else:
                settled(session, old)
            monkeypatch.setattr(ports, "_ready", lambda live: proof(live))
            task = asyncio.create_task(ports.adopt_port(session, commands, stop, api))
            if when == "move":
                await commands.put({"command": "move-port", "marker": MARKER, "port": new, "request": "e" * 32})
            for _ in range(200):
                if session.phase == "published":
                    break
                await asyncio.sleep(0.02)
            assert session.phase == "published"
            accepted = proof(session)
            asked = []

            def answer(current):
                asked.append(current)
                if live == "not-ready":
                    return ReadyProof.read({"marker": MARKER, "attempt_id": accepted.attempt_id, "candidate": new,
                                            "workspace_id": WORKSPACE, "ready": False})
                if live == "another-attempt":
                    return replace(accepted, attempt_id="f" * 32)
                return replace(accepted, port=free_port())

            monkeypatch.setattr(ports, "_ready", answer)
            accept = {"command": "accept-port", "marker": MARKER, "workspace_id": WORKSPACE,
                      "attempt_id": accepted.attempt_id, "candidate": new, "ready": True}
            await commands.put(accept)
            for _ in range(200):
                if asked and commands.empty():
                    break
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.1)
            assert asked, "the acceptance was checked against the live endpoint"
            assert session.phase == "published"
            assert windows_ports.read_record(tmp_path)["selected"] == (None if when == "start" else old)
            assert taken(new) and (when == "start" or taken(old))
            # The same acceptance commits once the live endpoint proves it.
            monkeypatch.setattr(ports, "_ready", lambda live: proof(live))
            await commands.put(accept)
            for _ in range(200):
                if session.phase == "committed":
                    break
                await asyncio.sleep(0.02)
            assert session.phase == "committed" and windows_ports.read_record(tmp_path)["selected"] == new
            stop.set()
            await asyncio.wait_for(task, 2)

    asyncio.run(exercise())


def test_a_move_to_a_busy_port_is_answered_without_moving_the_api(tmp_path):
    import asyncio

    from tracker.platform import windows_ports
    from tracker.supervisor import ports

    old = free_port()

    async def exercise():
        with windows_ports.PortSession(tmp_path, MARKER, WORKSPACE) as session:
            settled(session, old)
            api, commands, stop = MovingApi(), asyncio.Queue(), asyncio.Event()
            task = asyncio.create_task(ports.adopt_port(session, commands, stop, api))
            with socket.socket() as foreign:
                foreign.bind(("127.0.0.1", 0))
                busy = foreign.getsockname()[1]
                await commands.put({"command": "move-port", "marker": MARKER, "port": busy, "request": "e" * 32})
                for _ in range(200):
                    if windows_ports.read_refusal(tmp_path, MARKER):
                        break
                    await asyncio.sleep(0.02)
            assert windows_ports.read_refusal(tmp_path, MARKER)["reason"] == "busy"
            assert api.moves == [] and session.phase == "acknowledged" and session.selected == old
            stop.set()
            await asyncio.wait_for(task, 2)

    asyncio.run(exercise())
