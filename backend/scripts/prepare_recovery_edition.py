"""Prepare signed recovery catalog assets for a roleband-data edition."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tracker.connectors.recipes.recovery import CATALOG_LIMIT, compile_catalog
from tracker.dataset_editions.manifest import (
    MANIFEST,
    SIGNATURE,
    EditionId,
    Trust,
    signed_message,
    verify,
)

REPOSITORY = "roleband/roleband-data"


def prepare(
    catalog: Path, output: Path, *, edition: EditionId, commit: str,
    key: Ed25519PrivateKey, withdraws: list[EditionId], now: datetime,
) -> None:
    with catalog.open("rb") as handle:
        content = handle.read(CATALOG_LIMIT + 1)
    compile_catalog(content)
    manifest = json.dumps({
        "format": 1, "edition": str(edition), "repository": REPOSITORY, "commit": commit,
        "cut_at": now.isoformat(), "expires": (now + timedelta(days=365)).isoformat(),
        "schema": {"recovery": "1.0.0"},
        "datasets": {"recovery": {"files": {"catalog.json": {
            "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
        }}}},
        "withdraws": [str(item) for item in withdraws],
    }, indent=2).encode() + b"\n"
    signature = key.sign(signed_message(edition, manifest))
    public = key.public_key().public_bytes_raw()
    verify(Trust(REPOSITORY, public, public), edition, manifest, signature, datasets=("recovery",))
    output.mkdir()
    (output / MANIFEST).write_bytes(manifest)
    (output / SIGNATURE).write_bytes(signature)
    (output / "recovery.catalog.json").write_bytes(content)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--edition", required=True, type=EditionId.parse)
    parser.add_argument("--commit", required=True, help="commit of the catalog in roleband-data")
    parser.add_argument("--signing-key", required=True, type=Path, help="trusted Ed25519 release key")
    parser.add_argument("--withdraw", type=EditionId.parse, action="append", default=[])
    args = parser.parse_args()
    key = serialization.load_pem_private_key(args.signing_key.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("the signing key must be Ed25519")
    prepare(
        args.catalog, args.output, edition=args.edition, commit=args.commit,
        key=key, withdraws=args.withdraw, now=datetime.now(UTC),
    )


if __name__ == "__main__":
    main()
