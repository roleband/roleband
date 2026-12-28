"""Where this process reads the published datasets from.

A dataset file is named by its dataset and its file name (`atlas`, `rungs.csv`),
never by a path in the package, so the same file read from another folder is
still the same file to a loader and to a fingerprint.

One root per process: `ROLEBAND_DATASET_DIR`, a folder laid out as the data
repository is (`atlas/`, `benefits/`), or the copy the app ships. Modules build
their model from the files when they are imported, so the root is settled once
and a process that wants other data is started with it.

`reading` points one dataset at another folder for the length of a block, for a
check of a candidate copy. Only the calling thread or task sees it: a model
already built, and every other thread, keeps the process's own root.

Pure: reads the environment and folder names, imports no other tracker module.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

DATASET_DIR_ENV = "ROLEBAND_DATASET_DIR"

_TRACKER = Path(__file__).resolve().parents[1]
#: Each dataset's folder in the data repository -> the copy the app ships.
SHIPPED: Mapping[str, Path] = MappingProxyType({
    "atlas": _TRACKER / "levels" / "atlas",
    "benefits": _TRACKER / "profiles" / "benefits_dataset",
})

_reading: ContextVar[Mapping[str, Path]] = ContextVar("roleband_dataset_reading", default=MappingProxyType({}))


class DatasetRootError(ValueError):
    """`ROLEBAND_DATASET_DIR` names no usable data folder."""


@cache
def _process_folders() -> Mapping[str, Path]:
    override = os.environ.get(DATASET_DIR_ENV)
    if not override:
        return SHIPPED
    root = Path(override).expanduser()
    if not root.is_absolute():
        raise DatasetRootError(f"{DATASET_DIR_ENV} must be absolute: {override}")
    folders = {name: root / name for name in SHIPPED}
    # Reading the shipped copy instead would hide the mistake and mix two editions.
    if missing := [f"{name}/" for name, folder in folders.items() if not folder.is_dir()]:
        raise DatasetRootError(f"{DATASET_DIR_ENV}: {root} has no {' or '.join(missing)}")
    return MappingProxyType(folders)


def folder(dataset: str) -> Path:
    """The folder `dataset` is read from here and now."""
    return _reading.get().get(dataset) or _process_folders()[dataset]


@contextmanager
def reading(dataset: str, directory: Path) -> Iterator[None]:
    """Read `dataset` from `directory` in this thread or task, until the block ends.

    For a check of the files themselves. What a process keeps about its own data
    (the levels built at import, `level_bases`, the fingerprints) is not keyed by
    folder, so none of it is asked for inside the block; a process started on the
    other data answers that."""
    if dataset not in SHIPPED:
        raise KeyError(dataset)
    token = _reading.set(MappingProxyType({**_reading.get(), dataset: directory}))
    try:
        yield
    finally:
        _reading.reset(token)


class DataFile(NamedTuple):
    """One dataset file, by name: `DataFile("atlas", "rungs.csv")`."""

    dataset: str
    file: str

    @property
    def path(self) -> Path:
        return folder(self.dataset) / self.file

    def __str__(self) -> str:
        return f"{self.dataset}/{self.file}"
