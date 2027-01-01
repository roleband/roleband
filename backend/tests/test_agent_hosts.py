"""What Settings reads from each agent host's own files, against what `roleband connect` writes.

Every case runs in a scratch home (`HOME`, `CLAUDE_CONFIG_DIR` and `CODEX_HOME` point into
`tmp_path`), and the connected state is made by `connect --apply` itself, so the reader is
held to the writer: a change to what `connect` writes that the reader does not follow fails here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from tracker.cli import connect
from tracker.cli.errors import ClientError
from tracker.platform import agent_hosts
from tracker.platform.agent_hosts import caller, connection, running_host

#: The version each skill's files last changed at, and their digest.
SKILL_VERSIONS = Path(__file__).parent / "fixtures" / "skill_versions.json"


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "home"
    root.mkdir()
    # `Path.home()` reads `HOME`, and `USERPROFILE` on Windows.
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.setenv("USERPROFILE", str(root))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([str(root / ".local" / "bin"), os.defpath]))
    assert Path.home() == root, "the scratch home must be the one every host folder resolves under"
    # Connect reads the settings of the project it runs in, so it runs in none but the home.
    monkeypatch.chdir(root)
    monkeypatch.delenv(agent_hosts.POWERSHELL_TOOL_VARIABLE, raising=False)
    return root


def _connect(host: str) -> None:
    connect.run(argparse.Namespace(host=host, connect_mode="apply"))


def _digest(skill: agent_hosts.Skill) -> str:
    """The skill's files as one digest, whatever line ends this checkout has."""
    texts = [(skill.source / name).read_text(encoding="utf-8") for name in skill.files]
    return hashlib.sha256("\0".join(texts).encode()).hexdigest()


@pytest.mark.parametrize("skill", agent_hosts.SKILLS, ids=lambda skill: skill.name)
def test_changed_instructions_carry_a_new_version(skill):
    """A host keeps the files it has until it sees a higher version, so a change
    without one reaches nobody who connected before."""
    recorded = json.loads(SKILL_VERSIONS.read_text(encoding="utf-8"))[skill.name]
    assert {"version": skill.version, "sha256": _digest(skill)} == recorded, (
        f"the {skill.name} skill changed: raise its version in tracker/platform/agent_hosts.py and its SKILL.md above "
        f"{recorded['version']}, then record both in {SKILL_VERSIONS.name}"
    )


@pytest.mark.parametrize("host", agent_hosts.HOSTS)
def test_a_host_connect_set_up_reads_as_connected_and_one_it_did_not_reads_as_nothing(home, host):
    assert connection(host) is None
    _connect(host)
    assert connection(host) == "connected"
    # The other host's files were not touched, so it still reads as never connected.
    other = next(name for name in agent_hosts.HOSTS if name != host)
    assert connection(other) is None


def test_claude_code_without_its_permission_rule_asks_before_each_command(home):
    _connect("claude-code")
    settings = home / ".claude" / "settings.json"
    document = json.loads(settings.read_text())
    document["permissions"]["allow"].remove(agent_hosts.CLAUDE_RULE)
    settings.write_text(json.dumps(document))
    assert connection("claude-code") == "rule_missing"
    # The sandbox exclusion alone does not let the command run without asking either.
    document["permissions"]["allow"].append(agent_hosts.CLAUDE_RULE)
    document["sandbox"]["excludedCommands"] = []
    settings.write_text(json.dumps(document))
    assert connection("claude-code") == "rule_missing"


@pytest.mark.parametrize(
    ("kind", "rule"),
    [("deny", "Bash(roleband *)"), ("ask", "Bash(roleband describe *)"), ("deny", "Bash"),
     ("ask", "Bash(roleband:*)"), ("deny", "Bash(*status*)")],
)
def test_a_deny_or_ask_rule_over_roleband_outweighs_the_allow_rule(home, kind, rule):
    _connect("claude-code")
    settings = home / ".claude" / "settings.json"
    document = json.loads(settings.read_text())
    document["permissions"][kind] = [rule]
    settings.write_text(json.dumps(document))
    assert connection("claude-code") == "rule_missing"


@pytest.mark.parametrize("rule", ["Bash(sudo *)", "Bash(*--force*)", "Read(~/.ssh/**)"])
def test_a_deny_rule_that_no_roleband_call_matches_leaves_it_connected(home, rule):
    _connect("claude-code")
    settings = home / ".claude" / "settings.json"
    document = json.loads(settings.read_text())
    document["permissions"]["deny"] = [rule]
    settings.write_text(json.dumps(document))
    assert connection("claude-code") == "connected"


def _platform(monkeypatch, name: str) -> None:
    monkeypatch.setattr(sys, "platform", name)
    # Connect looks the command up on Windows with `shutil.which`, whose Windows branch needs Windows itself.
    monkeypatch.setattr(connect.shutil, "which", lambda command: None)


def _settings(home: Path) -> dict:
    return json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("platform", "rules"), [
    ("win32", ["Bash(roleband *)", "PowerShell(roleband *)"]),
    ("darwin", ["Bash(roleband *)"]),
])
def test_claude_code_on_windows_is_allowed_roleband_through_its_powershell_tool_too(home, monkeypatch, platform, rules):
    _platform(monkeypatch, platform)
    _connect("claude-code")
    assert _settings(home)["permissions"]["allow"] == rules
    assert connection("claude-code") == "connected"


def test_on_windows_the_bash_rule_alone_still_asks_before_each_powershell_command(home, monkeypatch):
    _platform(monkeypatch, "darwin")
    _connect("claude-code")
    _platform(monkeypatch, "win32")
    assert connection("claude-code") == "rule_missing"
    _connect("claude-code")
    assert _settings(home)["permissions"]["allow"] == ["Bash(roleband *)", "PowerShell(roleband *)"]
    assert connection("claude-code") == "connected"


@pytest.mark.parametrize(
    ("kind", "rule"),
    [("deny", "PowerShell"), ("ask", "PowerShell(roleband *)"), ("deny", "PowerShell(roleband describe *)"),
     ("ask", "PowerShell(roleband:*)"), ("deny", "PowerShell(*status*)"), ("ask", "PowerShell(RoleBand *)"),
     ("deny", "PowerShell(ROLEBAND describe *)"), ("ask", "PowerShell(*STATUS*)")],
)
def test_on_windows_a_powershell_deny_or_ask_rule_over_roleband_outweighs_the_allow_rule(home, monkeypatch, kind, rule):
    _platform(monkeypatch, "win32")
    _connect("claude-code")
    settings = home / ".claude" / "settings.json"
    document = json.loads(settings.read_text(encoding="utf-8"))
    document["permissions"][kind] = [rule]
    settings.write_text(json.dumps(document), encoding="utf-8")
    assert connection("claude-code") == "rule_missing"
    before = settings.read_bytes()
    with pytest.raises(ClientError) as refused:
        _connect("claude-code")
    assert refused.value.code == "approval_required"
    assert refused.value.details["rule"] == rule
    assert settings.read_bytes() == before
    # Where Claude Code has no PowerShell tool, the rule stops no roleband call.
    _platform(monkeypatch, "darwin")
    assert connection("claude-code") == "connected"


def test_bash_rules_are_matched_as_written_and_powershell_rules_whatever_their_case(monkeypatch):
    _platform(monkeypatch, "win32")
    assert agent_hosts.covers("PowerShell(ROLEBAND STATUS)")
    assert not agent_hosts.covers("Bash(ROLEBAND STATUS)")
    assert not agent_hosts.covers("Bash(RoleBand *)")


def _claude_settings(home: Path, document: dict) -> Path:
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps(document), encoding="utf-8")
    return settings


def test_on_windows_a_bash_deny_rule_that_keeps_powershell_off_is_the_persons_to_change(home, monkeypatch):
    # With Git Bash, Claude Code turns its PowerShell tool off for a scoped Bash deny rule unless a
    # settings file names a PowerShell rule; adding one would leave `git push` free to run there.
    _platform(monkeypatch, "win32")
    settings = _claude_settings(home, {"permissions": {"deny": ["Read(.env)", "Bash(git push *)"]}})
    before = settings.read_bytes()
    with pytest.raises(ClientError) as refused:
        _connect("claude-code")
    assert refused.value.code == "approval_required"
    assert refused.value.details == {"path": str(settings), "rule": "Bash(git push *)", "list": "permissions.deny"}
    assert "PowerShell(roleband *)" in refused.value.message
    assert settings.read_bytes() == before
    assert not agent_hosts.skill_dir("claude-code").exists()
    # Where there is no PowerShell tool to turn back on, the same file connects.
    _platform(monkeypatch, "darwin")
    _connect("claude-code")
    assert _settings(home)["permissions"]["allow"] == ["Bash(roleband *)"]


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
def test_on_windows_a_bash_deny_rule_in_the_project_it_runs_in_is_the_persons_to_change(
        home, tmp_path, monkeypatch, name):
    _platform(monkeypatch, "win32")
    project = tmp_path / "project"
    shared = project / ".claude" / name
    shared.parent.mkdir(parents=True)
    shared.write_text(json.dumps({"permissions": {"deny": ["Bash(git push *)"]}}), encoding="utf-8")
    monkeypatch.chdir(project)
    with pytest.raises(ClientError) as refused:
        _connect("claude-code")
    assert refused.value.code == "approval_required"
    assert refused.value.details == {"path": str(shared), "rule": "Bash(git push *)", "list": "permissions.deny"}
    assert not (home / ".claude" / "settings.json").exists()
    # A PowerShell rule in the person's own settings keeps the tool on in every project.
    _claude_settings(home, {"permissions": {"deny": ["PowerShell(git push *)"]}})
    _connect("claude-code")
    assert connection("claude-code") == "connected"


def test_on_windows_the_variable_in_the_environment_keeps_powershell_on(home, monkeypatch):
    _platform(monkeypatch, "win32")
    _claude_settings(home, {"permissions": {"deny": ["Bash(git push *)"]}})
    for value in ("0", ""):
        monkeypatch.setenv(agent_hosts.POWERSHELL_TOOL_VARIABLE, value)
        with pytest.raises(ClientError):
            _connect("claude-code")
    monkeypatch.setenv(agent_hosts.POWERSHELL_TOOL_VARIABLE, "1")
    _connect("claude-code")
    assert connection("claude-code") == "connected"


@pytest.mark.parametrize(("platform", "noted"), [("win32", True), ("darwin", False)])
def test_on_windows_the_cost_shown_before_apply_says_project_bash_rules_do_not_reach_powershell(
        home, monkeypatch, platform, noted):
    _platform(monkeypatch, platform)
    result = connect.run(argparse.Namespace(host="claude-code", connect_mode="print"))
    assert result["applied"] is False and not (home / ".claude").exists()
    assert result["cost"].startswith("A command that starts with `roleband ` runs outside Claude Code's sandbox")
    assert ("Bash deny rules do not apply to PowerShell commands" in result["cost"]) is noted
    assert result["files"][0]["notes"] == []


@pytest.mark.parametrize("document", [
    {"permissions": {"deny": ["Bash(git push *)", "PowerShell(git push *)"]}},
    {"permissions": {"deny": ["Bash(git push *)"], "allow": ["PowerShell(roleband *)"]}},
    {"permissions": {"deny": ["Bash(git push *)"]}, "env": {"CLAUDE_CODE_USE_POWERSHELL_TOOL": "1"}},
    {"permissions": {"deny": ["Read(.env)"], "ask": ["Bash(git push *)"]}},
])
def test_on_windows_a_bash_deny_rule_with_powershell_already_on_connects(home, monkeypatch, document):
    _platform(monkeypatch, "win32")
    _claude_settings(home, document)
    _connect("claude-code")
    allow = _settings(home)["permissions"]["allow"]
    assert "Bash(roleband *)" in allow and "PowerShell(roleband *)" in allow
    assert connection("claude-code") == "connected"


@pytest.mark.parametrize("rule", ["PowerShell(Remove-Item *)", "PowerShell(*-Force*)", "Pwsh(roleband *)"])
def test_on_windows_a_powershell_rule_no_roleband_call_matches_leaves_it_connected(home, monkeypatch, rule):
    _platform(monkeypatch, "win32")
    _connect("claude-code")
    settings = home / ".claude" / "settings.json"
    document = json.loads(settings.read_text(encoding="utf-8"))
    document["permissions"]["deny"] = [rule]
    settings.write_text(json.dumps(document), encoding="utf-8")
    assert connection("claude-code") == "connected"


@pytest.mark.parametrize(
    ("mode", "expected"),
    [('"read-only"', "read_only"), ('"workspace-write"', "connected"), (None, "connected")],
)
def test_codex_set_to_read_only_reads_as_blocked_whatever_its_network_setting(home, mode, expected):
    _connect("codex")
    config = home / ".codex" / "config.toml"
    if mode is not None:
        # A top-level key belongs before the first table.
        config.write_text(f"sandbox_mode = {mode}\n" + config.read_text())
    assert "network_access = true" in config.read_text()
    assert connection("codex") == expected


def test_codex_with_its_network_closed_again_reads_as_rule_missing(home):
    _connect("codex")
    config = home / ".codex" / "config.toml"
    config.write_text(config.read_text().replace("network_access = true", "network_access = false"))
    assert connection("codex") == "rule_missing"


@pytest.mark.parametrize("text", ["{not json", "[]", "\xff\xfe"])
def test_a_settings_file_that_cannot_be_read_counts_as_no_rule_and_never_raises(home, text):
    _connect("claude-code")
    (home / ".claude" / "settings.json").write_bytes(text.encode("latin-1"))
    assert connection("claude-code") == "rule_missing"


def _make_older(directory: Path, *, edited: bool) -> None:
    """Rewrite the installed skill as an older version's unedited copy, or as the person's edit of it."""
    older = b"<!-- roleband skill, an older version -->\n"
    (directory / "SKILL.md").write_bytes(older + (b"my own notes\n" if edited else b""))
    record = {"format": 1, "version": agent_hosts.ROLEBAND_SKILL.version - 1, "sha256": hashlib.sha256(older).hexdigest()}
    (directory / agent_hosts.SKILL_RECORD).write_text(json.dumps(record))


@pytest.mark.parametrize("host", agent_hosts.HOSTS)
def test_an_unedited_older_skill_reads_as_outdated_and_an_edited_one_does_not(home, host):
    _connect(host)
    directory = agent_hosts.skill_dir(host)
    _make_older(directory, edited=False)
    assert connection(host) == "outdated"
    # Connect never replaces the person's edit, so offering an update for it would offer nothing.
    _make_older(directory, edited=True)
    assert connection(host) == "connected"
    # The update connect makes is the one the state asked for.
    _make_older(directory, edited=False)
    _connect(host)
    assert connection(host) == "connected"


@pytest.mark.usefixtures("symlinks")
@pytest.mark.parametrize("host", agent_hosts.HOSTS)
def test_a_linked_skill_reads_as_current_since_connect_keeps_it(home, host, tmp_path):
    _connect(host)
    directory = agent_hosts.skill_dir(host)
    _make_older(directory, edited=False)
    # The link points at the very bytes the older record names, so only the link
    # tells it apart from an unedited copy.
    target = tmp_path / "linked-skill"
    target.write_bytes((directory / "SKILL.md").read_bytes())
    (directory / "SKILL.md").unlink()
    (directory / "SKILL.md").symlink_to(target)
    assert connection(host) == "connected"
    _connect(host)
    assert (directory / "SKILL.md").is_symlink(), "connect keeps the link"
    assert connection(host) == "connected"


def _older_top_picks_file(host: str, name: str, *, edited: bool) -> None:
    """Rewrite one file of the installed top picks skill as an older
    version's unedited copy, or as the person's edit of it."""
    directory = agent_hosts.skill_dir(host, agent_hosts.TOP_PICKS_SKILL)
    older = b"# An older version\n"
    (directory / name).write_bytes(older + (b"my own notes\n" if edited else b""))
    record = agent_hosts.read_record(directory)
    assert record is not None
    files = {**record.files, name: hashlib.sha256(older).hexdigest()}
    (directory / agent_hosts.SKILL_RECORD).write_text(json.dumps(
        {"format": 2, "version": agent_hosts.TOP_PICKS_SKILL.version - 1, "files": files}))


@pytest.mark.parametrize("host", agent_hosts.HOSTS)
def test_a_host_connected_before_the_top_picks_skill_shipped_reads_as_an_update(home, host):
    """An older connect installed the roleband skill alone: the card offers the
    update, and the connect it runs installs the second skill."""
    _connect(host)
    shutil.rmtree(agent_hosts.skill_dir(host, agent_hosts.TOP_PICKS_SKILL))
    assert connection(host) == "outdated"
    _connect(host)
    assert connection(host) == "connected"


@pytest.mark.parametrize("name", agent_hosts.TOP_PICKS_SKILL.files)
def test_one_unedited_older_file_of_the_top_picks_skill_reads_as_an_update_and_an_edited_one_does_not(home, name):
    _connect("claude-code")
    _older_top_picks_file("claude-code", name, edited=False)
    assert connection("claude-code") == "outdated"
    _older_top_picks_file("claude-code", name, edited=True)
    assert connection("claude-code") == "connected"
    _older_top_picks_file("claude-code", name, edited=False)
    _connect("claude-code")
    assert connection("claude-code") == "connected"


def test_a_top_picks_folder_connect_never_wrote_is_the_persons(home):
    _connect("codex")
    directory = agent_hosts.skill_dir("codex", agent_hosts.TOP_PICKS_SKILL)
    (directory / agent_hosts.SKILL_RECORD).unlink()
    (directory / "setup.md").write_text("my own setup notes\n")
    assert connection("codex") == "connected"


def test_a_top_picks_file_the_person_deleted_is_not_offered_back(home):
    """The sidecar lists it, so connect wrote it and the person removed it;
    a refresh never puts it back, so the card offers no update for it."""
    _connect("codex")
    _older_top_picks_file("codex", "setup.md", edited=True)
    (agent_hosts.skill_dir("codex", agent_hosts.TOP_PICKS_SKILL) / "judging.md").unlink()
    assert connection("codex") == "connected"


def test_a_host_whose_skill_was_deleted_reads_as_never_connected_whatever_its_settings_say(home):
    _connect("claude-code")
    (agent_hosts.skill_dir("claude-code") / "SKILL.md").unlink()
    assert connection("claude-code") is None


def test_the_hosts_own_folder_variables_are_read(home, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    _connect("claude-code")
    assert (tmp_path / "elsewhere" / "settings.json").exists()
    assert connection("claude-code") == "connected"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert connection("claude-code") is None


@pytest.mark.parametrize(
    ("environ", "host"),
    [
        ({"CLAUDECODE": "1"}, "claude-code"),
        ({"CODEX_THREAD_ID": "019a7c1e"}, "codex"),
        ({"CODEX_SANDBOX": "seatbelt"}, "codex"),
        ({"CODEX_SANDBOX_NETWORK_DISABLED": "1"}, "codex"),
        ({"CLAUDECODE": "0"}, None),
        ({"CODEX_THREAD_ID": ""}, None),
        ({"TERM": "xterm-256color"}, None),
    ],
)
def test_the_running_host_is_named_by_its_own_variable(environ, host):
    assert running_host(environ) == host


@pytest.mark.parametrize(
    ("header", "recorded"),
    [("claude-code", "claude-code"), ("codex", "codex"), (None, "other"), ("", "other"),
     ("gemini", "other"), ("Claude-Code", "other"), ("other", "other")],
)
def test_a_request_names_a_known_host_or_counts_as_another_app(header, recorded):
    assert caller(header) == recorded
