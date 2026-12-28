"""Ask the update feed for a newer Windows release, only as often as the person allowed.

Automatic checks run at most once a day, failed attempts included, unless the person turned them
off; an install that never chose checks without a choice being recorded. A manual check authorizes
one request without changing that choice. A rate limit delays manual checks too. The listing is not signed, so an
offer comes only from release files that verify with the installed package's key
(`windows_release`); a failed check keeps the last verified offer, and a verified offer is
never replaced by an older listing. An offer's important mark is read only when the listing names it, and counts
only when the release key signed it for that version.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from tracker.platform import release_feed
from tracker.platform.private_records import load, save
from tracker.platform.release_feed import RateLimited, ReleaseMissing
from tracker.platform.windows_release import (
    CHECKSUM_LIMIT,
    METADATA_LIMIT,
    Identity,
    Offer,
    ReleaseError,
    is_important,
    mark_name,
    names,
    stable_version,
    verify_offer,
)

AUTOMATIC_INTERVAL = 24 * 60 * 60
#: Recent releases a check reads: the releases both apps share, of which the newest may carry only the macOS app's.
LISTED = 20
CONSENT = Path("launcher") / "update-consent.json"
CHECK = Path("launcher") / "update-check.json"
_TEXT_LIMIT = 4000


@dataclass(frozen=True)
class Result:
    #: not-allowed, throttled, rate-limited, up-to-date, offered, failed
    status: str
    offer: Offer | None = None
    until: float | None = None


def record_consent(state: Path, *, automatic: bool, text: str, language: str, now: float | None = None) -> None:
    """Keep the choice with the exact words and language the person answered."""
    if type(automatic) is not bool or not isinstance(text, str) or not text.strip() or len(text) > _TEXT_LIMIT \
            or not isinstance(language, str) or not 2 <= len(language) <= 16:
        raise ValueError("A consent choice needs the shown text and its language")
    save(state / CONSENT, {"format": 1, "automatic": automatic, "text": text, "language": language,
                            "chosen_at": time.time() if now is None else now})


def automatic_allowed(state: Path) -> bool:
    """On unless a recorded choice turned automatic checks off."""
    record = load(state / CONSENT)
    return not (record and record.get("format") == 1 and record.get("automatic") is False)


def _stored_offer(record: dict[str, Any], identity: Identity, installed: str, held_back: str | None = None) -> Offer | None:
    stored = record.get("offer")
    if not isinstance(stored, dict):
        return None
    try:
        parts = [base64.b64decode(stored[name], validate=True) for name in ("checksum", "metadata", "signature")]
        offer = verify_offer(identity, installed, *parts)
    except (KeyError, TypeError, ValueError):
        return None
    return None if offer.version == held_back else offer


def _marked(record: dict[str, Any], identity: Identity, offer: Offer | None) -> bool:
    """Whether the kept offer carries an important mark signed by this installation's release keys."""
    stored = record.get("offer")
    if offer is None or not isinstance(stored, dict) or not isinstance(stored.get("important"), str):
        return False
    try:
        mark = base64.b64decode(stored["important"], validate=True)
    except ValueError:
        return False
    return is_important(identity, offer.version, mark)


def stored_offer(state: Path, identity: Identity, installed: str,
                 held_back: str | None = None) -> tuple[Offer, tuple[bytes, bytes, bytes]] | None:
    """The verified offer a check kept, with the signed files it came from."""
    record = load(state / CHECK) or {}
    offer = _stored_offer(record, identity, installed, held_back)
    if offer is None:
        return None
    stored = record["offer"]
    signed = tuple(base64.b64decode(stored[name], validate=True) for name in ("checksum", "metadata", "signature"))
    return offer, (signed[0], signed[1], signed[2])


def status(state: Path, identity: Identity, installed: str, held_back: str | None = None) -> dict[str, Any]:
    """Where updates stand, from what earlier checks kept: no request is made. A check counts only for the
    version that made it: one made before an update, or before an Undo, says nothing about this one."""
    record = load(state / CHECK) or {}
    offer = _stored_offer(record, identity, installed, held_back)
    checked = record.get("checked_at") if record.get("installed") == installed else None
    limited = record.get("rate_limited_until")
    return {"automatic": automatic_allowed(state),
            "checked_at": float(checked) if isinstance(checked, (int, float)) else None,
            "offer": offer.version if offer else None,
            "release_page": release_page(identity.feed, offer.version) if offer else None,
            "important": _marked(record, identity, offer),
            "rate_limited_until": float(limited) if isinstance(limited, (int, float)) else None}


def release_page(feed: str, version: str) -> str:
    """The release's page on the feed, where its notes are."""
    return release_feed.release_page(feed, f"v{version}")


def asset_url(feed: str, version: str, name: str) -> str:
    return release_feed.asset_url(feed, f"v{version}", name)


def permitted(url: str, feed: str, version: str) -> bool:
    return release_feed.permitted(url, feed, f"v{version}")


def _listed(client: httpx.Client, feed: str, now: float) -> dict[str, set[str]]:
    """The recent releases that carry this app's checksum file: version -> the files each lists. The listing is
    unsigned: it only names which release's signed files to read."""
    listed = {}
    for tag, files in release_feed.listing(client, feed, LISTED, now).items():
        try:
            checksum = names(tag.removeprefix("v"))[1]
        except ReleaseError:
            continue
        if tag.startswith("v") and checksum in files:
            listed[tag.removeprefix("v")] = files
    return listed


def _asset(client: httpx.Client, feed: str, version: str, name: str, limit: int, now: float) -> bytes:
    return release_feed.asset(client, feed, f"v{version}", name, limit, now)


def _read_mark(client: httpx.Client, identity: Identity, version: str, listed: dict[str, set[str]],
               now: float) -> bytes | None:
    """The release's important mark when the listing names it and it verifies. A mark that is missing, unreadable
    or not signed by this installation's release keys counts as none, and the next check reads it again."""
    if mark_name(version) not in listed.get(version, set()):
        return None
    try:
        mark = _asset(client, identity.feed, version, mark_name(version), 64, now)
    except (httpx.HTTPError, ReleaseError, RateLimited):
        return None
    return mark if is_important(identity, version, mark) else None


def fetch_release(identity: Identity, version: str, *,
                  transport: httpx.BaseTransport | None = None) -> tuple[bytes, bytes, bytes]:
    """The signed checksum, metadata and signature of one published release, unverified."""
    _package, checksum_name, metadata_name, signature_name = names(version)
    now = time.time()
    with release_feed.open_client(transport) as client:
        return (_asset(client, identity.feed, version, checksum_name, CHECKSUM_LIMIT, now),
                _asset(client, identity.feed, version, metadata_name, METADATA_LIMIT, now),
                _asset(client, identity.feed, version, signature_name, 64, now))


def check(state: Path, identity: Identity, installed: str, *, manual: bool, now: float | None = None,
          transport: httpx.BaseTransport | None = None, held_back: str | None = None) -> Result:
    """Ask the feed once, as allowed. `held_back` is a version this installation updated to and undid: it is
    not offered again, and only a newer release is. The feed's releases are shared with the macOS app, so a newer
    release without this app's files is no update yet, and does not hide an older one that has them."""
    now = time.time() if now is None else now
    record = load(state / CHECK) or {}
    offer = _stored_offer(record, identity, installed, held_back)
    if offer is None and "offer" in record:
        record.pop("offer")
        save(state / CHECK, record)
    if not manual:
        if not automatic_allowed(state):
            return Result("not-allowed", offer)
        # Only this version's own attempts count: a version just installed asks once, whatever the one before did.
        attempted = record.get("attempted_at") if record.get("attempted_by") == installed else None
        if isinstance(attempted, (int, float)) and 0 <= now - attempted < AUTOMATIC_INTERVAL:
            return Result("throttled", offer)
    limited = record.get("rate_limited_until")
    if isinstance(limited, (int, float)) and limited > now:
        return Result("rate-limited", offer, float(limited))
    record.update(attempted_at=now, attempted_by=installed)
    save(state / CHECK, record)
    try:
        with release_feed.open_client(transport) as client:
            # Only a release newer than the installed version, the held-back one and the kept offer is news: a
            # verified offer is never replaced by an older listing.
            known = (installed, held_back, offer.version if offer else None)
            above = max(stable_version(version) for version in known if version is not None)
            listed = _listed(client, identity.feed, now)
            version = max((v for v in listed if stable_version(v) > above), key=stable_version, default=None)
            checksum = None
            if version is not None:
                try:
                    checksum = _asset(client, identity.feed, version, names(version)[1], CHECKSUM_LIMIT, now)
                except ReleaseMissing:
                    # Listed with this app's checksum file, which is not there: no update for this app yet.
                    pass
            # A check counts as done only once the feed answered with releases this build can read.
            if version is None or checksum is None:
                # A mark can be attached after its release ships; one read stays, as a mark cannot be withdrawn.
                if offer is not None and not _marked(record, identity, offer) and (
                        mark := _read_mark(client, identity, offer.version, listed, now)) is not None:
                    record["offer"]["important"] = base64.b64encode(mark).decode()
                record.update(checked_at=now, installed=installed)
                save(state / CHECK, record)
                return Result("up-to-date" if offer is None else "offered", offer)
            _package, _checksum, metadata_name, signature_name = names(version)
            metadata = _asset(client, identity.feed, version, metadata_name, METADATA_LIMIT, now)
            signature = _asset(client, identity.feed, version, signature_name, 64, now)
            offer = verify_offer(identity, installed, checksum, metadata, signature)
            mark = _read_mark(client, identity, version, listed, now)
    except RateLimited as limit:
        record["rate_limited_until"] = limit.until
        save(state / CHECK, record)
        return Result("rate-limited", offer, limit.until)
    except (httpx.HTTPError, ReleaseError, ValueError):
        return Result("failed", offer)
    record["offer"] = {"checksum": base64.b64encode(checksum).decode(), "metadata": base64.b64encode(metadata).decode(),
                       "signature": base64.b64encode(signature).decode(),
                       **({"important": base64.b64encode(mark).decode()} if mark is not None else {})}
    record.update(checked_at=now, installed=installed)
    save(state / CHECK, record)
    return Result("offered", offer)
