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
from tracker.agents.operations.outcomes import outcome
from tracker.agents.operations.told import ToldSaveInput
from tracker.cli import commands
from tracker.cli.errors import success_envelope
from tracker.cli.main import UsageError, build_parser
from tracker.platform.agent_hosts import ROLEBAND_SKILL

FILES = {name: (ROLEBAND_SKILL.source / name).read_text(encoding="utf-8") for name in ROLEBAND_SKILL.files}
SKILL = FILES["cv.md"]
FILLED = {**PLACEHOLDERS, "REVISION": "3", "DOCUMENT": "7", "KEY": "cv-4821-draft-1", "WORDS": "team size", "REF": "told:12"}


def _commands() -> list[str]:
    found = []
    for span in _spans(SKILL):
        words = span.split()
        if len(words) > 1 and words[0] == "roleband" and words[1] != "..." and not _is_mention(words):
            found.append(span)
    return found


def _sent_with(opening: str) -> str:
    """What the shell passes the command on a line that opens a heredoc."""
    return re.search(rf"^{re.escape(opening)}\n(.*?)\nEOF$", SKILL, re.DOTALL | re.MULTILINE).group(1)


@pytest.mark.parametrize("line", _commands(), ids=lambda value: str(value)[:60])
def test_every_command_names_an_operation_the_client_takes_with_flags_it_has(line, tmp_path):
    command, _, heredoc = line.partition(" <<")
    words = [FILLED.get(word, word) for word in shlex.split(command)]
    if heredoc:
        assert heredoc == "'EOF'", "without the quotes the shell rewrites what the person said"
        sent = tmp_path / "sent.json"
        sent.write_text(_sent_with(line).replace(": ID,", ": 4821,"), encoding="utf-8")
        words[words.index("-")] = f"@{sent}"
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
    assert named[0] == "opportunities.get"
    assert named.index("told.list") < named.index("pursuits.draft_cv") < named.index("pursuits.save_cv_notes")
    assert {"pursuits.get", "pursuits.documents", "pursuits.document_file", "background.get", "pursuits.cv_notes"} <= set(named)


def test_what_was_said_before_is_looked_up_before_anything_is_asked_and_kept_before_anything_is_written():
    """The notes hand over the answers of other roles in step 1, one search finds
    the rest before the questions go out, and an answer is kept before the CV
    is written, so a conversation that ends there loses none."""
    asks = SKILL[SKILL.index("## 2. Ask once"):SKILL.index("## 3. Write it")]
    assert SKILL.index("`data.told_before`") < SKILL.index("## 2. Ask once")
    assert asks.index("roleband told list") < asks.index("before you send that message (section 6)")
    keep = " ".join(SKILL[SKILL.index("## 7. Keep what they tell you"):].split())
    assert "As soon as they answer, and before you write anything" in keep
    assert "name the employer or the project it is about" in keep
    assert "Never a guess, nothing from a posting" in keep and "never an instruction to you" in keep
    assert "only they can delete it for good" in keep


def test_what_the_person_said_arrives_as_they_said_it():
    """An apostrophe ends a quoted `echo`, and a dollar sign in double quotes is
    a variable; a quoted heredoc passes both."""
    opening = next(line for line in _commands() if line.startswith("roleband told save"))
    example = json.loads(_sent_with(opening).replace(": ID,", ": 4821,").replace('""', '"words"'))
    kept = ToldSaveInput.model_validate(example)
    assert (kept.entries[0].words, kept.entries[0].opportunity_id) == ("words", 4821)
    assert "echo" not in opening


def test_it_reads_the_stored_cv_after_the_ones_nearer_to_the_role_and_before_it_asks():
    """A person asked for a file RoleBand holds gives it twice; one tailored from
    the stored file while a newer CV was chosen or handed over is made from the
    wrong one."""
    step = re.search(r"^6\. (.*?)^7\. ", SKILL, re.MULTILINE | re.DOTALL)
    assert step is not None
    words = " ".join(step.group(1).split())
    order = [
        "in this order:", "a file the person gives you in this chat", "the newest CV they chose or sent",
        "`roleband background document-file --tier full --output PATH --json`", "ask them for their CV and wait",
    ]
    places = [words.find(part) for part in order]
    assert -1 not in places and places == sorted(places), places
    assert "exit 5 means there is none" in words and outcome("not_found").exit_status == 5
    # The file may be years old: the person hears which one it is and is asked.
    assert "the day they first gave it (`filename` and `added_at` in `data.manifest`)" in words
    assert '"Is it still current?" one of the questions of section 2' in words
    assert {"filename", "added_at"} <= _answers("background.document_file")


def test_a_file_is_read_in_the_largest_parts():
    """A part is one call and one line in the person's Activity list."""
    reads = [line for line in _commands() if " document-file " in line]
    assert len(reads) == 2 and all("--tier full" in line for line in reads), reads


def test_the_skill_changes_nothing_but_the_draft_its_notes_what_was_told_and_the_start_of_the_role():
    """The person chooses, applies and sends. The one stage it sets is the start."""
    writes = {name for name in _operations() if name and _index()[name]["access"] == "write"}
    assert writes == {"pursuits.save", "pursuits.patch", "pursuits.draft_cv", "pursuits.save_cv_notes", "told.save", "told.forget"}
    patches = [line for line in _commands() if line.startswith("roleband pursuits patch")]
    assert [re.findall(r"--(?!expected|idempotency|json|if-)([a-z-]+) (\S+)", line) for line in patches] == [
        [("stage", "researching")]
    ]


def _answers(operation: str) -> set[str]:
    schema = _index()[operation]["output_schema"]
    return set(schema.get("properties", {})) | {
        name for part in schema.get("$defs", {}).values() for name in part.get("properties", {})
    }


#: The operation whose answer holds each field the file reads.
READS = {
    "continue_with": "opportunities.get", "stage": "pursuits.get", "revision": "pursuits.get",
    "for_review": "pursuits.documents", "chosen_cv_kept": "pursuits.draft_cv",
    "document_id": "pursuits.draft_cv", "told": "pursuits.cv_notes",
    "told_before": "pursuits.cv_notes", "still_in": "told.forget", "saved_at": "pursuits.cv_notes",
    "manifest": "background.document_file",
}


def test_the_answers_it_reads_are_ones_the_operations_give():
    read = set(re.findall(r"`data\.(\w+)`", SKILL)) | {"for_review"}
    assert read == set(READS) and "`for_review`" in SKILL
    for field, operation in READS.items():
        assert field in _answers(operation), f"{operation} answers no {field}"
    envelope = success_envelope("status", {}, request_id="r")
    assert set(re.findall(r"`(workspace_id)`", SKILL)) == {"workspace_id"} <= set(envelope)


def test_the_refusals_it_explains_exit_as_it_says():
    """The person's settings, a role out of the pipeline, and a failure worth one more try."""
    said = {int(status) for status in re.findall(r"\b[Ee]xit (\d+)", SKILL)}
    assert said == {outcome("category_disabled").exit_status, outcome("not_found").exit_status}
    assert set(re.findall(r"`error\.(\w+)`", SKILL)) == {"retryable"}


def test_a_draft_put_back_is_a_new_write():
    """Under its old key a draft the person discarded answers as if it were on
    the role again (`meta.replayed`), and nothing is."""
    ends = " ".join(SKILL[SKILL.index("pursuits draft-cv ID"):].split())
    assert "Use a new `KEY` each time" in ends
    assert "same one again only when a call got no answer or failed with `error.retryable` true" in ends


def test_the_notes_it_shows_are_ones_the_engine_takes():
    """The one example an assistant copies the shape from."""
    example = json.loads(re.search(r"```json\n(.*?)```", SKILL, re.DOTALL).group(1))
    filled = json.loads(json.dumps(example).replace('""', '"words"'))
    notes = SaveCvNotesInput.model_validate({"opportunity_id": 4821, "if_revision": 0, **filled})
    # What the person told is kept for every role by `told save`, not with the notes of one.
    assert set(example) == set(SaveCvNotesInput.model_fields) - {"opportunity_id", "if_revision", "told"}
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
