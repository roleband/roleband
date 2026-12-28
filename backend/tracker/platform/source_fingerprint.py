"""A fingerprint of the code and data a stored result was computed from.

When it moves, the result is stale and its pass runs again. It hashes each
source's name and content, and a name is the same on every platform and in every
folder: code by its path in the package with `/` separators, a dataset file by
its dataset and file name. So the same data gives the same fingerprint whether it
was read from the shipped copy or from another folder.

Pure: reads files, imports no tracker module but `platform.datasets`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator
from pathlib import Path

from tracker.platform.datasets import DataFile

#: What a folder of code contributes: modules and the data files beside them.
_SUFFIXES = {".py", ".tsv", ".json"}


def _named(source: str | DataFile, package: Path) -> Iterator[tuple[str, Path]]:
    if isinstance(source, DataFile):
        # The colon keeps a dataset's name apart from a package path.
        yield f"dataset:{source}", source.path
        return
    root = package / source
    if not root.is_dir():
        yield source, root
        return
    named = [
        (path.relative_to(package).as_posix(), path) for path in root.rglob("*")
        if path.is_file() and path.suffix in _SUFFIXES and "__pycache__" not in path.parts
    ]
    # By name, not by path: Windows orders paths without regard to case.
    yield from sorted(named)


def source_fingerprint(sources: Iterable[str | DataFile], package: Path, seed: str = "") -> str:
    """sha256 over `sources`: files and folders under `package`, and dataset files.

    A source that does not exist raises: skipped, it would leave the fingerprint
    still while the result it guards goes stale. `seed` is another fingerprint
    this one builds on."""
    digest = hashlib.sha256(seed.encode())
    for source in sources:
        for name, path in _named(source, package):
            content = path.read_bytes()
            # The length keeps one file's end from reading as the next one's name.
            digest.update(f"\n{name}\n{len(content)}\n".encode())
            digest.update(content)
    return digest.hexdigest()
