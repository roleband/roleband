"""The warning that a source's postings went flat, and the phrases that back the reader."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from scripts.check_posting_structure import newest_notes
from scripts.learn_heading_phrases import add, learn
from tracker.connectors.detail.structure import heading_phrases, normalize_phrase
from tracker.db.models import TrackedCompany
from tracker.schema import JobDescriptionSection
from tracker.settings_store import get_setting_dict
from tracker.workflows.collection_types import empty_stats
from tracker.workflows.posting_structure import (
    STATE_KEY,
    WINDOW,
    count_structure,
    judge,
    watch_structure,
)


def _count(read: int, headings: int, lists: int) -> dict:
    return {"read": read, "headings": headings, "lists": lists}


def _scan(source: str, companies: int, *, headings: int, lists: int = 9) -> list[tuple[str, dict]]:
    """One scan of `companies` boards on `source`, ten postings each."""
    return [(source, _count(10, headings, lists)) for _ in range(companies)]


def test_a_source_that_goes_flat_is_noted_and_its_neighbour_is_not():
    state, lost = judge({}, _scan("ashby", 6, headings=9) + _scan("lever", 6, headings=9))
    assert lost == []

    _, lost = judge(state, _scan("ashby", 6, headings=1) + _scan("lever", 6, headings=8))

    assert [(note["source"], note["sign"]) for note in lost] == [("ashby", "headings")]
    assert (lost[0]["usual_share"], lost[0]["share"]) == (0.9, 0.1)


def test_lost_lists_are_noted_apart_from_headings():
    state, _ = judge({}, _scan("ashby", 6, headings=9))
    _, lost = judge(state, _scan("ashby", 6, headings=9, lists=0))
    assert [note["sign"] for note in lost] == ["lists"]


def test_one_large_board_of_plain_prose_does_not_speak_for_its_provider():
    state, _ = judge({}, _scan("greenhouse", 6, headings=9))
    _, lost = judge(state, [("greenhouse", _count(800, 0, 0)), *_scan("greenhouse", 6, headings=9)])
    assert lost == []


def test_small_scans_gather_until_there_is_enough_to_judge():
    state, _ = judge({}, _scan("workable", 6, headings=9))
    flat = _scan("workable", 1, headings=0, lists=0)
    for _ in range(WINDOW // 10 - 1):
        state, lost = judge(state, flat)
        assert lost == []
    state, lost = judge(state, flat)
    assert {note["sign"] for note in lost} == {"headings", "lists"}
    assert state["workable"]["read"] == 0


def test_boards_of_any_size_fill_the_window_with_ten_postings_each():
    # 77 postings at ten a board leave shares that add up to just under fifty.
    state, _ = judge({}, [("ashby", _count(77, 70, 70))] * 5)
    assert state["ashby"]["usual"] is not None


def test_a_change_that_stays_stops_being_news():
    state, _ = judge({}, _scan("ashby", 6, headings=9))
    notes = []
    for _ in range(12):
        state, lost = judge(state, _scan("ashby", 6, headings=2))
        notes.append(bool(lost))
    assert notes[0] and not notes[-1]


def test_a_sign_a_source_rarely_shows_is_never_lost():
    state, _ = judge({}, _scan("deel", 6, headings=3))
    _, lost = judge(state, _scan("deel", 6, headings=0))
    assert lost == []


def _posting(kinds: tuple, title: str = "Job description") -> JobDescriptionSection:
    return JobDescriptionSection("job_description", title, "\n".join(f"Line {n}" for n in range(len(kinds))), kinds)


def test_a_scan_counts_the_postings_long_enough_to_show_a_shape():
    stats = empty_stats()
    count_structure(stats, [_posting(("paragraph",) * 3)])
    assert stats["structure"] == _count(0, 0, 0)
    count_structure(stats, [_posting(("heading", *("item",) * 11))])
    count_structure(stats, [_posting(("paragraph",) * 12)])
    # Kinds the reader could not give (plain text) are a posting that shows none.
    count_structure(stats, [JobDescriptionSection("d", "D", "a\n" * 12)])
    assert stats["structure"] == _count(3, 1, 1)


@pytest.mark.asyncio
async def test_a_scan_keeps_what_it_learned_by_provider(db_session):
    db_session.add_all([
        TrackedCompany(slug=f"co-{n}", display=f"Co {n}", adapter="ashby") for n in range(6)
    ])
    await db_session.flush()

    def scan(headings: int) -> dict:
        return {f"co-{n}": {**empty_stats(), "structure": _count(10, headings, 9)} for n in range(6)}

    assert await watch_structure(db_session, scan(9)) == []
    held = await get_setting_dict(db_session, STATE_KEY)
    assert held["sources"]["ashby"]["usual"] == {"headings": 0.9, "lists": 0.9}
    [note] = await watch_structure(db_session, scan(0))
    assert (note["source"], note["sign"]) == ("ashby", "headings")
    [kept] = (await get_setting_dict(db_session, STATE_KEY))["notes"]
    assert {**note, "noted_at": kept["noted_at"]} == kept
    # A company whose scan read nothing long enough says nothing.
    assert await watch_structure(db_session, {"co-1": empty_stats()}) == []


def test_the_check_reports_the_newest_note_per_source_and_drops_old_ones():
    def note(day: int, share: float, source: str = "ashby") -> dict:
        at = datetime(2026, 1, day, tzinfo=UTC).isoformat()
        return {"source": source, "sign": "headings", "share": share, "noted_at": at}

    found = newest_notes([note(9, 0.1), note(5, 0.3), note(1, 0.2, "lever")], datetime(2026, 1, 3, tzinfo=UTC))
    assert found == {("ashby", "headings"): note(9, 0.1)}


# --- the phrase list ----------------------------------------------------------------


def test_a_phrase_is_learned_from_enough_companies_and_never_from_one():
    def posting(company: str, *titles: str, body: dict | None = None):
        sections = [{"key": "s", "title": title, "content": "Text."} for title in titles]
        return company, "Data Engineer", [*sections, *([body] if body else [])]

    marked = {"key": "d", "title": "Job", "content": "Wat ga je doen\nBouwen", "lines": ["heading", "item"]}
    rows = [
        *(posting(f"co-{n}", "What You’ll Bring:", "Data Engineer", body=marked) for n in range(3)),
        *(posting("loud", "Our Cosmic Promise") for _ in range(50)),
    ]
    # The role's own title opens each of these postings and heads nothing.
    assert learn(rows, min_companies=3) == ["wat ga je doen", "what you'll bring"]


def test_learning_from_a_small_database_forgets_nothing(tmp_path):
    path = tmp_path / "phrases.json"
    path.write_text('{"phrases": ["requirements", "nice to have"]}')
    add(["wat ga je doen"], path)
    assert json.loads(path.read_text())["phrases"] == ["nice to have", "requirements", "wat ga je doen"]


def test_the_shipped_phrases_are_as_the_reader_compares_them():
    phrases = heading_phrases()
    assert {"requirements", "what you'll do", "nice to have"} <= phrases
    assert all(normalize_phrase(phrase) == phrase for phrase in phrases)
