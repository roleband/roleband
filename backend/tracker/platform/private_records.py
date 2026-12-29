"""Small JSON records the app keeps for this account only, replaced in one step.

A reader sees the old record or the new one, never part of either.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


def private_folder(path: Path) -> None:
    """Create `path` for this account only. On Windows a folder others can write to is refused."""
    if sys.platform == "win32":
        from tracker.platform.windows_private import private_directory

        private_directory(path)
    else:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)


def load(path: Path) -> dict[str, Any] | None:
    """The record at `path`, or None when there is none or it is damaged."""
    if not path.exists():
        return None
    if sys.platform == "win32":
        from tracker.platform.windows_storage import StorageCompatibilityError, read_json

        try:
            return read_json(path)
        except (FileNotFoundError, StorageCompatibilityError):
            return None
    try:
        record = json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError, RecursionError):
        return None
    return record if isinstance(record, dict) else None


def save(path: Path, record: dict[str, Any]) -> None:
    private_folder(path.parent)
    if sys.platform == "win32":
        from tracker.platform.windows_storage import write_json

        write_json(path, record)
        return
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(json.dumps(record).encode())
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
