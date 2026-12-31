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
from tracker.db.models import (
    Favorite,
    Job,
    JobLifecycleEvent,
    JobLineageLink,
    JobTwinLink,
    Notification,
    ScrapeRun,
)
from tracker.db.repo import close_provider_stated
from tracker.lineage.detect import fetch_candidates
from tracker.lineage.score import SAME_PLACE_SET_REASON
from tracker.notifications.store import (
    announce_run_events,
    generate_notifications,
    notify_sweep_events,
)
from tracker.schema import CheckEvidence, SettledClaim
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


# --------------------------------------------------------------------------
# Listed again before the old posting's closing was confirmed
# --------------------------------------------------------------------------

# A posting closes on the second complete read that misses it. In every case
# here the role's new posting appears four days ago and the old one closes two
# days ago, so by `closed_at` alone the two overlap.
FOUND, CLOSED = 4, 2
AN_HOUR = 1 / 24


async def _scan(session, *, since: float) -> ScrapeRun:
    run = ScrapeRun(status="ok", started_at=_ago(since), finished_at=_ago(since - AN_HOUR),
                    per_source={}, drift_alerts=[])
    session.add(run)
    await session.flush()
    return run


async def _found_by_a_scan(session, job: Job) -> Job:
    """`job` first listed in the middle of a scan."""
    run = await _scan(session, since=FOUND + AN_HOUR / 2)
    session.add(JobLifecycleEvent(job_id=job.id, run_id=run.id, event_type="opened", created_at=job.first_seen))
    await session.flush()
    return job


async def _close(session, job: Job, *, first_missed: float | None) -> None:
    job.status, job.closed_at = "closed", _ago(CLOSED)
    detail = {} if first_missed is None else {"first_missed_at": _ago(first_missed).isoformat()}
    session.add(JobLifecycleEvent(job_id=job.id, event_type="closed", detail=detail, created_at=_ago(CLOSED)))
    await session.flush()


async def _relisted(session, *, first_missed: float | None, last_seen: float = 5,
                    places: tuple[str | None, str | None] = (None, None), body: str = BODY) -> tuple[int, int]:
    """The old London posting and the new one, once the old one has closed."""
    old = await _listed(session, 1, "London", since=60, primary=places[0])
    new = await _listed(session, 2, "London", since=FOUND, primary=places[1])
    old.last_seen, new.description_text = _ago(last_seen), body
    await _found_by_a_scan(session, new)
    await _close(session, old, first_missed=first_missed)
    return old.id, new.id


@pytest.mark.parametrize("first_missed", [
    pytest.param(4.5, id="by an earlier scan"),
    pytest.param(FOUND - AN_HOUR / 4, id="by the scan that found the new posting"),
])
async def test_a_role_listed_again_after_its_old_posting_was_missed_is_a_repost(db_session, first_missed):
    old, new = await _relisted(db_session, first_missed=first_missed)

    # The gap runs from the last sighting: a closing after the new posting
    # appeared would make it negative.
    assert await _run(db_session) == [(new, old, "repost", "auto", 1)]


@pytest.mark.parametrize(("first_missed", "last_seen"), [
    pytest.param(3, FOUND + 0.0001, id="one scan listed both"),
    pytest.param(3, 5, id="last stamped before, missed only by a later scan"),
    pytest.param(None, 5, id="closed with no miss on record"),
])
async def test_an_old_posting_not_known_to_be_gone_was_listed_beside_the_new_one(db_session, first_missed, last_seen):
    """Negative controls. `last_seen` is before the new posting in all three
    and proves nothing: one scan stamps its postings moments apart, and a probe
    leaves an open posting it sees unstamped."""
    old, new = await _relisted(db_session, first_missed=first_missed, last_seen=last_seen)

    assert await _run(db_session) == []
    scored = await fetch_candidates(db_session, await db_session.get(Job, new), k=5)
    assert [(s.candidate.prior_job_id, s.verdict.reasons) for s in scored] == [(old, [SAME_PLACE_SET_REASON])]


async def test_a_scan_that_stores_a_posting_seen_earlier_says_nothing_of_that_earlier_day(db_session):
    """Negative control: a scan reads every posting and stores those in scope,
    so one stored today can have been seen days ago, and `first_seen` is that
    day (`db.arrival`). The scan that stores it is the first to miss the old
    posting, which the earlier read may have listed beside it."""
    _, new = await _relisted(db_session, first_missed=FOUND - AN_HOUR / 4)
    job = await db_session.get(Job, new)
    job.first_seen = job.embedded_at = _ago(FOUND + 0.5)

    assert await _run(db_session) == []


@pytest.mark.parametrize(("again_in", "links"), [(OFFICES[0], 1), (OFFICES[1], 0)])
async def test_an_opening_at_another_office_does_not_follow_one_already_missed(db_session, again_in, links):
    """Negative control: the old posting was gone in time, and the new one is
    for the other of the two offices the board prints on both."""
    await _relisted(db_session, first_missed=4.5, places=(OFFICES[0], again_in))

    assert len(await _run(db_session)) == links


@pytest.mark.parametrize(("body", "while_open"), [
    pytest.param(BODY, [], id="the same words"),
    pytest.param(
        BODY + "You will report to the regional director and travel to sites across the south of England weekly.",
        [("duplicate", "suspected")], id="a paragraph more",
    ),
])
async def test_a_pair_is_read_again_when_the_old_posting_closes(db_session, body, while_open):
    """While the closing waits for its second miss the pair is no repost: the
    old posting may come back. No later scan touches the new posting. In the
    same words, the place set they shared ends with the closing and marks it;
    a pair in no set has only the closing itself to say it must be read again."""
    old = await _listed(db_session, 1, "London", since=60)
    new = await _listed(db_session, 2, "London", since=FOUND)
    old.last_seen, new.description_text = _ago(5), body
    old.absent_scans, old.absent_since = 1, _ago(4.5)
    await _found_by_a_scan(db_session, new)
    ids = old.id, new.id
    assert [link[2:4] for link in await _run(db_session)] == while_open
    await db_session.execute(text("UPDATE jobs SET lineage_checked_at = :at"), {"at": _ago(3)})

    await _close(db_session, await db_session.get(Job, ids[0]), first_missed=4.5)

    assert await _run(db_session) == [(ids[1], ids[0], "repost", "auto", 1)]
    checked = await db_session.scalar(select(Job.lineage_checked_at).where(Job.id == ids[1]))
    await _run(db_session)
    again = await db_session.scalar(select(Job.lineage_checked_at).where(Job.id == ids[1]))
    assert again == checked, "one closing asks for one reading"


# --------------------------------------------------------------------------
# What the closing tells the person who saved the old posting
# --------------------------------------------------------------------------

REWRITTEN = (
    "We are hiring a leader for programme controls. The person appointed answers for cost and time on "
    "rail, water and energy schemes, reports monthly to clients, and coaches eight planners. "
) * 4
STUB = "Lead controls analytics for our infrastructure portfolio."


async def _told_at_the_closing(session, old: int) -> list[tuple[str, int | None]]:
    """What a scan tells as it saves the closing of a saved posting: before its
    lineage pass, so nothing links the new posting yet."""
    session.add(Favorite(job_id=old))
    run = await _scan(session, since=CLOSED + AN_HOUR / 2)
    closing = (await session.scalars(select(JobLifecycleEvent).where(
        JobLifecycleEvent.job_id == old, JobLifecycleEvent.event_type == "closed"))).one()
    closing.run_id = run.id
    await session.flush()
    await announce_run_events(session, run.id, after=0)
    return [(n.category, n.job_id) for n in await session.scalars(select(Notification))]


@pytest.mark.parametrize("body", [pytest.param(REWRITTEN, id="rewritten"), pytest.param(STUB, id="too short a text")])
async def test_the_closing_of_a_role_listed_again_in_other_words_says_so(db_session, body):
    """The place-set rule reads neither pair, so only the detector can tell."""
    old, new = await _relisted(db_session, first_missed=4.5, body=body)

    assert await _told_at_the_closing(db_session, old) == [("repost", new)]
    assert [link[:4] for link in await _run(db_session)] == [(new, old, "repost", "auto")], "the notice and the link agree"


@pytest.mark.parametrize("case", ["missed only by a later scan", "waits for review", "called different roles",
                                  "follows another posting", "closed too"])
async def test_a_closing_the_detector_would_not_link_is_told_as_closed(db_session, case):
    """Negative controls: one opening like it is not the role listed again."""
    old, new = await _relisted(db_session, body=REWRITTEN,
                               first_missed=3 if case == "missed only by a later scan" else 4.5)
    job = await db_session.get(Job, new)
    if case == "waits for review":
        job.embedding = [0.9, 0.19 ** 0.5, *job.embedding[2:]]
    elif case == "called different roles":
        db_session.add(JobTwinLink(job_a_id=old, job_b_id=new, score=0.99, method="embedding", confidence="suspected",
                                   status="rejected", detector_version="twin/v2",
                                   evidence={"review_outcome": "different"}))
    elif case == "follows another posting":
        # Older than the saved one, which the detector alone would choose.
        other = await _listed(db_session, 3, "London", since=90, until=70)
        db_session.add(JobLineageLink(job_id=new, prior_job_id=other.id, relation="repost", method="title+embedding",
                                      score=0.99, title_similarity=1.0, confidence="suspected", status="confirmed",
                                      detector_version="lineage/v7", evidence={}))
    elif case == "closed too":
        job.status, job.closed_at = "closed", _ago(1)
    await db_session.flush()

    assert await _told_at_the_closing(db_session, old) == [("closed", old)]


async def test_the_closing_of_one_of_two_postings_listed_at_once_is_no_repost(db_session):
    """One scan first lists two postings of the role at one place, moments
    apart. The saved one closes; the other was there all along."""
    saved = await _listed(db_session, 1, "London", since=FOUND)
    twin = await _listed(db_session, 2, "London", since=FOUND - 0.0001)
    run = await _scan(db_session, since=FOUND + AN_HOUR / 2)
    db_session.add_all([JobLifecycleEvent(job_id=job.id, run_id=run.id, event_type="opened", created_at=job.first_seen)
                        for job in (saved, twin)])
    saved.last_seen = saved.first_seen
    await _close(db_session, saved, first_missed=3)
    ids = saved.id, twin.id

    assert await _told_at_the_closing(db_session, ids[0]) == [("saved_update", ids[1])]
    told = (await db_session.scalars(select(Notification))).one()
    assert told.title.endswith(" still lists a role you saved"), "London is where they saved it, not another place"
    assert told.body.endswith("; the role is still listed in London, UK.")
    assert await _run(db_session) == [], "the notice and the link agree"


async def test_a_posting_at_the_saved_one_s_place_is_opened_before_one_elsewhere(db_session):
    """Bristol was listed first, and the person saved London, where the role
    is still listed twice."""
    bristol = await _listed(db_session, 4, "Bristol", since=70)
    saved, beside = await _relisted(db_session, first_missed=3)
    second = await _listed(db_session, 3, "London", since=3.5)
    ids = [beside, second.id, bristol.id]

    assert await _told_at_the_closing(db_session, saved) == [("saved_update", beside)]
    told = (await db_session.scalars(select(Notification))).one()
    assert told.title.endswith(" still lists a role you saved")
    assert told.body.endswith("; the role is still listed in London, UK, Bristol, UK.")
    assert [listed["job_id"] for listed in told.meta["listed_elsewhere"]] == ids


@pytest.mark.parametrize(("first_gone", "links"), [
    pytest.param(4.5, 1, id="gone before the new posting"),
    pytest.param(3, 0, id="gone only after it"),
])
async def test_a_closing_on_the_provider_s_word_counts_from_its_first_gone_answer(db_session, first_gone, links):
    """No listing speaks for the old posting, so its closing records no miss:
    the provider's first gone answer says when it was gone."""
    old = await _listed(db_session, 1, "London", since=60)
    new = await _listed(db_session, 2, "London", since=FOUND)
    old.last_seen = _ago(5)
    embedding, new.embedding = new.embedding, None
    db_session.add(Favorite(job_id=old.id))
    await db_session.flush()
    ids = old.id, new.id
    closing = await close_provider_stated(db_session, old, SettledClaim(
        job_id=old.id, evidence=CheckEvidence.API_GONE, provider="greenhouse", first_gone_at=_ago(first_gone),
        last_gone_at=_ago(CLOSED), answers=2))

    await notify_sweep_events(db_session, [closing.id])

    told = [(n.category, n.job_id) for n in await db_session.scalars(select(Notification))]
    assert told == [("repost" if links else "saved_update", ids[1])]
    (await db_session.get(Job, ids[1])).embedding = embedding
    assert len(await _run(db_session)) == links, "the notice and the link agree"


@pytest.mark.parametrize(("first_missed", "category"), [
    pytest.param(4.5, "repost", id="missed by an earlier scan"),
    pytest.param(FOUND - AN_HOUR / 4, "repost", id="missed by the scan that found the new posting"),
    pytest.param(3, "saved_update", id="missed only by a later scan"),
])
async def test_the_same_words_are_a_repost_only_once_the_old_posting_was_gone(db_session, first_missed, category):
    """The new posting has no embedding yet, so the place-set rule answers
    alone, and answers as the detector does once it can read the pair."""
    old, new = await _relisted(db_session, first_missed=first_missed)
    job = await db_session.get(Job, new)
    embedding, job.embedding = job.embedding, None
    await db_session.flush()

    assert await _told_at_the_closing(db_session, old) == [(category, new)]

    job.embedding = embedding
    assert len(await _run(db_session)) == (category == "repost")


async def test_a_repost_is_told_over_a_posting_that_stood_beside_the_closed_one(db_session):
    """The employer's date on the one listed all along is the latest of the
    three, so by order alone it would be the one opened."""
    old, new = await _relisted(db_session, first_missed=4.5)
    beside = await _listed(db_session, 3, "London", since=50)
    beside.first_posted_at = _ago(1)
    (await db_session.get(Job, new)).embedding = None
    await db_session.flush()

    assert await _told_at_the_closing(db_session, old) == [("repost", new)]


async def _person_links(session, new: int, old: int) -> None:
    session.add(JobLineageLink(job_id=new, prior_job_id=old, relation="duplicate", method="title+embedding",
                               score=0.99, title_similarity=1.0, confidence="suspected", status="confirmed",
                               detector_version="lineage/v7", evidence={}))
    await session.flush()


@pytest.mark.parametrize("detector", [pytest.param(True, id="detector on"), pytest.param(False, id="detector off")])
async def test_the_closing_of_a_posting_a_person_linked_opens_the_other(db_session, monkeypatch, detector):
    """The two were listed at once, so the detector only suspects them. The
    person said they are one role, and it is still listed. Their word stands
    with the detector switched off."""
    monkeypatch.setattr(get_settings(), "lineage_enabled", detector)
    old, new = await _relisted(db_session, first_missed=3, body=REWRITTEN)
    await _person_links(db_session, new, old)

    assert await _told_at_the_closing(db_session, old) == [("repost", new)]


async def test_a_linked_posting_that_closed_too_is_not_opened(db_session):
    """Negative control: the person linked the two, and neither is listed."""
    old, new = await _relisted(db_session, first_missed=3, body=REWRITTEN)
    await _person_links(db_session, new, old)
    job = await db_session.get(Job, new)
    job.status, job.closed_at = "closed", _ago(1)
    await db_session.flush()

    assert await _told_at_the_closing(db_session, old) == [("closed", old)]


async def test_a_role_listed_again_twice_opens_the_latest(db_session):
    old, _ = await _relisted(db_session, first_missed=4.5, body=REWRITTEN)
    latest = await _listed(db_session, 3, "London", since=3)
    latest.description_text = STUB

    assert await _told_at_the_closing(db_session, old) == [("repost", latest.id)]


@pytest.mark.parametrize("linked", [pytest.param(False, id="by the detector"), pytest.param(True, id="by a person")])
async def test_a_posting_linked_to_the_closed_one_comes_before_one_beside_it(db_session, linked):
    """Another posting in the same words stood beside the saved one all along.
    The one that followed it is the one its closing opens, as the link says."""
    old, new = await _relisted(db_session, first_missed=4.5, body=REWRITTEN)
    await _listed(db_session, 3, "London", since=50)
    if linked:
        await _person_links(db_session, new, old)

    assert await _told_at_the_closing(db_session, old) == [("repost", new)]


async def test_two_saved_postings_one_role_continues_are_each_told(db_session):
    """The new posting was announced by the first closing. The second is of
    another posting the person saved, and says so for itself."""
    old, new = await _relisted(db_session, first_missed=4.5, body=REWRITTEN)
    second = await _listed(db_session, 3, "London", since=50)
    second.last_seen, second.description_text = _ago(5), STUB
    assert await _told_at_the_closing(db_session, old) == [("repost", new)]

    await _close(db_session, second, first_missed=4.5)

    assert await _told_at_the_closing(db_session, second.id) == [("repost", new)] * 2


async def test_a_posting_that_comes_back_and_closes_again_is_told_again(db_session):
    """Without it the last word the person has is that the posting is back."""
    old, new = await _relisted(db_session, first_missed=3, body=REWRITTEN)
    await _person_links(db_session, new, old)
    await _told_at_the_closing(db_session, old)

    for event_type, status in (("reopened", "open"), ("closed", "closed")):
        run = await _scan(db_session, since=1)
        (await db_session.get(Job, old)).status = status
        db_session.add(JobLifecycleEvent(job_id=old, run_id=run.id, event_type=event_type, created_at=_ago(1)))
        await db_session.flush()
        await announce_run_events(db_session, run.id, after=0)

    told = [(n.category, n.job_id) for n in await db_session.scalars(select(Notification).order_by(Notification.id))]
    assert told == [("repost", new), ("repost", old), ("repost", new)]


async def test_both_postings_saved_and_told_at_the_end_of_the_run(db_session):
    """The end of a run tells what the scan could not, from rows that hold only
    what a notification names, and the detector reads far more of a posting."""
    old, new = await _relisted(db_session, first_missed=4.5, body=REWRITTEN)
    run = await _scan(db_session, since=CLOSED + AN_HOUR / 2)
    closing = (await db_session.scalars(select(JobLifecycleEvent).where(
        JobLifecycleEvent.job_id == old, JobLifecycleEvent.event_type == "closed"))).one()
    closing.run_id = run.id
    db_session.add_all([
        Favorite(job_id=old), Favorite(job_id=new),
        JobLifecycleEvent(job_id=new, run_id=run.id, event_type="changed", detail={"team": ["a", "b"]}, created_at=NOW),
    ])
    await db_session.commit()
    run_id = run.id
    db_session.expunge_all()

    await generate_notifications(db_session, await db_session.get(ScrapeRun, run_id), include_run=False)

    told = {(n.category, n.job_id) for n in await db_session.scalars(select(Notification))}
    assert told == {("repost", new), ("changed", new)}
