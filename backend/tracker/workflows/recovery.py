"""Plan and verify a single binding's alternative reads."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx

from tracker.connectors import BaseAdapter, BreakerPool, RateLimiterPool
from tracker.connectors.recipes.recovery import MAX_RECOVERY_POSTINGS, RecoveryRecipe
from tracker.db.reconciliation import canonical_url
from tracker.platform.breaker import CircuitOpenError
from tracker.platform.http import RetryDeadlineExceeded
from tracker.platform.transport_tally import tally_transport
from tracker.schema import RawJob
from tracker.source_policy import CollectionPolicyDenied

if TYPE_CHECKING:
    from tracker.workflows.collection_types import SourceStats

logger = logging.getLogger(__name__)

PROBE_INTERVAL = timedelta(days=2)
PROBE_SECONDS = 30.0
NATIVE_FACETS = "workday-facets"


def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


@dataclass(frozen=True)
class RecoveryPlan:
    candidates: tuple[RecoveryRecipe, ...] = ()
    previous: Mapping = field(default_factory=dict)
    identities: tuple[tuple[str, str], ...] = ()

    @property
    def selected(self) -> RecoveryRecipe | None:
        return next((route for route in self.candidates if route.revision == self.previous.get("selected")), None)

    def preferred(self, now: datetime) -> RecoveryRecipe | None:
        until = timestamp(self.previous.get("probe_after"))
        return self.selected if until and now < until else None

    def next_route(self, now: datetime) -> RecoveryRecipe | None:
        holds = self.previous.get("holds") or {}
        choices = [
            route for route in self.candidates
            if not (until := timestamp(holds.get(route.revision))) or until <= now
        ]
        if not choices:
            return None
        scores = self.previous.get("scores") or {}

        def rank(candidate: RecoveryRecipe) -> tuple[float, float, float]:
            measured = scores.get(candidate.revision) or {}
            return (
                -measured.get("verified_postings", 0) / max(1, measured.get("requests", 0)),
                measured.get("bytes_received", float("inf")),
                measured.get("seconds", float("inf")),
            )

        return min(choices, key=rank)

    def status(self, now: datetime, *, selected: str | None = None, primary_healthy: bool = False) -> dict:
        if primary_healthy and self.previous.get("selected") and not self.previous.get("primary_healthy"):
            # A second healthy complete read confirms the primary before the fallback is forgotten.
            if self.selected or self.previous["selected"] == NATIVE_FACETS:
                return {**self.previous, "probe_after": now.isoformat(), "primary_healthy": True}
        if selected is None:
            return {}
        until = now + PROBE_INTERVAL
        if self.previous.get("selected") == selected and (previous := timestamp(self.previous.get("probe_after"))):
            until = previous if previous > now else until
        return {"selected": selected, "probe_after": until.isoformat()}

    def holds(self, attempts: list[dict], now: datetime, cap_seconds: int) -> dict[str, str]:
        existing = dict(self.previous.get("holds") or {})
        for attempt in attempts:
            if "revision" not in attempt or attempt["result"] == "verified":
                continue
            requested = timestamp(attempt.get("retry_after_until"))
            delay = max(now + timedelta(minutes=15), requested or now)
            existing[attempt["revision"]] = min(delay, now + timedelta(seconds=cap_seconds)).isoformat()
        return {
            route.revision: existing[route.revision] for route in self.candidates
            if (until := timestamp(existing.get(route.revision))) and until > now
        }

    def scores(self, attempts: list[dict]) -> dict:
        histories = dict(self.previous.get("scores") or {})
        for attempt in attempts:
            if "revision" not in attempt:
                continue
            if attempt["result"] == "verified":
                histories[attempt["revision"]] = {
                    key: attempt[key] for key in ("verified_postings", "requests", "bytes_received", "seconds")
                }
            else:
                histories.pop(attempt["revision"], None)
        return {route.revision: histories[route.revision] for route in self.candidates if route.revision in histories}

    def prefer_facets(self, now: datetime) -> bool:
        if self.candidates or self.previous.get("selected") != NATIVE_FACETS:
            return False
        expiry = timestamp(self.previous.get("probe_after"))
        return expiry is not None and now < expiry


def may_recover(
    stats: SourceStats, *, protected: bool, connection_failed: bool, stalled: bool, parse_failed: bool,
) -> bool:
    """An incomplete answer or a source failure warrants a bounded alternative."""
    if protected or any(stats.get(key) for key in ("blocked", "offline", "suspended", "unattempted", "capped", "bounded", "empty_proven")):
        return False
    return bool(
        connection_failed or stalled or parse_failed or stats.get("listing_invalidated") or stats.get("truncated")
        or stats.get("board_missing") or stats.get("records_dropped")
    )


def verified_rows(
    jobs: list[RawJob], known: tuple[tuple[str, str], ...], primary: Mapping[str, str], *,
    listing_host: str,
) -> bool:
    """Require a corroborated stable identity and reject conflicting identities."""
    by_id: dict[str, set[str]] = {}
    by_url: dict[str, set[str]] = {}
    for req_id, url in (*known, *primary.items()):
        if url := canonical_url(url):
            by_id.setdefault(req_id, set()).add(url)
            by_url.setdefault(url, set()).add(req_id)
    matches = False
    seen: dict[str, str] = {}
    hosts = {listing_host, *(urlsplit(url).hostname for url in by_url)}
    for job in jobs:
        url = canonical_url(job.url)
        if (
            not url or urlsplit(url).hostname not in hosts or not url.startswith("https://")
            or len(job.req_id) > 128 or (url in seen and seen[url] != job.req_id)
        ):
            return False
        seen[url] = job.req_id
        ids = by_url.get(url)
        urls = by_id.get(job.req_id)
        if (ids is not None and ids != {job.req_id}) or (urls is not None and url not in urls):
            return False
        matches |= ids == {job.req_id}
    return matches


@dataclass(frozen=True)
class RecoveryRead:
    jobs: list[RawJob] = field(default_factory=list)
    evidence: dict = field(default_factory=dict)


async def read_candidate(
    candidate: RecoveryRecipe, *, adapter_factory: Callable[..., BaseAdapter],
    limiter_pool: RateLimiterPool, breaker_pool: BreakerPool | None,
    seconds: float, known: tuple[tuple[str, str], ...], primary: Mapping[str, str],
    pacing_scope: str | None = None,
) -> RecoveryRead:
    if seconds <= 0 or not (known or primary):
        return RecoveryRead(evidence={"result": "no-validation-budget-or-identity"})
    started = time.monotonic()
    # The secondary tally keeps its requested pause on this candidate.
    with tally_transport() as tally:
        try:
            async with asyncio.timeout(min(seconds, PROBE_SECONDS)):
                adapter = adapter_factory(
                    candidate.company, "recipe", recipe_plan=replace(candidate.plan, pacing_scope=pacing_scope),
                    limiter_pool=limiter_pool, breaker_pool=breaker_pool,
                )
                async with adapter:
                    jobs: list[RawJob] = []
                    async for row in adapter.fetch():
                        if len(jobs) == MAX_RECOVERY_POSTINGS:
                            break
                        jobs.append(row)
        except (TimeoutError, httpx.HTTPError, CircuitOpenError, RetryDeadlineExceeded, CollectionPolicyDenied) as exc:
            return RecoveryRead(evidence={
                "result": type(exc).__name__, "retry_after_until": tally.stats()["retry_after_until"],
            })
        except Exception:  # noqa: BLE001 - isolation of secondary reads
            logger.exception("recovery read failed for %s", candidate.company)
            return RecoveryRead(evidence={"result": "recipe-error"})
    costs = {
        "requests": tally.requests, "bytes_received": tally.bytes_received,
        "seconds": round(time.monotonic() - started, 3),
        "retry_after_until": tally.stats()["retry_after_until"],
    }
    if not jobs or len(jobs) >= MAX_RECOVERY_POSTINGS or adapter.drift.listing_invalidated or adapter.drift.records_dropped:
        return RecoveryRead(evidence={**costs, "result": "unverified-listing"})
    if not verified_rows(jobs, known, primary, listing_host=candidate.plan.domains[0]):
        return RecoveryRead(evidence={**costs, "result": "identity-mismatch"})
    for job in jobs:
        job.description_complete = False
        job.sighting_only = True
    return RecoveryRead(jobs, {**costs, "result": "verified", "verified_postings": len(jobs)})


def utcnow() -> datetime:
    return datetime.now(UTC)
