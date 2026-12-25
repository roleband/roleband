"""Where the workspace lives, and the settings that keep it apart from everything real.

A process given `environment()` can reach one Postgres cluster, one state folder
and one cache, all under the workspace's own folder. The person's own RoleBand
settings do not reach it, from the shell (`environment` leaves them out) or from
`backend/.env` (`ignore_env_file`): one of them could name another server. It
sends nothing by itself: every job provider is refused, no scan is scheduled,
usage figures go to a port nothing listens on, and the assistant apps it looks
for are looked for in a folder of its own instead of the person's. It shows no
notification on the desktop: a made-up pick would look like news of the person's
own search, and the RoleBand app shows only what it finds in the folder a
`ROLEBAND_` variable names, which is left out with the others.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

DATABASE = "roleband_scenarios"
#: Written beside the database, so a folder that is not ours is never emptied.
MARKER = "scenario-workspace.json"
API_PORT, DASHBOARD_PORT = 8121, 5250
BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent


class NotAWorkspace(RuntimeError):
    """A folder the command will not build in or empty."""


def default_home() -> Path:
    return Path.home() / ".cache" / "roleband-scenarios"


def claim(home: Path) -> None:
    """Take a folder for the workspace: a new or empty one, or one taken before.
    What it held counts as gone from here, so a build that stops half way does
    not pass for a finished one."""
    from tracker.platform.paths import within_installed_data

    if within_installed_data(home):
        raise NotAWorkspace(f"{home} is inside an installed app's data.")
    if (home / MARKER).is_file():
        write_marker(home, {})
        return
    if home.exists() and any(home.iterdir()):
        raise NotAWorkspace(f"{home} holds files this command did not make. Name an empty folder with --home.")
    home.mkdir(parents=True, exist_ok=True)
    write_marker(home, {})


def read_marker(home: Path) -> dict:
    return json.loads((home / MARKER).read_text(encoding="utf-8")) if (home / MARKER).is_file() else {}


def write_marker(home: Path, record: dict) -> None:
    (home / MARKER).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def environment(home: Path, *, api_port: int = API_PORT, dashboard_port: int = DASHBOARD_PORT) -> dict[str, str]:
    """Every variable a workspace process runs with: the shell's, without its
    RoleBand settings, and the workspace's own."""
    from tracker.connectors.listing import ADAPTER_REGISTRY

    return {
        **{name: value for name, value in os.environ.items() if not name.upper().startswith("ROLEBAND_")},
        # The one setting of the shell's that names nothing of the person's: a
        # machine without the usual locale needs it to make any database.
        **{name: value for name, value in os.environ.items() if name == "ROLEBAND_DB_LOCALE"},
        # Without the embedding model, search compares words.
        **({} if _has_weights(home / "state" / "models") else {"ROLEBAND_SEARCH_SEMANTIC_ENABLED": "false"}),
        "ROLEBAND_DB_EMBEDDED": "true",
        "ROLEBAND_DATABASE_URL": "",
        "ROLEBAND_PGDATA": str(home / "pg"),
        "ROLEBAND_POSTGRES_DB": DATABASE,
        "ROLEBAND_STATE_DIR": str(home / "state"),
        "ROLEBAND_CACHE_DIR": str(home / "cache"),
        "ROLEBAND_PLUGINS_DIR": str(home / "plugins"),
        "ROLEBAND_SECRET_KEY_FILE": str(home / "secret.key"),
        "ROLEBAND_SYNC_POLICY_DENIED_PROVIDERS": json.dumps(sorted(ADAPTER_REGISTRY)),
        "ROLEBAND_SYNC_SCHEDULER_ENABLED": "false",
        "ROLEBAND_POSTING_PAGES_PER_RUN": "0",
        "ROLEBAND_DESCRIPTION_BACKFILL_PER_RUN": "0",
        "ROLEBAND_BOARD_MOVES_ENABLED": "false",
        "ROLEBAND_SEARCH_WARM_MODEL_ON_STARTUP": "false",
        "ROLEBAND_USAGE_STATS_HOST": "http://127.0.0.1:9",
        "ROLEBAND_DEV_ORIGINS": json.dumps([f"http://localhost:{dashboard_port}", f"http://127.0.0.1:{dashboard_port}"]),
        "ROLEBAND_API_PORT": str(api_port),
        "CLAUDE_CONFIG_DIR": str(home / "assistants" / "claude"),
        "CODEX_HOME": str(home / "assistants" / "codex"),
        # The code of this checkout, whichever virtualenv runs it.
        "PYTHONPATH": str(BACKEND),
    }


def ignore_env_file() -> None:
    """Read no setting from `backend/.env`. Called before the app is loaded, by
    every program of the workspace."""
    from tracker.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    get_settings.cache_clear()


#: Larger than any note the app keeps beside the weights, smaller than any weights.
_NOTE_BYTES = 100_000


def _has_weights(models: Path) -> bool:
    """The folder alone says nothing: the app keeps the chosen size there without any."""
    return models.is_dir() and any(one.is_file() and one.stat().st_size > _NOTE_BYTES for one in models.rglob("*"))


def borrow_model(home: Path) -> bool:
    """Give the workspace the checkout's embedding model, when it has one. The
    folders and the notes in them (the size in use, a file's checked hash) are the
    workspace's own copies and only the weights are linked, one by one: the app
    writes and deletes beside them, and must not reach the checkout by it."""
    # A linked worktree has no weights of its own: the main checkout's are beside its .git.
    for checkout in (ROOT, _main_checkout()):
        theirs = checkout / "data" / "models" if checkout else None
        if theirs is None or not _has_weights(theirs):
            continue
        for one in (one for one in theirs.rglob("*") if one.is_file()):
            ours = home / "state" / "models" / one.relative_to(theirs)
            ours.parent.mkdir(parents=True, exist_ok=True)
            if one.stat().st_size <= _NOTE_BYTES:
                shutil.copyfile(one, ours)
                continue
            try:
                os.symlink(one, ours)
            except OSError:
                # Windows lets only some accounts make a link.
                shutil.copyfile(one, ours)
        return True
    return False


def _main_checkout() -> Path | None:
    pointer = ROOT / ".git"
    if not pointer.is_file():
        return None
    folder = Path(pointer.read_text(encoding="utf-8").removeprefix("gitdir:").strip())
    return folder.parents[2] if len(folder.parents) > 2 else None
