"""Public route failures and signed recipe changes through the normal scan."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from scripts.prepare_recovery_edition import prepare
from tests.data_editions import Publisher
from tests.factories import NoComp, scope_filter, scope_for
from tracker.agents.operations.search import SearchInput, search
from tracker.config import get_settings
from tracker.connectors.recipes.outcome import (
    RESETS_ABSENCE,
    SourceOutcome,
    classify_source_outcome,
)
from tracker.connectors.recipes.recovery import compile_catalog
from tracker.dataset_editions.manifest import EditionId, Trust
from tracker.dataset_editions.store import Store
from tracker.db.models import (
    Job,
    Notification,
    ProviderPressureState,
    ScrapeRun,
    ScrapeSourceRun,
    SyncScheduleState,
    TrackedCompany,
)
from tracker.provider_pacing import service_pressure_key
from tracker.schema import RawJob
from tracker.settings_store import set_enabled_locations
from tracker.workflows import (
    collection,
    pipeline,
    post_passes,
    recovery,
    recovery_catalog,
    scheduler,
)
from tracker.workflows.collection import collect_sources
from tracker.workflows.collection_types import RunLookups, ScanMode
from tracker.workflows.schedule_status import schedule_payload, scheduler_status

_COMPANY = "sample-studio"
_PRIMARY = "boards-api.greenhouse.io"
_ALTERNATE = "careers.example.test"


def catalog(item: str, *, start_url: str = f"https://{_ALTERNATE}/openings") -> dict:
    return {"format": 1, "routes": [{
        "company": _COMPANY, "adapter": "greenhouse", "board_token": _COMPANY,
        "board_region": None,
        "recipe": {
            "format_version": 1, "kind": "job_listing", "id": "sample-careers",
            "match": {"domains": [_ALTERNATE]},
            "transport": {"mode": "static_http"},
            "listing": {
                "start_url": start_url, "response": "json", "item": item,
                "fields": {
                    "req_id": {"json_path": "id"}, "title": {"json_path": "title"},
                    "url": {"json_path": "absolute_url"}, "locations": {"json_path": "location.name"},
                },
            },
        },
    }]}


def publish(feed: Publisher, edition: str, document: dict, **fields):
    content = json.dumps(document).encode()
    assets = feed.publish(edition, {}, schema={"recovery": "1.0.0"}, datasets={
        "recovery": {"files": {"catalog.json": {
            "sha256": hashlib.sha256(content).hexdigest(), "size": len(content),
        }}},
    }, **fields)
    assets["recovery.catalog.json"] = content
    feed.releases[f"recovery-{edition}"] = feed.releases.pop(f"edition-{edition}")
    return assets


def refresh(store, feed, *, allowed=True):
    return recovery_catalog.refresh(store, feed.trust, allowed=allowed, manual=True, transport=feed.transport)


def test_an_installed_engine_uses_only_vetted_compatible_editions(tmp_path):
    store = Store(tmp_path / "recovery", datasets=("recovery",))
    feed = Publisher()
    publish(feed, "2026.12.01.1", catalog("vacancies"))
    assert refresh(store, feed, allowed=False).status == "not-allowed"
    assert not feed.requests
    assert refresh(store, feed).status == "taken"
    accepted = recovery_catalog.snapshot(store, feed.trust)

    corrupt = publish(feed, "2026.12.02.1", catalog("roles"))
    corrupt["edition.sig"] = b"x" * 64
    assert refresh(store, feed).status == "failed"
    assert recovery_catalog.snapshot(store, feed.trust) == accepted

    invalid = catalog("roles", start_url="https://careers.example.test:8443/openings")
    publish(feed, "2026.12.03.1", invalid)
    assert refresh(store, feed).status == "refused"
    assert recovery_catalog.snapshot(store, feed.trust) == accepted

    publish(feed, "2026.12.04.1", catalog("roles"), withdraws=["2026.12.01.1"])
    assert refresh(store, feed).status == "taken"
    assert recovery_catalog.snapshot(store, feed.trust)[0].plan.item == "roles"
    feed.answer = lambda _: httpx.Response(503)
    assert refresh(store, feed).status == "failed"
    assert recovery_catalog.snapshot(store, feed.trust)[0].plan.item == "roles"


def test_an_edition_one_version_refused_is_examined_again_by_the_next(tmp_path, monkeypatch):
    feed, store = Publisher(), Store(tmp_path / "recovery", datasets=("recovery",))
    publish(feed, "2026.12.01.1", catalog("openings"))

    def cannot_read(_content):
        raise ValueError("a format this version does not know")

    with monkeypatch.context() as older:
        older.setattr(recovery_catalog, "__version__", "0.0.1")
        older.setattr(recovery_catalog, "compile_catalog", cannot_read)
        assert refresh(store, feed).status == "refused"
        assert recovery_catalog.snapshot(store, feed.trust) == ()
    assert refresh(store, feed).status == "taken"
    assert recovery_catalog.snapshot(store, feed.trust)[0].plan.item == "openings"


@pytest.mark.parametrize(("days_old", "used"), [(0, True), (364, True), (366, False)])
def test_catalog_assets_prepared_by_the_publisher_are_usable_by_the_engine_for_a_year(tmp_path, days_old, used):
    feed = Publisher()
    trust = Trust("roleband/roleband-data", feed.trust.release_key, feed.trust.spare_key)
    document = tmp_path / "catalog.json"
    document.write_text(json.dumps(catalog("openings")))
    store = Store(tmp_path / "recovery", datasets=("recovery",), enforce_expiry=True)
    edition = EditionId.parse("2026.12.01.1")
    with store.fetching() as alone, store.staging() as folder:
        assert alone
        output = folder / "release-assets"
        prepare(
            document, output, edition=edition, commit="c" * 40, key=feed.key,
            withdraws=[], now=datetime.now(UTC) - timedelta(days=days_old),
        )
        (output / "recovery").mkdir()
        (output / "recovery.catalog.json").rename(output / "recovery/catalog.json")
        store.take(edition, output, None, compared_with=None)
    assert [route.plan.item for route in recovery_catalog.snapshot(store, trust)] == (["openings"] if used else [])


def _answers(value):
    async def answer():
        return value
    return answer


def job(req_id: int, *, url: str | None = None) -> dict:
    return {
        "id": req_id,
        "title": "Staff Product Manager",
        "absolute_url": url or f"https://{_ALTERNATE}/posting/{req_id}",
        "location": {"name": "Santa Clara, CA, USA"},
        "content": "<p>Build a distributed platform and mentor engineers.</p>",
    }


@pytest.mark.asyncio
async def test_an_existing_install_recovers_via_a_new_recipe_and_keeps_canonical_jobs(
    db_session, scratch_scope, monkeypatch, tmp_path,
):
    store = Store(tmp_path / "recovery", datasets=("recovery",))
    feed = Publisher()
    publish(feed, "2026.12.01.1", catalog("retired_selector"))
    assert refresh(store, feed).status == "taken"
    monkeypatch.setattr(pipeline, "installed_snapshot", lambda: recovery_catalog.snapshot(store, feed.trust))
    monkeypatch.setattr(post_passes, "POST_PASSES", ())
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    await set_enabled_locations(db_session, ["silicon_valley"])

    seen: list[tuple[str, str]] = []
    primary = "healthy"
    secondary = "valid"

    async def serve(_transport, request):
        host, path = request.url.host, request.url.path
        seen.append((host, path))
        if host == _PRIMARY and "/sample-studio/" in path:
            if primary == "throttled":
                return httpx.Response(429, headers={"Retry-After": "3600"})
            if primary == "invalid-json":
                return httpx.Response(200, content=b'{"jobs":')
            rows = {"jobs": [job(101), job(109)]} if primary == "healthy" else {"schema": "changed"}
            return httpx.Response(200, json=rows)
        if host == _PRIMARY and "/healthy-studio/" in path:
            return httpx.Response(200, json={"jobs": [job(201)]})
        if host == _ALTERNATE and path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /posting/\n")
        if host == _ALTERNATE and path == "/openings":
            rows = [job(101), job(102)] if secondary == "valid" else [job(999, url=job(101)["absolute_url"])]
            return httpx.Response(200, json={"openings": rows})
        pytest.fail(f"unexpected collection request {request.url}")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    for slug in (_COMPANY, "healthy-studio"):
        db_session.add(TrackedCompany(slug=slug, board_token=slug, display=slug, adapter="greenhouse"))
    await db_session.commit()
    companies = [_COMPANY, "healthy-studio"]
    seeded = await pipeline.run_pipeline(companies=companies, hydrate=False)
    initial = (await db_session.scalars(select(Job).where(Job.company == _COMPANY))).all()
    assert {row.req_id for row in initial} == {"101", "109"}, seeded["per_source"]
    old_ids = {row.req_id: row.id for row in initial}

    primary = "changed"
    failed = await pipeline.run_pipeline(companies=companies, hydrate=False)
    assert failed["per_source"][_COMPANY]["recovery"]["attempts"][0]["result"] == "unverified-listing"
    assert failed["per_source"]["healthy-studio"]["list_complete"]
    assert failed["closed"] == 0

    publish(feed, "2026.12.02.1", catalog("openings"))
    assert refresh(store, feed).status == "taken"
    primary = "invalid-json"
    succeeded = await pipeline.run_pipeline(companies=companies, hydrate=False)
    source = succeeded["per_source"][_COMPANY]
    assert source["recovery"]["used"] and not source["closure_eligible"]
    assert source["recovery"]["attempts"][0]["verified_postings"] == 2
    assert succeeded["closed"] == 0
    current = (await db_session.scalars(select(Job).where(Job.company == _COMPANY))).all()
    assert {row.req_id for row in current} == {"101", "102", "109"}
    assert all(row.status == "open" for row in current)
    assert all(row.id == old_ids[row.req_id] for row in current if row.req_id in old_ids)
    assert not (await db_session.scalars(select(Notification).where(
        Notification.run_id == succeeded["run_id"], Notification.category.in_(("sync_warning", "sync_failed")),
    ))).all()

    seen.clear()
    preferred = await pipeline.run_pipeline(companies=companies, hydrate=False)
    assert not any("/sample-studio/" in path for _, path in seen)
    assert (_ALTERNATE, "/openings") in seen
    assert any("/healthy-studio/" in path for _, path in seen)
    now = datetime.now(UTC)
    async with scratch_scope() as session:
        _, bindings = await scheduler._ensure_state(session, now, get_settings())
        bound = next(binding for binding in bindings.values() if binding.company_slug == _COMPANY)
        work = scheduler.DueWork(bound.id, _COMPANY, "greenhouse", ScanMode.RECONCILE, now)
        await scheduler.record_work_result(
            session, work, preferred["per_source"][_COMPANY], now, get_settings(),
        )
        service = await session.get(ProviderPressureState, "greenhouse")
        assert service is not None and service.cooldown_until is None
    read_count = len(seen)
    answer = await search(db_session, SearchInput(company=[_COMPANY]), workspace_id="recovery-test")
    assert {row.id for row in current} <= {row[0] for row in answer.page.rows}
    assert len(seen) == read_count

    secondary = "wrong-employer"
    primary = "healthy"
    rolled_back = await pipeline.run_pipeline(companies=companies, hydrate=False)
    final = rolled_back["per_source"][_COMPANY]
    assert final["list_complete"] and final["recovery"]["attempts"][0]["result"] == "identity-mismatch"
    assert not await db_session.scalar(select(Job.id).where(Job.req_id == "999"))

    primary = "throttled"
    later = recovery.utcnow() + recovery.PROBE_INTERVAL + timedelta(seconds=1)
    monkeypatch.setattr(recovery, "utcnow", lambda: later)
    seen.clear()
    held = await pipeline.run_pipeline(companies=companies, hydrate=False)
    assert held["per_source"][_COMPANY]["retry_after_until"]
    assert not held["per_source"][_COMPANY]["board_missing"]
    assert not any(host == _ALTERNATE for host, _ in seen)
    assert any("/healthy-studio/" in path for _, path in seen)


@pytest.mark.asyncio
@pytest.mark.parametrize("closed", [False, True])
async def test_a_recipe_that_states_less_only_records_that_a_held_posting_was_seen(
    db_session, scratch_scope, monkeypatch, closed,
):
    """The recipe has no department and names one place of two, outside the
    scope. The held posting keeps what its own board said and stays visible."""
    monkeypatch.setattr(pipeline, "installed_snapshot", lambda: compile_catalog(json.dumps(catalog("openings")).encode()))
    monkeypatch.setattr(post_passes, "POST_PASSES", ())
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    await set_enabled_locations(db_session, ["silicon_valley"])
    healthy = True

    async def serve(_transport, request):
        if request.url.host == _PRIMARY:
            rows = [{
                **job(ident), "departments": [{"name": "Product Management"}],
                "location": {"name": "New York, NY, USA; Santa Clara, CA, USA"},
            } for ident in (101, 109)]
            return httpx.Response(200, json={"jobs": rows} if healthy else {"schema": "changed"}, request=request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        thin = [{**job(ident), "title": "Product Manager", "location": {"name": "New York, NY, USA"}} for ident in (101, 109)]
        return httpx.Response(200, json={"openings": [*thin, job(110)]}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    db_session.add(TrackedCompany(slug=_COMPANY, board_token=_COMPANY, display=_COMPANY, adapter="greenhouse"))
    await db_session.commit()
    await pipeline.run_pipeline(companies=[_COMPANY], hydrate=False)

    def stated(row):
        return row.title, row.department, row.locations, row.location_groups, row.workplace_type, row.level_band, row.in_scope

    held = {row.req_id: row for row in await db_session.scalars(select(Job).where(Job.company == _COMPANY))}
    before = {req_id: stated(row) for req_id, row in held.items()}
    assert set(before) == {"101", "109"} and before["101"][1] == "Product Management" and before["101"][-1]
    if closed:
        held["109"].status, held["109"].closed_at = "closed", datetime.now(UTC)
    seen = held["109"].last_seen
    await db_session.commit()

    healthy = False
    result = await pipeline.run_pipeline(companies=[_COMPANY], hydrate=False)

    assert result["per_source"][_COMPANY]["recovery"]["used"]
    db_session.expire_all()
    after = {row.req_id: row for row in await db_session.scalars(select(Job).where(Job.company == _COMPANY))}
    assert {req_id: stated(after[req_id]) for req_id in before} == before
    assert after["109"].status == "open" and after["109"].last_seen > seen
    assert after["110"].in_scope and after["110"].locations == ["Santa Clara, CA, USA"], "a new posting is stored from the recipe"
    answer = await search(db_session, SearchInput(company=[_COMPANY]), workspace_id="recovery-fields")
    assert {row[0] for row in answer.page.rows} == {row.id for row in after.values()}


@pytest.mark.asyncio
async def test_a_recovered_row_that_cannot_be_kept_fails_its_company_alone(monkeypatch):
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    annotate = collection.annotate

    def refusing(raw, *args, **kwargs):
        if raw.req_id == "666":
            raise ValueError("this row cannot be read")
        return annotate(raw, *args, **kwargs)

    async def serve(_transport, request):
        if request.url.host == _PRIMARY:
            broken = f"/{_COMPANY}/" in request.url.path
            return httpx.Response(200, json={"schema": "changed"} if broken else {"jobs": [job(201)]}, request=request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        return httpx.Response(200, json={"openings": [job(101), job(666)]}, request=request)

    monkeypatch.setattr(collection, "annotate", refusing)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    plan = recovery.RecoveryPlan(
        candidates=compile_catalog(json.dumps(catalog("openings")).encode()), identities=(("101", job(101)["absolute_url"]),),
    )
    read = await collect_sources(
        {name: {"adapter": "greenhouse", "board_token": name} for name in (_COMPANY, "peer-one", "peer-two")},
        scope_filter(bands=(), roles=(), tracks=(), locations=(), domains=()), NoComp(), max_list=None, hydrate=False,
        max_concurrent_sources=1, lookups=RunLookups(recovery={_COMPANY: plan}),
    )

    assert any("this row cannot be read" in error for error in read[_COMPANY].stats["errors"])
    assert not read[_COMPANY].list_complete and read[_COMPANY].stats["recovery"]["attempts"]
    assert all(read[peer].list_complete for peer in ("peer-one", "peer-two"))


async def _work(session, now: datetime, slug: str) -> tuple[scheduler.DueWork, ProviderPressureState]:
    targets, bindings = await scheduler._ensure_state(session, now, get_settings())
    bound = next(binding for binding in bindings.values() if binding.company_slug == slug)
    provider = targets[slug]["adapter"]
    key = service_pressure_key(provider, targets[slug].get("board_token"), slug)
    pressure = await session.get(ProviderPressureState, key)
    return scheduler.DueWork(bound.id, slug, provider, ScanMode.RECONCILE, now, key), pressure


@pytest.mark.asyncio
@pytest.mark.parametrize("peer", [False, True])
async def test_a_provider_with_one_company_backs_off_without_a_second_to_confirm_it(db_session, scratch_scope, peer):
    """Its one company is all the evidence there will be. With a peer, one
    company's lost connections still leave the shared service available."""
    now = datetime.now(UTC)
    for slug in ("one-studio", *(["two-studio"] if peer else [])):
        db_session.add(TrackedCompany(slug=slug, board_token=slug, display=slug, adapter="lever"))
    await db_session.commit()
    failed = {"outcome": "failed", "errors": ["ReadTimeout"], "failure_scope": "connection"}
    async with scratch_scope() as session:
        work, service = await _work(session, now, "one-studio")
        waits = []
        for _ in range(3):
            service.last_started_at = now
            await scheduler.record_work_result(session, work, failed, now, get_settings())
            schedule = await session.scalar(select(SyncScheduleState).where(SyncScheduleState.binding_id == work.binding_id))
            waits.append(schedule.next_reconcile_at - now)
            now = schedule.next_reconcile_at
        assert (service.state, service.consecutive_pressure_events) == (("ready", 0) if peer else ("backoff", 3))
    step = timedelta(seconds=get_settings().sync_provider_backoff_seconds)
    assert waits == ([step] * 3 if peer else [step, 2 * step, 4 * step])


@pytest.mark.asyncio
@pytest.mark.parametrize("good", [
    {"outcome": "truncated", "recovery": {"used": True, "selected": "workday-facets"}},
    {"outcome": "degraded", "failure_scope": "binding", "recovery": {"used": True, "selected": "workday-facets"}},
])
async def test_a_read_the_facets_completed_ends_the_hosts_backoff(db_session, scratch_scope, good):
    """A board above the result window is never read in full, so its good scans
    are all recovered ones. A recipe's read asked another host and ends nothing."""
    now = datetime.now(UTC)
    db_session.add(TrackedCompany(slug="big-studio", board_token="big.fa.us2.oraclecloud.com|CX", display="Big", adapter="oracle"))
    await db_session.commit()
    async with scratch_scope() as session:
        work, host = await _work(session, now, "big-studio")
        await scheduler.record_work_result(
            session, work, {"outcome": "failed", "errors": ["503"], "failure_scope": "connection"}, now, get_settings(),
        )
        assert (host.state, host.consecutive_pressure_events) == ("backoff", 1)
        by_recipe = {"outcome": "degraded", "recovery": {"used": True, "selected": "a-recipe-revision"}}
        await scheduler.record_work_result(session, work, by_recipe, now + timedelta(days=1), get_settings())
        assert (host.state, host.consecutive_pressure_events) == ("backoff", 1)
        await scheduler.record_work_result(session, work, good, now + timedelta(days=2), get_settings())
        assert (host.state, host.consecutive_pressure_events, host.cooldown_until) == ("ready", 0, None)


@pytest.mark.asyncio
async def test_a_pause_kept_on_the_provider_goes_to_the_company_that_met_it(db_session, scratch_scope):
    """A tenant-hosted provider's row holds the pause one company met, and its
    peers answer from hosts of their own."""
    now = datetime.now(UTC)
    until = now + timedelta(hours=2)
    for slug in ("one-studio", "two-studio"):
        db_session.add(TrackedCompany(
            slug=slug, board_token=f"{slug}.fa.us2.oraclecloud.com|CX", display=slug, adapter="oracle",
        ))
    db_session.add(ProviderPressureState(
        pressure_key="oracle", state="blocked", cooldown_until=until, last_outcome="blocked",
        evidence={"company": "one-studio"},
    ))
    await db_session.commit()
    async with scratch_scope() as session:
        _, met = await _work(session, now, "one-studio")
        _, peer = await _work(session, now, "two-studio")
        assert (met.state, met.cooldown_until) == ("blocked", until)
        assert (peer.state, peer.cooldown_until) == ("ready", None)


@pytest.mark.asyncio
async def test_a_tenant_hosted_provider_is_reported_from_its_hosts(db_session, scratch_scope):
    """The provider's own row can be left from before hosts had theirs."""
    now = datetime.now(UTC)
    for slug in ("one-studio", "two-studio"):
        db_session.add(TrackedCompany(slug=slug, board_token=f"{slug}.fa.us2.oraclecloud.com|CX", display=slug, adapter="oracle"))
    db_session.add(ProviderPressureState(
        pressure_key="oracle", state="blocked", cooldown_until=now - timedelta(days=30), last_outcome="blocked", evidence={},
    ))
    await db_session.commit()

    async def reported(session) -> list[str]:
        targets, bindings = await scheduler._ensure_state(session, now, get_settings())
        payload = schedule_payload(
            bindings=list(bindings.values()), states=list(await session.scalars(select(SyncScheduleState))),
            pressure_rows=list(await session.scalars(select(ProviderPressureState))), targets=targets,
            settings=get_settings(), now=now,
        )
        status = await scheduler_status(session, get_settings(), now, full_reads={})
        return [
            next(row["state"] for row in payload["providers"] if row["provider"] == "oracle"),
            next((row["state"] for row in status["providers"] if row["provider"] == "oracle"), "ready"),
        ]

    async with scratch_scope() as session:
        assert await reported(session) == ["ready", "ready"]
        for slug, expected in (("one-studio", "ready"), ("two-studio", "blocked")):
            work, _ = await _work(session, now, slug)
            await scheduler.record_work_result(session, work, {"outcome": "blocked", "failure_scope": "service"}, now, get_settings())
            await session.flush()
            assert await reported(session) == [expected, expected], "held only while every host is"


@pytest.mark.asyncio
async def test_a_requested_pause_defers_the_companies_it_kept_from_being_asked(monkeypatch):
    """One long Retry-After: the company that got it failed, those behind it on
    the host were never asked, and another host reads on."""
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    asked: list[str] = []

    async def serve(_transport, request):
        asked.append(request.url.path)
        if request.url.host == _PRIMARY and "/two/" in request.url.path:
            return httpx.Response(429, headers={"Retry-After": "3600"}, request=request)
        row = job(1) if request.url.host == _PRIMARY else {
            "id": "a1", "title": "Staff Product Manager", "location": "Santa Clara, CA, USA", "isListed": True,
            "jobUrl": "https://jobs.ashbyhq.com/elsewhere/a1", "descriptionHtml": "<p>Build a platform.</p>",
        }
        return httpx.Response(200, json={"jobs": [row]}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    targets = {name: {"adapter": "greenhouse", "board_token": name} for name in ("one", "two", "three", "four")}
    targets["elsewhere"] = {"adapter": "ashby", "board_token": "elsewhere"}
    scope = scope_filter(bands=(), roles=(), tracks=(), locations=(), domains=())

    read = await collect_sources(targets, scope, NoComp(), max_list=None, hydrate=False, max_concurrent_sources=2)

    outcomes = {
        name: classify_source_outcome({**found.stats, "list_complete": found.list_complete})
        for name, found in read.items()
    }
    assert outcomes["one"] is outcomes["elsewhere"] is SourceOutcome.OK
    assert outcomes["two"] is SourceOutcome.FAILED
    for name in ("three", "four"):
        assert not any(f"/{name}/" in path for path in asked)
        assert outcomes[name] is SourceOutcome.UNATTEMPTED and outcomes[name] not in RESETS_ABSENCE
        assert read[name].stats["deferred_reason"] and not read[name].stats["errors"]


@pytest.mark.asyncio
async def test_a_short_pause_skips_no_company_behind_it(monkeypatch):
    """One company's address stays busy and asks for a second. Its own read
    fails and every company behind it on the host is read."""
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)

    async def serve(_transport, request):
        if "/two/" in request.url.path:
            return httpx.Response(503, headers={"Retry-After": "1"}, request=request)
        return httpx.Response(200, json={"jobs": [job(1)]}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    names = ("one", "two", "three", "four", "five")
    scope = scope_filter(bands=(), roles=(), tracks=(), locations=(), domains=())
    read = await collect_sources(
        {name: {"adapter": "greenhouse", "board_token": name} for name in names},
        scope, NoComp(), max_list=None, hydrate=False, max_concurrent_sources=2,
    )
    outcomes = {
        name: classify_source_outcome({**found.stats, "list_complete": found.list_complete})
        for name, found in read.items()
    }
    assert outcomes == {name: SourceOutcome.FAILED if name == "two" else SourceOutcome.OK for name in names}


@pytest.mark.asyncio
async def test_a_short_pause_on_one_posting_costs_that_posting_s_text_alone(monkeypatch):
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr(get_settings(), "scraper_max_retries", 0)

    async def serve(_transport, request):
        if request.method != "POST":
            if request.url.path.endswith("JR2"):
                return httpx.Response(503, headers={"Retry-After": "1"}, request=request)
            info = {"jobDescription": "<p>Build things.</p>", "location": "Santa Clara, CA, USA"}
            return httpx.Response(200, json={"jobPostingInfo": info}, request=request)
        return httpx.Response(200, request=request, json={"total": 6, "facets": [], "jobPostings": [{
            "title": "Staff Product Manager", "externalPath": f"/job/Santa-Clara/Staff-Product-Manager_JR{n}",
            "bulletFields": [f"JR{n}"], "locationsText": "Santa Clara, CA, USA",
        } for n in range(6)]})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    scope = scope_for(RawJob(
        company="acme", req_id="JR0", title="Staff Product Manager", url="https://example.test/1",
        locations=["Santa Clara, CA, USA"],
    ))
    target = {"adapter": "workday", "board_token": "acme.wd5.myworkdayjobs.com|acme|Careers", "consent": "agreed"}
    found = (await collect_sources(
        {"acme": target}, scope, NoComp(), max_list=None, hydrate=True, max_concurrent_sources=1,
    ))["acme"]
    assert found.list_complete and len(found.enriched) == 6
    assert classify_source_outcome({**found.stats, "list_complete": True}) is SourceOutcome.OK


@pytest.mark.asyncio
async def test_a_site_that_hangs_gets_its_recovery_read(monkeypatch):
    """The silence used up the company's own time, and the recipe has its own."""
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)
    monkeypatch.setattr("tracker.workflows.outage.network_up", _answers(True))
    now = [0.0]

    async def serve(_transport, request):
        if request.url.host == _PRIMARY:
            now[0] += 100
            raise httpx.ReadTimeout("no answer", request=request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        return httpx.Response(200, json={"openings": [job(101), job(102)]}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    plan = recovery.RecoveryPlan(
        candidates=compile_catalog(json.dumps(catalog("openings")).encode()),
        identities=(("101", job(101)["absolute_url"]),),
    )
    scope = scope_filter(bands=(), roles=(), tracks=(), locations=(), domains=())
    found = (await collect_sources(
        {_COMPANY: {"adapter": "greenhouse", "board_token": _COMPANY}}, scope, NoComp(), max_list=None, hydrate=False,
        max_concurrent_sources=1, source_stall_seconds=90, monotonic=lambda: now[0],
        lookups=RunLookups(recovery={_COMPANY: plan}),
    ))[_COMPANY]
    assert [attempt["result"] for attempt in found.stats["recovery"]["attempts"]] == ["verified"]
    assert found.stats["recovery"]["used"] and not found.list_complete


@pytest.mark.asyncio
async def test_a_recipe_that_fails_recovers_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0)

    async def serve(_transport, request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404, request=request)
        return httpx.Response(200, json={"schema": "changed"}, request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", serve)
    plan = recovery.RecoveryPlan(
        candidates=compile_catalog(json.dumps(catalog("openings")).encode()),
        identities=(("101", job(101)["absolute_url"]),),
    )
    found = (await collect_sources(
        {_COMPANY: {"adapter": "greenhouse", "board_token": _COMPANY}},
        scope_filter(bands=(), roles=(), tracks=(), locations=(), domains=()), NoComp(), max_list=None, hydrate=False,
        max_concurrent_sources=1, lookups=RunLookups(recovery={_COMPANY: plan}),
    ))[_COMPANY]
    assert [attempt["result"] != "verified" for attempt in found.stats["recovery"]["attempts"]] == [True]
    assert not found.stats["recovery"].get("used")


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_scope", ["binding", "connection"])
async def test_a_failing_company_with_its_own_scan_time_is_asked_ever_less_often(
    db_session, scratch_scope, failure_scope,
):
    """The plan spaces the companies it reads. One read at an hour of its own
    waits twice as long after each failure, is still read at that hour, and
    leaves the provider ready for its peers."""
    now = datetime.now(UTC).replace(hour=10, minute=0, second=0, microsecond=0)
    for slug in ("one-studio", "two-studio"):
        db_session.add(TrackedCompany(slug=slug, board_token=slug, display=slug, adapter="lever"))
    await db_session.commit()
    settings = get_settings()
    step = timedelta(seconds=settings.sync_provider_backoff_seconds)
    async with scratch_scope() as session:
        work, service = await _work(session, now, "one-studio")
        schedule = await session.scalar(select(SyncScheduleState).where(SyncScheduleState.binding_id == work.binding_id))
        schedule.reconcile_anchor_minute, schedule.schedule_timezone = 10 * 60, "UTC"
        peer = await session.scalar(select(SyncScheduleState).where(SyncScheduleState.binding_id != work.binding_id))

        async def recorded(at, outcome, mode=ScanMode.RECONCILE, company=work.company_slug, binding=work.binding_id):
            run = ScrapeRun(status="partial", started_at=at)
            session.add(run)
            await session.flush()
            session.add(ScrapeSourceRun(
                run_id=run.id, binding_id=binding, company_slug=company, provider_key="lever",
                scan_mode=mode.value, outcome=outcome.value, started_at=at, finished_at=at, stats={},
            ))

        async def read(at, outcome):
            good = outcome is SourceOutcome.OK
            await recorded(at, outcome)
            await scheduler.record_work_result(session, work, {
                "outcome": outcome.value, "errors": [], "scanned": 500, "list_complete": good,
                "closure_eligible": good, "failure_scope": None if good else failure_scope,
            }, at, settings)
            return schedule.next_reconcile_at

        at, waits = now, []
        while at < now + timedelta(days=1):
            due = await read(at, SourceOutcome.DEGRADED)
            # None of these is this company's own failed read, nor an answer to it.
            await recorded(at, SourceOutcome.DEGRADED, company="two-studio", binding=peer.binding_id)
            await recorded(at, SourceOutcome.DEGRADED, mode=ScanMode.DISCOVERY)
            await recorded(at, SourceOutcome.UNATTEMPTED)
            waits.append(due - at)
            at = due
        assert waits[:4] == [step, 2 * step, 4 * step, 8 * step]
        assert at == now + timedelta(days=1), "the hour the person chose still stands"
        assert service.state == "ready"
        await read(at, SourceOutcome.OK)
        later = at + timedelta(days=1, hours=2)
        assert await read(later, SourceOutcome.DEGRADED) == later + step, "a good read starts the count again"
        # One cut short, by our time or a sleeping computer, waits as a failed one does.
        for tries, outcome in enumerate((SourceOutcome.BOUNDED, SourceOutcome.SUSPENDED, SourceOutcome.DEGRADED), start=1):
            assert await read(later, outcome) == later + step * 2 ** tries, outcome
        for _ in range(3):
            assert await read(later, SourceOutcome.TRUNCATED) == at + timedelta(days=2), "past our page ceiling, no retry helps"
        assert await read(later, SourceOutcome.DEGRADED) == later + step, "a listing past the ceiling was no failure"
        # One the plan reads is spaced by the plan (`left_to_read`), which this deadline would hold back.
        schedule.reconcile_anchor_minute = None
        assert await read(later, SourceOutcome.DEGRADED) == later + step


@pytest.mark.asyncio
async def test_a_lifted_denial_frees_companies_on_tenant_hosts(db_session, scratch_scope, monkeypatch):
    """The provider's own row holds every tenant, so lifting the policy must
    clear it as well as the hosts' rows."""
    now = datetime.now(UTC)
    db_session.add(TrackedCompany(
        slug="one-studio", board_token="one.fa.us2.oraclecloud.com|CX", display="One", adapter="oracle",
    ))
    db_session.add(ProviderPressureState(pressure_key="oracle", state="policy_denied", evidence={"reason": "policy"}))
    await db_session.commit()

    monkeypatch.setattr(get_settings(), "sync_policy_denied_providers", frozenset({"oracle"}))
    assert "one-studio" not in {item.company_slug for item in (await scheduler.plan_tick(now)).work}
    db_session.expire_all()
    assert (await db_session.get(ProviderPressureState, "oracle")).state == "policy_denied"

    monkeypatch.setattr(get_settings(), "sync_policy_denied_providers", frozenset())
    assert "one-studio" in {item.company_slug for item in (await scheduler.plan_tick(now)).work}


@pytest.mark.asyncio
async def test_tenant_pressure_survives_ticks_without_pausing_sibling_hosts(db_session, scratch_scope):
    now = datetime.now(UTC)
    for slug, token in (
        ("one-studio", "wd1.myworkdaysite.com|careers|one"),
        ("one-sibling", "wd1.myworkdaysite.com|careers|two"),
        ("other-studio", "wd2.myworkdaysite.com|careers|other"),
    ):
        db_session.add(TrackedCompany(
            slug=slug, board_token=token, display=slug, adapter="workday",
            scan_on_schedule=True,
        ))
    await db_session.commit()
    # User-directed bindings need consent before they are automatic.
    from tracker.company_store import record_consent

    for slug in ("one-studio", "one-sibling", "other-studio"):
        company = await db_session.get(TrackedCompany, slug)
        record_consent(company, "Follow this company on Workday.", scan_on_schedule=True)
    await db_session.commit()
    async with scratch_scope() as session:
        bindings = (await scheduler._ensure_state(session, now, get_settings()))[1]
        one = next(binding for binding in bindings.values() if binding.company_slug == "one-studio")
        work = scheduler.DueWork(
            one.id, one.company_slug, "workday", ScanMode.RECONCILE, now, "workday:wd1.myworkdaysite.com",
        )
        await scheduler.record_work_result(session, work, {
            "outcome": "blocked", "failure_scope": "service",
            "retry_after_until": (now + timedelta(hours=1)).isoformat(),
        }, now, get_settings())
    due = (await scheduler.plan_tick(now + timedelta(minutes=5))).work
    assert "other-studio" in {item.company_slug for item in due}
    assert {"one-studio", "one-sibling"}.isdisjoint(item.company_slug for item in due)
    assert (await db_session.get(ProviderPressureState, "workday:wd1.myworkdaysite.com")).state == "blocked"
