"""The process the embedding model runs in, started by `encoder_process`.

    python -m tracker.semantic.encoder_worker --model <name> --tier <tier> --graph <path> --tokenizer <path>

One JSON object per line each way. It says `{"ready": true}` once the model is
loaded, then answers each `{"text", "kind"}` with `{"vector", "peak_rss_bytes"}`,
or with `{"error"}` when the model refused that text. It ends when its input
closes, which the operating system does for it when the process that started it
is gone, however that ended.

Imports stay small: what this process holds beside the model is paid for on
every start.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
from collections.abc import Callable
from typing import BinaryIO, Protocol


class Encodes(Protocol):
    def encode(self, texts: list[str], *, kind: str = "document") -> list[list[float]]: ...


def peak_rss_bytes() -> int | None:
    """Peak resident memory of this process, or None where unavailable.

    `ru_maxrss` is bytes on macOS and kilobytes on Linux, so the unit is
    normalised here rather than at every reader."""
    if sys.platform == "win32":
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if not peak:
        return None
    return int(peak) if sys.platform == "darwin" else int(peak) * 1024


def _claim_output() -> BinaryIO:
    """The pipe the answers go to, for them alone: whatever else prints to
    standard output, a native library included, goes to the log instead."""
    answers = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    return answers


def serve(load: Callable[[], Encodes]) -> int:
    """Load the model and answer until the input closes. Returns the exit code."""
    # Ctrl+C reaches every process of a terminal. The one that started this
    # process decides what it means, and closes the input if it is the end.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    answers = _claim_output()

    def answer(message: dict[str, object]) -> None:
        answers.write(json.dumps(message).encode() + b"\n")
        answers.flush()

    try:
        try:
            model = load()
        except Exception as error:  # noqa: BLE001 - reported to the process that asked
            answer({"error": f"{type(error).__name__}: {error}"})
            return 1
        answer({"ready": True})
        for line in sys.stdin.buffer:
            request = json.loads(line)
            try:
                vector = model.encode([request["text"]], kind=request["kind"])[0]
            except Exception as error:  # noqa: BLE001 - one text's failure, not the model's
                answer({"error": f"{type(error).__name__}: {error}"})
            else:
                answer({"vector": vector, "peak_rss_bytes": peak_rss_bytes()})
    except BrokenPipeError:
        # The process that asked is gone. Nothing is left to flush to.
        os._exit(0)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    for name in ("model", "tier", "graph", "tokenizer"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()

    def load() -> Encodes:
        from tracker.semantic.encoder import OnnxEncoder
        from tracker.semantic.manifest import spec_for

        return OnnxEncoder(spec_for(args.model), args.tier, args.graph, args.tokenizer)

    return serve(load)


if __name__ == "__main__":
    sys.exit(main())
