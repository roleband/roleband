"""The two automated reviewers judge a pull request by the same rules.

CodeRabbit reviews every pull request; Greptile reviews one when asked, from a free
monthly allowance a single automatic run per pull request would spend in days. Each
reads its own file (`.coderabbit.yaml`, `.greptile/`), so a rule added to one and not
the other makes the second review blind to it.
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
