"""A title word that is not a rung at one company.

iCapital runs a banking title ladder, published in its own "Job Listing
Level" field: Analyst < Associate < AVP < VP < SVP < Managing Director. Its
"Vice President" is mid-career, and the generic tier reads it as an executive,
which would put its postings on a director-only Board as Director+. The company's
profile masks those phrases, so they state no level until the ladder is
calibrated. "Vice President" anywhere else is still an executive.
"""

from __future__ import annotations

import pytest

from tracker.enrich.level_mapper import is_level_guess, read_level
from tracker.levels.titles import not_rung_pattern
from tracker.schema import LevelBand, LevelBasis, RawJob


def _read(company: str, title: str):
    return read_level(RawJob(company=company, req_id="x", title=title, url=""), None)


@pytest.mark.parametrize("title", [
    "Regulatory & Compliance (UK & EMEA) - Vice President",
    "Sales & Partnerships Europe - Vice President",
    "EMEA Legal Counsel - Assistant Vice President ",
    "Corporate Finance, Strategic Finance - AVP",
    "Head of Japan and Client Solutions, Japan - Senior Vice President",
    "Vice President",
])
def test_a_banking_vice_president_states_no_level(title):
    reading = _read("icapital", title)
    assert (reading.band, reading.basis) == (LevelBand.MID, LevelBasis.NONE)
    # Not stated, so the person's "level not stated" switch decides it.
    assert is_level_guess(title, reading, "icapital")


def test_a_managing_director_is_still_a_director_at_a_bank():
    # "Managing Director" is the only director word here (no Head of, no Chief).
    reading = _read("icapital", "Portfolio Construction - Managing Director")
    assert (reading.band, reading.basis) == (LevelBand.DIRECTOR_PLUS, LevelBasis.GENERIC)


@pytest.mark.parametrize(("company", "title"), [
    ("elastic", "Vice President, Product Management"),
    ("acme", "Senior Vice President, Engineering"),
    ("okta", "VP, Security Engineering"),
])
def test_a_vice_president_elsewhere_is_still_an_executive(company, title):
    assert not_rung_pattern(company) is None
    assert _read(company, title).band is LevelBand.DIRECTOR_PLUS


@pytest.mark.parametrize(("title", "band"), [
    # The rung is the assisted person's, or one the role may reach.
    ("Senior Executive Assistant to SVP of Product (SASE)", LevelBand.SENIOR),
    ("Executive Assistant to CEO and VP of Sales", LevelBand.MID),
    ("Executive Assistant to VPs", LevelBand.MID),
    ("Executive Assistant to a Senior Vice President", LevelBand.MID),
    ("Executive Assistant (to VP of Sales)", LevelBand.MID),
    ("Administrative Assistant for the VP of Sales", LevelBand.MID),
    ("Senior Executive Assistant to two VPs", LevelBand.SENIOR),
    ("Personal Assistants to Directors", LevelBand.MID),
    ("Administrative Assistant for Operations (Senior)", LevelBand.SENIOR),
    ("Recruiter (Path to Head of Talent)", LevelBand.MID),
    # A bracket after the assisted person is about them, unless it is a plain rank.
    ("Executive Assistant to the CTO (Chief Technology Officer)", LevelBand.MID),
    ("Executive Assistant to the SVP (Senior Vice President)", LevelBand.MID),
    ("Executive Assistant to the CFO (Head of Finance)", LevelBand.MID),
    ("Chief of Staff to the CTO (VP Engineering)", LevelBand.MID),
    ("Administrative Assistant to the Vice President (Principal Gifts)", LevelBand.MID),
    # The controls: a rung that is the role's own.
    ("Assistant Vice President, Operations", LevelBand.DIRECTOR_PLUS),
    ("VP of Product", LevelBand.DIRECTOR_PLUS),
    ("Assistant to Senior Consultant - Tax", LevelBand.SENIOR),
    ("Director, Path Planning", LevelBand.DIRECTOR_PLUS),
])
def test_another_persons_rung_is_not_the_roles(title, band):
    assert _read("acme", title).band is band


@pytest.mark.parametrize("title", [
    "Executive Assistant to CEO - Supervising Associate",
    "Assistant to the Partner - Supervising Associate",
])
def test_a_firms_rank_in_its_own_segment_reads_past_another_persons_rung(title):
    """EY appends its grade after the role, so only the reporting clause is masked."""
    reading = _read("ey", title)
    assert (reading.band, reading.basis) == (LevelBand.MID, LevelBasis.COMPANY)
    assert reading.band is _read("ey", "Supervising Associate").band


def test_a_rung_word_beside_the_masked_phrase_still_reads():
    # Only the declared phrase is masked: the rest of the title keeps its words.
    reading = _read("icapital", "Senior Software Engineer - Vice President")
    assert (reading.band, reading.basis) == (LevelBand.SENIOR, LevelBasis.GENERIC)


@pytest.mark.parametrize(("company", "title", "band"), [
    ("amazon", "Flight Director, Amazon LEO - Mission Operations", LevelBand.MID),
    ("acme", "Mission Operations, Flight Directors", LevelBand.MID),
    ("acme", "Senior Flight Director", LevelBand.SENIOR),
    ("acme", "Lead Engineer, Flight Director", LevelBand.STAFF),
    # The controls: a director whose work is flight, or whose title says more.
    ("acme", "Director of Flight Operations", LevelBand.DIRECTOR_PLUS),
    ("acme", "Director, Flight Software", LevelBand.DIRECTOR_PLUS),
    ("anduril", "Flight Test Director", LevelBand.DIRECTOR_PLUS),
    ("acme", "In-Flight Services, Director", LevelBand.DIRECTOR_PLUS),
    ("acme", "Director, Flight Directors", LevelBand.DIRECTOR_PLUS),
])
def test_a_flight_director_runs_a_console_and_names_no_rung(company, title, band):
    assert _read(company, title).band is band
