"""An edition's signed manifest: one commit of the data repository, file by file.

The signature covers the edition's id and the manifest's bytes, and the manifest holds the
size and sha256 of every dataset file, so one signature binds the whole edition. What is
signed opens with words no other signed file of the app opens with: a manifest cannot stand
in for an app release or an important mark, nor either of them for a manifest.

A manifest is read by every app version that takes editions. A field or a dataset this
version does not know is passed over; a new `format` is what an older version refuses.

Pure: the release tools import it with only the signing packages installed.
"""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, NamedTuple, Self

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519

from tracker.platform.datasets import SHIPPED
from tracker.platform.releases import ReleaseError

FORMAT = 1
MANIFEST = "edition.json"
SIGNATURE = "edition.sig"
SIGNATURE_BYTES = 64
MANIFEST_LIMIT = 256 * 1024
FILE_LIMIT = 64 * 1024 * 1024
EDITION_LIMIT = 128 * 1024 * 1024
FILES_LIMIT = 200
REASON_LIMIT = 500

_ID = re.compile(r"(20\d\d)\.(\d\d)\.(\d\d)\.([1-9]\d{0,3})", re.ASCII)
#: A plain file name on every platform: no separator, no leading dot, no trailing dot.
_FILE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?", re.ASCII)
#: Names Windows gives to devices whatever their extension.
_DEVICE = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.ASCII | re.I)
_HEX = re.compile(r"[0-9a-f]{64}", re.ASCII)
_COMMIT = re.compile(r"[0-9a-f]{40}", re.ASCII)
_REPOSITORY = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", re.ASCII)
_SCHEMA = re.compile(r"(\d{1,4})\.\d{1,4}\.\d{1,4}", re.ASCII)


class EditionId(NamedTuple):
    """`YYYY.MM.DD.N`, compared as numbers: `.10` is after `.9`."""

    year: int
    month: int
    day: int
    number: int

    @classmethod
    def parse(cls, text: object) -> Self:
        if not isinstance(text, str) or not (match := _ID.fullmatch(text)):
            raise ReleaseError(f"Not an edition id: {str(text)[:40]!r}")
        year, month, day, number = (int(part) for part in match.groups())
        try:
            date(year, month, day)
        except ValueError:
            raise ReleaseError(f"Not an edition id: {text!r}") from None
        return cls(year, month, day, number)

    def __str__(self) -> str:
        return f"{self.year}.{self.month:02}.{self.day:02}.{self.number}"

    @property
    def tag(self) -> str:
        return f"edition-{self}"

    @classmethod
    def of_tag(cls, tag: str) -> Self | None:
        """The edition a release tag names, or None: another kind of release."""
        try:
            return cls.parse(tag.removeprefix("edition-")) if tag.startswith("edition-") else None
        except ReleaseError:
            return None


@dataclass(frozen=True)
class Trust:
    """Whose editions this engine takes: one data repository, the release key and its offline spare.

    A type of its own: these keys authorize data and nothing else, whatever other keys the app holds."""

    repository: str
    release_key: bytes
    spare_key: bytes


def read_trust(record: Any) -> Trust:
    """The data keys an app carries, as JSON with the keys in base64."""
    if not isinstance(record, dict) or record.get("format") != 1 or set(record) != {
            "format", "repository", "release_public_key", "spare_release_public_key"}:
        raise ReleaseError("The data keys are damaged")
    repository = record["repository"]
    try:
        keys = [base64.b64decode(record[name], validate=True)
                for name in ("release_public_key", "spare_release_public_key")]
    except (TypeError, ValueError) as error:
        raise ReleaseError("The data keys are damaged") from error
    if (not isinstance(repository, str) or not _REPOSITORY.fullmatch(repository)
            or any(len(key) != 32 for key in keys) or keys[0] == keys[1]):
        raise ReleaseError("The data keys are damaged")
    return Trust(repository, keys[0], keys[1])


@dataclass(frozen=True)
class EditionFile:
    dataset: str
    file: str
    sha256: str
    size: int

    @property
    def asset(self) -> str:
        """Its name among the release's files, which have no folders."""
        return f"{self.dataset}.{self.file}"

    def within(self, folder: Path) -> Path:
        return folder / self.dataset / self.file


@dataclass(frozen=True)
class Reviewed:
    """The latest edition whose change went past the limit and was accepted when it was cut, and why."""

    edition: EditionId
    reason: str


@dataclass(frozen=True)
class Manifest:
    edition: EditionId
    commit: str
    cut_at: datetime
    expires: datetime
    #: dataset -> the version of its table shapes.
    schema: Mapping[str, str]
    #: Every file of the datasets this version knows.
    files: tuple[EditionFile, ...]
    #: Carried from edition to edition, so an install that skipped the accepted one still learns of it.
    reviewed: Reviewed | None
    #: Every edition withdrawn so far, for the same reason.
    withdraws: frozenset[EditionId]


def signed_message(edition: EditionId, manifest: bytes) -> bytes:
    return f"roleband-data-edition {edition}\n".encode() + manifest


def verify(
    trust: Trust, edition: EditionId, manifest: bytes, signature: bytes, *,
    datasets: tuple[str, ...] = tuple(SHIPPED),
) -> Manifest:
    """The manifest of `edition`, when one of the trusted keys signed it as that edition."""
    if len(manifest) > MANIFEST_LIMIT or len(signature) != SIGNATURE_BYTES:
        raise ReleaseError("The edition's manifest or signature has the wrong size")
    message = signed_message(edition, manifest)
    if not any(_signed(key, signature, message) for key in (trust.release_key, trust.spare_key)):
        raise ReleaseError("The edition is not signed by a trusted key")
    return _parse(trust, edition, manifest, datasets)


def _signed(key: bytes, signature: bytes, message: bytes) -> bool:
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(key).verify(signature, message)
    except InvalidSignature:
        return False
    return True


def _parse(trust: Trust, edition: EditionId, payload: bytes, datasets: tuple[str, ...]) -> Manifest:
    try:
        record = json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise ReleaseError("The edition's manifest is not JSON") from error
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ReleaseError("The edition's manifest has a format this version does not read")
    if EditionId.parse(record.get("edition")) != edition or record.get("repository") != trust.repository:
        raise ReleaseError("The manifest is another edition's, or another repository's")
    commit = record.get("commit")
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise ReleaseError("The manifest names no data commit")
    cut_at, expires = _time(record.get("cut_at")), _time(record.get("expires"))
    if expires <= cut_at:
        raise ReleaseError("The edition expires before it was cut")
    return Manifest(edition, commit, cut_at, expires, _schema(record.get("schema"), datasets),
                    _files(record.get("datasets"), datasets),
                    _reviewed(record.get("reviewed"), edition), _withdraws(record.get("withdraws"), edition))


def _time(value: object) -> datetime:
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        found = None
    if found is None or found.tzinfo is None:
        raise ReleaseError("The manifest's times name no moment")
    return found.astimezone(UTC)


def _schema(value: object, datasets: tuple[str, ...]) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ReleaseError("The manifest states no schema versions")
    found = {name: value.get(name) for name in datasets}
    if not all(isinstance(version, str) and _SCHEMA.fullmatch(version) for version in found.values()):
        raise ReleaseError("The manifest states no schema version for a dataset")
    return {name: str(version) for name, version in found.items()}


def _files(value: object, datasets: tuple[str, ...]) -> tuple[EditionFile, ...]:
    out: list[EditionFile] = []
    for dataset in datasets:
        entry = value.get(dataset) if isinstance(value, dict) else None
        files = entry.get("files") if isinstance(entry, dict) else None
        if not isinstance(files, dict) or not files:
            raise ReleaseError(f"The manifest lists no files for {dataset}")
        for name, stated in files.items():
            sha, size = (stated.get("sha256"), stated.get("size")) if isinstance(stated, dict) else (None, None)
            if (not _FILE.fullmatch(name) or _DEVICE.fullmatch(name) or not isinstance(sha, str)
                    or not _HEX.fullmatch(sha) or type(size) is not int or not 0 <= size <= FILE_LIMIT):
                raise ReleaseError(f"The manifest lists a file of {dataset} this version cannot keep")
            out.append(EditionFile(dataset, name, sha, size))
        # Two names a case-insensitive disk keeps as one file.
        if len({name.casefold() for name in files}) != len(files):
            raise ReleaseError(f"The manifest lists a file of {dataset} twice")
    if len(out) > FILES_LIMIT or sum(file.size for file in out) > EDITION_LIMIT:
        raise ReleaseError("The edition is larger than this version keeps")
    return tuple(out)


def _reviewed(value: object, edition: EditionId) -> Reviewed | None:
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(reason := value.get("reason"), str) or not reason.strip():
        raise ReleaseError("The manifest accepts a large change without a reason")
    accepted = EditionId.parse(value.get("edition"))
    if accepted > edition:
        raise ReleaseError("The manifest accepts a later edition's change")
    return Reviewed(accepted, reason.strip()[:REASON_LIMIT])


def _withdraws(value: object, edition: EditionId) -> frozenset[EditionId]:
    if not isinstance(value, list):
        raise ReleaseError("The manifest does not say which editions it withdraws")
    withdrawn = frozenset(EditionId.parse(entry) for entry in value)
    if any(other >= edition for other in withdrawn):
        raise ReleaseError("An edition withdraws only earlier ones")
    return withdrawn
