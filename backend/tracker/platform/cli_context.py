"""The `app` context: the entry in the `roleband` context file that names the app's own engine.

The client reaches an engine only through a named context, and never guesses one
(`tracker/cli/contexts.py`). The installed app keeps one context for itself: each time it starts its
own engine it writes `app` with its address or discovery selector, and makes it current when the
file names no current context. A person's other contexts and their choice of current one are
kept as they are, and so is a `workspace_id` the person pinned to `app`. A file that is not a
context file the client can read, or a link, is left alone, so a hand-kept file is never
rewritten into something else. Standard library only.
"""

from __future__ import annotations

import errno
import json
import os
import re
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from tracker.platform import filelock

#: Overrides where the context file lives, for the client and for the app.
CONFIG_ENV = "ROLEBAND_CLI_CONFIG"
#: The name the app's own engine has in the context file.
APP = "app"
FORMAT = 1

WRITTEN = "written"
UNCHANGED = "unchanged"
#: The file is not one the client could read, or is a link: nothing is written.
KEPT_FOREIGN = "kept_foreign"

FILE_KEYS = frozenset({"format", "current", "contexts"})
ENTRY_KEYS = frozenset({"url", "workspace_id"})
WORKSPACE = re.compile(r"^ws_[0-9a-f]{32}$")
NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
#: Every engine serves 127.0.0.1; only a Windows desktop engine holds ::1 too. A
#: name would depend on resolution, and elsewhere ::1 reaches whatever else holds
#: the port there, never the engine.
LOOPBACK = "127.0.0.1"


def context_file(environ: Mapping[str, str], home: Path | None = None) -> Path:
    """Where the context file is: `ROLEBAND_CLI_CONFIG`, else `roleband/cli.json` under
    `XDG_CONFIG_HOME`, else under `~/.config`.

    The home folder is looked up only for the last case: a process started without one (no
    `HOME` or `USERPROFILE`) still finds a file the environment names."""
    explicit = environ.get(CONFIG_ENV)
    if explicit:
        return Path(explicit).expanduser()
    base = environ.get("XDG_CONFIG_HOME") or str((home if home is not None else Path.home()) / ".config")
    return Path(base).expanduser() / "roleband" / "cli.json"


def loopback_port(url: str) -> int | None:
    """The port of a context's `http://127.0.0.1:PORT` url, or None for any other url.

    Raises `ValueError` when the url does not parse."""
    parts = urlsplit(url)
    port = parts.port
    if (
        parts.scheme != "http"
        or parts.hostname != LOOPBACK
        or port is None
        or parts.username is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        return None
    return port


def no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """A JSON object hook that refuses a repeated key, which `json` would otherwise resolve to
    its last value."""
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("a key is repeated")
    return dict(pairs)


def _readable(document: object) -> bool:
    if not (
        isinstance(document, dict)
        and set(document) <= FILE_KEYS
        and document.get("format") in (1, 2)
        and isinstance(document.get("contexts", {}), dict)
    ):
        return False
    current = document.get("current")
    if current is not None and not (isinstance(current, str) and NAME.fullmatch(current)):
        return False
    if APP not in document.get("contexts", {}):
        return True
    # The entry about to be replaced: one the client refuses is the person's to fix, so a
    # field it would drop is never dropped here.
    entry = document["contexts"][APP]
    if document.get("format") == 2 and isinstance(entry, dict) and "state_dir" in entry:
        return (not set(entry) - {"state_dir", "workspace_id"}
                and isinstance(entry["state_dir"], str) and Path(entry["state_dir"]).is_absolute()
                and (entry.get("workspace_id") is None or isinstance(entry["workspace_id"], str)
                     and WORKSPACE.fullmatch(entry["workspace_id"]) is not None))
    if not isinstance(entry, dict) or not set(entry) <= ENTRY_KEYS or not isinstance(entry.get("url"), str):
        return False
    try:
        if loopback_port(entry["url"]) is None:
            return False
    except ValueError:
        return False
    workspace = entry.get("workspace_id")
    return workspace is None or (isinstance(workspace, str) and WORKSPACE.fullmatch(workspace) is not None)


@contextmanager
def _writer(path: Path) -> Iterator[None]:
    lock_path = path.with_name(path.name + ".lock")
    if os.name == "nt":
        from tracker.platform.windows_fs import checked_path

        checked_path(path)
        checked_path(lock_path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        deadline = time.monotonic() + 2
        while True:
            try:
                filelock.lock(descriptor, blocking=False)
                break
            except filelock.LockHeld:
                if time.monotonic() >= deadline:
                    raise TimeoutError("The context file is being updated by another process") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(descriptor)


def write_app_context(path: Path, port: int) -> str:
    if path.is_symlink():
        return KEPT_FOREIGN
    with _writer(path):
        return _write_app_context(path, {"url": f"http://127.0.0.1:{port}"})


def write_discovery_context(path: Path, state: Path) -> str:
    """Publish the installed app's private discovery location without exporting its key."""
    if not state.is_absolute():
        raise ValueError("Engine state must be absolute")
    if path.is_symlink():
        return KEPT_FOREIGN
    with _writer(path):
        return _write_app_context(path, {"state_dir": str(state)})


def _write_app_context(path: Path, entry: dict[str, object]) -> str:
    """Merge the app entry, returning one of the outcome constants above.

    Raises `OSError` when the folder or file cannot be written; the caller decides whether that
    matters (an engine start goes on without it)."""
    if path.is_symlink():
        return KEPT_FOREIGN
    try:
        # O_NOFOLLOW also refuses a link put in place after the check above.
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        current_text = None
    except OSError as error:
        if error.errno == errno.ELOOP:
            return KEPT_FOREIGN
        raise
    else:
        try:
            with os.fdopen(descriptor, encoding="utf-8") as handle:
                current_text = handle.read()
        except (UnicodeDecodeError, IsADirectoryError):
            return KEPT_FOREIGN
    found: object = {"format": FORMAT}
    if current_text is not None:
        try:
            found = json.loads(current_text, object_pairs_hook=no_duplicates)
        except ValueError:
            return KEPT_FOREIGN
    if not isinstance(found, dict) or not _readable(found):
        return KEPT_FOREIGN
    contexts = dict(found.get("contexts") or {})
    previous = contexts.get(APP)
    if isinstance(previous, dict) and isinstance(previous.get("workspace_id"), str):
        entry["workspace_id"] = previous["workspace_id"]
    contexts[APP] = entry
    document = {**found, "contexts": contexts}
    if "state_dir" in entry:
        document["format"] = 2
    if document.get("current") is None:
        document["current"] = APP
    # A file that already says this keeps its own layout.
    if current_text is not None and document == found:
        return UNCHANGED
    text = json.dumps(document, indent=2) + "\n"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Created exclusively (mode 0600), so a link already at a staging name is never followed.
    descriptor, staged = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".partial")
    partial = Path(staged)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        if path.is_symlink():
            return KEPT_FOREIGN
        try:
            latest = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            latest = None
        except (UnicodeDecodeError, IsADirectoryError):
            return KEPT_FOREIGN
        if latest != current_text:
            return KEPT_FOREIGN
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
    return WRITTEN
