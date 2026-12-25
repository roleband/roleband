"""An installed app's folder is recognised by which folder it is on disk, not by how its name is typed.

A trial or repair tool asks `within_installed_data` before it writes. macOS disks usually ignore case, so
`~/.Roleband` opens the installed app's folder there; on a disk that tells case apart it is a folder of its own,
which a tool may use. Each test runs on a pretend home and reads from the disk which of the two it is on.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tracker.platform import paths


@pytest.fixture
def installed(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    root = home / ".roleband"
    root.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    assert root in paths.installed_data_roots()
    return root


@pytest.mark.parametrize("inside", ["", "db", "new/folders/db"])
def test_another_spelling_is_the_installed_folder_only_where_the_disk_says_so(installed, inside):
    respelled = installed.with_name(".Roleband")
    one_folder = respelled.exists()
    assert paths.within_installed_data(respelled / inside) is one_folder
    if not one_folder:
        respelled.mkdir()
        assert not paths.within_installed_data(respelled / inside)


def test_the_installed_folder_is_recognised_under_its_own_name_and_through_a_link(installed, tmp_path):
    link = tmp_path / "trial"
    try:
        link.symlink_to(installed, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    for path in (installed, installed / "db", link, link / "new" / "db"):
        assert paths.within_installed_data(path)


def test_folders_beside_and_above_the_installed_one_are_outside_it(installed, tmp_path):
    (installed.parent / ".roleband-trial").mkdir()
    for path in (installed.parent, installed.parent / ".roleband-trial" / "db", tmp_path / "missing" / ".roleband",
                 installed / os.pardir / "elsewhere"):
        assert not paths.within_installed_data(path)


def test_an_app_folder_not_made_yet_is_still_recognised_by_name(installed):
    installed.rmdir()
    assert paths.within_installed_data(installed / "db")
