"""Two writers of what the Board shows, at the same moment.

A save of the radar, a team rule, an accepted suggestion and the passes that
re-read levels and subjects each change what `jobs.in_scope` is projected from, or project it. Each runs in
its own transaction, so a writer that reads the saved filters before the other
commits, and writes after it, puts the Board back on filters nobody has saved
any more, and no later write corrects it until the next save.

Each test holds a real save open, starts the second writer beside it until that
one queues, then lets the save commit. The rule asserted is the outcome: every
posting's `in_scope` is what projecting the stored scope once more gives, and
neither person's change is lost. Real Postgres; every read-back is a fresh session.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from tests.barriers import until_waiting
from tracker.api.routers.settings import SettingsPayload, write_board_scope
from tracker.api.scope_saves import begin_scope_save
from tracker.db.models import CompanyScopeRule, Job, ProfileSuggestion, TrackedCompany
from tracker.scope.projection import recompute_saved_scope
from tracker.settings_store import get_enabled_domains
from tracker.workflows import post_passes, relevel
from tracker.workflows.relevel import relevel_jobs

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

T0 = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
STAFF_IN_UK = {
    "enabled_role_groups": ["software_engineering"],
    "enabled_seniority_bands": ["staff"],
    "enabled_role_tracks": ["technical"],
    "enabled_location_groups": ["uk"],
    "enabled_domain_groups": ["ai_ml"],
}
STAFF_IN_FRANCE = {**STAFF_IN_UK, "enabled_location_groups": ["france"]}


def _job(key: str, **over) -> Job:
    row = {
        "company": "acme", "req_id": key, "dedupe_key": f"acme:{key}",
        "title": "Staff Software Engineer", "url": f"https://careers.example.test/acme/{key}",
        "locations": ["London, UK"], "location_groups": ["uk"], "domains": ["ai_ml"],
        "workplace_type": "onsite", "level_band": "staff", "level_confidence": "confirmed",
        "family": "software_engineering", "track": "technical", "comp_currency": "USD",
        "status": "open", "in_scope": True, "first_seen": T0, "last_seen": T0,
        "description_sections": [],
    }
    row.update(over)
    return Job(**row)


@pytest_asyncio.fixture
async def radar(db_session, api_client):
    """A radar on London, one posting there, one in Paris, one in London with a
    team a rule can name."""
    db_session.add(TrackedCompany(
        slug="acme", display="Acme", adapter="greenhouse", status="active", enabled=True,
        visible=True, source="catalog", role_catalog_status="ready",
    ))
    db_session.add_all([
        _job("london"), _job("ads", team="Ads Sales"),
        _job("paris", locations=["Paris, France"], location_groups=["france"]),
        _job("paris_ads", locations=["Paris, France"], location_groups=["france"], team="Ads Sales"),
    ])
    await db_session.commit()
    # Each posting holds what its title reads, so a later re-read writes only
    # the row a test made stale.
    await relevel_jobs(db_session)
    await db_session.commit()
    assert (await api_client.put("/api/settings", json=STAFF_IN_UK)).status_code == 200
    assert await _on_the_radar(db_session) == {"london", "ads"}
    return async_sessionmaker(db_session.bind, expire_on_commit=False)


async def _on_the_radar(db_session) -> set[str]:
    async with async_sessionmaker(db_session.bind)() as session:
        return set((await session.scalars(select(Job.req_id).where(Job.in_scope))).all())


async def _beside_a_save(db_session, factory, second, scope=STAFF_IN_FRANCE):
    """Hold a save open, start `second` beside it, commit the save once
    `second` queues on it. Returns what `second` answered."""
    async with factory() as saving:
        await write_board_scope(saving, SettingsPayload(**scope))
        other = asyncio.create_task(second)
        await until_waiting(db_session.bind, other)
        assert not other.done(), "the second writer waits for the save"
        await saving.commit()
    return await asyncio.wait_for(other, 30)


async def _is_current(factory) -> None:
    async with factory() as session:
        assert await recompute_saved_scope(session) == 0, "the Board is on filters nobody has saved"


async def test_a_rule_added_during_a_save_keeps_the_saved_filters(db_session, api_client, radar):
    answer = await _beside_a_save(db_session, radar, api_client.post(
        "/api/scope/rules", json={"company": "acme", "kind": "team", "value": "Ads Sales"},
    ))
    assert answer.status_code == 200, answer.text
    assert await _on_the_radar(db_session) == {"paris"}
    await _is_current(radar)


async def test_a_rule_removed_during_a_save_keeps_the_saved_filters(db_session, api_client, radar):
    rule = CompanyScopeRule(company="acme", kind="team", value="Ads Sales", created_at=T0)
    db_session.add(rule)
    await db_session.commit()
    answer = await _beside_a_save(db_session, radar, api_client.delete(f"/api/scope/rules/{rule.id}"))
    assert answer.status_code == 200, answer.text
    assert await _on_the_radar(db_session) == {"paris", "paris_ads"}
    await _is_current(radar)


def _suggest(world: str) -> ProfileSuggestion:
    basis = {
        "score": 3.0, "favorited": 1, "pursued": 0, "dismissed_wrong_domain": 0, "dismissed_other": 0,
        "sectors": [], "intent_matched": False, "background": False,
    }
    return ProfileSuggestion(
        kind="world_on", payload={"world": world}, basis=basis, dedupe_key=f"world_on:{world}", status="pending",
    )


async def _accept(api_client, suggestion):
    answer = await api_client.post(f"/api/profile/suggestions/{suggestion.id}/accept")
    assert answer.status_code == 200, answer.text


async def test_a_suggestion_accepted_during_a_save_adds_to_what_was_saved(db_session, api_client, radar):
    suggestion = _suggest("payments_fintech")
    db_session.add(suggestion)
    await db_session.commit()
    await _beside_a_save(
        db_session, radar, _accept(api_client, suggestion),
        {**STAFF_IN_FRANCE, "enabled_domain_groups": ["ai_ml", "cloud_infra"]},
    )
    async with radar() as session:
        assert set(await get_enabled_domains(session)) == {"ai_ml", "cloud_infra", "payments_fintech"}
    assert await _on_the_radar(db_session) == {"paris", "paris_ads"}
    await _is_current(radar)


async def test_two_suggestions_accepted_together_are_both_kept(db_session, api_client, radar):
    rows = [_suggest("payments_fintech"), _suggest("cloud_infra")]
    db_session.add_all(rows)
    await db_session.commit()
    await asyncio.gather(*(_accept(api_client, row) for row in rows))
    async with radar() as session:
        assert set(await get_enabled_domains(session)) == {"ai_ml", "payments_fintech", "cloud_infra"}


async def _relevel(factory):
    async with factory() as session:
        counts = await relevel_jobs(session)
        await session.commit()
        return counts


async def test_a_level_re_read_during_a_save_keeps_the_saved_filters(db_session, radar):
    """A row whose stored band is not what its title reads makes the pass write."""
    db_session.add(_job("stale", level_band="entry", in_scope=False))
    await db_session.commit()
    assert (await _beside_a_save(db_session, radar, _relevel(radar)))["relevelled"] == 1
    assert await _on_the_radar(db_session) == {"paris", "paris_ads"}
    await _is_current(radar)


async def _reclassify(factory):
    async with factory() as session:
        return await post_passes.reclassify_domains(session)


@pytest.mark.parametrize(("module", "write", "run", "stale"), [
    (relevel, "set_job_levels", _relevel, {"level_band": "entry"}),
    (post_passes, "set_job_domains", _reclassify, {"domains": None}),
], ids=["levels", "subjects"])
async def test_a_save_during_a_pass_that_writes_postings_waits_and_both_finish(
    db_session, radar, monkeypatch, module, write, run, stale
):
    """The pass writes a posting the save moves too: each holding what the
    other needs would end one of them."""
    db_session.add(_job("stale", in_scope=True, **stale))
    await db_session.commit()
    written, go = asyncio.Event(), asyncio.Event()
    real = getattr(module, write)

    async def paused(session, changes):
        await real(session, changes)
        written.set()
        await go.wait()

    monkeypatch.setattr(module, write, paused)
    running = asyncio.create_task(run(radar))
    await asyncio.wait_for(written.wait(), 10)

    async def save():
        async with radar() as session:
            await write_board_scope(session, SettingsPayload(**STAFF_IN_FRANCE))
            await session.commit()

    saving = asyncio.create_task(save())
    await until_waiting(db_session.bind, saving)
    go.set()
    results = await asyncio.wait_for(asyncio.gather(running, saving, return_exceptions=True), 30)
    assert not [result for result in results if isinstance(result, BaseException)], results
    assert "london" not in await _on_the_radar(db_session)
    await _is_current(radar)


async def test_the_same_rule_added_twice_at_once_is_one_rule(db_session, api_client, radar):
    rule = {"company": "acme", "kind": "team", "value": "Ads Sales"}
    answers = await asyncio.gather(*(api_client.post("/api/scope/rules", json=rule) for _ in range(2)))
    assert [answer.status_code for answer in answers] == [200, 200]
    assert sorted(answer.json()["created"] for answer in answers) == [False, True]
    assert await _on_the_radar(db_session) == {"london"}


async def test_a_suggestion_being_accepted_cannot_be_dismissed(db_session, api_client, radar):
    """Read as pending by both, it would end dismissed with its subject on the radar."""
    suggestion = _suggest("payments_fintech")
    db_session.add(suggestion)
    await db_session.commit()
    async with radar() as accepting:
        await begin_scope_save(accepting)
        (await accepting.get(ProfileSuggestion, suggestion.id)).status = "accepted"
        await accepting.flush()
        dismissal = asyncio.create_task(api_client.post(f"/api/profile/suggestions/{suggestion.id}/dismiss"))
        await until_waiting(db_session.bind, dismissal)
        await accepting.commit()
    assert (await asyncio.wait_for(dismissal, 30)).status_code == 409
    async with radar() as session:
        assert (await session.get(ProfileSuggestion, suggestion.id)).status == "accepted"
