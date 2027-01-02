"""The embedding model's process: it ends when idle and with its owner, and a
crash costs one restart.

The life-cycle tests run a real child through the real pipe protocol, with a
small model of its own in place of the weights: each answer is the child's own
PID, so a test reads which process encoded a text, and the number the text named,
if any. The parity test runs the real runtime.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from tracker.platform.paths import BACKEND_DIR
from tracker.semantic import embed, provision
from tracker.semantic.encoder_process import EncoderFailed, EncoderProcess, worker_command
from tracker.semantic.manifest import TIER_FP32, TIER_INT8, spec_for

WORKER = '''
import os, sys, time
from pathlib import Path
from tracker.semantic.encoder_worker import serve

class Model:
    def encode(self, texts, *, kind="document"):
        word, _, rest = texts[0].partition(" ")
        if word == "die":
            os._exit(9)
        if word == "die-once" and not Path(rest).exists():
            Path(rest).touch()
            os._exit(9)
        if word == "refuse":
            raise ValueError("no such text")
        if word == "hang":
            time.sleep(60)
        if word == "slow":
            time.sleep(1.2)
        if word == "allocator":
            return [[float(os.environ.get("MallocLargeCache", -1))]]
        if word == "print":
            print("a library talks")
            os.write(1, b"and so does its native half\\n")
        return [[float(os.getpid()), float(rest) if word == "number" else 0.0]]

sys.exit(serve(Model))
'''


@pytest.fixture
def start(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(WORKER)
    opened: list[EncoderProcess] = []

    def make(*, idle: float = 30.0, answer: float = 30.0) -> EncoderProcess:
        opened.append(EncoderProcess([sys.executable, str(script)], tier="fp32",
                                     idle_seconds=idle, answer_seconds=answer))
        return opened[-1]

    yield make
    for encoder in opened:
        encoder.close()


def _pid(encoder: EncoderProcess, text: str = "hello") -> int:
    return int(encoder.encode([text])[0][0])


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        import psutil

        return psutil.pid_exists(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _gone(pid: int, within: float = 10.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.02)
    return False


def test_the_model_runs_outside_this_process_and_stays_for_the_next_text(start):
    encoder = start()
    first = _pid(encoder)
    assert first != os.getpid()
    assert _pid(encoder) == first


def test_an_idle_model_gives_its_memory_back_and_returns_when_needed(start):
    encoder = start(idle=0.3)
    first = _pid(encoder)
    assert _gone(first), "the idle model is still holding its memory"
    assert encoder.pid is None
    assert _pid(encoder) != first


def test_a_model_in_use_is_not_closed_as_idle(start):
    """Each text starts the idle clock again, and a text longer than the whole
    idle time is not cut off by the clock of the one before it."""
    encoder = start(idle=1.0)
    first = _pid(encoder)
    for _ in range(4):
        time.sleep(0.3)
        assert _pid(encoder) == first
    assert _pid(encoder, "slow") == first


def test_a_crash_costs_one_restart_and_no_text(start, tmp_path):
    encoder = start()
    first = _pid(encoder)
    answered = encoder.encode(["hello", f"die-once {tmp_path / 'died'}", "hello"])
    pids = [int(vector[0]) for vector in answered]
    assert pids[0] == first
    assert pids[1] == pids[2] != first


def test_a_text_that_always_crashes_fails_and_the_next_one_works(start):
    encoder = start()
    with pytest.raises(EncoderFailed, match="exit code 9"):
        encoder.encode(["die"])
    assert _pid(encoder)


def test_a_refused_text_restarts_nothing(start):
    encoder = start()
    first = _pid(encoder)
    with pytest.raises(EncoderFailed, match="no such text"):
        encoder.encode(["refuse"])
    assert _pid(encoder) == first


def test_a_hung_model_is_ended_instead_of_waited_for(start):
    encoder = start(answer=1.5)
    started = time.monotonic()
    with pytest.raises(EncoderFailed):
        encoder.encode(["hang"])
    assert time.monotonic() - started < 20


def test_what_a_library_prints_never_reaches_the_answers(start):
    encoder = start()
    first = _pid(encoder)
    assert _pid(encoder, "print") == first
    assert _pid(encoder) == first


def test_the_model_runs_without_macos_cache_of_freed_blocks(start, monkeypatch):
    """The cache keeps a long text's memory in the process in the Python the Mac app ships,
    though not in every Python, so the setting is what a test can hold on each of them."""
    monkeypatch.delenv("MallocLargeCache", raising=False)
    assert start().encode(["allocator"]) == [[0.0]]


def test_closing_waits_for_the_text_in_progress(start):
    encoder = start()
    _pid(encoder)
    answers: list[int] = []
    asking = threading.Thread(target=lambda: answers.append(_pid(encoder, "slow")))
    asking.start()
    time.sleep(0.1)
    encoder.close()
    asking.join(timeout=10)
    assert len(answers) == 1
    assert _gone(answers[0])


def test_texts_from_many_threads_get_their_own_answers(start):
    encoder = start()
    first = _pid(encoder)
    answers: dict[int, list[list[float]]] = {}

    def ask(number: int) -> None:
        answers[number] = encoder.encode([f"number {number}"] * 20)

    threads = [threading.Thread(target=ask, args=(number,)) for number in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert answers == {number: [[first, number]] * 20 for number in range(8)}


def test_the_model_does_not_outlive_a_killed_owner(tmp_path):
    """No clean-up of the owner's runs here: a force-quit or a crash skips it."""
    worker = tmp_path / "worker.py"
    worker.write_text(WORKER)
    owner = tmp_path / "owner.py"
    owner.write_text(
        "import sys, time\n"
        "from tracker.semantic.encoder_process import EncoderProcess\n"
        f"encoder = EncoderProcess([sys.executable, {str(worker)!r}], tier='fp32', idle_seconds=60)\n"
        "print(int(encoder.encode(['hello'])[0][0]), flush=True)\n"
        "time.sleep(60)\n"
    )
    process = subprocess.Popen([sys.executable, str(owner)], stdout=subprocess.PIPE, text=True,
                               env={**os.environ, "PYTHONPATH": str(BACKEND_DIR)})
    assert process.stdout is not None
    try:
        model = int(process.stdout.readline())
        assert _alive(model)
    finally:
        process.kill()
        process.wait()
        process.stdout.close()
    assert _gone(model), "the model's process was left behind"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and signals")
def test_ctrl_c_is_left_to_the_owner(start):
    encoder = start()
    first = _pid(encoder)
    os.kill(first, signal.SIGINT)
    time.sleep(0.2)
    assert _pid(encoder) == first


def test_weights_that_do_not_load_say_so(tmp_path):
    spec = spec_for("all-MiniLM-L6-v2")
    encoder = EncoderProcess(
        worker_command(spec, TIER_FP32, str(tmp_path / "absent.onnx"), str(tmp_path / "absent.json")),
        tier=TIER_FP32, idle_seconds=30,
    )
    with pytest.raises(EncoderFailed):
        encoder.open()
    assert encoder.pid is None


def test_another_checkouts_code_in_the_current_folder_is_not_the_one_that_runs(tmp_path, monkeypatch):
    elsewhere = tmp_path / "tracker"
    elsewhere.mkdir()
    (elsewhere / "__init__.py").write_text("raise RuntimeError('the wrong tracker')\n")
    monkeypatch.chdir(tmp_path)
    encoder = EncoderProcess(
        worker_command(spec_for("all-MiniLM-L6-v2"), TIER_FP32, "absent.onnx", "absent.json"),
        tier=TIER_FP32, idle_seconds=30,
    )
    with pytest.raises(EncoderFailed) as failed:
        encoder.open()
    # Its own code ran and said why it could not load, instead of dying on import.
    assert "ended twice" not in str(failed.value)


def test_a_re_embed_records_the_models_own_memory(start, monkeypatch):
    from tracker.semantic import backfill

    encoder = start()
    monkeypatch.setattr(embed, "_model", encoder)
    encoder.peak_rss_bytes = 3 * 2**30
    _pid(encoder)
    assert backfill._peak_rss_bytes() == 3 * 2**30


@pytest.mark.asyncio
async def test_a_search_goes_on_by_words_when_the_model_fails(start, monkeypatch):
    monkeypatch.setattr(embed, "_model", start())
    assert await embed.embed_query("die") == []
    assert await embed.embed_query("hello") != []


def test_a_tier_switch_ends_the_old_model_and_loads_the_new_one(start, monkeypatch):
    old = start()
    first = _pid(old)
    monkeypatch.setattr(embed, "_model", old)
    embed.reset_model()
    monkeypatch.setattr(provision, "resolve_tier", lambda: TIER_INT8)
    monkeypatch.setattr(provision, "require_ready", lambda *_: None)
    assert embed.get_model().tier == TIER_INT8
    assert _gone(first)


@pytest.mark.asyncio
async def test_the_engine_keeps_the_model_between_searches_and_ends_it_on_quit(db_session, start, monkeypatch):
    """A search every few minutes must not wait for a load each time."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from tracker.api import app as composition

    monkeypatch.setattr(composition, "get_session_factory",
                        lambda: async_sessionmaker(db_session.bind, expire_on_commit=False))
    monkeypatch.setattr(embed, "_idle_seconds", embed.IDLE_SECONDS)
    monkeypatch.setattr(embed, "_model", None)
    monkeypatch.setattr(provision, "resolve_tier", lambda: TIER_INT8)
    monkeypatch.setattr(provision, "require_ready", lambda *_: None)
    async with composition._engine_lifespan(composition.app):
        assert embed.get_model()._idle_seconds >= 300
        model = start()
        monkeypatch.setattr(embed, "_model", model)
        running = _pid(model)
    assert _gone(running)


@pytest.fixture
def weights() -> tuple[str, str]:
    """The small real model's files."""
    spec = spec_for("all-MiniLM-L6-v2")
    if not provision.is_ready(spec, TIER_FP32):
        pytest.skip("MiniLM ONNX artifacts not provisioned locally")
    return (str(provision.artifact_path(spec, spec.tiers[TIER_FP32])),
            str(provision.artifact_path(spec, spec.tokenizer)))


def test_every_text_asks_the_runtime_for_its_working_memory_back(weights):
    """Asked per run, so an option built and not passed would do nothing."""
    from tracker.semantic.encoder import OnnxEncoder

    encoder = OnnxEncoder(spec_for("all-MiniLM-L6-v2"), TIER_FP32, *weights)
    session, asked = encoder._session, []

    class Recorded:
        def run(self, outputs, feeds, options=None):
            asked.append(options and options.get_run_config_entry("memory.enable_memory_arena_shrinkage"))
            return session.run(outputs, feeds, options)

    encoder._session = Recorded()
    encoder.encode(["one", "two"])
    assert asked == ["cpu:0", "cpu:0"]


def test_the_process_gives_exactly_the_encoders_vectors(weights):
    from tracker.semantic.encoder import OnnxEncoder

    spec, paths = spec_for("all-MiniLM-L6-v2"), weights
    texts = ["Staff engineer\nDistributed systems", "Diseñadora de producto, 设计师", ""]
    encoder = EncoderProcess(worker_command(spec, TIER_FP32, *paths), tier=TIER_FP32, idle_seconds=30)
    try:
        answered = encoder.encode(texts)
        if sys.platform != "win32":
            assert encoder.peak_rss_bytes is not None and encoder.peak_rss_bytes > 50 * 2**20
    finally:
        encoder.close()
    assert json.dumps(answered) == json.dumps(OnnxEncoder(spec, TIER_FP32, *paths).encode(texts))
