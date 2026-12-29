"""Read a GitHub repository's published releases, as the app's own update checks do.

One set of rules for every signed thing the app fetches by itself: https to GitHub only, no
credentials, a size limit on every answer, a file's redirect only to GitHub's asset host, and a
rate limit honoured until it ends. The listing is not signed. It only says which release's files
to read; the caller verifies those with keys it already holds.
"""

from __future__ import annotations

import json
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from tracker.platform.releases import ReleaseError

RATE_LIMIT_FLOOR = 60
LISTING_LIMIT = 1024 * 1024
REDIRECT_LIMIT = 5
USER_AGENT = "RoleBand-Launcher"
API_VERSION = "2026-03-10"


class ReleaseMissing(ReleaseError):
    """The feed has no such release file: never published, or removed. Trying again does not bring it back."""


class RateLimited(Exception):
    """The feed asked RoleBand to wait until `until` before asking again."""

    def __init__(self, until: float) -> None:
        super().__init__("The update feed asked RoleBand to wait before asking again")
        self.until = until


def open_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    """The client every feed request goes through: no redirect followed unseen, no proxy or credential taken from
    the environment."""
    return httpx.Client(transport=transport, follow_redirects=False, trust_env=False, timeout=httpx.Timeout(10.0),
                        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})


def releases_url(feed: str, count: int) -> str:
    return f"https://api.github.com/repos/{feed}/releases?per_page={count}"


def release_page(feed: str, tag: str) -> str:
    """The release's page on the feed, where its notes are."""
    return f"https://github.com/{feed}/releases/tag/{tag}"


def asset_url(feed: str, tag: str, name: str) -> str:
    return f"https://github.com/{feed}/releases/download/{tag}/{name}"


def permitted(url: str, feed: str, tag: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password or parts.fragment:
        return False
    return parts.hostname == "release-assets.githubusercontent.com" or (
        parts.hostname == "github.com" and parts.path.startswith(f"/{feed}/releases/download/{tag}/"))


def _rate_limit(response: httpx.Response, now: float) -> None:
    if response.status_code not in (403, 429):
        return
    retry = response.headers.get("Retry-After", "")
    delay = float(RATE_LIMIT_FLOOR)
    if retry.isdecimal():
        delay = max(delay, float(retry))
    elif retry:
        try:
            delay = max(delay, parsedate_to_datetime(retry).timestamp() - now)
        except (TypeError, ValueError):
            pass
    until = now + delay
    if response.headers.get("X-RateLimit-Remaining") == "0" and response.headers.get("X-RateLimit-Reset", "").isdecimal():
        until = max(until, float(response.headers["X-RateLimit-Reset"]))
    raise RateLimited(until)


def _read(response: httpx.Response, limit: int) -> bytes:
    declared = response.headers.get("Content-Length", "")
    if declared.isdecimal() and int(declared) > limit:
        raise ReleaseError("A release response exceeds its size limit")
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) > limit:
            raise ReleaseError("A release response exceeds its size limit")
    return bytes(body)


def _published(release: Any, feed: str) -> tuple[str, set[str]] | None:
    """A listed entry's tag and file names, when it is a published stable release of this feed."""
    if not isinstance(release, dict):
        return None
    tag, assets = release.get("tag_name"), release.get("assets")
    if (not isinstance(tag, str) or release.get("draft") is not False or release.get("prerelease") is not False
            or release.get("html_url") != release_page(feed, tag) or not isinstance(assets, list)):
        return None
    return tag, {name for asset in assets if isinstance(asset, dict) and isinstance(name := asset.get("name"), str)}


def listing(client: httpx.Client, feed: str, count: int, now: float) -> dict[str, set[str]]:
    """The feed's `count` most recent releases that are published and stable: tag -> the files each lists."""
    with client.stream("GET", releases_url(feed, count), headers={"Accept": "application/vnd.github+json",
                                                                  "X-GitHub-Api-Version": API_VERSION}) as response:
        _rate_limit(response, now)
        if response.status_code != 200:
            raise ReleaseError("The update feed did not answer with its releases")
        body = _read(response, LISTING_LIMIT)
    try:
        releases = json.loads(body)
    except RecursionError as error:
        raise ReleaseError("The update feed did not answer with a list of releases") from error
    if not isinstance(releases, list):
        raise ReleaseError("The update feed did not answer with a list of releases")
    return dict(entry for release in releases if (entry := _published(release, feed)) is not None)


def asset(client: httpx.Client, feed: str, tag: str, name: str, limit: int, now: float) -> bytes:
    """One release file, unverified, of at most `limit` bytes."""
    url = asset_url(feed, tag, name)
    for _ in range(REDIRECT_LIMIT + 1):
        with client.stream("GET", url) as response:
            _rate_limit(response, now)
            if response.is_redirect:
                url = str(response.next_request.url) if response.next_request else ""
                if not permitted(url, feed, tag):
                    raise ReleaseError("A release file redirected outside the update feed")
                continue
            if response.status_code in (404, 410):
                raise ReleaseMissing("A release file is not published")
            if response.status_code != 200:
                raise ReleaseError("The update feed did not send a release file")
            return _read(response, limit)
    raise ReleaseError("A release file redirected too many times")
