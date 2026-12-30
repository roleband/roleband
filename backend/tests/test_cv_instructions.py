"""The CV part of the `roleband` skill against the engine it drives.

An assistant follows the file while the person waits, and ends by putting a CV
on their role. A command, flag or answer field it names that the engine does not
have stops it with a file nobody receives, so each is resolved here against the
client's bundled index. What only the person may do is never among them.
"""

from __future__ import annotations

import json
import re
import shlex

import pytest

from tests.test_top_picks_skill import PLACEHOLDERS, _index, _is_mention, _operation_of, _spans
from tracker.agents.operations.cv_notes import SaveCvNotesInput
from tracker.cli import commands
from tracker.cli.main import UsageError, build_parser
from tracker.platform.agent_hosts import ROLEBAND_SKILL

FILES = {name: (ROLEBAND_SKILL.source / name).read_text(encoding="utf-8") for name in ROLEBAND_SKILL.files}
SKILL = FILES["cv.md"]
FILLED = {**PLACEHOLDERS, "REVISION": "3", "DOCUMENT": "7", "KEY": "cv-4821-draft-1"}


def _commands() -> list[str]:
    found = []
    for span in _spans(SKILL):
        words = span.split()
        if len(words) > 1 and words[0] == "roleband" and words[1] != "..." and not _is_mention(words):
            found.append(span)
    return found


@pytest.mark.parametrize("line", _commands(), ids=lambda value: str(value)[:60])
def test_every_command_names_an_operation_the_client_takes_with_flags_it_has(line, tmp_path):
    words = [FILLED.get(word, word) for word in shlex.split(line)]
    if "--file" in words:
        cv = tmp_path / "cv.pdf"
        cv.write_bytes(b"%PDF-1.4 a CV")
        words[words.index("PATH")] = str(cv)
    if "@FILE" in words:
        notes = tmp_path / "notes.json"
        notes.write_text(re.search(r"```json\n(.*?)```", SKILL, re.DOTALL).group(1), encoding="utf-8")
        words[words.index("@FILE")] = f"@{notes}"
    try:
        args = build_parser().parse_args(words[1:])
    except UsageError as error:
        pytest.fail(f"{line}: {error}")
    generated = getattr(args, "generated", None)
    assert generated is not None, f"{line} names no operation of the index"
    schema = _index()[generated.operation]["input_schema"]
    assert set(schema.get("required", [])) <= set(commands.payload(generated, args)), line
    if generated.keyed:
        assert args.idempotency_key, f"{line} is a write and names no --idempotency-key"
    if generated.access == "write":
        assert any(value for key, value in vars(args).items() if key.endswith("expected_workspace")), line


def _operations() -> list[str | None]:
    named = []
    for line in _commands():
        words = [word for word in line.split()[1:] if re.fullmatch(r"[a-z][a-z-]*", word)]
        named.append(next(filter(None, (_operation_of(words[:cut]) for cut in range(len(words), 0, -1))), None))
    return named


def test_the_skill_reads_the_role_and_the_person_before_it_writes_and_ends_on_the_draft_and_its_notes():
    named = _operations()
    assert named[0] == "opportunities.get" and named[-2:] == ["pursuits.draft_cv", "pursuits.save_cv_notes"]
    assert {"pursuits.get", "pursuits.documents", "pursuits.document_file", "background.get", "pursuits.cv_notes"} <= set(named)


def test_the_skill_changes_nothing_but_the_draft_its_notes_and_the_start_of_the_role():
    """The person chooses, applies and sends. The one stage it sets is the start."""
    writes = {name for name in _operations() if name and _index()[name]["access"] == "write"}
    assert writes == {"pursuits.save", "pursuits.patch", "pursuits.draft_cv", "pursuits.save_cv_notes"}
    patches = [line for line in _commands() if line.startswith("roleband pursuits patch")]
    assert [re.findall(r"--(?!expected|idempotency|json|if-)([a-z-]+) (\S+)", line) for line in patches] == [
        [("stage", "researching")]
    ]


def test_the_answers_it_reads_are_ones_the_operations_give():
    documents = _index()["pursuits.documents"]["output_schema"]["properties"]
    assert "`for_review`" in SKILL and "for_review" in documents
    drafted = _index()["pursuits.draft_cv"]["output_schema"]["properties"]
    assert re.findall(r"`data\.(chosen_\w+)`", SKILL) == ["chosen_cv_kept"] and "chosen_cv_kept" in drafted


def test_the_notes_it_shows_are_ones_the_engine_takes():
    """The one example an assistant copies the shape from."""
    example = json.loads(re.search(r"```json\n(.*?)```", SKILL, re.DOTALL).group(1))
    filled = json.loads(json.dumps(example).replace('""', '"words"'))
    notes = SaveCvNotesInput.model_validate({"opportunity_id": 4821, "if_revision": 0, **filled})
    assert set(example) == set(SaveCvNotesInput.model_fields) - {"opportunity_id", "if_revision"}
    assert notes.points[0].standing == "thin"
    answered = _index()["pursuits.cv_notes"]["output_schema"]["properties"]
    assert {"told", "revision"} <= set(answered)
    assert "Never score your own work" in SKILL and "not the chance of an interview" in SKILL


def test_a_person_who_asks_for_a_cv_is_led_to_the_file_and_it_to_the_customs():
    """The sentence the app gives names the `roleband` command, so the skill of
    that name has to say where a CV is explained. It travels in that skill's
    folder: a file new in a version reaches a host connected before, and a
    skill new in one does not."""
    front = FILES["SKILL.md"]
    assert re.search(r"^description: .*\bCV or resume\b", front, re.MULTILINE)
    assert "`cv.md`" in front and "`cv-conventions.md`" in SKILL
    assert f"roleband skill, version {ROLEBAND_SKILL.version}." in front
    assert sorted(ROLEBAND_SKILL.files) == sorted(path.name for path in ROLEBAND_SKILL.source.iterdir())


@pytest.mark.parametrize("name", ("cv.md", "cv-conventions.md"))
def test_no_long_dash_reaches_the_person(name):
    assert "\u2014" not in FILES[name] and "\u2013" not in FILES[name]
