"""The place sets are refreshed at the cost of what changed.

Comparing one company's texts takes seconds and most scans change few
companies. The refresh forms only the companies whose inputs moved, and the
contract is that it lands on exactly the table a whole rebuild writes. Real
Postgres: the inputs are read as an md5 in SQL.
"""

from __future__ import annotations

import ast
from dataclasses import fields
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.place_set_rows import BODY, NOW, pending_duplicate, place_set_job
from tracker.config import get_settings
from tracker.db.models import Job, JobPlaceSet, JobTwinLink
from tracker.lineage import place_set_refresh as refresh_module
from tracker.lineage.place_set_refresh import refresh_place_sets
from tracker.lineage.place_sets import Posting, rebuild_place_sets, review_place_set_member

pytestmark = pytest.mark.asyncio

OTHER_JOB = "You will run the depot, keep its fleet on the road and train the night shift drivers. " * 9


async def _table(session) -> list[tuple]:
    return [
        tuple(row)
        for row in await session.execute(text(
            "SELECT s.company, s.title, s.text_hash, s.size, s.places, s.evidence::text, m.job_id, m.status,"
            " m.evidence->>'relation', m.evidence->>'place_key'"
            " FROM job_place_set_member m LEFT JOIN job_place_set s ON s.id = m.set_id ORDER BY m.job_id"
        ))
    ]


async def _corpus(session) -> dict[str, Job]:
    """Three companies, each listing one role in several cities."""
    jobs = {
        f"{company}{n}": await place_set_job(session, n, city, company=company)
        for company in ("aecom", "brex", "corgi")
        for n, city in enumerate(("London", "Bristol", "Leeds"), start=1)
    }
    # A closed posting of each: its text still counts as the company's.
    for company in ("aecom", "brex", "corgi"):
        jobs[f"{company}-closed"] = await place_set_job(session, 9, "York", company=company, status="closed")
    await session.commit()
    await refresh_place_sets(session)
    return jobs


def _spy(monkeypatch, *, stop_after: int | None = None) -> list[str]:
    """The companies a refresh forms, and its work cut off once `stop_after`
    batches are saved."""
    formed: list[str] = []
    batches = 0

    async def rebuild(session, *, companies, commit):
        nonlocal batches
        if batches == stop_after:
            raise RuntimeError("cut off")
        batches += 1
        formed.extend(sorted(companies))
        return await rebuild_place_sets(session, companies=companies, commit=commit)

    monkeypatch.setattr(refresh_module, "rebuild_place_sets", rebuild)
    return formed


async def _is_a_whole_rebuild(session) -> None:
    refreshed = await _table(session)
    await rebuild_place_sets(session)
    assert refreshed == await _table(session)


async def test_nothing_changed_forms_nothing(db_session, monkeypatch):
    await _corpus(db_session)
    assert len(await _table(db_session)) == 9
    formed = _spy(monkeypatch)
    # What a scan moves on every read says nothing about a set.
    await db_session.execute(update(Job).values(last_seen=NOW + timedelta(hours=1), total_days_open=40))
    await db_session.commit()
    summary = await refresh_place_sets(db_session)
    assert (summary["companies"], summary["changed"], formed) == (3, 0, [])


CHANGES = {
    "closed": dict(status="closed"),
    "text": dict(description_text=OTHER_JOB),
    "sections": dict(description_sections=[{"key": "duties", "title": "Duties", "content": OTHER_JOB}]),
    "title": dict(title="Depot Manager"),
    "places": dict(locations=["Derby, United Kingdom"], location_cities=["Derby, UK"]),
    "cities": dict(location_cities=["Derby, UK"]),
    "level": dict(level_band="senior"),
    "family": dict(family="operations"),
    "first seen": dict(first_seen=NOW - timedelta(days=90)),
    "employer's date": dict(first_posted_at=NOW - timedelta(days=90)),
    "employer's label": dict(source_facts={"requisition_label": "R-1"}),
    "employer's job": dict(source_facts={"source_job_id": "77"}),
    "own place": dict(source_facts={"locations": [{"label": "Derby", "is_primary": True}]}),
    "no text": dict(description_text=None),
}


#: The case of `CHANGES` that moves each field the rule reads of a posting.
MOVED_BY = {
    "title": "title", "locations": "places", "cities": "cities", "text_hash": "text", "family": "family",
    "level_band": "level", "first_seen": "first seen", "employer_label": "employer's label",
    "employer_job": "employer's job", "primary": "own place", "first_posted": "employer's date",
}


async def test_every_field_the_rule_reads_has_a_change_that_must_be_seen():
    """The md5 of a company covers what the rule reads, by a query of its own. A
    field added to `Posting` needs a case here, or its changes go unseen."""
    # Which row it is, whose, and how its text class was reached.
    given = {"id", "company", "text_match"}
    assert {field.name for field in fields(Posting)} - given == set(MOVED_BY)
    assert set(MOVED_BY.values()) <= set(CHANGES)


@pytest.mark.parametrize("change", CHANGES)
async def test_a_changed_posting_forms_its_company_again_and_no_other(db_session, monkeypatch, change):
    jobs = await _corpus(db_session)
    formed = _spy(monkeypatch)
    await db_session.execute(update(Job).where(Job.id == jobs["brex2"].id).values(CHANGES[change]))
    await db_session.commit()
    await refresh_place_sets(db_session)
    assert formed == ["brex"]
    await _is_a_whole_rebuild(db_session)


async def test_a_posting_that_changes_while_its_company_is_formed_is_left_to_the_next_run(db_session, monkeypatch):
    """The md5s are read before the sets are formed, so what changes in between
    is not recorded as done."""
    jobs = await _corpus(db_session)
    other_writer = async_sessionmaker(db_session.bind, expire_on_commit=False)
    await db_session.execute(update(Job).where(Job.id == jobs["brex1"].id).values(status="closed"))
    await db_session.commit()
    real = refresh_module.rebuild_place_sets

    async def then_another_closes(session, **options):
        formed = await real(session, **options)
        async with other_writer() as writer:
            await writer.execute(update(Job).where(Job.id == jobs["brex2"].id).values(status="closed"))
            await writer.commit()
        return formed

    with monkeypatch.context() as patch:
        patch.setattr(refresh_module, "rebuild_place_sets", then_another_closes)
        await refresh_place_sets(db_session)
    await refresh_place_sets(db_session)
    await _is_a_whole_rebuild(db_session)


async def test_a_new_posting_a_gone_company_and_a_closed_text_are_seen(db_session, monkeypatch):
    jobs = await _corpus(db_session)
    formed = _spy(monkeypatch)
    await place_set_job(db_session, 4, "Derby", company="aecom")
    await db_session.execute(delete(Job).where(Job.company == "brex"))
    await db_session.execute(
        update(Job).where(Job.id == jobs["corgi-closed"].id).values(description_text=OTHER_JOB)
    )
    await db_session.commit()
    await refresh_place_sets(db_session)
    assert formed == ["aecom", "brex", "corgi"]
    assert set((await db_session.scalars(select(JobPlaceSet.company))).all()) == {"aecom", "corgi"}
    await _is_a_whole_rebuild(db_session)
    formed.clear()
    await refresh_place_sets(db_session)
    assert formed == []


async def test_a_person_s_word_forms_the_company_again(db_session, monkeypatch):
    jobs = await _corpus(db_session)
    await review_place_set_member(db_session, jobs["aecom2"].id, "different")
    pair = sorted((jobs["corgi1"].id, jobs["corgi3"].id))
    db_session.add(JobTwinLink(
        job_a_id=pair[0], job_b_id=pair[1], method="m", confidence="suspected", status="confirmed",
        detector_version="t", evidence={},
    ))
    await db_session.commit()
    formed = _spy(monkeypatch)
    await refresh_place_sets(db_session)
    assert formed == ["aecom", "corgi"]
    assert (jobs["aecom2"].id, "rejected") in {(row[6], row[7]) for row in await _table(db_session)}
    await _is_a_whole_rebuild(db_session)


@pytest.mark.parametrize("moved", ["code", "setting"])
async def test_a_changed_rule_forms_every_company_again(db_session, monkeypatch, moved):
    await _corpus(db_session)
    formed = _spy(monkeypatch)
    if moved == "code":
        monkeypatch.setattr(refresh_module, "_sources", lambda: "another rule")
    else:
        monkeypatch.setattr(get_settings(), "place_set_min_text_chars", len(BODY) + 100)
    await refresh_place_sets(db_session)
    assert formed == ["aecom", "brex", "corgi"]
    assert len(await _table(db_session)) == (9 if moved == "code" else 0)


@pytest.mark.parametrize("saved", range(3))
async def test_a_refresh_cut_off_is_finished_by_the_next(db_session, monkeypatch, saved):
    jobs = await _corpus(db_session)
    await db_session.execute(
        update(Job).where(Job.id.in_([jobs[f"{c}1"].id for c in ("aecom", "brex", "corgi")])).values(status="closed")
    )
    await db_session.commit()
    monkeypatch.setattr(refresh_module, "_BATCH", 1)
    with monkeypatch.context() as patch:
        first = _spy(patch, stop_after=saved)
        with pytest.raises(RuntimeError, match="cut off"):
            await refresh_place_sets(db_session)
    formed = _spy(monkeypatch)
    await refresh_place_sets(db_session)
    assert first + formed == ["aecom", "brex", "corgi"] and len(first) == saved
    await _is_a_whole_rebuild(db_session)


async def test_a_proposal_inside_an_unchanged_set_is_withdrawn(db_session, monkeypatch):
    jobs = await _corpus(db_session)
    db_session.add(pending_duplicate(jobs["brex2"], jobs["brex1"]))
    await db_session.commit()
    formed = _spy(monkeypatch)
    summary = await refresh_place_sets(db_session)
    assert (summary["withdrawn_lineage"], formed) == (1, [])


#: What the rule's modules import that decides no set: where the rows and the
#: setting come from, the lock, the machine's time zone, and when a closed
#: posting stopped being listed, which only a closing's notification asks.
_NOT_THE_RULE = {
    "tracker.config", "tracker.lineage.decision_history", "tracker.lineage.listing_time", "tracker.lineage.lock",
    "tracker.platform.local_zone", "tracker.platform.locks",
}


async def test_the_rule_s_fingerprint_covers_every_module_the_rule_imports():
    """A rule module missing from the fingerprint changes the sets a company
    should have and leaves the stored ones standing."""
    package = Path(refresh_module.__file__).parents[1]
    sources = refresh_module._RULE_SOURCES
    imported: set[str] = set()
    for source in sources:
        if (package / source).suffix != ".py":
            continue
        for node in ast.walk(ast.parse((package / source).read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("tracker"):
                imported.add(node.module)
    assert "tracker.lineage.explained_text" in imported and "tracker.taxonomy.locations" in imported
    covered = tuple(f"tracker/{source}".removesuffix(".py").replace("/", ".") for source in sources)
    assert {m for m in imported - _NOT_THE_RULE if not m.startswith(covered)} == set()
