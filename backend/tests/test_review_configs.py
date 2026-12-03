"""The automated reviewers judge a pull request by the same rules.

CodeRabbit reviews every pull request; cubic and Greptile review one only when asked,
from free allowances an automatic run per pull request would spend in days. Each reads
its own file (`.coderabbit.yaml`, `cubic.yaml`, `.greptile/`), so a rule added to one
and not the others makes their reviews blind to it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]


def _coderabbit() -> dict:
    return yaml.safe_load((REPO / ".coderabbit.yaml").read_text(encoding="utf-8"))


def _greptile() -> dict:
    return json.loads((REPO / ".greptile" / "config.json").read_text(encoding="utf-8"))


def _cubic() -> dict:
    return yaml.safe_load((REPO / "cubic.yaml").read_text(encoding="utf-8"))


def expand(pattern: str) -> set[str]:
    """A glob with `{a,b}` alternatives, as the plain globs it stands for."""
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        return {pattern}
    head, tail = pattern[: match.start()], pattern[match.end() :]
    return set().union(*(expand(head + part + tail) for part in match.group(1).split(",")))


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def missing_scopes(coderabbit: dict, greptile: dict) -> list[str]:
    """CodeRabbit path instructions with no Greptile rule scoped to exactly the same paths."""
    scopes = [set(rule.get("scope", [])) for rule in greptile["rules"]]
    return [
        entry["path"]
        for entry in coderabbit["reviews"]["path_instructions"]
        if expand(entry["path"]) not in scopes
    ]


def missing_checks(coderabbit: dict, greptile: dict) -> list[str]:
    """CodeRabbit custom checks with no Greptile rule of the same name."""
    ids = {rule.get("id") for rule in greptile["rules"]}
    checks = coderabbit["reviews"]["pre_merge_checks"]["custom_checks"]
    return [check["name"] for check in checks if slug(check["name"]) not in ids]


def unmatched_rules(coderabbit: dict, greptile: dict) -> list[str]:
    """Greptile rules CodeRabbit has no counterpart for.

    A scoped rule answers a path instruction with the same paths; a rule with no scope
    answers a custom check of the same name.
    """
    reviews = coderabbit["reviews"]
    paths = [expand(entry["path"]) for entry in reviews["path_instructions"]]
    checks = {slug(check["name"]) for check in reviews["pre_merge_checks"]["custom_checks"]}
    return [
        rule.get("id", rule["rule"])
        for rule in greptile["rules"]
        if (set(rule["scope"]) not in paths if rule.get("scope") else rule.get("id") not in checks)
    ]


def _words(text: str) -> str:
    return " ".join(text.split())


def cubic_path_rules(instructions: str) -> dict[str, str]:
    """The `- `glob`: text` items of cubic's instructions, by glob.

    cubic runs at most five custom agents per repository, and those are the merge
    checks, so the path rules are items of its free-form instructions.
    """
    items = re.split(r"^- `([^`]+)`:", instructions, flags=re.MULTILINE)
    return {glob: _words(text) for glob, text in zip(items[1::2], items[2::2], strict=True)}


def path_rule_drift(coderabbit: dict, cubic: dict) -> list[str]:
    """Globs whose rule is not word for word the same in both, or is in one only."""
    ours = cubic_path_rules(cubic["reviews"]["custom_instructions"])
    theirs = {
        entry["path"]: _words(entry["instructions"])
        for entry in coderabbit["reviews"]["path_instructions"]
    }
    return sorted(
        glob for glob in ours.keys() | theirs.keys() if ours.get(glob) != theirs.get(glob)
    )


def check_drift(coderabbit: dict, cubic: dict) -> list[str]:
    """Merge checks not word for word the same in both, or in one only."""
    ours = {rule["name"]: _words(rule["description"]) for rule in cubic["reviews"]["custom_rules"]}
    theirs = {
        check["name"]: _words(check["instructions"])
        for check in coderabbit["reviews"]["pre_merge_checks"]["custom_checks"]
    }
    return sorted(
        name for name in ours.keys() | theirs.keys() if ours.get(name) != theirs.get(name)
    )


def test_cubic_has_every_path_rule_word_for_word():
    assert path_rule_drift(_coderabbit(), _cubic()) == []


def test_cubic_has_every_merge_check_word_for_word():
    assert check_drift(_coderabbit(), _cubic()) == []


def test_a_rule_changed_added_or_dropped_on_one_side_is_caught():
    coderabbit, cubic = _coderabbit(), _cubic()
    entries = coderabbit["reviews"]["path_instructions"]
    launcher = next(entry for entry in entries if entry["path"] == "launcher/**")
    launcher["instructions"] += " Ask for a screenshot."
    coderabbit["reviews"]["path_instructions"] = [
        entry for entry in entries if entry["path"] != ".github/workflows/**"
    ]
    cubic["reviews"]["custom_instructions"] += "- `sdk/**`: Keep the SDK small.\n"
    assert path_rule_drift(coderabbit, cubic) == [".github/workflows/**", "launcher/**", "sdk/**"]

    cubic["reviews"]["custom_rules"].pop()
    cubic["reviews"]["custom_rules"][0]["description"] = "Pass always."
    assert check_drift(coderabbit, cubic) == [
        "Not mergeable by rule",
        "Test that fails without the change",
    ]


def test_cubic_keeps_within_its_agent_and_length_limits():
    # Agents past the fifth do not run, and each reads only its first 10,000 characters.
    rules = _cubic()["reviews"]["custom_rules"]
    assert len(rules) <= 5
    assert all(len(rule["description"]) < 10_000 and "file_paths" not in rule for rule in rules)


def test_cubic_reviews_only_when_asked_and_never_an_ultrareview():
    reviews = _cubic()["reviews"]
    assert reviews["enabled"] is False
    assert reviews["incremental_commits"] is False
    assert reviews["check_drafts"] is False
    # An ultrareview spends three reviews' worth, and can be asked for by anyone who
    # can comment.
    assert reviews["ultrareview"] == "disabled"
    assert reviews["auto_ultrareview"] == "disabled"


def test_cubic_writes_nothing_to_the_pull_request_but_comments():
    config = _cubic()
    assert config["reviews"]["auto_approve"] == "disabled"
    assert config["reviews"]["auto_approve_behavior"] == "disabled"
    assert config["pr_descriptions"] == {"generate": False, "cubic_review_link": False}
    # Unquoted, YAML reads `off` as false, which is not one of cubic's values.
    assert config["issues"] == {
        "fix_with_cubic_buttons": False,
        "pr_comment_fixes": False,
        "auto_fix": "off",
    }


def test_cubic_skips_the_same_generated_files():
    skipped = {
        path[1:] for path in _coderabbit()["reviews"]["path_filters"] if path.startswith("!")
    }
    assert set(_cubic()["reviews"]["ignore"]["files"]) == skipped


def test_every_path_instruction_has_a_greptile_rule_with_the_same_scope():
    assert missing_scopes(_coderabbit(), _greptile()) == []


def test_every_custom_check_has_a_greptile_rule():
    assert missing_checks(_coderabbit(), _greptile()) == []


def test_every_greptile_rule_has_a_coderabbit_counterpart():
    assert unmatched_rules(_coderabbit(), _greptile()) == []


def test_a_rule_added_only_to_greptile_is_caught():
    greptile = _greptile()
    greptile["rules"].append({"id": "sdk-rules", "rule": "x", "scope": ["sdk/**"]})
    greptile["rules"].append({"id": "licence-header", "rule": "x"})
    assert unmatched_rules(_coderabbit(), greptile) == ["sdk-rules", "licence-header"]


def test_a_coderabbit_instruction_removed_while_its_greptile_rule_stays_is_caught():
    coderabbit = _coderabbit()
    coderabbit["reviews"]["path_instructions"] = [
        entry
        for entry in coderabbit["reviews"]["path_instructions"]
        if entry["path"] != "launcher/**"
    ]
    checks = coderabbit["reviews"]["pre_merge_checks"]["custom_checks"]
    coderabbit["reviews"]["pre_merge_checks"]["custom_checks"] = [
        check for check in checks if check["name"] != "Data safety"
    ]
    assert unmatched_rules(coderabbit, _greptile()) == ["launcher-rules", "data-safety"]


def test_a_path_instruction_added_only_to_coderabbit_is_caught():
    coderabbit = _coderabbit()
    coderabbit["reviews"]["path_instructions"].append({"path": "sdk/**", "instructions": "x"})
    coderabbit["reviews"]["path_instructions"].append(
        {"path": "{backend/**,sdk/**}", "instructions": "x"}
    )
    assert missing_scopes(coderabbit, _greptile()) == ["sdk/**", "{backend/**,sdk/**}"]


def test_a_custom_check_added_only_to_coderabbit_is_caught():
    coderabbit = _coderabbit()
    coderabbit["reviews"]["pre_merge_checks"]["custom_checks"].append({"name": "Licence header"})
    assert missing_checks(coderabbit, _greptile()) == ["Licence header"]


def test_both_skip_the_same_generated_files():
    skipped = {
        path[1:] for path in _coderabbit()["reviews"]["path_filters"] if path.startswith("!")
    }
    ignored = set(_greptile()["ignorePatterns"].splitlines())
    assert skipped and ignored == skipped


def test_greptile_reviews_only_when_asked_and_at_the_cheapest_tier():
    # An automatic review per pull request, or a tier that costs 3 or 10 credits,
    # would spend the free allowance in days.
    config = _greptile()
    assert config["autoReview"] == []
    assert config["effort"] == "base"
    assert "triggerOnDrafts" not in config or config["triggerOnDrafts"] is False


def test_greptile_writes_nothing_to_the_pull_request_itself():
    config = _greptile()
    assert config["shouldUpdateDescription"] is False
    assert config["fixWithAI"] is False
    assert "autoApprove" not in config


def test_every_file_greptile_reads_for_context_exists():
    files = json.loads((REPO / ".greptile" / "files.json").read_text(encoding="utf-8"))["files"]
    assert files
    assert [entry["path"] for entry in files if not (REPO / entry["path"]).is_file()] == []


def test_expand_splits_each_alternative():
    assert expand("backend/{requirements*.txt,constraints/**}") == {
        "backend/requirements*.txt",
        "backend/constraints/**",
    }
    assert expand("{a,b}/{c,d}") == {"a/c", "a/d", "b/c", "b/d"}
    assert expand("launcher/**") == {"launcher/**"}
