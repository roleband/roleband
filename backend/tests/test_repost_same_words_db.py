"""A role that closed and is listed again in the same words continues its
history, over real Postgres and in the order a run works in: place sets first,
then lineage.

The place-set rule calls two postings of one title and one text the same role,
listed once per place, and the detector never links two such postings. The rule
has no sense of time and reads only texts longer than a stub, so every posting
here carries a text of a real posting's length: a shorter one never meets it.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from tests.place_set_rows import BODY, NOW, place_set_job
from tracker.config import get_settings
from tracker.db.models import Job, JobLineageLink
from tracker.lineage.detect import fetch_candidates
from tracker.lineage.score import SAME_PLACE_SET_REASON
from tracker.workflows.post_passes import PostPassContext, _pass_lineage, _pass_place_sets

pytestmark = pytest.mark.asyncio

OFFICES = ["London, United Kingdom", "Bristol, United Kingdom"]


def _ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


async def _listed(session, n: int, city: str, *, since: float, until: float | None = None,
                  primary: str | None = None) -> Job:
    """Posting `n` listed `since` days ago and, with `until`, closed that many
    days ago. With `primary`, its board prints every office on it and names
    that one as its own."""
    job = await place_set_job(session, n, city, status="open" if until is None else "closed")
    job.first_seen = job.embedded_at = _ago(since)
    job.last_seen = NOW if until is None else _ago(until)
    job.closed_at = None if until is None else _ago(until)
    if primary is not None:
        job.locations = [primary, *(office for office in OFFICES if office != primary)]
        job.location_cities = ["London, UK", "Bristol, UK"]
        job.source_facts = {"locations": [{"label": p, "is_primary": p == primary} for p in job.locations]}
    await session.flush()
    return job


async def _run(session) -> list[tuple[int, int, str, str, int | None]]:
    """One run's place-set and lineage passes, and the links they leave."""
    await session.commit()
    ctx = PostPassContext(session=session, touched_ids=[], per_source={"aecom": {"errors": []}},
                          settings=get_settings(), max_list=None)
    await _pass_place_sets(ctx)
    await _pass_lineage(ctx)
    await session.commit()
    session.expire_all()
    links = await session.scalars(select(JobLineageLink).order_by(JobLineageLink.job_id))
    return [(link.job_id, link.prior_job_id, link.relation, link.confidence, link.gap_days) for link in links]


async def test_a_role_listed_again_in_the_same_words_is_a_repost(db_session):
    assert len(BODY) > get_settings().place_set_min_text_chars, "a shorter text never meets the rule"
    earlier = await _listed(db_session, 1, "London", since=60, until=20)
    again = await _listed(db_session, 2, "London", since=5)
    ids = earlier.id, again.id

    assert await _run(db_session) == [(ids[1], ids[0], "repost", "auto", 15)]
    roles = {r.id: r.lineage_role for r in (await db_session.execute(select(Job.id, Job.lineage_role))).all()}
    assert roles == {ids[0]: "original", ids[1]: "repost"}


async def test_a_repost_is_linked_while_the_role_stays_open_in_another_city(db_session):
    """London closes and is listed again; Bristol stays open throughout. London's
    new posting follows London's old one, and Bristol is nobody's predecessor."""
    london = await _listed(db_session, 1, "London", since=60, until=20)
    await _listed(db_session, 2, "Bristol", since=50)
    again = await _listed(db_session, 3, "London", since=5)
    wanted = [(again.id, london.id, "repost", "auto", 15)]

    assert await _run(db_session) == wanted


async def test_a_role_listed_a_third_time_follows_its_latest_posting(db_session):
    first = await _listed(db_session, 1, "London", since=90, until=70)
    second = await _listed(db_session, 2, "London", since=50, until=30)
    third = await _listed(db_session, 3, "London", since=10)
    wanted = [
        (second.id, first.id, "repost", "auto", 20),
        (third.id, second.id, "repost", "auto", 20),
    ]

    assert await _run(db_session) == wanted


@pytest.mark.parametrize("closing", ["earlier", "later"])
async def test_a_sibling_that_closes_while_the_other_stays_open_is_no_repost(db_session, closing):
    """Negative control: the two were listed at once, in two offices of one
    list. Neither follows the other, and the pair never reaches the queue."""
    earlier = await _listed(db_session, 1, "London", since=60, primary=OFFICES[0],
                            until=2 if closing == "earlier" else None)
    later = await _listed(db_session, 2, "London", since=50, primary=OFFICES[1],
                          until=2 if closing == "later" else None)
    pair = earlier.id, later.id

    assert await _run(db_session) == []
    scored = await fetch_candidates(db_session, await db_session.get(Job, pair[1]), k=5)
    assert [(s.candidate.prior_job_id, s.verdict.reasons) for s in scored] == [(pair[0], [SAME_PLACE_SET_REASON])]


@pytest.mark.parametrize(("again_in", "links"), [(OFFICES[0], 1), (OFFICES[1], 0)])
async def test_an_opening_at_another_office_does_not_continue_the_closed_one(db_session, again_in, links):
    """The board prints both offices on every posting, so by the full lists the
    places are the same: only the office each names as its own tells London
    listed again from Bristol opened after London was filled."""
    await _listed(db_session, 1, "London", since=60, until=20, primary=OFFICES[0])
    await _listed(db_session, 2, "London", since=5, primary=again_in)

    assert len(await _run(db_session)) == links


@pytest.mark.parametrize("changed", ["earlier", "again"])
async def test_a_link_is_withdrawn_when_a_board_names_another_office(db_session, changed):
    """The board corrects which office a posting is for and nothing else: the
    list of offices, their order and the text stay. The two are then openings
    at different offices, whichever of them was corrected."""
    jobs = {
        "earlier": await _listed(db_session, 1, "London", since=60, until=20, primary=OFFICES[0]),
        "again": await _listed(db_session, 2, "London", since=5, primary=OFFICES[0]),
    }
    ids = {name: job.id for name, job in jobs.items()}
    assert await _run(db_session) == [(ids["again"], ids["earlier"], "repost", "auto", 15)]

    job = await db_session.get(Job, ids[changed])
    job.source_facts = {"locations": [{"label": p, "is_primary": p == OFFICES[1]} for p in job.locations]}

    assert await _run(db_session) == []


async def test_a_pair_the_last_detector_turned_down_is_read_again(db_session):
    """An existing database repairs itself: a posting an earlier detector
    checked is stale by its version, so the capped catch-up reads it again
    though no scan touched it."""
    earlier = await _listed(db_session, 1, "London", since=60, until=20)
    again = await _listed(db_session, 2, "London", since=5)
    wanted = [(again.id, earlier.id, "repost", "auto", 15)]
    await _run(db_session)
    await db_session.execute(text("DELETE FROM job_lineage_link"))
    assert await _run(db_session) == [], "control: a posting this detector checked is not read again"

    await db_session.execute(text("UPDATE jobs SET lineage_detector_version = 'lineage/v5'"))

    assert await _run(db_session) == wanted
