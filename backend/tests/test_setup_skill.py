"""The `roleband-setup` skill against the engine it drives, and its hand-over
to `roleband-top-picks`.

An assistant follows the file with the person waiting in the chat: a command,
flag, value or code it names that the engine does not have stops first setup
in front of them. So every name in it is resolved here against the client's
bundled index and the engine's own types. The person waits through every
call the assistant makes, so the file holds every value first setup sends and
sends the assistant nowhere else first; the lists it holds are checked here
against the engine's. The questions it shares with top picks are top picks'
own words.
"""

from __future__ import annotations

import io
import json
import re
import shlex
import typing
from pathlib import Path

import pytest

from tests.test_top_picks_skill import (
    _NOT_THE_VOICE,
    ENVELOPE,
    PLACEHOLDERS,
    WRITTEN,
    _index,
    _is_mention,
    _message,
    _operation_of,
    _piped,
    _section,
    _spans,
    _walk,
)
from tracker.agents.operations.descriptor import ActionGroup
from tracker.agents.operations.first_setup import State
from tracker.agents.operations.outcomes import OUTCOMES
from tracker.agents.operations.picks import KnownFromFirstSetup
from tracker.cli import commands
from tracker.cli.main import _REFRESHES_SKILLS, UsageError, build_parser
from tracker.enrich.track import classify_track
from tracker.levels import LEVELS
from tracker.platform.agent_hosts import SETUP_SKILL, SKILLS, TOP_PICKS_SKILL
from tracker.scope.first_setup import ANSWERS, CompanySet, SaidAbout
from tracker.taxonomy.domains import DOMAIN_GROUPS
from tracker.taxonomy.role_rows import named_pairs
from tracker.taxonomy.roles import ROLE_GROUPS, classify_role
from tracker.taxonomy.tracks import TRACKS

SKILL = (SETUP_SKILL.source / "SKILL.md").read_text(encoding="utf-8")
TOP_PICKS_SETUP = (TOP_PICKS_SKILL.source / "setup.md").read_text(encoding="utf-8")
#: Stand-ins this file uses beside the ones top picks' files use.
FILLED = {
    **PLACEHOLDERS, "VALUE": "management", "TEXT": "By following them, you agree.", "NAME": "Monzo",
    "REVISION": "3f2a9c1d0b7e4a65",
}


def _filled(line: str) -> list[str]:
    return [FILLED.get(word, word) for word in shlex.split(line) if word != "..."]


def _commands() -> list[tuple[str, str | None]]:
    """Every `roleband ...` command the file shows, as (command line, the JSON
    piped into it)."""
    found = []
    for span in _spans(SKILL):
        piped = None
        line = span
        if " | roleband " in span:
            echo, line = span.split(" | ", 1)
            piped = shlex.split(echo)[1]
        words = line.split()
        if len(words) > 1 and words[0] == "roleband" and words[1] != "..." and not _is_mention(words):
            found.append((line, piped))
    return found


def _operations_named() -> set[str]:
    named = set()
    for line, _ in _commands():
        words = [word for word in _filled(line)[1:] if not word.startswith("-")]
        named |= {_operation_of(words[:cut]) for cut in range(1, len(words) + 1)}
    return {name for name in named if name in _index()}


def test_the_file_shows_the_setup_commands():
    lines = {line.split(" --")[0] for line, _ in _commands()}
    for expected in ("roleband radar status", "roleband radar draft patch", "roleband radar start",
                     "roleband background set", "roleband background add-document", "roleband vocabulary list",
                     "roleband picks status"):
        assert expected in lines, expected


@pytest.mark.parametrize(("line", "piped"), _commands(), ids=lambda value: str(value)[:60])
def test_every_command_names_an_operation_the_client_takes_with_flags_it_has(line, piped, tmp_path):
    """A command that names no operation, a flag the operation lacks, a piped
    field outside its input, or a write without its workspace fails here."""
    words = _filled(line)
    if "PATH" in words:
        cv = tmp_path / "cv.pdf"
        cv.write_bytes(b"%PDF-1.4 a CV")
        words[words.index("PATH")] = str(cv)
    try:
        args = build_parser().parse_args(words[1:])
    except UsageError as error:
        pytest.fail(f"{line}: {error}")
    generated = getattr(args, "generated", None)
    assert generated is not None, f"{line} names no operation of the index"
    schema = _index()[generated.operation]["input_schema"]
    data = _piped(piped) if piped is not None else None
    if data is not None:
        assert set(data) <= set(schema["properties"]), (line, sorted(set(data) - set(schema["properties"])))
    if "..." in line:
        return
    stdin = io.StringIO(json.dumps(data)) if data is not None else None
    sent = commands.payload(generated, args, stdin=stdin)
    assert set(schema.get("required", [])) <= set(sent), line
    if generated.keyed and "--dry-run" not in words:
        # A dry run saves nothing, so it has nothing to send twice.
        assert args.idempotency_key, f"{line} is a write and names no --idempotency-key"
    if generated.access == "write":
        assert any(value for key, value in vars(args).items() if key.endswith("expected_workspace")), \
            f"{line} is a write without its expected workspace"


def _flags_of(operation: str) -> set[str]:
    words = list(commands.words_of(operation))
    try:
        build_parser().parse_args([*words, "--help"])
    except SystemExit:
        pass
    parser = build_parser()
    actions = []
    for action in parser._actions:  # the generated subcommand parsers hang off the root
        actions.append(action)
    subparser = parser
    for word in words:
        choices = next(action.choices for action in subparser._actions if getattr(action, "choices", None)
                       and isinstance(action.choices, dict) and word in action.choices)
        subparser = choices[word]
    return {option for action in subparser._actions for option in action.option_strings}


def test_the_reading_the_file_shows_is_one_background_set_takes():
    """The reading's shape is shown, not only its field names: a `current`
    given as a sentence, or a field the reading lacks, is refused."""
    from tracker.agents.operations.background import BackgroundSetInput

    shown = [_piped(piped) for line, piped in _commands() if line.startswith("roleband background set") and piped]
    assert shown and all(data["reading"] for data in shown)
    for data in shown:
        BackgroundSetInput.model_validate(data)
    # Both kinds of `years` are shown: the reading's a number, a role's a span in words.
    assert any(data["reading"].get("history") and "years" in data["reading"] for data in shown)
    with pytest.raises(ValueError):
        BackgroundSetInput.model_validate({"reading": {"history": [{"title": "Engineer", "years": 3}]},
                                           "source": "spoken"})
    with pytest.raises(ValueError):
        BackgroundSetInput.model_validate({"reading": {"current": "Senior Data Engineer"}, "source": "spoken"})
    with pytest.raises(ValueError):
        BackgroundSetInput.model_validate({"reading": {"current": {"title": "X", "industry": "Banking"}},
                                           "source": "spoken"})


def test_every_flag_the_saving_table_names_is_one_draft_patch_takes():
    """The table is how an assistant turns what it heard into a save; a flag
    the operation dropped or renamed fails every save that uses it."""
    table = _section(SKILL, "## Saving as you go")
    named = set(re.findall(r"`(--[a-z-]+)", table)) - {"--kind"}
    flags = _flags_of("radar.draft.patch")
    assert {"--track", "--level-now", "--level-aim", "--places", "--work-modes", "--discipline", "--world",
            "--pay-floor-amount", "--companies", "--company-set", "--said", "--said-about"} <= named
    assert named <= flags, sorted(named - flags)
    assert "--clear" in flags and "`--clear`" in SKILL


def test_the_one_lookup_the_file_names_is_for_a_place_name_that_failed():
    """Every other value is in the file's own lists; places are open-ended."""
    kinds = set(re.findall(r"--kind ([a-z_]+)", SKILL))
    accepted = set(_index()["vocabulary.list"]["input_schema"]["properties"]["kind"]["enum"])
    assert kinds == {"location"} <= accepted
    assert "--contains" in _flags_of("vocabulary.list")


def _breadth_faults(skill: str) -> list[str]:
    """Naming a dream company says nothing about the rest of the market, so
    how wide to look is asked with the companies, and each set is a row the
    answer lands on."""
    faults = []
    table = _section(skill, "## Companies")
    if set(re.findall(r"--company-set ([a-z_]+)", table)) != set(typing.get_args(CompanySet)):
        faults.append("the rows are not the engine's sets")
    question = _words(_section(skill, "## The questions"))
    asked = re.search(r'\*\*"Any companies[^"]*"\*\*', question)
    if asked is None or "only at well-known companies, or at every company" not in asked.group(0):
        faults.append("the companies question leaves out how wide to look")
    if "When they already named companies, ask only the second half." not in question:
        faults.append("a person who named companies is never asked how wide")
    return faults


def test_how_wide_to_look_is_asked_with_the_companies_and_lands_on_a_set():
    assert _breadth_faults(SKILL) == []
    narrow = SKILL.replace(
        "And should I look only at\n   well-known companies, or at every company I can read?", "Names are enough.",
    )
    assert narrow != SKILL
    assert _breadth_faults(narrow) == [
        "the companies question leaves out how wide to look",
    ]


def test_the_states_the_file_routes_on_are_every_state_the_engine_answers():
    table = _section(SKILL, "## Where things stand")
    routed = {state for cell in re.findall(r"^\| ([^|]+) \|", table, re.MULTILINE)
              for state in re.findall(r"`([a-z_]+)`", cell)} - {"data"}
    assert routed == set(typing.get_args(State))


def test_each_exit_status_the_file_pairs_with_a_code_is_that_codes():
    rows = re.findall(r"^\| (\d) \| `([a-z_]+)` \|", SKILL, re.MULTILINE)
    sentences = re.findall(r"Exit (\d) with `([a-z_]+)`", SKILL)
    pairs = [(int(status), code) for status, code in rows + sentences]
    assert {code for _, code in pairs} >= {"invalid_input", "setup_finished", "approval_required", "writes_disabled"}
    for status, code in pairs:
        assert OUTCOMES[code].exit_status == status, (status, code)
    assert f"exit {OUTCOMES['setup_finished'].exit_status}, `setup_finished`" in SKILL


#: The `error.details` fields the file reads, which no answer schema lists.
_REFUSAL_DETAILS = ("missing", "unexpected", "names", "agreements", "candidates", "unfiled")

#: Every value the file's lists may name: what `radar.draft.patch` accepts
#: for the closed answers, beside `all`.
_WORK_MODES = frozenset({"onsite", "remote", "hybrid"})
_ENGINE_VALUES = {
    "Tracks": {track.slug for track in TRACKS},
    "Levels": {level.slug for level in LEVELS},
    "Disciplines": {group.slug for group in ROLE_GROUPS},
    "Industries": {group.slug for group in DOMAIN_GROUPS},
}


def _known() -> tuple[dict[str, bool], frozenset[str]]:
    paths: dict[str, bool] = {}
    names: set[str] = set()
    for operation in _operations_named():
        for kind, prefix in (("output_schema", "data"), ("input_schema", "input")):
            schema = _index()[operation][kind]
            _walk(schema, schema.get("$defs", {}), prefix, paths, names)
    names |= {"roleband", "all", *WRITTEN, *OUTCOMES, *ENVELOPE, *typing.get_args(SaidAbout), *_REFUSAL_DETAILS}
    names |= set(typing.get_args(ActionGroup))
    names |= {skill.name for skill in SKILLS}
    names |= _WORK_MODES.union(*_ENGINE_VALUES.values())
    return paths, frozenset(names)


def test_every_data_path_the_file_names_is_in_an_answer():
    paths, _ = _known()
    for span in _spans(SKILL):
        for path in re.findall(r"^(?:data|error)(?:\.[a-z_]+)+$", span):
            if path.startswith("error."):
                assert path.split(".")[1] in ENVELOPE, path
                continue
            assert path in paths, path


def test_every_name_the_file_puts_in_code_is_one_the_engine_has():
    _, names = _known()
    unknown = [span for span in _spans(SKILL)
               if re.fullmatch(r"[a-z][a-z0-9_-]*", span) and span not in names]
    assert unknown == []


def test_the_refusals_the_file_explains_are_the_ones_the_engine_sends():
    """`missing` and `unexpected` are the details `radar start` refuses with,
    and `names` the candidates a shared place name answers."""
    source = (SETUP_SKILL.source.parents[2] / "agents/operations/first_setup.py").read_text(encoding="utf-8")
    for detail in _REFUSAL_DETAILS:
        assert f'"{detail}":' in source, detail
        assert f"`{detail}`" in SKILL or f"error.details.{detail}" in SKILL, detail


# --------------------------------------------------------------------------- #
# Voice
# --------------------------------------------------------------------------- #


def test_no_question_falls_back_into_consultant_or_form_language():
    for phrase in _NOT_THE_VOICE:
        assert phrase not in SKILL.lower(), phrase


def test_the_file_carries_no_em_dash_and_no_step_counter():
    assert "—" not in SKILL
    assert re.search(r"step \d+ of", SKILL, re.IGNORECASE) is None


def _words(text: str) -> str:
    return " ".join(text.split())


def test_the_place_question_is_top_picks_own_word_for_word():
    """Asked here, it is never asked there, so it must be the same question."""
    situation = _words(_section(TOP_PICKS_SETUP, "## `situation`"))
    question = "Would you move for the right job? And does it have to be remote, or are some days in an office fine?"
    assert question in situation
    assert question in _words(SKILL)


def test_the_pay_question_is_top_picks_own_after_its_first_sentence():
    situation = _words(_section(TOP_PICKS_SETUP, "## `situation`"))
    rest = ("Roughly what do you earn now, or what would a new job have to beat? Skip it if you would rather not.")
    assert rest in situation and rest in _words(SKILL)
    first = "To keep out jobs that pay too little I need a number."
    assert first in _words(SKILL) and first not in situation


def test_the_opening_is_a_question_and_the_cv_is_offered_in_passing():
    opening = _words(_section(SKILL, "## The opening"))
    question = re.search(r"\*\*(.+?)\*\*", opening)
    assert question is not None
    assert question.group(1).startswith("What kind of work do you do, and what should the next job be?")
    assert "If you happen to have a CV to hand" in question.group(1)
    assert "never a request" in opening


def test_the_chat_templates_carry_placeholders_and_no_figures():
    blocks = re.findall(r"```\n(.*?)```", SKILL, re.DOTALL)
    assert blocks
    for block in blocks:
        assert "[" in block, block
        assert re.search(r"[$€£¥]\s?\d|\d{3}|\d[kKmM]\b|\d+%", block) is None, block


def test_the_radar_is_approved_before_it_is_started_and_agreements_ride_on_that_yes():
    approve = _words(_section(SKILL, "## The radar to approve"))
    start = _words(_section(SKILL, "## Starting"))
    assert "`data.preview`" in approve and "make no other call" in approve
    assert "--dry-run" not in SKILL
    assert "word for word" in approve
    assert start.startswith("## Starting When the person says yes to the radar they were shown")
    assert "never agree for them" in start


def test_the_offer_hands_over_to_top_picks_in_the_same_chat():
    after = _words(_section(SKILL, "## After the yes"))
    assert "`roleband-top-picks`" in after and "`data.setup.next_step`" in after
    assert "set up my top picks" in after


# --------------------------------------------------------------------------- #
# The skill as installed, and top picks' side of the hand-over
# --------------------------------------------------------------------------- #


def test_the_skill_names_its_folder_and_its_version():
    assert SKILL.startswith(f"---\nname: {SETUP_SKILL.name}\ndescription: ")
    assert f"<!-- {SETUP_SKILL.name} skill, version {SETUP_SKILL.version}." in SKILL
    description = SKILL.split("description: ", 1)[1].split("\n", 1)[0]
    for phrase in ("set up my radar", "in any language", "configura mi radar", "设置我的雷达"):
        assert phrase in description
    assert SETUP_SKILL.source.name == SETUP_SKILL.name


def test_the_message_that_shows_the_reading_says_the_cv_can_be_read_again():
    taken = " ".join(SKILL.split("- **A CV.**")[1].split("## Saving as you go")[0].split())
    order = [
        "Show the reading in at most eight lines", "can read the file again later, to make a CV, while they share "
        "their profile", '"Anything wrong or out of date?"', '`"confirmed": true`',
    ]
    places = [taken.find(part) for part in order]
    assert -1 not in places and places == sorted(places), places


def test_connect_installs_it_beside_the_other_two():
    assert [skill.name for skill in SKILLS] == ["roleband", "roleband-top-picks", "roleband-setup"]


def test_the_first_call_the_skill_makes_keeps_the_installed_skills_current():
    """The skill's own header promises it: an unedited copy is brought up to
    the client's version by the first command it tells the assistant to run."""
    first = _section(SKILL, "## Where things stand")
    assert "`roleband radar status --json` first" in first
    assert "radar.status" in _REFRESHES_SKILLS
    assert "`roleband radar status` keeps it current" in SKILL


def test_the_answers_the_file_saves_cover_every_answer_of_the_draft():
    table = _section(SKILL, "## Saving as you go")
    flags = set(re.findall(r"`--([a-z-]+)", table))
    by_answer = {
        "track": "track", "level": "level-now", "places": "places", "discipline": "discipline",
        "world": "world", "pay_floor": "pay-floor-amount", "companies": "company-set",
    }
    assert set(by_answer) == set(ANSWERS)
    for answer, flag in by_answer.items():
        assert flag in flags, answer


def test_top_picks_has_a_branch_for_a_person_arriving_from_first_setup():
    """Every fact first setup hands over is named where top picks decides not
    to ask it, and the branch comes before the opening speech it skips."""
    opening = _section(TOP_PICKS_SETUP, "## Opening")
    branch = opening.split("### Starting fresh", 1)[0]
    assert "### Arriving from first setup" in branch and "### Starting fresh" in opening
    assert "`data.known.first_setup`" in branch
    for field in KnownFromFirstSetup.model_fields:
        assert f"`{field}`" in branch, field
    assert "skip it, and never ask about their work" in _words(branch)
    assert '"Any you would never join?"' in branch
    assert "Is that a real no, or would the right job change your mind?" in _words(branch)


@pytest.mark.parametrize(("locale", "radar"), [("en", "set up my radar"), ("es", "configura mi radar"), ("zh-Hans", "设置我的雷达")])
def test_the_sentences_first_setup_hands_the_person_carry_a_phrase_the_skill_answers_to(locale, radar):
    """The assistant screen gives one sentence for an assistant not yet
    connected and one for a connected one. Each must hold the words the skill
    is described by in that language, or the assistant never loads it."""
    description = SKILL.split("description: ", 1)[1].split("\n", 1)[0]
    phrases = re.findall(r'"([^"]+)"', description)
    assert radar in phrases, (radar, phrases)
    connected = _message(locale, "profile.ftl", "profile-setup-assistant-sentence-connected")
    assert "RoleBand" in connected and radar in connected, connected
    whole = _message(locale, "profile.ftl", "profile-setup-assistant-sentence")
    # The engine names the command, by its full path on a Mac.
    assert "`{ $command }`" in whole and radar in whole, whole


# --------------------------------------------------------------------------- #
# The conversation as the person hears it. Each rule is a function over the
# file's text, checked on the file and on a plausible way of breaking it.
# --------------------------------------------------------------------------- #

_CV_DEMAND = re.compile(r"\b(share|send|upload|attach|paste|give me|i need) (me )?(your|a) cv\b", re.IGNORECASE)


def _opening_faults(skill: str) -> list[str]:
    """The opening leads with what the person wants next, and a CV comes up
    only after that question, as a shortcut they may take."""
    said = re.findall(r'^"(.*?)(?:"$|$)|\*\*(.+?)\*\*', _section(skill, "## The opening"), re.MULTILINE | re.DOTALL)
    speech = _words(" ".join(part for pair in said for part in pair))
    faults = []
    question = speech.find("What kind of work do you do, and what should the next job be?")
    cv = speech.find("CV")
    if question < 0:
        faults.append("no question about the work and the next job")
    if cv >= 0 and (question < 0 or cv < question):
        faults.append("the CV comes up before the question")
    if _CV_DEMAND.search(_words(skill)):
        faults.append("a CV is asked for")
    return faults


_GATES = ("Only when", "Whatever the answers so far left open", "Once")


def _ungated_questions(skill: str) -> list[str]:
    """Every question first setup asks names when it is asked, so nothing the
    person already said is asked again."""
    items = re.split(r"^\d+\. ", _section(skill, "## The questions"), flags=re.MULTILINE)[1:]
    assert len(items) == 4, items
    return [item.split("\n", 1)[0] for item in items if not _words(item).startswith(_GATES)]


def _started_before_the_yes(skill: str) -> bool:
    """The radar is shown, from the preview, and approved before anything starts it."""
    starts = [match.start() for match in re.finditer(r"`roleband radar start ", skill)]
    shown = skill.find("`data.preview`")
    question = skill.find("**Shall I start the scan?**")
    return not starts or shown < 0 or question < 0 or min(starts) < max(shown, question)


def _offer_faults(skill: str) -> list[str]:
    after = _words(_section(skill, "## After the yes"))
    offer = re.search(r"\*\*(.+?)\*\*", after)
    faults = []
    if "in the same message" not in after:
        faults.append("the offer waits for another message")
    if offer is None or not offer.group(1).endswith("?"):
        faults.append("no offer is put to the person")
    said = re.search(r'"(\*\*.+?)"', after)
    if said is None or "read every new role" not in said.group(1) or "the few that fit" not in said.group(1):
        faults.append("the offer does not say what the person gets")
    elif re.search(r"\b(seconds?|minutes?|mins?|hours?|quick(ly)?|takes)\b", said.group(1), re.I):
        faults.append("the offer leads with what it costs")
    if "`roleband picks status --json`" not in after:
        faults.append("no hand-over to top picks")
    return faults


def _first_setup_faults(top_picks_setup: str) -> list[str]:
    """First setup asks the pay question, where the person would work and
    whether remote, hybrid or on-site; it never asks whether they would move.
    Top picks' branch for a person arriving from it skips exactly what it
    asked: the pay step whole, and only the remote-or-office half of the
    place step, so the move question is still asked."""
    situation = _section(top_picks_setup, "## `situation`")
    branch = _words(_section(top_picks_setup, "## Opening").split("### Starting fresh", 1)[0])

    def number(question: str) -> str:
        item = next(item for item in re.split(r"^(?=\d+\. )", situation, flags=re.MULTILINE) if question in _words(item))
        return item.split(".", 1)[0]

    pay, place = number("Roughly what do you earn now"), number("Would you move for the right job?")
    faults = []
    if f"skip step {pay}" not in branch:
        faults.append("the pay question is asked again")
    if f"skip step {place}" in branch:
        faults.append("the move question is skipped")
    if f"ask step {place} without its remote-or-office half" not in branch:
        faults.append("the remote-or-office question is asked again")
    return faults


def test_the_opening_leads_with_the_next_job_and_offers_a_cv_only_in_passing():
    assert _opening_faults(SKILL) == []
    demanding = SKILL.replace("**What kind of work do you do", "**Please share your CV first. What kind of work do you do")
    assert _opening_faults(demanding) == ["the CV comes up before the question", "a CV is asked for"]


def test_every_question_says_when_it_is_asked_so_nothing_said_is_asked_again():
    assert _ungated_questions(SKILL) == []
    eager = SKILL.replace("4. Only when they have not said how wide to look:\n", "4. Then ask:\n")
    assert eager != SKILL
    assert _ungated_questions(eager) == ["Then ask:"]


def test_what_the_person_said_in_passing_or_saved_is_never_asked():
    stand = _words(_section(SKILL, "## Where things stand"))
    assert "Never ask again what is saved" in stand
    assert "`data.said` holds what the person already said in passing. Never ask it again." in stand
    companies = _words(_section(SKILL, "## Companies"))
    assert companies.startswith("## Companies Names and how wide to look are saved together, from the last question.")


def test_the_radar_is_shown_for_a_yes_before_it_starts():
    assert not _started_before_the_yes(SKILL)
    approve, start = _section(SKILL, "## The radar to approve"), _section(SKILL, "## Starting")
    hasty = SKILL.replace(approve, "").replace(start, start + approve)
    assert _started_before_the_yes(hasty)


def test_top_picks_is_offered_in_the_same_chat():
    assert _offer_faults(SKILL) == []
    after = _section(SKILL, "## After the yes")
    later = SKILL.replace(after, after.replace("Then offer top picks in the same message:", "Then wait. When they come back, offer top picks:"))
    assert _offer_faults(later) == ["the offer waits for another message"]
    timed = SKILL.replace("show you the few that\nfit.", "show you the few that\nfit. About five minutes.")
    assert timed != SKILL
    assert _offer_faults(timed) == ["the offer leads with what it costs"]
    slow = SKILL.replace("show you the few that\nfit.", "show you the few that\nfit. This takes half an hour.")
    assert slow != SKILL
    assert _offer_faults(slow) == ["the offer leads with what it costs"]
    vague = SKILL.replace("I will read every new role and show you the few that\nfit.", "I will help.")
    assert vague != SKILL
    assert _offer_faults(vague) == ["the offer does not say what the person gets"]


def test_top_picks_skips_what_first_setup_asked_and_asks_what_it_did_not():
    assert _first_setup_faults(TOP_PICKS_SETUP) == []
    whole = re.sub(r"ask\s+step\s+4\s+without\s+its\s+remote-or-office\s+half", "skip step 4", TOP_PICKS_SETUP)
    assert whole != TOP_PICKS_SETUP
    assert _first_setup_faults(whole) == ["the move question is skipped", "the remote-or-office question is asked again"]
    renumbered = TOP_PICKS_SETUP.replace("skip step 3", "skip step 5")
    assert _first_setup_faults(renumbered) == ["the pay question is asked again"]


def _place_faults(text: str) -> list[str]:
    """What keeps an assistant from saving the place the person named."""
    saving = _words(_section(text, "## Saving as you go"))
    faults = []
    if "A place goes by the name the person said" not in saving:
        faults.append("places are not sent by name")
    if "Never send a wider place than the one they named" not in saving:
        faults.append("a place may be widened")
    return faults


def test_a_place_is_sent_by_the_persons_name_and_never_widened():
    # The location lookup lists no cities and no unions: an assistant that
    # takes it for the whole list turns "the EU" into all of Europe.
    assert _place_faults(SKILL) == []
    section = _section(SKILL, "## Saving as you go")
    start = section.index("A place goes by the name")
    looser = SKILL.replace(section, section[:start])
    assert _place_faults(looser) == ["places are not sent by name", "a place may be widened"]


def place_examples() -> list[str]:
    """The place names the skill shows as examples of what to send."""
    section = _section(SKILL, "## Saving as you go")
    paragraph = section[section.index("A place goes by the name"):].split("\n\n")[0]
    return re.findall(r'"([^"]+)"', paragraph)


def _value_list_faults(skill: str) -> list[str]:
    """Each list the assistant saves from holds exactly the values the patch
    accepts: one it refuses stalls the chat on a retry, and one missing is a
    value the assistant would have to look up while the person waits."""
    faults = []
    for name, engine in _ENGINE_VALUES.items():
        start = skill.index(f"**{name}")
        listed = set(re.findall(r"`([a-z_]+)`", skill[start:].split("\n\n", 1)[0])) - {"all"}
        faults += [f"{name} lists {value}, which the patch refuses" for value in sorted(listed - engine)]
        faults += [f"{name} leaves out {value}" for value in sorted(engine - listed)]
    row = next(line for line in _section(skill, "## Saving as you go").splitlines() if "`--work-modes`" in line)
    modes = set(re.findall(r"`([a-z]+)`", row.rsplit("|", 2)[1])) - {"all"}
    if modes != _WORK_MODES:
        faults.append(f"the work modes are {sorted(modes)}")
    return faults


def test_the_values_the_file_saves_from_are_every_value_the_patch_accepts():
    assert _value_list_faults(SKILL) == []
    short = re.sub(r"^- `ml_ai_research`.*\n(?:  .*\n)*", "", SKILL, flags=re.MULTILINE)
    assert short != SKILL
    assert _value_list_faults(short) == ["Disciplines leaves out ml_ai_research"]
    invented = SKILL.replace("- `principal` Principal\n", "- `principal` Principal\n- `vp` VP\n")
    assert invented != SKILL
    assert _value_list_faults(invented) == ["Levels lists vp, which the patch refuses"]


#: What sends the assistant away from the person before it saves or asks.
_DETOURS = {
    "reads a top picks file first": re.compile(r"`setup\.md`|`roleband-top-picks` skill before"),
    "runs capabilities or describe": re.compile(r"`roleband (?:capabilities|describe)\b"),
    "looks a value up before saving it": re.compile(r"vocabulary list --kind (?!location)"),
    "finds each company before saving it": re.compile(r"`roleband companies find"),
    "reads the status again after a save": re.compile(r"When `roleband radar status --json` says"),
}


def _detour_faults(skill: str) -> list[str]:
    """Until the radar starts, each answer costs one call: the save. The hand
    over to top picks, after the start, may read its files."""
    before = skill.split("## After the yes", 1)[0]
    faults = [name for name, pattern in _DETOURS.items() if pattern.search(before)]
    calls = _words(_section(skill, "## One call a turn"))
    if "Read nothing else first" not in calls:
        faults.append("other files may be read first")
    if "never run `radar status` after it" not in calls:
        faults.append("the status may be read again after a save")
    return faults


def test_each_answer_costs_one_call_and_nothing_is_read_first():
    assert _detour_faults(SKILL) == []
    talk = _section(SKILL, "## How to talk")
    pointer = SKILL.replace(talk, talk + "Read the \"How to talk\" part of `setup.md` in the `roleband-top-picks` "
                            "skill before your first message.\n\n")
    assert _detour_faults(pointer) == ["reads a top picks file first"]
    lookup = SKILL.replace("Repeat a list flag", "Look each value up first with "
                           "`roleband vocabulary list --kind family --json`. Repeat a list flag")
    assert lookup != SKILL
    assert _detour_faults(lookup) == ["looks a value up before saving it"]
    finder = SKILL.replace("The patch finds each company", "Find each with `roleband companies find --query NAME "
                           "--json` first. The patch finds each company")
    assert finder != SKILL
    assert _detour_faults(finder) == ["finds each company before saving it"]


_READ_BACK = re.compile(r"^(?:saved|got it|so you|you said|noted|added)\b|\byou said\b", re.IGNORECASE)


def _read_back_faults(skill: str) -> list[str]:
    """No line the file gives the assistant to say hands the person their own
    answer back; the radar table at the end is where they check it. The rule's
    own examples of what not to say are excluded."""
    talk = _section(skill, "## How to talk")
    faults = []
    if "Never read their answer back" not in talk:
        faults.append("nothing stops a read-back")
    said = re.findall(r'"([^"\n]+)', skill.replace(talk, ""))
    faults += [f"says back: {line}" for line in said if _READ_BACK.search(line.strip("* "))]
    return faults


def test_the_person_never_reads_their_own_answer_back():
    assert _read_back_faults(SKILL) == []
    saving = _section(SKILL, "## Saving as you go")
    echo = SKILL.replace(saving, saving + 'Then say in one line what you saved: "Saved: [their answer]."\n\n')
    assert _read_back_faults(echo) == ["says back: Saved: [their answer]."]


#: The two follow-ups that get the level when the first answer leaves half of it open.
_LEVEL_HELD = "Is that a senior role, or earlier in your career? Senior, mid-level, or just starting out?"
_LEVEL_AIMED = "What title should your next job have?"


def _level_faults(skill: str) -> list[str]:
    """The level decides which roles reach the Board, so it is asked until both
    halves are known, each follow-up asking only for the missing half; a title
    with no level in it is asked about, never guessed."""
    ask = _words(_section(skill, "## The questions"))
    faults = []
    if _LEVEL_HELD not in ask:
        faults.append("no follow-up for the level they hold")
    if _LEVEL_AIMED not in ask:
        faults.append("no follow-up for the level they aim for")
    if "until both are known, ask only for the half still missing" not in ask:
        faults.append("the level may be left half answered")
    if "never guessed" not in ask:
        faults.append("the level may be guessed")
    return faults


def test_the_level_is_asked_until_both_halves_are_known_and_never_guessed():
    assert _level_faults(SKILL) == []
    ask = _section(SKILL, "## The questions")
    rules = ask[ask.index("   Then, until both are known"):ask.index("2. Whatever")]
    guessing = SKILL.replace(rules, "   A bare title is mid-level; the aim is one step up.\n")
    assert guessing != SKILL
    assert _level_faults(guessing) == [
        "no follow-up for the level they hold", "no follow-up for the level they aim for",
        "the level may be left half answered", "the level may be guessed",
    ]


def _around_the_calls_faults(skill: str) -> list[str]:
    """What the person reads is the question: no note before a call, and
    nothing after the question that explains it or names this file."""
    faults = []
    if "Write nothing before a call" not in _words(_section(skill, "## One call a turn")):
        faults.append("a note may come before a call")
    if "never explain why you ask something" not in _words(_section(skill, "## How to talk")):
        faults.append("a question may be explained")
    if "The message ends with the question. Nothing follows it" not in _words(_section(skill, "## The radar to approve")):
        faults.append("the approval may be followed by a rule or a link")
    if re.search(r"and only then:", skill):
        faults.append("the start reads as a rule to quote")
    return faults


def test_the_person_reads_the_question_and_nothing_about_the_file():
    assert _around_the_calls_faults(SKILL) == []
    approve = _section(SKILL, "## The radar to approve")
    trailing = SKILL.replace(approve, approve.replace("- The message ends with the question.", "- Then"))
    assert trailing != SKILL
    assert _around_the_calls_faults(trailing) == ["the approval may be followed by a rule or a link"]
    quoted = SKILL.replace("When the person says yes to the radar they were shown:", "After a clear yes, and only then:")
    assert _around_the_calls_faults(quoted) == ["the start reads as a rule to quote"]


#: The app's own English names, which the person sees on the Board.
_APP_COPY = Path(__file__).resolve().parents[2] / "dashboard" / "src" / "copy" / "en"


def _app_names() -> dict[str, dict[str, str]]:
    messages: dict[str, str] = {}
    for name in ("vocab.ftl", "taxonomy.ftl"):
        for line in (_APP_COPY / name).read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition(" = ")
            if sep and not key.startswith(("#", " ")):
                messages[key] = value.strip()

    def kind(prefix: str, slugs: typing.Iterable[str]) -> dict[str, str]:
        return {slug: messages[f"{prefix}-{slug.replace('_', '-')}"] for slug in slugs}

    return {
        "Tracks": kind("vocab-track", (track.slug for track in TRACKS)),
        "Levels": kind("taxonomy-band", (level.slug for level in LEVELS)),
        "Disciplines": kind("vocab-role", (group.slug for group in ROLE_GROUPS)),
        "Industries": kind("vocab-domain", (group.slug for group in DOMAIN_GROUPS)),
        "Hints": kind("vocab-domain-hint", (group.slug for group in DOMAIN_GROUPS)),
    }


def _listed(skill: str, name: str) -> dict[str, tuple[str, str]]:
    """Each value of a list, with its name and what follows the name."""
    block = skill[skill.index(f"**{name}"):].split("\n\n", 1)[0].replace("\n  ", " ")
    return {
        match.group(1): (match.group(2).strip(), (match.group(3) or "").strip())
        for match in re.finditer(r"^- `([a-z_]+)` ([^:\n]+)(?::(.*))?$", block, re.MULTILINE)
    }


def _name_faults(skill: str) -> list[str]:
    """The radar the person approves names each value as the app does, so the
    Board they land on reads the same words; a name of the file's own would
    be a second vocabulary for one filter."""
    app = _app_names()
    faults = []
    for name in ("Tracks", "Levels", "Disciplines", "Industries"):
        listed = _listed(skill, name)
        if set(listed) != set(app[name]):
            faults.append(f"{name} names {sorted(listed)}")
        for slug, (said, rest) in listed.items():
            if said != app[name].get(slug):
                faults.append(f"{slug} is {said!r}, the app says {app[name].get(slug)!r}")
            if name == "Industries" and rest != app["Hints"][slug]:
                faults.append(f"{slug} holds {rest!r}, the app says {app['Hints'][slug]!r}")
    return faults


def test_every_value_is_named_as_the_app_names_it():
    assert _name_faults(SKILL) == []
    renamed = SKILL.replace("- `technical` Technical IC:", "- `technical` Hands-on specialist:")
    assert renamed != SKILL
    assert _name_faults(renamed) == ["technical is 'Hands-on specialist', the app says 'Technical IC'"]


def _example_faults(skill: str) -> list[str]:
    """Each title the file gives as an example is filed where the app files
    the postings that carry it. An example filed elsewhere teaches the
    assistant to save a radar that never reads the person's roles."""
    faults = []
    for slug, (_, rest) in _listed(skill, "Disciplines").items():
        titles = re.findall(r'"([^"]+)"', rest)
        if not titles:
            faults.append(f"{slug} has no example")
        faults += [f"{title!r} files under {classify_role(title)}, not {slug}"
                   for title in titles if classify_role(title) != slug]
    for slug, (_, rest) in _listed(skill, "Tracks").items():
        for title in re.findall(r'"([^"]+)"', rest):
            filed = classify_track(title, classify_role(title)).value
            if filed != slug:
                faults.append(f"{title!r} files under {filed}, not {slug}")
    return faults


def test_every_example_title_is_filed_where_the_app_files_it():
    assert _example_faults(SKILL) == []
    # A director of product leads people, and is still a product role.
    misfiled = SKILL.replace('"VP of Engineering", "Head of\n  Sales"', '"VP of Engineering", "Director of\n  Product"')
    assert misfiled != SKILL
    assert _example_faults(misfiled) == ["'Director of Product' files under product_program, not management"]


def _pairing_faults(skill: str) -> list[str]:
    """The line that says which track reads which discipline states the
    patch's rule, so the assistant never saves a pair the patch refuses."""
    said = _words(skill[skill.index("The discipline is never its own question"):].split("\n\n", 1)[0])
    filed = named_pairs()
    reads = {group.slug: {track.slug for track in TRACKS if (track.slug, group.slug) in filed} for group in ROLE_GROUPS}
    listed = list(_listed(skill, "Disciplines"))
    business = set(listed[listed.index("sales_business_development"):listed.index("legal_policy") + 1])
    business -= {"operations_facilities"}
    faults = []
    for family, tracks in reads.items():
        stated = (
            {"product_program"} if family in ("product_management", "technical_program_management", "program_management")
            else {"management"} if family == "engineering_management"
            else {"management", "technical", "business_customer"} if family in business
            else {"management", "technical"}
        )
        if tracks != stated:
            faults.append(f"{family} is read by {sorted(tracks)}, the file says {sorted(stated)}")
    for line in (
        "Product and program disciplines go with `product_program` and Engineering Management with `management`",
        "every other discipline goes with `management` or `technical`",
        "the business ones from Sales to Legal with `business_customer` too",
    ):
        if line not in said:
            faults.append(f"the file no longer says: {line}")
    return faults


def test_the_file_says_which_track_reads_each_discipline_as_the_patch_does():
    assert _pairing_faults(SKILL) == []
    narrowed = SKILL.replace("and the business ones from Sales to Legal with\n`business_customer` too", "and no other")
    assert narrowed != SKILL
    assert "the file no longer says: the business ones from Sales to Legal with `business_customer` too" in _pairing_faults(narrowed)
