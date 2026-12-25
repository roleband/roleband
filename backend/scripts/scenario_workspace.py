"""A made-up job search to click through and to test against, the same every time.

    python -m scripts.scenario_workspace build    # start over: about a minute, a few the first time
    python -m scripts.scenario_workspace serve    # the dashboard on it, http://localhost:5250, and the
                                                  # checklist of what to look at, http://localhost:5251
    python -m scripts.scenario_workspace check    # does the app still say what each scenario expects?
    python -m scripts.scenario_workspace walk     # open every scenario in a browser and look for its words
    python -m scripts.scenario_workspace list     # every scenario, where to open it and what to see
    python -m scripts.scenario_workspace stop     # stop the workspace's database

Two months of one person's search over invented employers: some 190 postings as
long and as untidy as real ones, pay stated in every form the app reads, a role
at every stage of the pipeline with its CVs, letters, interviews and offers, an
assistant that chose Top picks, and the notifications all of that left. Days are
counted back from the day it is built, so something is always due today: build
again on another day.

It never touches real data, and reads none of your own RoleBand settings. It lives
in `~/.cache/roleband-scenarios` (`--home` names another folder), which nothing
else uses. Change anything you like while looking: `build` replaces the database
and every file the app kept, once `serve` is stopped. Its database server stays up between commands, as
the app's does, until `stop`. For macOS and Linux, like the rest of the source
setup.

What it holds is in `scripts/scenarios/`; docs/testing.md says when to run it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Literal

from scripts.scenarios.environment import (
    API_PORT,
    BACKEND,
    DASHBOARD_PORT,
    ROOT,
    NotAWorkspace,
    borrow_model,
    claim,
    default_home,
    environment,
    is_workspace,
    read_marker,
    write_marker,
)
from tracker.platform import filelock


def _start(command: list[str], **options: Any) -> subprocess.Popen[bytes]:
    """A child with a process group of its own: npm runs a script through a shell,
    and a signal to npm alone does not reach what that shell is running."""
    return subprocess.Popen(command, start_new_session=True, **options)


def _group(child: subprocess.Popen[bytes], do: Literal["look", "stop", "kill"]) -> bool:
    """Stop or kill a child's whole group, or only look. False: nothing is left of it."""
    if sys.platform == "win32":  # no groups to signal there: the child alone
        if do != "look":
            child.terminate()
        return child.poll() is None
    try:
        os.killpg(child.pid, {"look": 0, "stop": signal.SIGTERM, "kill": signal.SIGKILL}[do])
    except (ProcessLookupError, PermissionError):  # macOS answers the second for a group of zombies
        return False
    return True


def _stop(children: Sequence[subprocess.Popen[bytes]]) -> None:
    left = [one for one in children if one.poll() is None]
    for one in left:
        _group(one, "stop")
    until = time.monotonic() + 20
    for one in left:
        while (one.poll() is None or _group(one, "look")) and time.monotonic() < until:
            time.sleep(0.05)
        if one.poll() is None or _group(one, "look"):
            _group(one, "kill")
        one.wait()


def _finish(command: list[str], *, cwd: Path, env: dict[str, str]) -> int:
    """Run a command to its end, and stop it when this one is stopped: a killed
    `subprocess.run` takes npm with it and leaves what npm started."""
    child = _start(command, cwd=cwd, env=env)
    try:
        return child.wait()
    finally:
        _stop([child])


def _run(home: Path, module: str, *args: str) -> int:
    """One of the workspace's own programs, in a process that can reach nothing else."""
    return _finish([sys.executable, "-m", module, *args], cwd=BACKEND, env=environment(home))


#: What can be under way on a workspace. `serve` and `walk` can share one; `build`
#: and `stop` take its database away, so they need all three.
_USES = ("build", "serve", "walk")


@contextmanager
def _using(home: Path, *uses: str) -> Iterator[None]:
    with ExitStack() as held:
        for use in uses:
            lock = held.enter_context((home / f"{use}.lock").open("a+b"))
            try:
                filelock.lock(lock.fileno(), blocking=False)
            except filelock.LockHeld:
                raise NotAWorkspace(f"{home} is in use: a `build`, `serve` or `walk` of it is running. Stop that first.") from None
        yield


def build(home: Path) -> int:
    claim(home)
    with _using(home, *_USES):
        # From here what it held is gone, so a build that stops half way does not pass for a finished one.
        write_marker(home, {})
        return _build(home)


def stop(home: Path) -> int:
    if not is_workspace(home):  # the program says so, and nothing is written into a folder that is not ours
        return _run(home, "scripts.scenarios.program", "stop")
    with _using(home, *_USES):
        return _run(home, "scripts.scenarios.program", "stop")


def _build(home: Path) -> int:
    for folder in ("state", "assistants", "plugins"):
        # Linked model weights are unlinked, never followed.
        if (home / folder).exists():
            shutil.rmtree(home / folder)
        (home / folder).mkdir(parents=True)
    if not borrow_model(home):
        print("No embedding model in this checkout: related roles are matched by shared words.")
    return _run(home, "scripts.scenarios.program", "build")


def _npm() -> str:
    npm = shutil.which("npm")
    if npm is None:
        raise NotAWorkspace("npm is not on the PATH; the dashboard needs Node (.nvmrc).")
    return npm


def _free(port: int) -> bool:
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as probe:
                probe.settimeout(1)
                if probe.connect_ex((host, port)) == 0:
                    return False
        except OSError:
            continue
    return True


def _of_another_day(home: Path) -> str | None:
    """What to say of a workspace that was not built today: its days count from the
    build, so what was due then is late now."""
    built = date.fromisoformat(read_marker(home)["built_on"])
    return None if built == date.today() else f"Built on {built.day} {built:%B}, and its days count from then."


@contextmanager
def _served(home: Path, api_port: int, dashboard_port: int, *, built: Path | None = None) -> Iterator[list[subprocess.Popen[bytes]]]:
    """The API, the dashboard and the checklist of the workspace, stopped on the way
    out. The dashboard is the dev server, or the app already built into `built`."""
    for port in (api_port, dashboard_port, dashboard_port + 1):
        if not _free(port):
            raise NotAWorkspace(f"Port {port} is in use. Is a `serve` already running? --port and --api-port name others.")
    env = {**environment(home, api_port=api_port, dashboard_port=dashboard_port),
           **({"ROLEBAND_DIST_OUT": str(built)} if built else {}),
           "VITE_API_TARGET": f"http://127.0.0.1:{api_port}"}
    api = [sys.executable, "-m", "uvicorn", "scripts.scenarios.served:app", "--host", "127.0.0.1", "--port", str(api_port),
           "--no-proxy-headers", "--log-level", "warning"]
    page = [_npm(), "run", "preview" if built else "dev", "--", "--port", str(dashboard_port), "--strictPort"]
    checklist = [sys.executable, "-m", "http.server", str(dashboard_port + 1), "--bind", "127.0.0.1",
                 "--directory", str(home / "walkthrough")]
    running: list[subprocess.Popen[bytes]] = []
    try:
        running.append(_start(api, cwd=BACKEND, env=env))
        running.append(_start(page, cwd=ROOT / "dashboard", env=env))
        running.append(_start(checklist, stderr=subprocess.DEVNULL))
        yield running
    finally:
        _stop(running)


def serve(home: Path, api_port: int, dashboard_port: int) -> int:
    if not read_marker(home).get("built_on") and (code := build(home)):
        return code
    if old := _of_another_day(home):
        print(f"{old} `build` starts over from today.")
    with _using(home, "serve"), _served(home, api_port, dashboard_port) as running:
        print(f"Dashboard  http://localhost:{dashboard_port}\nChecklist  http://localhost:{dashboard_port + 1}\n"
              "Ctrl-C stops both.", flush=True)
        try:
            while all(one.poll() is None for one in running):
                time.sleep(0.5)
        except KeyboardInterrupt:
            return 0
        return 1


def walk(home: Path) -> int:
    """Every scenario in a browser, on the built app and on ports of its own, so a
    `serve` can stay up beside it."""
    api_port, dashboard_port = API_PORT + 10, DASHBOARD_PORT + 10
    output, built = home / "walkthrough", home / "dist"
    if built.exists():
        shutil.rmtree(built)
    if code := _finish([_npm(), "run", "build:serve"], cwd=ROOT / "dashboard",
                       env={**os.environ, "ROLEBAND_DIST_OUT": str(built)}):
        return code
    with _served(home, api_port, dashboard_port, built=built) as running:
        for address in (f"http://127.0.0.1:{api_port}/api/status", f"http://localhost:{dashboard_port}/"):
            if not _answers(address, running):
                print(f"{address} did not answer.", file=sys.stderr)
                return 1
        code = _finish(
            [_npm(), "run", "test:scenarios"], cwd=ROOT / "dashboard",
            env={**os.environ, "ROLEBAND_SCENARIOS_URL": f"http://localhost:{dashboard_port}",
                 "ROLEBAND_SCENARIOS_FILE": str(output / "scenarios.json"), "ROLEBAND_SCENARIOS_OUTPUT": str(output)},
        )
    print(f"A picture of each page is in {output / 'pictures'}")
    return code


def _answers(address: str, running: list[subprocess.Popen[bytes]]) -> bool:
    # A proxy named in the shell would be asked for this machine's own address.
    straight = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(240):
        if any(one.poll() is not None for one in running):
            return False
        try:
            with straight.open(address, timeout=5):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.scenario_workspace", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=("build", "serve", "check", "walk", "list", "stop"))
    parser.add_argument("--home", type=Path, default=default_home(), help="the workspace's folder")
    parser.add_argument("--port", type=int, default=DASHBOARD_PORT, help="serve: the dashboard's port; the checklist takes the next one")
    parser.add_argument("--api-port", type=int, default=API_PORT, help="serve: the API's port")
    args = parser.parse_args(argv)
    home = args.home.expanduser().absolute()
    try:
        if args.command == "build":
            return build(home)
        if args.command == "serve":
            return serve(home, args.api_port, args.port)
        if args.command == "stop":
            return stop(home)
        if not read_marker(home).get("built_on"):
            print("There is no finished workspace: run `build` first.", file=sys.stderr)
            return 1
        if args.command == "list":
            return _run(home, "scripts.scenarios.program", "list", str(args.port))
        if old := _of_another_day(home):
            print(f"{old} Run `build` first: the answers would be wrong for that alone.", file=sys.stderr)
            return 1
        if args.command == "walk":
            with _using(home, "walk"):
                return walk(home)
        return _run(home, "scripts.scenarios.program", args.command)
    except NotAWorkspace as refused:
        print(refused, file=sys.stderr)
        return 1


def _stop_on_a_signal() -> None:
    """A preview pane or a time limit stops the command with a signal, which must
    stop what it started too: leave by the same way out as Ctrl-C."""
    def leave(signum: int, _frame: object) -> None:
        signal.signal(signum, signal.SIG_IGN)
        sys.exit(128 + signum)

    signal.signal(signal.SIGTERM, leave)


if __name__ == "__main__":
    _stop_on_a_signal()
    raise SystemExit(main())
