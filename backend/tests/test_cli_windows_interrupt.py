"""The real Windows console cancels an HTTP wait before its network deadline."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tests import test_cli
from tests.test_cli import BACKEND, _env

home = test_cli.home

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows process control requires Windows")


@pytest.mark.parametrize("waiting_for", ["headers", "body"])
def test_ctrl_c_interrupts_the_real_socket_wait_and_keeps_the_json_contract(home, tmp_path, waiting_for):
    ready = tmp_path / "request-ready"
    release = threading.Event()
    body = b'{"not": "a complete agent envelope"}'

    class Peer(BaseHTTPRequestHandler):
        def do_GET(self):
            if waiting_for == "body":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body[:1])
                self.wfile.flush()
            ready.write_bytes(b"ready")
            release.wait(timeout=15)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Peer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    home.contexts(current="fixture", fixture={"url": f"http://127.0.0.1:{server.server_port}"})
    state = tmp_path / "state"
    env = _env(home, ROLEBAND_STATE_DIR=str(state), ROLEBAND_PGDATA=str(state / "db"),
               ROLEBAND_CACHE_DIR=str(state / "cache"), ROLEBAND_PLUGINS_DIR=str(state / "plugins"),
               ROLEBAND_DATABASE_URL="", PYTHONUTF8="1")
    driver = Path(__file__).with_name("fixtures") / "cli_interrupt_driver.py"
    try:
        completed = subprocess.run([sys.executable, str(driver), str(ready)], cwd=BACKEND, env=env,
                                   capture_output=True, text=True, timeout=15,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        assert completed.returncode == 0, completed.stderr
        packet = json.loads(completed.stdout)
        assert packet["code"] == 130
        assert packet["seconds"] < 3
        assert packet["stderr"] == ""
        envelope = json.loads(packet["stdout"])
        assert envelope["error"]["code"] == "interrupted"
        assert envelope["operation"] == "status"
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        assert not thread.is_alive()
