"""Finding a short text by a few words, in the languages a person mixes.

Each search names what it must find and, as its negative control, what it must
not: a matcher that answers everything, or only whole English words, fails here.
"""

from __future__ import annotations

import pytest

from tracker.agents import told_search
from tracker.agents.word_match import Text, scores, words_of

SAID = {
    "team": Text("team size, people management How big was the team you led?", "I led twelve engineers at Harrowgate"),
    "team_de": Text("team size, people management, Teamgröße", "Ich habe ein Team von zwölf Leuten geleitet"),
    "team_es": Text("team size, people management, equipos", "Gestioné un equipo de doce personas"),
    "team_zh": Text("team size, people management, 团队规模", "我带过一个十二人的团队"),
    "cpp": Text("programming languages, C++", "Six years of C++ on the trading engine"),
    "sponsor": Text("stakeholders, executives", "I had a C-level sponsor for the migration"),
    "dotnet": Text("programming languages, .NET", "Two services on .NET at Tidewell"),
    "net": Text("pay, net salary", "My net salary is 180,000"),
    "node": Text("programming languages, JavaScript", "The backend ran on Node.js"),
    "visa": Text("work permit, visa", "I need a work permit for the UK"),
    "jose": Text("references, former manager", "José Marín would give me a reference"),
    "version": Text("databases", "We went from PostgreSQL 9.6 to 16"),
}
TEAMS = {"team", "team_de", "team_es", "team_zh"}


def _found(*wordings: str) -> list[str]:
    fits = scores(wordings, list(SAID.values()))
    return [name for _, name in sorted(((fit, name) for fit, name in zip(fits, SAID, strict=True) if fit), reverse=True)]


@pytest.mark.parametrize(("wordings", "first"), (
    (["how many people did you manage"], TEAMS),
    (["direct reports", "team size"], TEAMS),
    (["Teamgröße"], {"team_de"}),
    (["TEAMGROESSE", "teamgrösse"], {"team_de"}),
    (["gestionar equipos"], {"team_es"}),
    (["团队规模"], {"team_zh"}),
    (["带过团队"], {"team_zh"}),
    (["C++"], {"cpp"}),
    ([".NET"], {"dotnet"}),
    (["net salary"], {"net"}),
    (["180000"], {"net"}),
    (["180.000"], {"net"}),
    (["Node"], {"node"}),
    (["visa sponsorship"], {"visa"}),
    (["Jose Marin"], {"jose"}),
    (["postgres 9.6"], {"version"}),
))
def test_what_fits_comes_first(wordings, first):
    assert set(_found(*wordings)[:len(first)]) == first


@pytest.mark.parametrize(("wording", "never"), (
    ("C++", "sponsor"), ("C-level", "cpp"), (".NET", "net"), ("net salary", "dotnet"), ("18", "net"), ("96", "version"),
    ("Java", "node"), ("团队规模", "team"),
))
def test_what_only_looks_alike_is_not_found(wording, never):
    found = _found(wording)
    assert never not in found, found


@pytest.mark.parametrize("wording", ("kubernetes", "机器学习", "how many did you have", "", "...", "?!"))
def test_words_nothing_holds_find_nothing(wording):
    assert _found(wording) == []


def test_the_best_wording_counts_not_how_many_were_given():
    alone, among = _found("visa"), _found("visa", "kubernetes", "terraform")
    assert alone == among == ["visa"]


def test_no_texts_and_no_wordings_are_no_error():
    assert scores(["team"], []) == [] and scores([], [Text("", "I led a team")]) == [0.0]


def test_one_wording_reads_the_same_however_it_is_typed():
    assert words_of("ＴＥＡＭ　Ｓｉｚｅ") == words_of("team size") and words_of("Größe") == words_of("GRÖSSE")


@pytest.mark.parametrize("gap", (" ", "，"))
def test_a_long_sentence_is_cut_between_its_words(gap):
    words = [f"部署{at}" if gap == "，" else f"kubernetes{at}" for at in range(300)]
    parts = told_search.passages(gap.join(words))
    assert len(parts) > 1 and max(map(len, parts)) <= told_search.PASSAGE
    assert [word for part in parts for word in part.strip(gap).split(gap)] == words


def test_a_run_with_no_gap_in_it_loses_nothing():
    run = "x" * (told_search.PASSAGE * 2 + 5)
    parts = told_search.passages(run)
    assert "".join(parts) == run and max(map(len, parts)) <= told_search.PASSAGE


@pytest.mark.parametrize(("asked", "said", "fits"), (
    ("180000", "My net salary is 180 000", True), ("180 000", "My net salary is 180,000", True),
    ("180000", "My net salary is 180\u202f000", True), ("180000", "My net salary is 180\u00a0000", True),
    ("180000", "My net salary is 180'000", True), ("180000", "My net salary is 180\u2019000", True),
    ("1200000", "A budget of 1 200 000 a year", True), ("1,200,000.50", "A budget of 1 200 000.50", True),
    # Two numbers side by side are still found one by one.
    ("300", "We had 12 300 times", True), ("180", "In 2024 180 people joined", True), ("2024", "In 2024 180 people joined", True),
    ("2024180", "In 2024 180 people joined", False), ("311300", "Python 3.11 300 tests", False), ("3.11", "Python 3.11 300 tests", True),
    ("123456", "12 3456 items", False), ("18", "My net salary is 180 000", False),
))
def test_a_number_matches_however_its_thousands_are_marked(asked, said, fits):
    assert bool(scores([asked], [Text("", said), Text("", "I speak Dutch at home")])[0]) is fits


@pytest.mark.parametrize(("words", "text"), (
    ("开发经验", "Java开发五年经验"), ("Java", "Java开发五年经验"), ("Kafka", "我用Kafka做过三个项目"), ("项目", "我用Kafka做过三个项目"),
    ("Python", "Python工程师团队负责人"), ("C++", "用C++写过引擎"), (".NET", "熟悉.NET开发"), ("Kafka", "Kafka를 운영했습니다"),
))
def test_latin_words_inside_unspaced_text_are_words_of_their_own(words, text):
    assert scores([words], [Text("", text), Text("", "I speak Dutch at home")])[0] > 0
