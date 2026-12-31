from __future__ import annotations

import asyncio
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from tracker.config import get_settings
from tracker.connectors import BreakerPool, RateLimiterPool, build_adapter
from tracker.db.models import Job, TrackedCompany
from tracker.platform import ratelimit, workday_cooldown
from tracker.platform.http import RetryPolicy, request_with_retry, stream_with_retry
from tracker.platform.transport_tally import tally_transport
from tracker.platform.workday_cooldown import WorkdayRateLimited
from tracker.schema import CheckRequest
from tracker.workflows import pipeline, posting_checks, scheduler
from tracker.workflows.collection_types import ScanMode
from tracker.workflows.post_passes import backfill_missing_descriptions

_HOST = "example.wd5.myworkdayjobs.com"
_PEER = "other.wd5.myworkdayjobs.com"
_NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)
_JOB_PATH = "/job/London/Staff-Product-Manager_JR1"


@pytest.fixture
def shared_clock(tmp_path, monkeypatch):
    class Clock:
        now = _NOW

        def advance(self, seconds: int) -> None:
            self.now += timedelta(seconds=seconds)

    moment = Clock()
    monkeypatch.setattr(ratelimit, "_shared_dir", tmp_path)
    monkeypatch.setattr(workday_cooldown, "_now", lambda: moment.now.timestamp())
    monkeypatch.setattr(get_settings(), "scraper_min_delay_seconds", 0.0)
    return moment


@pytest.mark.asyncio
@pytest.mark.parametrize(("retry_after", "seconds"), [
    ("30", 30),
    (format_datetime(_NOW + timedelta(seconds=300), usegmt=True), 300),
    ("315360000", 86_400),
    (format_datetime(_NOW + timedelta(days=365), usegmt=True), 86_400),
    (None, 900),
    ("later", 900),
    ("²", 900),
])
async def test_first_workday_429_holds_the_actual_host_across_request_paths(
    shared_clock, monkeypatch, retry_after, seconds,
):
    requests = []
    headers = [(b"Retry-After", retry_after.encode("latin-1"))] if retry_after is not None else []

    async def respond(_transport, request):
        requests.append((request.method, request.url.host))
        if request.url.host == "api.lever.co":
            return httpx.Response(302, headers={"Location": f"https://{_HOST}/Careers{_JOB_PATH}"})
        if request.method == "POST":
            return httpx.Response(429, headers=headers)
        return httpx.Response(200, json={"jobPostingInfo": {"jobReqId": "JR1"}})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    # A throttle reached through a listing POST must hold a different career
    # site on the host and a posting check that redirects to the host.
    async with build_adapter("example", "workday", f"{_HOST}|Careers", location_groups=["uk"]) as board:
        with tally_transport() as tally, pytest.raises(WorkdayRateLimited) as error:
            _ = [job async for job in board.fetch()]
    assert error.value.attempted
    assert error.value.retry_after == seconds
    assert (tally.requests, tally.retries) == (1, 0)
    assert requests == [("POST", _HOST)]

    now = shared_clock.now
    due = scheduler.DueWork(1, "example", "workday", ScanMode.RECONCILE, now, f"workday:{_HOST}")
    assert not scheduler.work_eligible(due, {}, now)
    target = posting_checks._Target("lever-example", "lever", "example", None, None)
    answers = await posting_checks._ask(
        target, [CheckRequest(1, "posting-one")], limiter_pool=RateLimiterPool(), breaker_pool=BreakerPool(),
    )
    assert not answers
    assert requests == [("POST", _HOST), ("GET", "api.lever.co")]

    async with httpx.AsyncClient() as client:
        other_site = f"https://{_HOST}/wday/cxs/example/OtherCareers{_JOB_PATH}"
        with pytest.raises(WorkdayRateLimited) as blocked:
            async with stream_with_retry(client, "GET", other_site, retry=RetryPolicy()):
                pytest.fail("a streaming request reached a cooling host")
        assert not blocked.value.attempted

        peer = await request_with_retry(client, "GET", f"https://{_PEER}{_JOB_PATH}", retry=RetryPolicy())
        assert peer.status_code == 200
        shared_clock.advance(seconds - 1)
        assert not scheduler.work_eligible(due, {}, shared_clock.now)
        with pytest.raises(WorkdayRateLimited):
            await request_with_retry(client, "GET", other_site, retry=RetryPolicy())
        shared_clock.advance(1)
        assert scheduler.work_eligible(due, {}, shared_clock.now)
        response = await request_with_retry(client, "GET", other_site, retry=RetryPolicy())
        assert response.status_code == 200
    assert requests == [("POST", _HOST), ("GET", "api.lever.co"), ("GET", _PEER), ("GET", _HOST)]


@pytest.mark.asyncio
async def test_only_one_probe_can_retry_workday_and_a_second_429_extends_the_hold(shared_clock):
    # A second client represents an independent worker with its own pools.
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def respond(_request):
        nonlocal calls
        calls += 1
        if calls == 2:
            started.set()
            await release.wait()
        return httpx.Response(200 if calls == 3 else 429)

    transport = httpx.MockTransport(respond)
    url = f"https://{_HOST}/wday/cxs/example/Careers/jobs"
    async with httpx.AsyncClient(transport=transport) as scan, httpx.AsyncClient(transport=transport) as refresh:
        with pytest.raises(WorkdayRateLimited, match="HTTP 429"):
            await request_with_retry(scan, "POST", url, retry=RetryPolicy())
        shared_clock.advance(900)
        probe = asyncio.create_task(request_with_retry(scan, "POST", url, retry=RetryPolicy()))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            with pytest.raises(WorkdayRateLimited) as blocked:
                await request_with_retry(refresh, "POST", url, retry=RetryPolicy())
            assert not blocked.value.attempted and calls == 2
        finally:
            release.set()
        with pytest.raises(WorkdayRateLimited) as throttled:
            await probe
        assert throttled.value.retry_after == 1800
        shared_clock.advance(1799)
        with pytest.raises(WorkdayRateLimited):
            await request_with_retry(refresh, "POST", url, retry=RetryPolicy())
        shared_clock.advance(1)
        assert (await request_with_retry(refresh, "POST", url, retry=RetryPolicy())).status_code == 200
        with pytest.raises(WorkdayRateLimited) as fresh:
            await request_with_retry(scan, "POST", url, retry=RetryPolicy())
        assert fresh.value.retry_after == 900
    assert calls == 4


@pytest.mark.asyncio
async def test_a_fresh_process_observes_a_streaming_workday_throttle(tmp_path, shared_clock):
    url = f"https://{_HOST}/wday/cxs/example/Careers/jobs"
    transport = httpx.MockTransport(lambda _request: httpx.Response(429, headers={"Retry-After": "600"}))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(WorkdayRateLimited) as throttled:
            async with stream_with_retry(client, "GET", url, retry=RetryPolicy()):
                pytest.fail("the throttled stream was opened")
    assert throttled.value.attempted

    script = textwrap.dedent(f"""
        import asyncio
        from pathlib import Path
        import httpx
        from tracker.platform import workday_cooldown
        from tracker.platform.http import RetryPolicy, request_with_retry
        from tracker.platform.ratelimit import enable_shared_pacing

        async def main():
            def unexpected_request(request):
                raise AssertionError(f"cooling host got {{request.method}} {{request.url}}")

            workday_cooldown._now = lambda: {_NOW.timestamp()!r}
            enable_shared_pacing(Path({str(tmp_path)!r}))
            async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected_request)) as client:
                try:
                    await request_with_retry(client, "POST", {url!r}, retry=RetryPolicy())
                except workday_cooldown.WorkdayRateLimited as error:
                    assert not error.attempted and error.retry_after == 600
                else:
                    raise AssertionError("fresh worker ignored the cooldown")

        asyncio.run(main())
    """)
    subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1], check=True, timeout=30)


@pytest.mark.asyncio
@pytest.mark.parametrize("retry_after", ["600", None])
async def test_description_backfill_429_defers_the_same_host_for_a_manual_scan(
    db_session, scratch_scope, monkeypatch, shared_clock, retry_after,
):
    headers = {"Retry-After": retry_after} if retry_after else {}
    sent = []

    async def respond(_transport, request):
        sent.append((request.method, request.url.host))
        if request.url.host == _HOST:
            return httpx.Response(429, headers=headers)
        return httpx.Response(200, json={"jobPostingInfo": {
            "jobDescription": "<p>Lead product development in London.</p>",
            "location": "London, United Kingdom",
        }})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond)
    rows = []
    for slug, host, req_ids in (("example", _HOST, ["JR1", "JR2"]), ("peer", _PEER, ["JR3", "JR4"])):
        db_session.add(TrackedCompany(
            slug=slug, display=slug.title(), adapter="workday", board_token=f"{host}|Careers",
            enabled=True, status="active", consent_fingerprint="directed:fixture", scan_on_schedule=True,
        ))
        for req_id in req_ids:
            rows.append(Job(
                company=slug, req_id=req_id, dedupe_key=f"{slug}:{req_id}",
                title="Staff Product Manager", url=f"https://{host}/Careers{_JOB_PATH.removesuffix('JR1')}{req_id}",
                status="open", in_scope=True, first_seen=_NOW - timedelta(seconds=4 - len(rows)), last_seen=_NOW,
                description_sections=[], level_band="staff", family="product_management",
                locations=["London, United Kingdom"], location_groups=["london"],
            ))
    db_session.add_all(rows)
    await db_session.commit()

    assert await backfill_missing_descriptions(db_session, limit=3) == [rows[2].id]
    assert sent == [("GET", _HOST), ("GET", _PEER)]

    # The oldest owed descriptions are still at the cooling host.
    assert await backfill_missing_descriptions(db_session, limit=1) == [rows[3].id]
    assert sent == [("GET", _HOST), ("GET", _PEER), ("GET", _PEER)]

    result = await pipeline.run_pipeline(companies=["example"], hydrate=False)
    assert result["per_source"]["example"]["service_hold"]
    assert result["closed"] == 0
    assert sent == [("GET", _HOST), ("GET", _PEER), ("GET", _PEER)]
