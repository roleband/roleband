"""Install compatible recovery recipes from signed data editions."""

from __future__ import annotations

import argparse
import logging
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import httpx

from tracker.connectors.recipes.recovery import CATALOG_LIMIT, RecoveryRecipe, compile_catalog
from tracker.dataset_editions import client
from tracker.dataset_editions.examine import Report
from tracker.dataset_editions.manifest import Trust, read_trust
from tracker.dataset_editions.store import Store
from tracker.platform.paths import DATA_DIR, PACKAGED, REPO_ROOT, build_channel
from tracker.platform.releases import ReleaseError

logger = logging.getLogger(__name__)
_CATALOG_FILE = Path("recovery/catalog.json")
_ASSET = "recovery.catalog.json"
_SCHEMA = {"recovery": "1.0.0"}
_ENGINE_CONTRACT = "recovery-1"


def _draft(folder: Path) -> tuple[RecoveryRecipe, ...]:
    with (folder / _CATALOG_FILE).open("rb") as handle:
        return compile_catalog(handle.read(CATALOG_LIMIT + 1))


def _contract(folder: Path) -> tuple[str, ...]:
    try:
        _draft(folder)
    except (ValueError, OSError, RecursionError) as exc:
        return (str(exc)[:240],)
    return ()


def _examine(edition: Path, _current: Path | None) -> Report:
    return Report(problems=_contract(edition))


def refresh(
    store: Store, trust: Trust | None, *, allowed: bool, manual: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> client.Result:
    return client.check(
        store, trust, allowed=allowed, manual=manual, bundled=None, schemas=_SCHEMA,
        code=_ENGINE_CONTRACT, transport=transport, examine=_examine,
        asset_limits={_ASSET: CATALOG_LIMIT},
        tag_prefix="recovery-",
    )


def snapshot(store: Store, trust: Trust | None) -> tuple[RecoveryRecipe, ...]:
    """Pin one verified catalog at the start of the pipeline."""
    if trust is None:
        return ()
    try:
        choice = store.settle(trust, bundled=None, code=_ENGINE_CONTRACT, contract=_contract)
        if choice.folder is not None:
            return _draft(choice.folder)
    except (ReleaseError, ValueError, OSError, RecursionError) as exc:
        logger.warning("the recovery catalog could not be loaded: %s", exc)
    return ()


def _installed_trust() -> tuple[Trust | None, str | None]:
    if sys.platform != "darwin" or not PACKAGED or build_channel(REPO_ROOT) != "release":
        return None, None
    try:
        with (REPO_ROOT.parent / "Info.plist").open("rb") as handle:
            info = plistlib.load(handle)
        bundle = info.get("CFBundleIdentifier")
        if not isinstance(bundle, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]+", bundle):
            return None, None
        return read_trust({
            "format": 1,
            "repository": "roleband/roleband-data",
            "release_public_key": info.get("RoleBandUpdatePublicKey"),
            "spare_release_public_key": info.get("RoleBandUpdateSpareKey"),
        }), bundle
    except (OSError, ValueError, ReleaseError, plistlib.InvalidFileException, AttributeError):
        return None, None


def _check_preference(bundle: str) -> bool:
    try:
        choice = subprocess.run(
            ["/usr/bin/defaults", "read", bundle, "updateConsent"],
            capture_output=True, text=True, timeout=3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if choice.returncode:
        # The launcher treats an unrecorded choice as automatic updates enabled.
        return choice.returncode == 1 and "does not exist" in choice.stderr
    return choice.stdout.strip() in {"undecided", "daily"}


def installed_store() -> Store:
    return Store(DATA_DIR / "recovery-editions", datasets=("recovery",), enforce_expiry=True)


def installed_snapshot() -> tuple[RecoveryRecipe, ...]:
    return snapshot(installed_store(), _installed_trust()[0])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-now", action="store_true", help="explicitly check for a recovery catalog")
    parser.add_argument("--validate", type=Path, help="validate a proposed catalog without accessing the feed")
    args = parser.parse_args()
    if args.validate is not None:
        with args.validate.open("rb") as handle:
            print(f"{len(compile_catalog(handle.read(CATALOG_LIMIT + 1)))} recovery recipes")
        return
    trust, bundle = _installed_trust()
    if trust is None or bundle is None:
        return
    result = refresh(
        installed_store(), trust, allowed=args.check_now or _check_preference(bundle),
        manual=args.check_now,
    )
    logger.info("recovery catalog: %s", result.status)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
