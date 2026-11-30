"""A file the engine keeps beside the database is written in its own folder,
for this account only, and a name that would reach out of the folder is
refused before anything is created."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tracker.platform.stored_files import write_new


def test_a_stored_file_is_written_in_its_folder_for_this_account_only(tmp_path: Path) -> None:
    folder = tmp_path / "role-documents"
    path = write_new(folder, "ab12cd34-5e6f.pdf", b"%PDF-1.7 Ana Ruiz")
    assert path == folder / "ab12cd34-5e6f.pdf"
    assert path.read_bytes() == b"%PDF-1.7 Ana Ruiz"
    if sys.platform != "win32":  # Windows has no POSIX file modes.
        assert path.stat().st_mode & 0o777 == 0o600
        assert folder.stat().st_mode & 0o777 == 0o700


def test_a_name_that_reaches_out_of_its_folder_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    folder = tmp_path / "role-documents"
    # The sibling shares the folder's name as a prefix: a check on the bare
    # prefix would let it through.
    names = ["../outside.pdf", "../role-documents-2/cv.pdf", "a/../../cv.pdf", str(tmp_path / "cv.pdf"), "."]
    for name in names:
        with pytest.raises(ValueError):
            write_new(folder, name, b"%PDF-1.7")
    assert not folder.exists()
    assert sorted(tmp_path.rglob("*")) == []


def test_a_name_already_in_the_folder_is_never_written_over(tmp_path: Path) -> None:
    folder = tmp_path / "role-documents"
    write_new(folder, "ab12cd34-5e6f.pdf", b"first")
    with pytest.raises(FileExistsError):
        write_new(folder, "ab12cd34-5e6f.pdf", b"second")
    assert (folder / "ab12cd34-5e6f.pdf").read_bytes() == b"first"
