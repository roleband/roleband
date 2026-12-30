"""The editions kept on this computer, and which one is in use.

    datasets/
      state.json       the edition in use, the one before it, what was refused, held and checked
      running.json     what the engine run that started last reads
      editions/<id>/   edition.json, edition.sig, checked.json and one folder per dataset
      held/<id>/       an edition waiting for a yes, laid out the same
      staging/         a download in progress

The edition in use is one field of one record, replaced in one step, and it is written only
after that edition's folder is complete. So a stop at any point leaves the old edition in use
or the new one, whole.

`settle` picks what an engine start reads and falls back when it must: from the edition in use
to the one before it to the copy the app ships. An edition it had to give up is refused from
then on, so a bad one is left once, not at every start.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
from tracker.platform import filelock
from tracker.platform.datasets import SHIPPED
from tracker.platform.private_records import load, private_folder, save
from tracker.platform.releases import ReleaseError

logger = logging.getLogger(__name__)

FORMAT = 1
CHECKED = "checked.json"

#: Why an edition is refused. A contract refusal is one code version's own: another may read it.
WITHDRAWN = "withdrawn"
DAMAGED = "damaged"
CONTRACT = "contract"

#: How long a rename waits out another program (an indexer, a virus scanner) holding a file.
_MOVE_ATTEMPTS = 20
_MOVE_PAUSE = 0.1


class NotExamined(Exception):
    """The check of an edition did not finish, which says nothing about the edition."""


class Superseded(ReleaseError):
    """Another edition came into use while this one was compared with the one before it."""

    def __init__(self) -> None:
        super().__init__("Another dataset edition came into use meanwhile")


@dataclass(frozen=True)
class Refusal:
    why: str
    detail: str = ""
    code: str | None = None


@dataclass(frozen=True)
class Held:
    """An edition that moved further than the limit, and the tables that did."""

    edition: EditionId
    over: tuple[str, ...]


@dataclass(frozen=True)
class State:
    #: None is the copy the app ships.
    active: EditionId | None = None
    previous: EditionId | None = None
    #: The newest edition whose signature verified. A listing brings nothing older any more; one that
    #: was held before it can still get its yes.
    seen: EditionId | None = None
    refused: Mapping[EditionId, Refusal] = field(default_factory=dict)
    held: Held | None = None
    attempted_at: float | None = None
    checked_at: float | None = None
    rate_limited_until: float | None = None

    def refuses(self, edition: EditionId, code: str | None) -> bool:
        refusal = self.refused.get(edition)
        return refusal is not None and (refusal.why != CONTRACT or refusal.code == code)

    def refusing(self, edition: EditionId, refusal: Refusal) -> State:
        """With `edition` refused. A withdrawal is final; nothing that follows it replaces it."""
        if (known := self.refused.get(edition)) is not None and known.why == WITHDRAWN:
            return self
        return replace(self, refused={**self.refused, edition: refusal},
                       previous=None if self.previous == edition else self.previous,
                       held=None if self.held is not None and self.held.edition == edition else self.held)

    def to_keep(self) -> State:
        """Without the refusals nothing can ask about any more, or the record would grow with every
        withdrawal a manifest repeats. An edition older than the newest seen is never offered again."""
        named = {self.active, self.previous, self.held.edition if self.held is not None else None}
        return replace(self, refused={edition: refusal for edition, refusal in self.refused.items()
                                      if edition in named or self.seen is None or edition >= self.seen})


@dataclass(frozen=True)
class InUse:
    """What one engine run reads: an edition and its folder, or the shipped copy (both None)."""

    edition: EditionId | None = None
    folder: Path | None = None


SHIPPED_COPY = InUse()

#: Raises `NotExamined`, or returns why this version cannot read the edition in a folder.
Contract = Callable[[Path], tuple[str, ...]]


class Store:
    def __init__(
        self, root: Path, *, datasets: tuple[str, ...] = tuple(SHIPPED), enforce_expiry: bool = False,
    ) -> None:
        self.root = root
        self.datasets = datasets
        self.enforce_expiry = enforce_expiry

    # ----------------------------------------------------------------- #
    # Records
    # ----------------------------------------------------------------- #

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """Held around every change to the store; brief, so a start never waits for a download."""
        private_folder(self.root)
        with (self.root / "store.lock").open("a+b") as handle:
            filelock.lock(handle)
            try:
                yield
            finally:
                filelock.unlock(handle)

    @contextlib.contextmanager
    def fetching(self) -> Iterator[bool]:
        """Whether this process may check and download now: one at a time does."""
        private_folder(self.root)
        with (self.root / "fetch.lock").open("a+b") as handle:
            try:
                filelock.lock(handle, blocking=False)
            except filelock.LockHeld:
                yield False
                return
            try:
                yield True
            finally:
                filelock.unlock(handle)

    def state(self) -> State:
        return _state(load(self.root / "state.json")) or State()

    def change(self, update: Callable[[State], State]) -> State:
        """Read the state, update it and keep it, in one hold of the lock."""
        with self.locked():
            return self._change(update)

    def _change(self, update: Callable[[State], State]) -> State:
        state = update(self.state()).to_keep()
        save(self.root / "state.json", _record(state))
        return state

    def running(self) -> EditionId | None:
        record = load(self.root / "running.json") or {}
        return _edition(record.get("edition")) if record.get("format") == FORMAT else None

    # ----------------------------------------------------------------- #
    # Folders
    # ----------------------------------------------------------------- #

    def folder(self, edition: EditionId) -> Path:
        return self.root / "editions" / str(edition)

    def held_folder(self, edition: EditionId) -> Path:
        return self.root / "held" / str(edition)

    @contextlib.contextmanager
    def staging(self) -> Iterator[Path]:
        """An empty folder for one download, gone afterwards unless it was taken or held. Only the
        holder of `fetching` opens it, so what an interrupted download left is no one's."""
        folder = self.root / "staging"
        _remove(folder)
        private_folder(folder)
        try:
            yield folder
        finally:
            _remove(folder)

    def take(self, edition: EditionId, source: Path, code: str | None, *, compared_with: EditionId | None) -> None:
        """Make the edition in `source`, which was examined, the one to use from the next start.
        Raises `Superseded` when it would replace another edition than `compared_with`."""
        save(source / CHECKED, {"format": FORMAT, "code": code})
        with self.locked():
            if self.state().active != compared_with:
                raise Superseded
            self._take(edition, source, code)

    def _take(self, edition: EditionId, source: Path, code: str | None) -> None:
        state = self.state()
        if state.active is not None and edition <= state.active:
            raise ReleaseError(f"Edition {edition} is not newer than the one in use")
        if (refusal := state.refused.get(edition)) is not None and refusal.why == WITHDRAWN:
            raise ReleaseError(f"Edition {edition} was withdrawn")
        if source != self.folder(edition):
            _place(source, self.folder(edition))
        before = next((e for e in (state.active, state.previous) if e and not state.refuses(e, code)), None)
        held = state.held if state.held is not None and state.held.edition > edition else None
        self._change(lambda state: replace(state, active=edition, previous=before, held=held))
        self._prune()
        logger.info("dataset edition %s is taken; the next engine start reads it", edition)

    def hold(self, edition: EditionId, source: Path, over: tuple[str, ...], code: str | None, *,
             compared_with: EditionId | None) -> None:
        """Keep the edition in `source` until someone says yes to it. Raises `Superseded` as `take` does."""
        save(source / CHECKED, {"format": FORMAT, "code": code})
        with self.locked():
            if self.state().active != compared_with:
                raise Superseded
            _place(source, self.held_folder(edition))
            self._change(lambda state: replace(state, held=Held(edition, over)))
            self._prune()
        logger.info("dataset edition %s is held: %s", edition, "; ".join(over))

    def take_held(self, edition: EditionId, trust: Trust, *, now: float) -> None:
        """Say yes to the edition that is held. One that expired or was damaged while it waited no longer waits.

        One hold of the lock covers it all: a newer edition held in between would clear this one's folder."""
        with self.locked():
            held = self.state().held
            if held is None or held.edition != edition:
                raise ReleaseError(f"Edition {edition} is not waiting for an answer")
            folder = self.held_folder(edition)
            if not folder.exists():
                # An earlier yes stopped between the move and the state that names it.
                folder = self.folder(edition)
            try:
                if read_edition(folder, edition, trust, datasets=self.datasets).expires <= datetime.fromtimestamp(now, UTC):
                    raise ReleaseError("it has expired")
            except (ReleaseError, FileNotFoundError, NotADirectoryError) as error:
                self._change(lambda state: replace(state, held=None))
                raise ReleaseError(f"Edition {edition} can no longer be taken: {error}") from error
            self._take(edition, folder, (load(folder / CHECKED) or {}).get("code"))

    def _prune(self) -> None:
        """Remove the editions nothing points at. The one a running engine reads is kept, and one that is
        held in either place: a yes that stopped halfway has moved it already.

        A state record that is there and cannot be read may point at any of them, so nothing is removed:
        a newer version of the app may have written it, and reads it again when it is back. That holds
        until the next check, which writes a new record: a damaged one would otherwise stay for good,
        and the check brings the newest edition again."""
        record = self.root / "state.json"
        state = _state(load(record))
        if state is None:
            if record.exists():
                return
            state = State()
        held = {str(state.held.edition)} if state.held is not None else set()
        keep = {str(e) for e in (state.active, state.previous, self.running()) if e is not None} | held
        for parent, kept in ((self.root / "editions", keep), (self.root / "held", held)):
            if parent.is_dir():
                for child in parent.iterdir():
                    if child.name not in kept:
                        _remove(child)

    # ----------------------------------------------------------------- #
    # What a start reads
    # ----------------------------------------------------------------- #

    def settle(self, trust: Trust | None, *, bundled: EditionId | None, code: str | None, contract: Contract) -> InUse:
        """Choose what this engine start reads, and record it for every process on this data.

        `bundled` is the edition the app ships, None when its copy is no published edition: then
        any edition is newer. `contract` is asked only when this code version has not read the
        edition before. Without data keys no edition is used, and none is given up."""
        if trust is None and not self.root.exists():
            return SHIPPED_COPY
        with self.locked():
            chosen = self._choose(trust, bundled, code, contract) if trust is not None else SHIPPED_COPY
            save(self.root / "running.json", {
                "format": FORMAT, "edition": str(chosen.edition) if chosen.edition else None,
                "folder": str(chosen.folder) if chosen.folder else None})
            if trust is not None:
                self._prune()
        return chosen

    def _choose(self, trust: Trust, bundled: EditionId | None, code: str | None, contract: Contract) -> InUse:
        state = self.state()
        if state.active is not None and bundled is not None and state.active <= bundled:
            self._change(lambda state: replace(state, active=None, previous=None))
            return SHIPPED_COPY
        chosen = SHIPPED_COPY
        for edition in (state.active, state.previous):
            if edition is None or (bundled is not None and edition <= bundled) or self.state().refuses(edition, code):
                continue
            try:
                refusal = self._refusal(edition, trust, code, contract)
            except (NotExamined, OSError) as error:
                # Nothing is known against it: it stays the one in use, and the next start asks again.
                logger.warning("dataset edition %s could not be read at this start: %s", edition, error)
                continue
            if refusal is None:
                chosen = InUse(edition, self.folder(edition))
                break
            logger.warning("dataset edition %s is refused (%s): %s", edition, refusal.why, refusal.detail)
            self._refuse(edition, refusal)
        if state.active is not None and self.state().refuses(state.active, code):
            # Also when the one before it could not be examined now: the next start asks again.
            self._change(lambda state: replace(state, active=_usable(state, bundled, code), previous=None))
        return chosen

    def _refuse(self, edition: EditionId, refusal: Refusal) -> None:
        self._change(lambda state: state.refusing(edition, refusal))

    def _refusal(self, edition: EditionId, trust: Trust, code: str | None, contract: Contract) -> Refusal | None:
        folder = self.folder(edition)
        try:
            manifest = read_edition(folder, edition, trust, datasets=self.datasets)
            if self.enforce_expiry and manifest.expires <= datetime.now(UTC):
                return Refusal(DAMAGED, "the edition has expired")
        except (ReleaseError, FileNotFoundError, NotADirectoryError) as error:
            return Refusal(DAMAGED, str(error))
        checked = load(folder / CHECKED) or {}
        if checked.get("format") == FORMAT and "code" in checked and checked["code"] == code:
            return None
        if problems := contract(folder):
            return Refusal(CONTRACT, problems[0], code)
        save(folder / CHECKED, {"format": FORMAT, "code": code})
        return None


def _usable(state: State, bundled: EditionId | None, code: str | None) -> EditionId | None:
    """The edition to go back to: the one before, unless it is refused or the app ships as new a one."""
    before = state.previous
    if before is None or state.refuses(before, code) or (bundled is not None and before <= bundled):
        return None
    return before


def read_edition(
    folder: Path, edition: EditionId, trust: Trust, *, datasets: tuple[str, ...] = tuple(SHIPPED),
) -> Manifest:
    """The manifest of the edition in `folder`, once its signature and every file match."""
    manifest = verify(
        trust, edition, _bytes(folder / MANIFEST, MANIFEST_LIMIT), _bytes(folder / SIGNATURE, SIGNATURE_BYTES),
        datasets=datasets,
    )
    for name in datasets:
        stated = {file.file for file in manifest.files if file.dataset == name}
        if unstated := sorted({entry.name for entry in (folder / name).iterdir()} - stated):
            raise ReleaseError(f"{name}/{unstated[0]} is not a file of the edition")
    for file in manifest.files:
        path = file.within(folder)
        if path.is_symlink() or not path.is_file() or path.stat().st_size != file.size:
            raise ReleaseError(f"{file.dataset}/{file.file} is not the file the edition signed")
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != file.sha256:
                raise ReleaseError(f"{file.dataset}/{file.file} is not the file the edition signed")
    return manifest


def write_file(path: Path, content: bytes) -> None:
    """A new file, on the disk before this returns."""
    private_folder(path.parent)
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _bytes(path: Path, limit: int) -> bytes:
    if path.is_symlink():
        raise ReleaseError(f"{path.name} is a link")
    with path.open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise ReleaseError(f"{path.name} is larger than an edition's")
    return content


def _place(source: Path, target: Path) -> None:
    """Move a complete folder to its name. What is there is not in use: a stop came before it was, or the
    state that named it can no longer be read."""
    _remove(target)
    private_folder(target.parent)
    if sys.platform == "win32":
        from tracker.platform.windows_fs import move

        for attempt in range(1, _MOVE_ATTEMPTS + 1):
            try:
                move(source, target)
                return
            except PermissionError:
                if attempt == _MOVE_ATTEMPTS:
                    raise
                time.sleep(_MOVE_PAUSE)
        return
    for folder in (source, *(entry for entry in source.iterdir() if entry.is_dir())):
        _flush_folder(folder)
    source.rename(target)
    _flush_folder(target.parent)


def _flush_folder(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _remove(folder: Path) -> None:
    """Delete one of the store's own folders. A file another program holds open is left for next time."""
    if folder.is_symlink() or folder.is_file():
        folder.unlink(missing_ok=True)
    elif folder.exists():
        shutil.rmtree(folder, ignore_errors=True)


# --------------------------------------------------------------------------- #
# The state as JSON
# --------------------------------------------------------------------------- #


def _edition(value: Any) -> EditionId | None:
    try:
        return EditionId.parse(value)
    except ReleaseError:
        return None


def _moment(value: Any) -> float | None:
    try:
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    except OverflowError:
        return None


def _state(record: dict[str, Any] | None) -> State | None:
    """The kept state, or None when there is none this version can read: then the shipped copy is in use."""
    if record is None or record.get("format") != FORMAT:
        return None
    refusals, held = record.get("refused", {}), record.get("held")
    if not isinstance(refusals, dict) or not all(isinstance(entry, dict) for entry in refusals.values()):
        return None
    if held is not None and not (isinstance(held, dict) and isinstance(held.get("over", []), list)):
        return None
    try:
        active, previous, seen = (EditionId.parse(value) if (value := record.get(name)) is not None else None
                                  for name in ("active", "previous", "seen"))
        refused = {EditionId.parse(name): Refusal(str(entry.get("why")), str(entry.get("detail", "")), entry.get("code"))
                   for name, entry in refusals.items()}
        waiting = Held(EditionId.parse(held.get("edition")), tuple(str(line) for line in held.get("over", ()))) if held is not None else None
    except ReleaseError:
        # A name that cannot be read may be an edition in one of the folders.
        return None
    return State(
        active=active, previous=previous, seen=seen, refused=refused, held=waiting,
        attempted_at=_moment(record.get("attempted_at")), checked_at=_moment(record.get("checked_at")),
        rate_limited_until=_moment(record.get("rate_limited_until")),
    )


def _record(state: State) -> dict[str, Any]:
    def name(edition: EditionId | None) -> str | None:
        return str(edition) if edition is not None else None

    return {
        "format": FORMAT, "active": name(state.active), "previous": name(state.previous), "seen": name(state.seen),
        "refused": {str(edition): {"why": r.why, "detail": r.detail[:500], "code": r.code}
                    for edition, r in state.refused.items()},
        "held": {"edition": str(state.held.edition), "over": list(state.held.over)} if state.held is not None else None,
        "attempted_at": state.attempted_at, "checked_at": state.checked_at,
        "rate_limited_until": state.rate_limited_until,
    }
