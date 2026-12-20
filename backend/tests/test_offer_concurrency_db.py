"""Two saves of one offer at once.

An application's first offer and the calculator's own offer are each one row
(`pursuit_offers.pursuit_id` is unique, and one row has none). Two writes that
both find no row would both insert it, and the second would fail on the
constraint. Each write takes the offer's lock before it reads, so the second
waits for the first, then reads what it wrote: an application's offer is
refused as moved, and the calculator's offer is written over, its last writer
winning.

Each test holds the first write's transaction open, starts the second beside
it, waits until Postgres reports it queued, then commits the first.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tests.factories import add_pursuit, make_job
from tracker.db.models import PursuitOffer
from tracker.user_profile.offer import OfferMoved, save_offer, write_application_offer

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 12, 20, 9, tzinfo=UTC)
TERMS = {
    "company": "northwind", "listed": True, "base": 200_000, "bonus_pct": 10, "vehicle": "rsu",
    "grant_unit": "dollars", "grant": 400_000, "strike": None, "price": None, "vesting": [25, 25, 25, 25],
    "sign_on": [None, None],
}


async def _offers(factory) -> list[tuple[int | None, float]]:
    async with factory() as session:
        rows = await session.execute(select(PursuitOffer.pursuit_id, PursuitOffer.terms["base"].as_float()))
        return sorted(tuple(row) for row in rows)


async def test_a_second_first_offer_waits_and_is_refused_as_moved(db_session):
    job = make_job("n1", company="northwind")
    db_session.add(job)
    await db_session.flush()
    pursuit, _ = await add_pursuit(db_session, job.id, stage="offer")
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async def second() -> PursuitOffer:
        async with factory() as session:
            offer = await write_application_offer(
                session, job.id, {"terms": {**TERMS, "base": 210_000}}, expected_revision=0, now=NOW,
            )
            await session.commit()
            return offer

    async with factory() as first:
        await write_application_offer(first, job.id, {"terms": TERMS}, expected_revision=0, now=NOW)
        racing = asyncio.create_task(second())
        await until_waiting(db_session.bind, racing)
        queued = not racing.done()
        await first.commit()
    (outcome,) = await asyncio.gather(racing, return_exceptions=True)

    assert queued, "the second write waits for the first one's lock"
    assert isinstance(outcome, OfferMoved), outcome
    assert outcome.current is not None and outcome.current.terms["base"] == 200_000
    assert await _offers(factory) == [(pursuit.id, 200_000)]


async def test_two_saves_of_the_calculators_offer_keep_one_offer_the_last_one(db_session):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    def saved(base: int) -> dict:
        return {"inputs": {**TERMS, "base": base}, "answered": [], "started_from": None}

    async def second() -> dict:
        async with factory() as session:
            answer = await save_offer(session, saved(220_000), NOW)
            await session.commit()
            return answer

    async with factory() as first:
        await save_offer(first, saved(200_000), NOW)
        racing = asyncio.create_task(second())
        await until_waiting(db_session.bind, racing)
        queued = not racing.done()
        await first.commit()
    (outcome,) = await asyncio.gather(racing, return_exceptions=True)

    assert queued, "the second save waits for the first one's lock"
    assert not isinstance(outcome, Exception), outcome
    assert await _offers(factory) == [(None, 220_000)]
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(PursuitOffer)) == 1
