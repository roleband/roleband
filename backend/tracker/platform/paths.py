"""Code, immutable resources and writable state for source and packaged engines."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def user_data_dir() -> Path:
    """Retained account state, with an explicit override for isolated trials."""
    override = os.environ.get("ROLEBAND_STATE_DIR")
    if override:
        selected = Path(override).expanduser()
        if not selected.is_absolute():
            raise ValueError("ROLEBAND_STATE_DIR must be absolute")
        return selected
    if sys.platform == "win32":
        from tracker.platform.windows_state import local_app_data

        # Windows creates the package's kept folder with wider access; the private data lives in one inside it.
        return local_app_data() / "RoleBand" / "data"
    return Path.home() / ".roleband"


def installed_data_roots() -> tuple[Path, ...]:
    """Default state roots of installed apps, which trial and repair tools never open.

    `~/.roleband` is the macOS app's and a source install's; Windows installs keep
    theirs under the LocalAppData known folder: the GitHub copy in `RoleBand`, the Microsoft Store copy in its
    package's own folder under `Packages`."""
    roots = [Path.home() / ".roleband"]
    if sys.platform == "win32":
        from tracker.platform.windows_state import local_app_data

        roots.extend((local_app_data() / "RoleBand", local_app_data() / "Packages"))
    return tuple(roots)


def _inside(path: Path, folder: Path) -> bool:
    """Whether `path` is `folder` or inside it, by where both really are.

    Links are followed, and the folders that exist are compared as the disk knows them: `.Roleband` and `.roleband`
    are one folder where the disk ignores case and two where it does not. A `folder` that does not exist has only its
    name to compare, as the platform compares names: Windows ignores case."""
    selected, real = Path(os.path.realpath(path)), os.path.realpath(folder)
    if not os.path.exists(real):
        return selected.is_relative_to(real)
    for ancestor in (selected, *selected.parents):
        try:
            if os.path.samefile(ancestor, real):
                return True
        except OSError:
            continue
    return False


def within_installed_data(path: Path) -> bool:
    """Whether `path` is an installed app's state root or inside one, by where it really is: a junction, a link or
    another spelling of the name cannot lead a tool into an installed app's data."""
    return any(_inside(path, root) for root in installed_data_roots())


# Both layouts put tracker two levels below the resource root:
# backend/tracker/platform in a checkout, engine/tracker/platform in a bundle.
REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGED = os.environ.get("ROLEBAND_PACKAGED") == "1"
BACKEND_DIR = REPO_ROOT / ("engine" if PACKAGED else "backend")
DATA_DIR = user_data_dir() if PACKAGED or os.environ.get("ROLEBAND_STATE_DIR") else REPO_ROOT / "data"
#: One slot file per rate-limit scope, shared by every provider-facing process
#: of this checkout (`ratelimit.enable_shared_pacing`).
PACING_DIR = DATA_DIR / "pacing"
DASHBOARD_DIST = REPO_ROOT / "dashboard" if PACKAGED else REPO_ROOT / "dashboard" / "dist"
VERSION_FILE = BACKEND_DIR / "release.json" if PACKAGED else REPO_ROOT / "dashboard" / "package.json"


#: The channels of builds made for people's own data: the GitHub release, and the Microsoft Store's copy.
CHANNELS = ("release", "store")


def build_channel(resources: Path) -> str | None:
    """The channel a packaged build for people's own data names in its resources' `build.json`, or None.
    Development trials carry `trial.json` instead, and a checkout carries neither."""
    marker = resources / "build.json"
    try:
        record = json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else None
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("format") != 1 or record.get("channel") not in CHANNELS:
        return None
    return str(record["channel"])


def release_channel(resources: Path) -> bool:
    """Whether a packaged build is made for people's own data, from GitHub or the Microsoft Store."""
    return build_channel(resources) is not None


#: An installed release engine, the one process that works in an installed app's data.
RELEASE = PACKAGED and release_channel(REPO_ROOT)
#: An installed release from the Microsoft Store, which the Store updates.
STORE = PACKAGED and build_channel(REPO_ROOT) == "store"


#: Code running from a Microsoft Store bundle, however it was started: `STORE` needs the packaged entry point's
#: environment, which a process started by hand from the bundle's own Python does not have.
STORE_BUNDLE = build_channel(REPO_ROOT) == "store"
#: Why no plugin runs in a build that does not run them.
NO_PLUGINS = "the Microsoft Store copy runs no plugins"


def runs_plugins() -> bool:
    """Whether this build runs plugin code: every build but the Microsoft Store's, which neither ships the plugin
    wheels nor starts a plugin it finds installed (decision 0049)."""
    return not (STORE or STORE_BUNDLE)


def reaches_installed_data(path: Path) -> bool:
    """Whether `path` is installed app data this process must leave alone: any of it, except the state a release
    engine was started on, which is its own."""
    if not within_installed_data(path):
        return False
    return not (RELEASE and _inside(path, DATA_DIR))


def venv_python(venv: Path) -> Path:
    """A virtual environment's interpreter: `Scripts\\python.exe` on Windows, `bin/python` elsewhere."""
    return venv / "Scripts" / "python.exe" if sys.platform == "win32" else venv / "bin" / "python"


def backend_dir(root: Path) -> Path:
    """Backend working directory within a caller's resource root."""
    return root / ("engine" if PACKAGED else "backend")
