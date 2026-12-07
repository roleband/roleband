"""The client sends a write to one workspace under one idempotency key, and hands both back.

Against a stub engine on a loopback port that records each request: a write
the caller gave no key is sent under a key the client makes, every resend in
the same invocation reuses it, the key comes back in `meta.idempotency_key`
on the result, and a write that timed out or was interrupted returns it in its
error envelope, with the workspace it was pinned to, so the caller can retry
without writing twice. A write without a key (a natural-key write) is pinned
and checked the same way through the command.
"""

from __future__ import annotations

import _thread
import io
import json
import re
import signal
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from tests import test_cli
from tests.test_cli import cli
from tracker.agents.operations.outcomes import EXIT_DEADLINE, EXIT_INTERRUPTED, outcome
from tracker.cli import interrupt, main, writes
from tracker.cli.contexts import Context
from tracker.cli.errors import ClientError, error_envelope
from tracker.cli.writes import IDEMPOTENCY_KEY_HEADER, send_write

home = test_cli.home

OPERATION = "pursuits.patch"
PATH = "/api/agent/v1/pursuits/7"
STATUS_PATH = "/api/agent/v1/status"
WORKSPACE = "ws_" + "a" * 32
ELSEWHERE = "ws_" + "b" * 32
#: An engine's own refusal of a write meant for another workspace, as its
#: admission answers it: the envelope names the engine's workspace.
ELSEWHERE_ERROR = {
    "code": "workspace_mismatch", "message": "This request belongs to another workspace; nothing was changed.",
    "retryable": False, "details": {"expected": WORKSPACE, "answered": ELSEWHERE}, "next_actions": [],
}
#: A refusal from a newer engine, under a code this client's table does not name.
NEWER_ERROR = {
    "code": "brand_new_refusal", "message": "A refusal this client has no code for.", "retryable": False,
    "details": {"setting": "agent_access.somewhere"}, "next_actions": [{"operation": "capabilities", "arguments": {}}],
}
#: The error an engine from before the expected-workspace field answers a write
#: carrying it with, as that engine's admission code builds it (HTTP 422).
OLDER_ENGINE_ERROR = {
    "code": "invalid_input", "message": "The input does not match the operation's schema.", "retryable": False,
    "details": {"errors": [{"location": ["_roleband_workspace"], "type": "extra_forbidden"}]}, "next_actions": [],
}
#: The same engine refusing a field of the operation's own input instead.
OTHER_FIELD_ERROR = {
    **OLDER_ENGINE_ERROR, "details": {"errors": [{"location": ["notes"], "type": "extra_forbidden"}]},
}
#: The same engine refusing both at once.
BOTH_FIELDS_ERROR = {
    **OLDER_ENGINE_ERROR,
    "details": {"errors": [*OTHER_FIELD_ERROR["details"]["errors"], *OLDER_ENGINE_ERROR["details"]["errors"]]},
}


@dataclass
class Seen:
    method: str
    path: str
    key: str | None
    body: dict[str, Any]


def _interrupt_main_thread() -> None:
    """Ctrl+C, delivered to this process's main thread as a console delivers it."""
    if sys.platform == "win32":
        # The console's handler trips SIGINT and writes the wakeup socket the command waits on.
        _thread.interrupt_main()
    else:
        signal.pthread_kill(threading.main_thread().ident or 0, signal.SIGINT)


@contextmanager
def _as_the_command_runs() -> Iterator[None]:
    """The signal state `roleband` starts with, whatever the test process inherited.

    Python keeps SIGINT ignored when the process that started it ignored it (a
    job started in the background, as a runner may start the suite), and then
    Ctrl+C never reaches a waiting call. On Windows the command installs its
    own wakeup socket only where no other is set. Both are restored after."""
    handler = signal.signal(signal.SIGINT, signal.default_int_handler)
    wakeup = signal.set_wakeup_fd(-1) if sys.platform == "win32" else -1
    try:
        with interrupt.install():
            yield
    finally:
        if wakeup != -1:
            signal.set_wakeup_fd(wakeup)
        signal.signal(signal.SIGINT, handler)


@dataclass
class Engine:
    """Answers each request with the next behaviour: `drop` closes the
    connection without a reply, `hold` answers only once the test is over,
    `interrupt` presses Ctrl+C in the client and then holds, `ok` answers a
    success envelope that names no key, `older` refuses as an engine that does
    not know the expected-workspace field, `other` refuses another field,
    `both` refuses the two together, `elsewhere` refuses a write meant for
    another workspace, and `newer` refuses under a code this client does not
    know. A reply to the status route is the `status` operation's; any other
    is `operation`'s."""

    behaviours: list[str]
    seen: list[Seen] = field(default_factory=list)
    #: A `hold` reply waits for this, set only when the engine stops, so the
    #: client's deadline passes first however slowly the host runs.
    release: threading.Event = field(default_factory=threading.Event)
    operation: str = OPERATION

    def __enter__(self) -> Engine:
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - http.server's name
                engine.seen.append(Seen("GET", self.path, None, {}))
                self._answer(engine.behaviours.pop(0) if engine.behaviours else "ok")

            def do_PATCH(self) -> None:  # noqa: N802 - http.server's name
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                engine.seen.append(Seen(self.command, self.path, self.headers.get(IDEMPOTENCY_KEY_HEADER), body))
                self._answer(engine.behaviours.pop(0) if engine.behaviours else "ok")

            do_POST = do_PATCH  # noqa: N815 - http.server's name

            def _answer(self, behaviour: str) -> None:
                if behaviour == "drop":
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                if behaviour == "interrupt":
                    _interrupt_main_thread()
                if behaviour in {"hold", "interrupt"}:
                    engine.release.wait(30)
                error = {"older": OLDER_ENGINE_ERROR, "other": OTHER_FIELD_ERROR, "both": BOTH_FIELDS_ERROR,
                         "elsewhere": ELSEWHERE_ERROR, "newer": NEWER_ERROR}.get(behaviour)
                workspace = {"elsewhere": ELSEWHERE, "newer": None}.get(behaviour, WORKSPACE)
                operation = "status" if self.path.split("?")[0] == STATUS_PATH else engine.operation
                reply = json.dumps({
                    "contract_version": "1.0", "request_id": "req_stub", "workspace_id": workspace,
                    "operation": operation, "ok": error is None, "data": None if error else {"revision": 2},
                    "meta": {"observed_at": "2026-11-15T10:00:00Z", "partial": False, "truncated": False,
                             "data_classes": []},
                    "warnings": [], "error": error,
                }).encode()
                try:
                    self.send_response(422 if error else 200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(reply)))
                    self.end_headers()
                    self.wfile.write(reply)
                except OSError:
                    pass

            def log_message(self, *_args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.context = Context(name="dev", host="127.0.0.1", port=self.server.server_address[1], workspace_id=WORKSPACE)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


def _send(engine: Engine, *, key: str | None = None, seconds: float = 5.0) -> dict[str, Any]:
    return send_write(
        engine.context, "PATCH", PATH, operation=OPERATION, body={"if_revision": 1, "notes": "x"},
        deadline=time.monotonic() + seconds, request_id="req_test", user_agent="roleband/test",
        keyed=True, idempotency_key=key,
    )


def test_a_write_without_a_key_gets_one_and_returns_it():
    with Engine(["ok"]) as engine:
        envelope = _send(engine)
    (sent,) = engine.seen
    assert re.fullmatch(r"idk_[0-9a-f]{32}", sent.key or "")
    assert envelope["meta"]["idempotency_key"] == sent.key
    assert sent.body == {"if_revision": 1, "notes": "x"}
    assert sent.path == PATH + "?_roleband_workspace=" + WORKSPACE


def test_two_invocations_make_two_keys_and_a_given_key_is_used_as_is():
    with Engine(["ok", "ok", "ok"]) as engine:
        _send(engine)
        _send(engine)
        _send(engine, key="my-own-key-0001")
    assert len({seen.key for seen in engine.seen}) == 3
    assert engine.seen[2].key == "my-own-key-0001"


def test_a_lost_reply_is_resent_under_the_same_key():
    with Engine(["drop", "ok"]) as engine:
        envelope = _send(engine)
    assert [seen.key for seen in engine.seen] == [engine.seen[0].key] * 2
    assert envelope["ok"] is True and envelope["meta"]["idempotency_key"] == engine.seen[0].key
    assert [seen.path for seen in engine.seen] == [PATH + "?_roleband_workspace=" + WORKSPACE] * 2


def test_a_resend_the_deadline_leaves_no_time_for_keeps_the_failure_that_happened(monkeypatch):
    # A pause longer than the whole deadline, so the time left after the lost reply never covers it.
    monkeypatch.setattr(writes, "_PAUSE_SECONDS", 60.0)
    with Engine(["drop", "ok"]) as engine:
        with pytest.raises(ClientError) as raised:
            _send(engine, seconds=10)
    error = raised.value
    assert error.code == "transport_error", error.message
    (sent,) = engine.seen
    assert error.details["idempotency_key"] == sent.key and error.details["workspace_id"] == WORKSPACE


def test_a_timed_out_write_names_its_key_operation_and_workspace():
    with Engine(["hold"]) as engine:
        engine.context = Context(name="dev", host="127.0.0.1", port=engine.context.port, workspace_id=WORKSPACE)
        with pytest.raises(ClientError) as raised:
            _send(engine, seconds=0.5)
    error = raised.value
    assert error.code == "deadline_exceeded"
    assert outcome(error.code).exit_status == EXIT_DEADLINE
    (sent,) = engine.seen  # a timeout is not resent: the write may have landed
    assert error.details["idempotency_key"] == sent.key
    assert error.details["operation"] == OPERATION and error.details["workspace_id"] == WORKSPACE
    envelope = error_envelope(OPERATION, error, request_id="req_test")
    assert envelope["meta"]["idempotency_key"] == sent.key


def test_a_key_that_is_not_a_plain_token_is_refused_before_sending():
    with Engine([]) as engine:
        with pytest.raises(ClientError) as raised:
            _send(engine, key="has spaces in it")
    assert raised.value.code == "invalid_arguments"
    assert engine.seen == []


def test_reusing_a_key_requires_the_original_workspace_before_sending():
    with Engine([]) as engine:
        engine.context = Context("dev", "127.0.0.1", engine.context.port)
        with pytest.raises(ClientError, match="expected-workspace") as raised:
            _send(engine, key="idk_original")
    assert raised.value.code == "invalid_arguments"
    assert engine.seen == []


@pytest.mark.parametrize("value", [float("nan"), float("inf"), object()], ids=["nan", "infinity", "object"])
def test_an_input_json_cannot_carry_is_refused_with_its_key_before_sending(value):
    with Engine([]) as engine:
        with pytest.raises(ClientError) as raised:
            send_write(
                engine.context, "PATCH", PATH, operation=OPERATION, body={"if_revision": 1, "score": value},
                deadline=time.monotonic() + 5, request_id="req_test", user_agent="roleband/test", keyed=True,
            )
    assert raised.value.code == "invalid_arguments"
    assert re.fullmatch(r"idk_[0-9a-f]{32}", raised.value.idempotency_key or "")
    assert engine.seen == []


def test_an_older_engine_refusing_the_workspace_field_says_to_reopen_the_app_and_is_not_resent():
    with Engine(["older", "ok"]) as engine:
        with pytest.raises(ClientError) as raised:
            _send(engine)
    error = raised.value
    assert error.code == "contract_incompatible"
    assert "older than this command" in error.message and "wrote nothing" in error.message
    assert "reopen RoleBand" in error.message and "that engine's version" in error.message
    assert error.details["field"] == "_roleband_workspace"
    assert error.details["engine_errors"] == OLDER_ENGINE_ERROR["details"]["errors"]
    (sent,) = engine.seen
    assert error.details["idempotency_key"] == sent.key and error.details["workspace_id"] == WORKSPACE
    assert error_envelope(OPERATION, error, request_id="req_test")["error"]["code"] == "contract_incompatible"


def test_a_refusal_naming_other_fields_too_leads_with_the_version_gap_and_keeps_every_error():
    # The older engine would refuse the write for the workspace field whatever else is fixed.
    with Engine(["both"]) as engine:
        with pytest.raises(ClientError) as raised:
            _send(engine)
    assert raised.value.code == "contract_incompatible"
    assert raised.value.details["engine_errors"] == BOTH_FIELDS_ERROR["details"]["errors"]


def test_a_refused_field_of_the_input_itself_stays_the_engines_own_answer():
    with Engine(["other"]) as engine:
        envelope = _send(engine)
    assert envelope["ok"] is False
    assert envelope["error"] == OTHER_FIELD_ERROR


def test_the_same_refusal_to_a_request_that_did_not_carry_the_field_is_left_as_answered():
    from tracker.cli import transport

    with Engine(["older"]) as engine:
        envelope = transport.send(engine.context, "GET", PATH, operation=OPERATION,
                                  deadline=time.monotonic() + 5, request_id="req_test", user_agent="roleband/test")
    assert engine.seen[0].path == PATH
    assert envelope["error"] == OLDER_ENGINE_ERROR


# --------------------------------------------------------------------------- #
# Through the command: keyed and natural-key writes alike
# --------------------------------------------------------------------------- #

FOLLOW = "/api/agent/v1/companies/acme/follow"
#: A write of each kind, as the command line gives it, and its operation.
KEYED = (["pursuits", "patch", "7", "--if-revision", "1", "--notes", "x"], OPERATION)
NATURAL = (["companies", "follow", "acme"], "companies.follow")


def test_a_natural_key_write_through_the_command_is_pinned_to_the_workspace_it_read(home):
    with Engine(["ok", "ok"], operation="companies.follow") as engine:
        home.contexts(current="dev", dev={"url": engine.url})
        result = cli(home, "companies", "follow", "acme", "--json")
    assert result.status == 0, result
    status, write = engine.seen
    assert (status.method, status.path) == ("GET", STATUS_PATH)
    assert (write.method, write.path, write.key) == ("POST", FOLLOW + "?_roleband_workspace=" + WORKSPACE, None)
    assert result.envelope["meta"]["expected_workspace"] == WORKSPACE
    assert "idempotency_key" not in result.envelope["meta"]


@pytest.mark.parametrize(("argv", "operation", "pinned"), [(*NATURAL, False), (*NATURAL, True), (*KEYED, True)],
                         ids=["natural", "natural-pinned", "keyed-pinned"])
def test_an_engine_refusing_a_write_for_another_workspace_is_answered_as_it_said(home, argv, operation, pinned):
    with Engine(["elsewhere"] if pinned else ["ok", "elsewhere"], operation=operation) as engine:
        home.contexts(current="dev", dev={"url": engine.url, **({"workspace_id": WORKSPACE} if pinned else {})})
        result = cli(home, *argv, "--json")
    assert result.status == 3
    envelope = result.envelope
    assert envelope["error"] == ELSEWHERE_ERROR
    assert envelope["workspace_id"] == ELSEWHERE
    assert envelope["meta"]["expected_workspace"] == WORKSPACE
    assert engine.seen[-1].path.endswith("?_roleband_workspace=" + WORKSPACE)


@pytest.mark.parametrize(("argv", "operation"), [KEYED, NATURAL], ids=["keyed", "natural"])
def test_a_write_names_its_operation_when_the_workspace_read_fails_under_a_code_this_client_lacks(
        home, argv, operation):
    with Engine(["newer"], operation=operation) as engine:
        home.contexts(current="dev", dev={"url": engine.url})
        result = cli(home, *argv, "--json")
    assert result.status == 1, result
    assert result.stderr == ""
    error = result.envelope["error"]
    assert error["code"] == "internal_error" and error["message"] == NEWER_ERROR["message"]
    assert error["details"]["engine_code"] == NEWER_ERROR["code"]
    assert error["details"]["setting"] == NEWER_ERROR["details"]["setting"]
    assert error["next_actions"] == NEWER_ERROR["next_actions"]
    assert error["details"]["operation"] == operation and error["details"]["workspace_id"] is None
    assert [seen.path for seen in engine.seen] == [STATUS_PATH]


def test_a_natural_key_write_json_cannot_carry_is_refused_before_the_workspace_read(home, tmp_path):
    document = tmp_path / "follow.json"
    document.write_text('{"agreement": NaN}', encoding="utf-8")
    with Engine([], operation="companies.follow") as engine:
        home.contexts(current="dev", dev={"url": engine.url})
        result = cli(home, "companies", "follow", "acme", "--input", f"@{document}", "--json")
    assert result.status == 2
    assert result.envelope["error"]["code"] == "invalid_arguments"
    assert result.envelope["error"]["details"]["operation"] == "companies.follow"
    assert engine.seen == []


@pytest.mark.parametrize(("argv", "operation"), [KEYED, NATURAL], ids=["keyed", "natural"])
def test_an_interrupted_write_hands_back_its_key_and_workspace(home, monkeypatch, argv, operation):
    """Ctrl+C while the engine holds the write: the reply may never come, and
    the write may have landed, so the envelope names what a retry needs."""
    stdout = io.StringIO()
    with Engine(["ok", "interrupt"], operation=operation) as engine:
        home.contexts(current="dev", dev={"url": engine.url})
        monkeypatch.setenv("ROLEBAND_CLI_CONFIG", str(home.config))
        try:
            with _as_the_command_runs():
                status = main.run([*argv, "--json", "--timeout", "20s"], stdout=stdout, stderr=io.StringIO(),
                                  environ={})
        except KeyboardInterrupt:
            pytest.fail("Ctrl+C escaped the command instead of ending it with an envelope")
    envelope = json.loads(stdout.getvalue())
    assert status == EXIT_INTERRUPTED
    assert envelope["error"]["code"] == "interrupted"
    _, write = engine.seen
    assert write.path.endswith("?_roleband_workspace=" + WORKSPACE)
    details = envelope["error"]["details"]
    assert details["workspace_id"] == WORKSPACE and details["operation"] == operation
    if operation == OPERATION:
        assert write.key is not None
        assert details["idempotency_key"] == envelope["meta"]["idempotency_key"] == write.key
    else:
        assert write.key is None and "idempotency_key" not in details
