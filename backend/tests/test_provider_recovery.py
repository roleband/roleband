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
from tests.factories import NoComp, scope_filter
from tracker.agents.operations.search import SearchInput, search
from tracker.config import get_settings
from tracker.connectors.recipes.outcome import (
    RESETS_ABSENCE,
    SourceOutcome,
    classify_source_outcome,
)
from tracker.dataset_editions.manifest import EditionId, Trust
from tracker.dataset_editions.store import Store
from tracker.db.models import Job, Notification, ProviderPressureState, TrackedCompany
from tracker.settings_store import set_enabled_locations
from tracker.workflows import pipeline, post_passes, recovery, recovery_catalog, scheduler
from tracker.workflows.collection import collect_sources
from tracker.workflows.collection_types import ScanMode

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


def test_catalog_assets_prepared_by_the_publisher_are_usable_by_the_engine(tmp_path):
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
            withdraws=[], now=datetime.now(UTC),
        )
        (output / "recovery").mkdir()
        (output / "recovery.catalog.json").rename(output / "recovery/catalog.json")
        store.take(edition, output, None, compared_with=None)
    assert recovery_catalog.snapshot(store, trust)[0].plan.item == "openings"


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
