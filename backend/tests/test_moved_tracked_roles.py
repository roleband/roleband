"""A role the person tracks follows its company to a new careers page, through
the real pipeline on real Postgres.

The case: the person tracks a role, later changes their places so the role
lies outside them, and the company then moves its careers page. A scan keeps
only what the scope covers, so the role's new posting was dropped, nothing
could link the two, and the old posting closed though the role was up.

Embeddings are written by hand (the model is not a test dependency); storing,
linking, closing, notifying and the card are the real code.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, update

from tests.factories import make_job
from tracker.agents import applications
from tracker.company_store import record_board_move
from tracker.config import get_settings
from tracker.connectors import ADAPTER_REGISTRY, BaseAdapter
from tracker.db.models import (
    Favorite,
    Job,
    JobLineageLink,
    JobTwinLink,
    Notification,
    SourceBinding,
    TrackedCompany,
)
from tracker.db.repo import record_source_identity
from tracker.lineage import detect
from tracker.lineage.moved import MovedTo, load_left_behind, moved_to
from tracker.lineage.place_sets import rebuild_place_sets
from tracker.schema import RawJob
from tracker.settings_store import set_enabled_locations
from tracker.workflows import pipeline, post_passes

pytestmark = pytest.mark.asyncio

TITLE = "Staff Product Manager, Notebooks"
OTHER = "Staff Product Manager, Billing"
NOW = datetime.now(UTC)
MOVED_AT = NOW - timedelta(days=5)


#: As long as a real posting's: the place-set rule reads no shorter text, and
#: it claims two postings in the same words.
DUTIES = (
    "Own the notebook editor and its collaboration roadmap, from the first sketch to the release. "
    "You will work with design and engineering on how people write, run and share an analysis, talk to "
    "customers every week, and decide what we build next. You will set the measures the team reads, "
    "write the plans the company follows, and explain the choices to people who disagree with them. "
    "You have shipped tools that technical people use every day, you read SQL and Python with ease, "
    "and you would rather remove a step than document it."
)


def _vector() -> list[float]:
    return [1.0] + [0.0] * (get_settings().embedding_dim - 1)


# --- through the pipeline -------------------------------------------------------


@pytest.fixture
def board(scratch_scope, monkeypatch):
    """hex's careers page, whichever board it is on: {req_id: title} per scan."""
    listed: dict[str, str] = {}

    class Listing(BaseAdapter):
        async def fetch(self):
            # A source with a manifest lists only the places it is asked about.
            if self.location_queries is not None and not self.planned_location_terms():
                return
            for req_id, title in listed.items():
                yield RawJob(
                    company="hex", req_id=req_id, title=title, url=f"https://jobs.example.test/hex/{req_id}",
                    locations=["San Francisco, CA, USA"],
                    description_html=f"<p>{DUTIES}</p>",
                )

    class Compensation:
        def __init__(self, *_providers) -> None:
            pass

        async def resolve(self, _context):
            return None, []

        def reset(self, _providers, *, fingerprint):
            self.fingerprint = fingerprint

        async def aclose(self):
            pass

    monkeypatch.setattr(pipeline, "CompResolver", Compensation)
    monkeypatch.setattr(post_passes, "POST_PASSES", ())
    for adapter in ADAPTER_REGISTRY:
        monkeypatch.setitem(ADAPTER_REGISTRY, adapter, Listing)
    network = AsyncMock(side_effect=AssertionError("pipeline test attempted external HTTP"))
    monkeypatch.setattr(httpx.AsyncClient, "send", network)

    async def scan(roles: dict[str, str]):
        listed.clear()
        listed.update(roles)
        return await pipeline.run_pipeline(companies=["hex"], hydrate=False)

    scan.adapter = Listing
    yield scan
    network.assert_not_awaited()


async def _follow(db_session) -> None:
    db_session.add(TrackedCompany(
        slug="hex", display="Hex", adapter="greenhouse", board_token="hex", status="active",
        enabled=True, visible=True, source="directory-set", role_catalog_status="done",
    ))
    await db_session.commit()


async def _held(db_session) -> dict[str, Job]:
    db_session.expire_all()
    return {job.req_id: job for job in (await db_session.scalars(select(Job).where(Job.company == "hex"))).all()}


async def _leave_for_a_new_board(db_session, board, *, track: bool) -> None:
    """Listed and tracked in San Francisco; then the person moves their places
    to Sweden, and Hex moves its careers page."""
    await _follow(db_session)
    await set_enabled_locations(db_session, ["united_states"])
    await db_session.commit()
    await board({"gh-1": TITLE})
    old = (await _held(db_session))["gh-1"]
    if track:
        db_session.add(Favorite(job_id=old.id))
    await set_enabled_locations(db_session, ["sweden"])
    assert await record_board_move(db_session, "hex", adapter="ashby", board_token="hex")
    await db_session.commit()


async def _link(db_session) -> None:
    await db_session.execute(update(Job).values(embedding=_vector(), embedded_at=datetime.now(UTC)))
    await db_session.commit()
    # A run's order: the stored place sets are there when the detector asks.
    await rebuild_place_sets(db_session)
    await detect.detect_lineage(db_session, None)
    await detect.rebuild_lineage_projection(db_session)
    await db_session.commit()


async def _close_the_old_one(db_session, board, roles: dict[str, str]) -> Job:
    for _ in range(3):
        await board(roles)
        await db_session.execute(
            update(Job).where(Job.absent_since.isnot(None)).values(absent_since=Job.absent_since - timedelta(hours=21))
        )
        await db_session.commit()
    old = (await _held(db_session))["gh-1"]
    assert old.status == "closed", "the new board was read in full without it, twice"
    return old


async def _categories(db_session) -> list[str]:
    return list((await db_session.scalars(select(Notification.category).where(Notification.job_id.isnot(None)))).all())


async def test_a_tracked_role_outside_the_places_is_found_on_the_new_board(db_session, board):
    await _leave_for_a_new_board(db_session, board, track=True)

    await board({"as-1": TITLE, "as-2": OTHER})

    held = await _held(db_session)
    assert set(held) == {"gh-1", "as-1"}, "only the tracked role's title is kept, not the rest of the board"
    assert held["as-1"].in_scope is False, "kept for the person's pipeline; the Board shows what it did"

    assert len(held["as-1"].description_text) > get_settings().place_set_min_text_chars
    await _link(db_session)
    # The next run reads both again, now stored as one place set while the old
    # posting is still open: the link stands.
    await db_session.execute(update(Job).values(lineage_checked_at=None))
    await _link(db_session)
    old = await _close_the_old_one(db_session, board, {"as-1": TITLE, "as-2": OTHER})

    new_id = held["as-1"].id
    assert await moved_to(db_session, [old.id]) == {old.id: MovedTo(new_id, certain=True)}
    cards = await applications.board(db_session, now=datetime.now(UTC))
    assert [(c["job_id"], c["moved_to"]) for c in cards] == [(old.id, {"job_id": new_id, "certain": True})]
    # Linked after the scan that found it, so nothing had announced it yet: the
    # old posting's closing does, once, and opens the new one.
    rang = (await db_session.scalars(select(Notification).where(Notification.job_id.isnot(None)))).all()
    assert [(n.category, n.job_id) for n in rang] == [("repost", new_id)]


async def test_a_closing_adds_nothing_once_the_new_posting_has_rung(db_session, board):
    await _leave_for_a_new_board(db_session, board, track=True)
    await board({"as-1": TITLE})
    await _link(db_session)
    new_id = (await _held(db_session))["as-1"].id
    db_session.add(Notification(priority="high", category="repost", title="Listed again", job_id=new_id,
                                source_type="event", source_id=999_999, meta={}, created_at=NOW))
    await db_session.commit()

    await _close_the_old_one(db_session, board, {"as-1": TITLE})

    assert await _categories(db_session) == ["repost"]


async def test_a_source_that_lists_by_place_is_asked_for_the_role_it_left(db_session, monkeypatch, board):
    await _leave_for_a_new_board(db_session, board, track=True)
    monkeypatch.setattr(board.adapter, "location_queries", {"united_states": ["United States"]})

    await board({"as-1": TITLE, "as-2": OTHER})

    assert set(await _held(db_session)) == {"gh-1", "as-1"}, "asked for the role's places, not only the person's"


async def test_a_role_nobody_tracks_is_not_kept(db_session, board):
    await _leave_for_a_new_board(db_session, board, track=False)

    await board({"as-1": TITLE})

    assert set(await _held(db_session)) == {"gh-1"}


async def test_a_tracked_role_that_is_not_on_the_new_board_closes_and_rings(db_session, board):
    await _leave_for_a_new_board(db_session, board, track=True)

    old = await _close_the_old_one(db_session, board, {"as-2": OTHER})

    assert await moved_to(db_session, [old.id]) == {}
    cards = await applications.board(db_session, now=datetime.now(UTC))
    assert [(c["posting_status"], c["moved_to"]) for c in cards] == [("closed", None)]
    assert "closed" in await _categories(db_session)


# --- what counts as moved --------------------------------------------------------


async def _pair(db_session, *, moved: bool = True, new_title: str = TITLE, new_status: str = "open",
                first_seen: datetime = MOVED_AT + timedelta(days=1), **old_fields) -> tuple[Job, Job]:
    await _follow(db_session)
    binding = SourceBinding(company_slug="hex", connector_kind="adapter", connector_id="greenhouse",
                            status="stable", closure_capability="authoritative", created_at=NOW - timedelta(days=90))
    old = make_job("gh-1", company="hex", title=TITLE, first_seen=NOW - timedelta(days=40), last_seen=MOVED_AT,
                   **old_fields)
    new = make_job("as-1", company="hex", title=new_title, first_seen=first_seen, last_seen=NOW, status=new_status)
    db_session.add_all([binding, old, new])
    await db_session.flush()
    await record_source_identity(db_session, binding_id=binding.id, job_id=old.id, source_key=old.dedupe_key, now=NOW)
    if moved:
        assert await record_board_move(db_session, "hex", adapter="ashby", board_token="hex", now=MOVED_AT)
    await db_session.commit()
    return old, new


async def test_the_same_title_alone_is_only_a_maybe(db_session):
    old, new = await _pair(db_session)
    assert await moved_to(db_session, [old.id]) == {old.id: MovedTo(new.id, certain=False)}


@pytest.mark.parametrize(("case", "fields"), [
    ("the company did not move", {"moved": False}),
    ("a senior role is not the staff one", {"new_title": "Senior Product Manager, Notebooks"}),
    ("the new posting is gone too", {"new_status": "closed"}),
    ("it was listed before the move", {"first_seen": MOVED_AT - timedelta(days=3)}),
    ("the role had closed before the move", {"status": "closed", "closed_at": MOVED_AT - timedelta(days=1)}),
])
async def test_what_is_not_a_move(db_session, case, fields):
    old, _new = await _pair(db_session, **fields)
    assert await moved_to(db_session, [old.id]) == {}, case


@pytest.mark.parametrize(("case", "fields", "moved"), [
    ("the same title is on the new board", {}, True),
    ("the company did not move", {"moved": False}, False),
])
async def test_the_role_page_knows_a_move_of_a_role_nobody_saved(api_client, db_session, case, fields, moved):
    old, new = await _pair(db_session, status="closed", closed_at=MOVED_AT + timedelta(days=1), **fields)
    body = (await api_client.get(f"/api/jobs/{old.id}")).json()
    assert (body["status"], body["pursuit"], body["moved"]) == ("closed", None, moved), case
    assert (await api_client.get(f"/api/jobs/{new.id}")).json()["moved"] is False, "the new posting went nowhere"


async def test_a_pair_the_person_said_is_not_one_role_is_not_offered_again(db_session):
    old, new = await _pair(db_session)
    db_session.add(JobLineageLink(job_id=new.id, prior_job_id=old.id, relation="repost", method="title+embedding",
                                  confidence="suspected", status="rejected", detector_version="test", evidence={}))
    await db_session.commit()
    assert await moved_to(db_session, [old.id]) == {}


async def test_a_twin_the_person_called_a_different_role_is_not_offered(db_session):
    old, new = await _pair(db_session)
    db_session.add(JobTwinLink(job_a_id=old.id, job_b_id=new.id, method="title", confidence="suspected",
                               status="rejected", detector_version="test", evidence={"review_outcome": "different"}))
    await db_session.commit()
    assert await moved_to(db_session, [old.id]) == {}


async def test_only_roles_left_behind_by_a_move_are_kept(db_session):
    old, _new = await _pair(db_session)
    kept = await load_left_behind(db_session, {old.id}, {"hex"})
    assert set(kept) == {"hex"} and len(kept["hex"].titles) == 1
    assert await load_left_behind(db_session, {old.id}, {"figma"}) == {}
    assert await load_left_behind(db_session, set(), {"hex"}) == {}
