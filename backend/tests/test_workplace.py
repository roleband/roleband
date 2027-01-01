"""Where a job is done, read from the posting's own words (`tracker/workplace.py`).

Each clue has a posting it must read and a look-alike it must leave alone. The
text around every case is ordinary posting prose, because only a posting whose
text reads as English is read at all.
"""

from __future__ import annotations

import pytest

from tracker.schema import WorkplaceType
from tracker.workplace import effective_workplace, reads_as_english, workplace_clues

ABOUT = (
    "We are looking for an engineer to join the team that builds our billing platform. You will work with the "
    "product and design teams, and you are the person who owns the service from the first idea to production."
)
GERMAN = (
    "Wir suchen eine erfahrene Person für unser Team in Berlin. Du arbeitest eng mit dem Produktteam zusammen und "
    "bist verantwortlich für die Entwicklung unserer Plattform, von der ersten Idee bis zum Betrieb."
)
ENGLISH_FOOT = "We are an equal opportunity employer."

REMOTE, HYBRID, ONSITE = WorkplaceType.REMOTE, WorkplaceType.HYBRID, WorkplaceType.ONSITE
UNCLEAR, UNKNOWN = WorkplaceType.UNCLEAR, WorkplaceType.UNKNOWN


def read(line: str = "", *, title: str = "Software Engineer", places: tuple[str, ...] = ("Austin, TX",),
         listed: WorkplaceType = UNKNOWN) -> WorkplaceType:
    return effective_workplace(title, places, f"{ABOUT}\n{line}", listed)


@pytest.mark.parametrize(("line", "answer"), [
    ("#LI-Remote", REMOTE),
    ("#LI-Hybrid", HYBRID),
    ("#LI-Onsite", ONSITE),
    ("Work Location: Remote", REMOTE),
    ("Workplace type: Hybrid", HYBRID),
    ("Location: Austin, TX (On-site)", ONSITE),
    ("This is a fully remote role.", REMOTE),
    ("The position is hybrid and reports to the CTO.", HYBRID),
    ("This role is in-person.", ONSITE),
    ("You will be in the office three days a week.", HYBRID),
    ("We ask everyone to spend 3 days per week in our Austin office.", HYBRID),
    ("We work from the office five days a week.", ONSITE),
    ("You will work on-site, Monday to Friday.", ONSITE),
    ("Location: Chicago, IL (Hybrid, 3 days/week in office)", HYBRID),
])
def test_a_posting_that_says_it_in_words_is_read(line, answer):
    assert read(line) is answer


@pytest.mark.parametrize(("title", "places", "answer"), [
    ("Software Engineer (Remote)", ("Austin, TX",), REMOTE),
    ("Software Engineer - Hybrid", ("Austin, TX",), HYBRID),
    ("Software Engineer", ("Remote - US",), REMOTE),
    ("Software Engineer", ("Berlin", "Hybrid, Munich"), HYBRID),
])
def test_the_title_and_the_places_say_it_too(title, places, answer):
    assert read(title=title, places=places) is answer


@pytest.mark.parametrize("line", [
    "You will lead remote teams across four countries.",
    "Experience with hybrid cloud and hybrid search is a plus.",
    "Our offices have an on-site gym and free lunch.",
    "This is not a remote role.",
    "This role is a hybrid between sales and support.",
    "Parking is covered 4 days a week at the office.",
    "The interview takes 2 days at our office.",
    "You may work abroad for three weeks a year, away from the office.",
    "We raised $4.5 million for the new office.",
])
def test_words_about_something_else_say_nothing(line):
    assert read(line) is UNKNOWN
    assert read(line, listed=ONSITE) is ONSITE, "the careers site's field stands"


def test_a_city_alone_never_decides():
    assert read(places=("San Francisco, CA",)) is UNKNOWN


def test_the_postings_words_beat_the_careers_sites_field():
    assert read("You will be in the office three days a week.", listed=REMOTE) is HYBRID


def test_clues_that_contradict_each_other_are_unclear_whatever_the_field_says():
    line = "You will be in the office three days a week."
    assert read(line, places=("Remote - US",)) is UNCLEAR
    assert read(line, places=("Remote - US",), listed=REMOTE) is UNCLEAR
    assert set(workplace_clues("Engineer", ("Remote - US",), f"{ABOUT}\n{line}")) == {"place", "days"}


@pytest.mark.parametrize("line", [
    "This role will be in-office on a hybrid schedule, 3 days per week.",
    "This role is onsite four days per week.",
    "#LI-Onsite\nOur staff is expected to be in the office at least three times a week.",
])
def test_on_site_for_some_days_is_hybrid_and_no_contradiction(line):
    assert read(line) is HYBRID


def test_on_site_all_week_against_a_hybrid_tag_is_still_unclear():
    assert read("This role is onsite.\n#LI-Hybrid") is UNCLEAR
    assert read("We work from the office five days a week.\n#LI-Hybrid") is UNCLEAR


def test_clues_that_agree_are_one_answer():
    assert read("This is a fully remote role.\n#LI-Remote", places=("Remote - US",)) is REMOTE


@pytest.mark.parametrize("foot", ["", ENGLISH_FOOT])
def test_a_posting_in_another_language_keeps_the_careers_sites_field(foot):
    text = f"{GERMAN}\n#LI-Remote\n{foot}"
    assert not reads_as_english(text)
    assert effective_workplace("Entwickler (Remote)", ("Berlin",), text, HYBRID) is HYBRID
    # The same clue in an English posting is read.
    assert read("#LI-Remote", listed=HYBRID) is REMOTE


@pytest.mark.parametrize("text", [None, "", "12345"])
def test_a_posting_with_no_text_keeps_the_careers_sites_field(text):
    assert effective_workplace("Engineer (Remote)", ("Remote - US",), text, UNKNOWN) is UNKNOWN
    assert effective_workplace("Engineer (Remote)", None, text, None) is UNKNOWN


@pytest.mark.parametrize(("line", "places", "answer"), [
    pytest.param("Interviews:\n2. Video call\n3. Onsite (1 day) in San Francisco", ("Austin, TX",), UNKNOWN,
                 id="an interview step under a label"),
    pytest.param("This is a hybrid role spanning growth marketing, strategy and operations.", ("Austin, TX",), UNKNOWN,
                 id="a role of mixed duties"),
    pytest.param("Location: Remote or Hybrid", ("Austin, TX",), UNCLEAR, id="a label with a choice of two"),
    pytest.param("This role is onsite four days per week and requires travel about 5 times per year.",
                 ("Austin, TX",), HYBRID, id="office days in a sentence that also counts trips"),
    pytest.param("You will visit patients in their homes every day.", ("US Remote",), ONSITE,
                 id="a place the employer calls remote"),
])
@pytest.mark.xfail(strict=True, reason="a known mistake: the phrases that would catch it read other postings wrong")
def test_known_mistakes(line, places, answer):
    assert read(line, places=places) is answer
