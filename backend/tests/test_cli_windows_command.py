"""Windows setup diagnoses command lookup without executing a discovered program."""

import io
import json

import pytest

from tracker.cli import connect
from tracker.cli.main import run
from tracker.platform.agent_hosts import ROLEBAND_SKILL, SKILL_RECORD, Record, sha256


@pytest.mark.parametrize("found", [None, r"C:\WindowsApps\roleband.exe", r"C:\tools\roleband.cmd"])
def test_windows_setup_reports_the_command_windows_will_resolve(tmp_path, monkeypatch, found):
    monkeypatch.setattr(connect.sys, "platform", "win32")
    monkeypatch.setattr(connect.shutil, "which", lambda command: found if command == "roleband" else None)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    output = io.StringIO()
    assert run(["connect", "codex", "--print", "--json"], stdout=output, stderr=io.StringIO(), environ={}) == 0
    result = json.loads(output.getvalue())
    command = result["data"]["command"]
    assert command["path"] == (found or "roleband.exe")
    assert command["present"] == command["on_path"] == (found is not None)
    if found is not None:
        assert "does not verify" in " ".join(command["notes"])
        assert "reported path is unexpected" in " ".join(command["notes"])
    else:
        assert "App execution aliases" in " ".join(command["notes"])
        assert "export PATH" not in " ".join(command["notes"])
    assert not (tmp_path / "codex").exists()


def _trial(tmp_path, monkeypatch):
    resources = tmp_path / "resources"
    resources.mkdir()
    marker = resources / "trial.json"
    marker.write_text('{"trial_only":true}', encoding="utf-8")
    monkeypatch.setattr(connect, "__file__", str(resources / "engine/tracker/cli/connect.py"))
    monkeypatch.setenv("ROLEBAND_PACKAGED", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    return marker


def test_trial_connect_does_not_change_assistant_configuration(tmp_path, monkeypatch):
    _trial(tmp_path, monkeypatch)
    output = io.StringIO()
    assert run(["connect", "codex", "--apply", "--json"], stdout=output, stderr=io.StringIO(), environ={}) == 2
    assert json.loads(output.getvalue())["error"]["code"] == "invalid_arguments"
    assert not (tmp_path / "codex").exists()


def test_trial_reads_do_not_refresh_production_host_skills(tmp_path, monkeypatch):
    marker = _trial(tmp_path, monkeypatch)
    folder = tmp_path / "codex/skills/roleband"
    folder.mkdir(parents=True)
    old = b"older installed skill\n"
    (folder / "SKILL.md").write_bytes(old)
    (folder / SKILL_RECORD).write_text(Record(ROLEBAND_SKILL.version - 1, {"SKILL.md": sha256(old)}).as_json())
    assert connect.refresh_installed_skills() == []
    assert (folder / "SKILL.md").read_bytes() == old
    marker.unlink()
    assert any(notice["code"] == "skill_updated" for notice in connect.refresh_installed_skills())
    assert (folder / "SKILL.md").read_bytes() == (ROLEBAND_SKILL.source / "SKILL.md").read_bytes()
