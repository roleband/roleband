"""The embedding model, held in a process of its own that closes when idle.

The model's weights take hundreds of megabytes and a long posting takes
gigabytes of working memory on top, which the runtime keeps for its next use. A
process that ends is the one thing that reliably gives all of it back, so the
model runs in a child (`encoder_worker`) that starts when a text needs encoding
and is closed once none has for `idle_seconds`.

`EncoderProcess` has the encoder's own shape (`tier`, `encode`) and is safe to
call from any thread. Texts go one at a time, so a search waits for at most the
text being encoded, not for the rest of a batch.

A child that dies is replaced once per text: it may have been killed for its
memory by the system. A second death on the same text is an `EncoderFailed`. A
text the model itself refuses is one at once, since asking again changes nothing.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from tracker.platform.paths import BACKEND_DIR
from tracker.semantic.manifest import ModelSpec

logger = logging.getLogger(__name__)

#: The longest one answer may take, loading included, before the child counts as
#: hung and is killed. Far above the longest posting on a slow computer.
ANSWER_SECONDS = 300.0

#: How long a child whose input has closed may take to end by itself.
_EXIT_SECONDS = 5.0


class EncoderFailed(RuntimeError):
    """The model could not encode a text."""


class _Died(Exception):
    """The child ended, or was killed, instead of answering."""


def worker_command(spec: ModelSpec, tier: str, graph: str, tokenizer: str) -> list[str]:
    # -P: `-m` would put the current folder ahead of the import path set below,
    # and another checkout's `tracker` in it would be the one that runs.
    return [sys.executable, "-P", "-X", "utf8", "-m", "tracker.semantic.encoder_worker",
            "--model", spec.name, "--tier", tier, "--graph", graph, "--tokenizer", tokenizer]


class EncoderProcess:
    def __init__(self, command: Sequence[str], *, tier: str, idle_seconds: float,
                 answer_seconds: float = ANSWER_SECONDS):
        self.tier = tier
        #: The most memory any child of this one has held, None where unknown.
        self.peak_rss_bytes: int | None = None
        self._command = list(command)
        self._idle_seconds = idle_seconds
        self._answer_seconds = answer_seconds
        self._lock = threading.Lock()
        self._child: subprocess.Popen[bytes] | None = None
        self._idle: threading.Timer | None = None
        # Counts uses, so a timer that fires as a text arrives closes nothing.
        self._uses = 0

    @property
    def pid(self) -> int | None:
        """The running child's, or None while there is none."""
        child = self._child
        return child.pid if child is not None and child.poll() is None else None

    def encode(self, texts: list[str], *, kind: str = "document") -> list[list[float]]:
        return [self._encode_one(text, kind) for text in texts]

    def open(self) -> None:
        """Load the model now, so a failure to load shows here and the first
        text does not wait. It closes when idle like any other."""
        with self._in_use():
            self._retrying(self._running)

    def close(self) -> None:
        """End the child, after the text it is on. A later text starts another."""
        with self._lock:
            self._uses += 1
            self._end()

    def _encode_one(self, text: str, kind: str) -> list[float]:
        request = json.dumps({"text": text, "kind": kind}).encode() + b"\n"

        def ask() -> dict[str, Any]:
            return self._exchange(self._running(), request)

        with self._in_use():
            answer = self._retrying(ask)
        peak = answer.get("peak_rss_bytes")
        if peak is not None:
            self.peak_rss_bytes = max(peak, self.peak_rss_bytes or 0)
        return answer["vector"]

    @contextmanager
    def _in_use(self) -> Iterator[None]:
        """Hold the child for one exchange, then start its idle clock again."""
        with self._lock:
            self._uses += 1
            if self._idle is not None:
                self._idle.cancel()
            try:
                yield
            finally:
                self._idle = threading.Timer(self._idle_seconds, self._close_if_unused_since, (self._uses,))
                self._idle.daemon = True
                self._idle.start()

    def _retrying[T](self, step: Callable[[], T]) -> T:
        try:
            return step()
        except _Died as first:
            logger.warning("the embedding model's process ended (%s); starting another", first)
            try:
                return step()
            except _Died as second:
                raise EncoderFailed(f"the embedding model's process ended twice: {second}") from second

    def _running(self) -> subprocess.Popen[bytes]:
        if self._child is not None:
            if self._child.poll() is None:
                return self._child
            self._end()
        started = time.monotonic()
        try:
            self._child = subprocess.Popen(  # noqa: S603 - this module's own command
                self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **_popen_options(),
            )
        except OSError as error:
            raise EncoderFailed(f"the embedding model's process could not start: {error}") from error
        self._exchange(self._child, None)
        logger.info("embedding model loaded in process %d in %.1fs", self._child.pid, time.monotonic() - started)
        return self._child

    def _exchange(self, child: subprocess.Popen[bytes], request: bytes | None) -> dict[str, Any]:
        """Send `request`, or nothing when the child speaks first, and read its answer."""
        assert child.stdin is not None and child.stdout is not None
        overdue = threading.Timer(self._answer_seconds, child.kill)
        overdue.daemon = True
        overdue.start()
        try:
            if request is not None:
                child.stdin.write(request)
                child.stdin.flush()
            line = child.stdout.readline()
        except OSError:  # the pipe broke: it ended before it read the request
            line = b""
        finally:
            overdue.cancel()
        if not line.endswith(b"\n"):
            code = self._end()
            raise _Died(f"exit code {code}")
        answer = json.loads(line)
        if "error" in answer:
            if request is None:  # the model did not load, and the child is ending
                self._end()
            raise EncoderFailed(answer["error"])
        return answer

    def _end(self) -> int | None:
        """Close the child's input, wait for it to end, and return its exit code."""
        child, self._child = self._child, None
        if child is None:
            return None
        assert child.stdin is not None and child.stdout is not None
        try:
            child.stdin.close()
        except OSError:  # unsent bytes for a child that is already gone
            pass
        try:
            code = child.wait(timeout=_EXIT_SECONDS)
        except subprocess.TimeoutExpired:
            child.kill()
            code = child.wait()
        child.stdout.close()
        return code

    def _close_if_unused_since(self, uses: int) -> None:
        with self._lock:
            if self._uses == uses and self._child is not None:
                self._end()
                logger.info("embedding model closed after %.0fs unused", self._idle_seconds)


def _popen_options() -> dict[str, Any]:
    """This code's own `tracker` first on the import path, wherever the caller
    runs from, no cache of freed memory in the child on macOS, and on Windows no
    console window and no venv redirector between this process and the child it
    has to be able to end."""
    path = os.environ.get("PYTHONPATH", "")
    env = {**os.environ, "PYTHONPATH": f"{BACKEND_DIR}{os.pathsep}{path}" if path else str(BACKEND_DIR)}
    # macOS's allocator can keep large freed blocks for reuse. In the Python the Mac
    # app ships it keeps all of them, so the memory the runtime frees after each text
    # (`encoder.py`) stays here and the next long text adds to it. The switch is not
    # documented by Apple; where nothing reads it, it changes nothing.
    env["MallocLargeCache"] = "0"
    if sys.platform != "win32":
        return {"env": env}
    import psutil

    env["__PYVENV_LAUNCHER__"] = sys.executable
    return {"env": env, "executable": psutil.Process().exe(), "creationflags": subprocess.CREATE_NO_WINDOW}
