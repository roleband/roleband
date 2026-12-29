"""Ask the data repository for a newer edition, download it, and take it or hold it.

At most once a day by itself, or when the person asks. Without data keys, or with update
checks off, no request is made at all.

The listing is not signed. The most a false one can do is keep a newer edition from this
install: an edition is taken only when a trusted key signed it under its own id, it is newer
than the one in use, and it is no older than any whose signature this install has seen.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import httpx

from tracker.dataset_editions import examine
from tracker.dataset_editions.manifest import (
    MANIFEST,
    MANIFEST_LIMIT,
    SIGNATURE,
    SIGNATURE_BYTES,
    EditionId,
    Manifest,
    Trust,
    verify,
)
from tracker.dataset_editions.store import (
    CONTRACT,
    WITHDRAWN,
    NotExamined,
    Refusal,
    State,
    Store,
    Superseded,
    write_file,
)
from tracker.platform import release_feed
from tracker.platform.release_feed import RateLimited
from tracker.platform.releases import ReleaseError

logger = logging.getLogger(__name__)

AUTOMATIC_INTERVAL = 24 * 60 * 60
#: Recent releases a check reads. The newest edition is the only one it wants.
LISTED = 10

Examine = Callable[[Path, Path | None], examine.Report]


@dataclass(frozen=True)
class Result:
    #: no-keys, not-allowed, busy, throttled, rate-limited, up-to-date, taken, held, refused, failed
    status: str
    edition: EditionId | None = None
    detail: str = ""
    until: float | None = None


def check(store: Store, trust: Trust | None, *, allowed: bool, manual: bool, bundled: EditionId | None,
          schemas: Mapping[str, str], code: str | None, now: float | None = None,
          transport: httpx.BaseTransport | None = None, examine: Examine = examine.against,
          asset_limits: Mapping[str, int] | None = None, tag_prefix: str = "edition-") -> Result:
    """Check once, as allowed, and take or hold what is new.

    `allowed` is the app's update switch. `schemas` is each dataset's table version in this
    code, `code` names it, and `bundled` is the edition the app ships, None when its copy is
    no published edition."""
    if trust is None:
        return Result("no-keys")
    if not allowed:
        return Result("not-allowed")
    now = time.time() if now is None else now
    with store.fetching() as alone:
        if not alone:
            return Result("busy")
        state = store.state()
        if not manual and state.attempted_at is not None and 0 <= now - state.attempted_at < AUTOMATIC_INTERVAL:
            return Result("throttled")
        if state.rate_limited_until is not None and state.rate_limited_until > now:
            return Result("rate-limited", until=state.rate_limited_until)
        store.change(lambda state: replace(state, attempted_at=now))
        try:
            result = _check(store, trust, bundled, schemas, code, now, transport, examine, asset_limits or {}, tag_prefix)
        except RateLimited as limited:
            until = limited.until
            store.change(lambda state: replace(state, rate_limited_until=until))
            return Result("rate-limited", until=until)
        except (httpx.HTTPError, ValueError, OSError, NotExamined) as error:
            logger.warning("the dataset check did not finish: %s", error)
            return Result("failed", detail=str(error))
        store.change(lambda state: replace(state, checked_at=now, rate_limited_until=None))
        return result


def _check(store: Store, trust: Trust, bundled: EditionId | None, schemas: Mapping[str, str], code: str | None,
           now: float, transport: httpx.BaseTransport | None, examine: Examine,
           asset_limits: Mapping[str, int], tag_prefix: str) -> Result:
    state = store.state()
    current = _newest(state.active, bundled)
    with store.staging() as folder, release_feed.open_client(transport) as client:
        offers = release_feed.listing(client, trust.repository, LISTED, now)
        edition = _offered({
            tag: files for tag, files in offers.items() if asset_limits.keys() <= files
        }, state, current, code, tag_prefix=tag_prefix)
        if edition is None:
            return Result("up-to-date", current)
        if state.held is not None and state.held.edition == edition:
            return Result("held", edition, "; ".join(state.held.over))

        def read(name: str, limit: int) -> bytes:
            return release_feed.asset(client, trust.repository, tag_prefix + str(edition), name, limit, now)

        payload, signature = read(MANIFEST, MANIFEST_LIMIT), read(SIGNATURE, SIGNATURE_BYTES)
        manifest = verify(trust, edition, payload, signature, datasets=store.datasets)
        # What a signed manifest withdraws counts whether or not the edition itself can be taken.
        store.change(lambda state: _witness(state, manifest))
        if manifest.expires <= datetime.fromtimestamp(now, UTC):
            return Result("refused", edition, "it has expired")
        if behind := [f"{name} {theirs}" for name, theirs in manifest.schema.items()
                      if theirs.split(".")[0] != schemas[name].split(".")[0]]:
            return _refuse(store, edition, f"this version does not read {', '.join(behind)}", code)
        if asset_limits and (
            {file.asset for file in manifest.files} != asset_limits.keys()
            or any(file.size > asset_limits.get(file.asset, 0) for file in manifest.files)
        ):
            return _refuse(store, edition, "the edition's files exceed this catalog's limits", code)
        for file in manifest.files:
            content = read(file.asset, file.size)
            if len(content) != file.size or hashlib.sha256(content).hexdigest() != file.sha256:
                raise ReleaseError(f"{file.dataset}/{file.file} is not the file the edition signed")
            write_file(file.within(folder), content)
        write_file(folder / MANIFEST, payload)
        write_file(folder / SIGNATURE, signature)

        while True:
            active = store.state().active
            current = _newest(active, bundled)
            report = examine(folder, store.folder(active) if active is not None and active == current else None)
            if report.problems:
                return _refuse(store, edition, report.problems[0], code)
            try:
                if report.over and not _accepted(manifest, current):
                    store.hold(edition, folder, report.over, code, compared_with=active)
                    return Result("held", edition, "; ".join(report.over))
                store.take(edition, folder, code, compared_with=active)
                return Result("taken", edition)
            except Superseded:
                # A held edition got its yes meanwhile: how far this one moves is measured against that one.
                logger.info("another dataset edition came into use while %s was examined; comparing again", edition)


def _newest(*editions: EditionId | None) -> EditionId | None:
    return max((edition for edition in editions if edition is not None), default=None)


def _offered(listed: Mapping[str, set[str]], state: State, current: EditionId | None,
             code: str | None, *, tag_prefix: str = "edition-") -> EditionId | None:
    """The newest listed edition this install may still take."""
    editions = (
        EditionId.of_tag("edition-" + tag.removeprefix(tag_prefix))
        for tag, files in listed.items()
        if tag.startswith(tag_prefix) and {MANIFEST, SIGNATURE} <= files
    )
    return _newest(*(
        edition for edition in editions if edition is not None
        and (current is None or edition > current)
        and (state.seen is None or edition >= state.seen)
        and not state.refuses(edition, code)
    ))


def _witness(state: State, manifest: Manifest) -> State:
    for withdrawn in manifest.withdraws:
        state = state.refusing(withdrawn, Refusal(WITHDRAWN, f"by edition {manifest.edition}"))
    return replace(state, seen=_newest(state.seen, manifest.edition))


def _accepted(manifest: Manifest, current: EditionId | None) -> bool:
    """Whether a large change this install has not taken yet was accepted when it was cut."""
    return manifest.reviewed is not None and (current is None or manifest.reviewed.edition > current)


def _refuse(store: Store, edition: EditionId, detail: str, code: str | None) -> Result:
    store.change(lambda state: state.refusing(edition, Refusal(CONTRACT, detail, code)))
    logger.warning("dataset edition %s is refused: %s", edition, detail)
    return Result("refused", edition, detail)
