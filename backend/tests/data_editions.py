"""Editions signed with throwaway keys, and a fake GitHub that serves them.

The data in an edition is the app's own copy with one change, so an edition is as large and
as real as a published one, and what a test sees move is what it changed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric import ed25519

from tracker.dataset_contract.rules import SCHEMAS
from tracker.dataset_editions.manifest import MANIFEST, SIGNATURE, EditionId, Trust, signed_message
from tracker.platform.datasets import SHIPPED

REPOSITORY = "roleband/roleband-data-trials"
NOW = 1_800_000_000.0
CDN = "https://release-assets.githubusercontent.com/assets/"

Files = dict[str, bytes]  # "atlas/rungs.csv" -> content


def edition_id(text: str) -> EditionId:
    return EditionId.parse(text)


def shipped_files() -> Files:
    return {f"{name}/{path.name}": path.read_bytes()
            for name, folder in SHIPPED.items() for path in sorted(folder.iterdir()) if path.is_file()}


def noted(files: Files, note: str) -> Files:
    """The same data with one evidence note changed, so its files differ and nothing it says does."""
    header, first, *rest = files["atlas/rungs.csv"].decode().split("\n")
    assert header.split(",")[-1] == "note" and '"' not in first
    first = ",".join([*first.split(",")[:-1], note])
    return {**files, "atlas/rungs.csv": "\n".join([header, first, *rest]).encode()}


def without_rows(files: Files, name: str, share: float) -> Files:
    lines = files[name].decode().splitlines(keepends=True)
    return {**files, name: "".join(lines[:1 + round((len(lines) - 1) * (1 - share))]).encode()}


class Publisher:
    """Signs editions as the owner would, and serves them as GitHub does."""

    def __init__(self) -> None:
        self.key, self.spare = ed25519.Ed25519PrivateKey.generate(), ed25519.Ed25519PrivateKey.generate()
        self.trust = Trust(REPOSITORY, *(key.public_key().public_bytes_raw() for key in (self.key, self.spare)))
        self.releases: dict[str, dict[str, bytes]] = {}
        self.requests: list[str] = []
        self.answer: Callable[[str], httpx.Response | None] = lambda url: None
        self.listing_fields: dict[str, object] = {}

    def manifest(self, edition: str, files: Files, /, **fields: object) -> dict:
        cut = datetime.fromtimestamp(NOW, UTC) - timedelta(hours=1)
        datasets: dict[str, dict] = {name: {"files": {}} for name in SHIPPED}
        for name, content in files.items():
            dataset, _, file = name.partition("/")
            datasets[dataset]["files"][file] = {
                "asset": f"{dataset}.{file}", "sha256": hashlib.sha256(content).hexdigest(), "size": len(content)}
        return {"format": 1, "edition": edition, "previous": None, "repository": REPOSITORY, "commit": "c" * 40,
                "cut_at": cut.isoformat(), "expires": (cut + timedelta(days=5 * 365)).isoformat(),
                "schema": dict(SCHEMAS), "datasets": datasets, "changes": [], "withdraws": [], **fields}

    def signed(self, edition: str, files: Files, /, *, signer: ed25519.Ed25519PrivateKey | None = None,
               **fields: object) -> tuple[bytes, bytes]:
        payload = (json.dumps(self.manifest(edition, files, **fields), indent=2) + "\n").encode()
        return payload, (signer or self.key).sign(signed_message(edition_id(edition), payload))

    def publish(self, edition: str, files: Files, **fields: object) -> dict[str, bytes]:
        payload, signature = self.signed(edition, files, **fields)
        assets = {MANIFEST: payload, SIGNATURE: signature,
                  **{name.replace("/", "."): content for name, content in files.items()}}
        self.releases[f"edition-{edition}"] = assets
        return assets

    def write(self, folder: Path, edition: str, files: Files, **fields: object) -> Path:
        """An edition as a download leaves it in a folder."""
        from tracker.dataset_editions.store import write_file

        payload, signature = self.signed(edition, files, **fields)
        for name, content in {MANIFEST: payload, SIGNATURE: signature, **files}.items():
            write_file(folder / name, content)
        return folder

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        assert "Authorization" not in request.headers and "Cookie" not in request.headers
        if (answer := self.answer(url)) is not None:
            return answer
        if url == f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=10":
            return httpx.Response(200, json=[
                {"tag_name": tag, "draft": False, "prerelease": False,
                 "html_url": f"https://github.com/{REPOSITORY}/releases/tag/{tag}",
                 "assets": [{"name": name} for name in assets], **self.listing_fields}
                for tag, assets in reversed(self.releases.items())])
        prefix = f"https://github.com/{REPOSITORY}/releases/download/"
        if url.startswith(prefix):
            return httpx.Response(302, headers={"Location": CDN + url.removeprefix(prefix)})
        tag, _, name = url.removeprefix(CDN).partition("/")
        content = self.releases.get(tag, {}).get(name)
        return httpx.Response(404) if content is None else httpx.Response(200, content=content)
