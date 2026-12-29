"""The command reference in `docs/cli.md` is what the command takes.

It must equal what `scripts.gen_cli_reference` renders from the command's own
parser, the engine's catalog and the Settings › AI copy, and give every
operation the client ships a command of its own.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from scripts import gen_cli_reference as gen
from tracker.agents.operations.outcomes import OUTCOMES
from tracker.cli import main as cli

#: The document the reference lives in.
REFERENCE = Path(__file__).resolve().parents[2] / "docs" / "cli.md"


def test_the_reference_is_written_into_the_commands_own_document():
    assert gen.OUT == REFERENCE


def _operations() -> list[str]:
    return [entry["operation"] for entry in json.loads(cli.BUNDLE.read_text(encoding="utf-8"))["operations"]]


def test_the_committed_reference_is_the_one_the_command_renders():
    current = gen.OUT.read_text(encoding="utf-8")
    assert gen.document(current, gen.render()) == current, f"run `{gen.COMMAND}`"


def test_every_operation_the_client_ships_has_its_own_command_in_the_reference():
    operations = _operations()
    assert len(operations) == len(set(operations)) > 0
    assert gen.missing_operations(gen.OUT.read_text(encoding="utf-8"), operations) == []


def test_a_reference_without_one_command_is_caught():
    current = gen.OUT.read_text(encoding="utf-8")
    heading = "#### `roleband pursuits patch`\n"
    start = current.index(heading)
    end = current.index("#### ", start + len(heading))
    without = current[:start] + current[end:]
    assert gen.missing_operations(without, _operations()) == ["pursuits.patch"]
    assert gen.document(without, gen.render()) != without, "the render check alone catches it too"


def test_a_reference_naming_an_operation_twice_or_under_another_command_is_caught():
    current = gen.OUT.read_text(encoding="utf-8")
    twice = current.replace("Operation `steps.add`.", "Operation `steps.add`.\nOperation `steps.add`.", 1)
    assert gen.missing_operations(twice, ["steps.add"]) == ["steps.add"]
    renamed = current.replace("#### `roleband steps add`\n", "#### `roleband steps insert`\n", 1)
    assert gen.missing_operations(renamed, ["steps.add"]) == ["steps.add"]
    swapped = (current.replace("Operation `steps.add`.", "Operation `@`.", 1)
               .replace("Operation `steps.done`.", "Operation `steps.add`.", 1)
               .replace("Operation `@`.", "Operation `steps.done`.", 1))
    assert gen.missing_operations(swapped, ["steps.add", "steps.done"]) == ["steps.add", "steps.done"]
    assert gen.missing_operations(current, ["steps.add", "steps.done"]) == []


def test_each_access_label_is_a_message_of_the_settings_copy():
    copy = gen.messages()
    for message in (*gen.CATEGORY_MESSAGES.values(), *gen.GROUP_MESSAGES.values()):
        assert message in copy, f"{message} is not a plain message in {gen.COPY}"
    reference = gen.render()
    assert "**Tuning the radar**" in reference
    assert "| Tracking progress | `offer notes patch`, `pursuits draft-cv`, `pursuits patch`, `pursuits propose`," in reference


def test_the_exit_statuses_are_the_ones_the_help_lists():
    listed = re.search(r"Exit status: (.*?)\.\n", cli.EPILOG, flags=re.DOTALL)
    assert listed is not None
    statuses = {int(status) for status in re.findall(r"(\d+) ", listed.group(1))}
    assert statuses == set(gen.EXIT_MEANINGS)
    assert {result.exit_status for result in OUTCOMES.values()} <= statuses


def test_a_command_says_which_options_it_cannot_run_without():
    reference = gen.render()
    steps = reference.split("#### `roleband steps add`\n", 1)[1].split("#### ", 1)[0]
    assert "roleband steps add OPPORTUNITY_ID --if-revision IF_REVISION --text TEXT [options]" in steps
    assert "- `--text TEXT` (required): " in steps
    assert "- `--due DUE`: " in steps
    export = reference.split("#### `roleband tools export`\n", 1)[1].split("#### ", 1)[0]
    assert "roleband tools export --dialect VALUE [options]" in export
    assert "- `--tier VALUE`: " in export
