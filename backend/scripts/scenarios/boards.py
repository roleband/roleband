"""The invented job boards, scanned over two months by the app's own scan code.

A scan here is the real one after the network: the board's postings go through
the enrichment, the persistence seam and the post-passes a pipeline run uses,
and the run is recorded and announced as a run. What happens to a posting
(closed after two misses, reopened, reposted, paired with its other listing) is
therefore decided by the app, and a scenario checks the decision.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from scripts.scenarios.clock import StoryClock
from scripts.scenarios.employers import EMPLOYERS, HOST, Employer
from scripts.scenarios.postings import FIRST_SCAN, POSTINGS, SCAN_DAYS, Posting
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.company_store import (
    add_company,
    ensure_builtins,
    ensure_source_bindings,
    get_tracked_companies,
    set_enabled,
)
from tracker.config import Settings
from tracker.connectors.detail import structure_job_detail
from tracker.connectors.recipes.outcome import SourceOutcome
from tracker.db.binding import get_active_binding
from tracker.db.models import (
    CompanyCompLevel,
    ScrapeRun,
    SourceBinding,
)
from tracker.enrich.comp import EstimateSet
from tracker.enrich.enricher import annotate, build_enriched, reread_level
from tracker.platform.drift import SchemaDriftDetector
from tracker.plugins.reestimate import reestimate, reference_inputs
from tracker.prices.provider import FIXTURE_SOURCE, Bar, Quote
from tracker.profiles import prices as price_store
from tracker.profiles import store as profile_store
from tracker.profiles.seed import ensure_company_profiles
from tracker.schema import LevelBand
from tracker.semantic import embed, provision
from tracker.semantic.manifest import spec_for
from tracker.settings_store import (
    set_enabled_bands,
    set_enabled_locations,
    set_enabled_roles,
    set_enabled_tracks,
    set_include_unstated_level,
)
from tracker.taxonomy.locations import all_location_group_slugs
from tracker.taxonomy.roles import ROLE_GROUPS
from tracker.taxonomy.tracks import TRACKS
from tracker.workflows.collection_types import ScanMode, SourceCollection, empty_stats
from tracker.workflows.post_passes import PostPassContext, run_post_passes
from tracker.workflows.run_persistence import persist_source, record_run_finished

Sessions = async_sessionmaker[AsyncSession]

#: Settings under which no post-pass opens a connection: no posting page, no
#: missing description, no moved board, no model review.
OFFLINE: dict[str, object] = {
    "posting_pages_per_run": 0,
    "description_backfill_per_run": 0,
    "board_moves_enabled": False,
    "relevance_review_in_pipeline": False,
}


class HashedWords:
    """Stand-in vectors for a machine without the embedding model.

    Each word adds to a few places of the vector, so two texts are as close as
    the words they share. Enough to pair a repost with its first listing and to
    rank similar roles; not a language model, so the workspace turns semantic
    search off with it.
    """

    tier = "scenario"

    def __init__(self, dimensions: int) -> None:
        self._dimensions = dimensions

    def encode(self, texts: list[str], kind: str) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        for word in re.findall(r"\w+", text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            for at in range(0, 12, 4):
                place = int.from_bytes(digest[at:at + 3], "big") % self._dimensions
                vector[place] += 1.0 if digest[at + 3] % 2 else -1.0
        length = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / length for value in vector]


class RememberedModel:
    """The real embedding model, asked once for each text. The postings are the
    same words in every build, and encoding them is most of a build's time."""

    def __init__(self, model: embed.EncoderProcess, kept: Path) -> None:
        self.tier = model.tier
        self._model, self._kept = model, kept
        try:
            self._vectors: dict[str, list[float]] = json.loads(kept.read_text())
        except (OSError, ValueError):  # none yet, or one that cannot be read: ask the model again
            self._vectors = {}

    def encode(self, texts: list[str], kind: str) -> list[list[float]]:
        keys = [hashlib.sha256(f"{self.tier}|{kind}|{text}".encode()).hexdigest() for text in texts]
        unknown = [at for at, key in enumerate(keys) if key not in self._vectors]
        for at, vector in zip(unknown, self._model.encode([texts[at] for at in unknown], kind=kind), strict=True):
            self._vectors[keys[at]] = [round(float(value), 7) for value in vector]
        return [self._vectors[key] for key in keys]

    def keep(self) -> None:
        self._kept.parent.mkdir(parents=True, exist_ok=True)
        partial = self._kept.with_suffix(".tmp")
        partial.write_text(json.dumps(self._vectors))
        partial.replace(self._kept)


def remember_vectors(kept: Path) -> RememberedModel:
    model = RememberedModel(embed.get_model(), kept)
    embed._model = model  # type: ignore[assignment]
    return model


def model_ready(settings: Settings) -> bool:
    spec = spec_for(settings.embedding_model)
    return provision.is_ready(spec, provision.resolve_tier())


def use_hashed_words(settings: Settings) -> None:
    embed._model = HashedWords(settings.embedding_dim)  # type: ignore[assignment]


async def open_boards(session: AsyncSession, clock: StoryClock) -> None:
    """The invented employers followed, profiled, priced and given their pay
    ladders, and the radar set to take everything they list."""
    # What the engine does when it starts, on a database it has not met.
    await ensure_workspace_id(session)
    await ensure_builtins(session)
    await ensure_source_bindings(session)
    # The real companies a new install follows are never read here, and a followed
    # company nobody reads is a warning on every screen.
    for company in await get_tracked_companies(session):
        await set_enabled(session, company.slug, False)
    for employer in EMPLOYERS:
        # No adapter reads it, so no scan can: a company followed by its address alone.
        await add_company(session, {
            "slug": employer.slug, "display": employer.name, "careers_url": f"{HOST}/{employer.slug}",
            "status": "active", "enabled": True, "visible": True, "source": "url",
        })
        session.add(SourceBinding(
            company_slug=employer.slug, connector_kind="adapter", connector_id="scenario", status="stable",
            closure_capability="none",
        ))
    await session.flush()
    await ensure_company_profiles(session)
    for employer in EMPLOYERS:
        await _profile(session, employer, clock)
    await set_enabled_bands(session, [band.value for band in LevelBand])
    await set_enabled_roles(session, [group.slug for group in ROLE_GROUPS])
    await set_enabled_tracks(session, [track.slug for track in TRACKS])
    await set_enabled_locations(session, list(all_location_group_slugs()))
    await set_include_unstated_level(session, True)
    await session.commit()
    # The ladders above are pay rows like any other: the estimates start from them.
    await reestimate(session)
    await session.commit()


async def _profile(session: AsyncSession, employer: Employer, clock: StoryClock) -> None:
    facts: dict[str, object] = {
        "is_public": employer.ticker is not None, "hq_city": employer.city.split(",")[0],
        "headcount": employer.headcount, "brand_color": employer.color,
        "website": f"https://{employer.slug}.example.invalid",
    }
    if employer.ticker:
        facts |= {"ticker": employer.ticker, "equity_vehicle": "rsu", "vesting_schedule": "25/25/25/25"}
    for name, value in facts.items():
        await profile_store.record_fact(
            session, employer.slug, name, value, "roleband", observed_at=clock.on(FIRST_SCAN - 2)
        )
    await profile_store.resolve_and_materialize(session, employer.slug, now=clock.now)
    for rung in employer.ladder:
        whole = None if rung.stock is None else rung.base + rung.stock + (rung.bonus or 0)
        session.add(CompanyCompLevel(
            company_slug=employer.slug, family=rung.family, level_label=rung.label, band=rung.band,
            band_source="manual", currency=employer.currency, country=employer.country, base_amount=rung.base,
            stock_amount=rung.stock, bonus_amount=rung.bonus, tc_median=whole,
            base_pct=round(rung.base / whole, 4) if whole else None,
            stock_pct=round((rung.stock or 0) / whole, 4) if whole else None,
            bonus_pct=round((rung.bonus or 0) / whole, 4) if whole else None,
            provider="roleband", source_url=f"https://{employer.slug}.example.invalid/pay",
        ))
    if employer.ticker:
        await _prices(session, employer, clock.today)


async def _prices(session: AsyncSession, employer: Employer, today: date) -> None:
    """Two years of weekday closes: a walk that ends at the employer's price."""
    walk = random.Random(employer.slug)
    closes = [employer.price]
    while len(closes) < 520:
        closes.append(closes[-1] / (1 + walk.gauss(0.0006, 0.017)))
    closes.reverse()
    days: list[date] = []
    day = today - timedelta(days=1)
    while len(days) < len(closes):
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    days.reverse()
    bars = [
        Bar(day, round(close * 0.996, 2), round(close * 1.011, 2), round(close * 0.988, 2), round(close, 2),
            walk.randrange(900_000, 4_000_000))
        for day, close in zip(days, closes, strict=True)
    ]
    change = round(closes[-1] - closes[-2], 2)
    await price_store.upsert_history(session, employer.slug, bars, FIXTURE_SOURCE)
    await price_store.upsert_quote(
        session, employer.slug,
        Quote(employer.ticker or "", round(closes[-1], 2), "USD", days[-1], change,
              round(100 * change / closes[-2], 2)),
        FIXTURE_SOURCE,
    )


async def scan(sessions: Sessions, settings: Settings, clock: StoryClock, day: int) -> None:
    """One full scan of every invented board, as the boards stood that day."""
    async with sessions() as session:
        for employer in EMPLOYERS:
            if employer.moved == day:
                await _move_board(session, employer.slug)
        run = ScrapeRun(status="running", scope="full", started_at=datetime.now(UTC), heartbeat_at=datetime.now(UTC))
        session.add(run)
        await session.commit()
        resolver = (await reference_inputs(session)).estimate_set()
        touched: list[int] = []
        per_source: dict[str, dict] = {}
        outcomes: dict[str, SourceOutcome] = {}
        totals = {"seen": 0, "new": 0, "closed": 0}
        try:
            for employer in EMPLOYERS:
                listed = [posting.as_of(day) for posting in POSTINGS
                          if posting.company_slug == employer.slug and posting.on_board(day)]
                collection = await _read_board(employer.slug, listed, clock, resolver)
                outcomes[employer.slug] = await persist_source(
                    session, run, employer.slug, collection, provider_key="scenario", scan_mode=ScanMode.RECONCILE,
                    max_list=None, touched_ids=touched,
                )
                per_source[employer.slug] = dict(collection.stats)
                totals["seen"] += collection.stats["scanned"]
                totals["new"] += collection.stats["new"]
                totals["closed"] += collection.stats["closed"]
                await session.commit()
        finally:
            await resolver.aclose()
        passes = PostPassContext(
            session=session, touched_ids=touched, per_source=per_source,  # type: ignore[arg-type]
            settings=settings.model_copy(update=OFFLINE), max_list=None, run_id=run.id,
        )
        await run_post_passes(passes)
        await record_run_finished(
            session, run, outcomes=outcomes, totals=totals, per_source=per_source, drift_all=[],
            demand_slices=passes.results.get("demand_slices", 0), scan_mode=ScanMode.RECONCILE,
        )
        await session.commit()


async def _move_board(session: AsyncSession, slug: str) -> None:
    """The company's roles are read from another page from now on. The app does
    this itself when it finds a moved page; here there is no page to find."""
    now = datetime.now(UTC)
    old = await get_active_binding(session, slug)
    assert old is not None
    old.status, old.retired_at, old.notes = "retired", now, "retired: board moved"
    await session.flush()
    session.add(SourceBinding(
        company_slug=slug, connector_kind="adapter", connector_id="scenario-moved", status="stable",
        closure_capability="none",
    ))
    await session.flush()


async def _read_board(slug: str, listed: list[Posting], clock: StoryClock, resolver: EstimateSet) -> SourceCollection:
    drift = SchemaDriftDetector(slug)
    enriched, seen = [], set()
    for posting in listed:
        posted = posting.posted if posting.posted is not None else posting.listed
        job = posting.raw(clock.past(posted, 7))
        annotation = annotate(job)
        structure_job_detail(job, drift)
        # An employer's own pay field, which a connector reads beside the text.
        job.source_disclosed_comp = posting.pay_field or job.source_disclosed_comp
        enriched.append(await build_enriched(job, reread_level(job, annotation), resolver))
        seen.add(job.dedupe_key())
    stats = empty_stats()
    stats["scanned"] = stats["kept"] = len(listed)
    # A read's start is worked out back from its end; none of it may fall before
    # the beat, or the clock would leave the start on the day of the build.
    stats["duration_seconds"] = 0.0
    # A board that answers and lists nothing is read in full, not broken.
    stats["empty_proven"] = not listed
    return SourceCollection(
        company=slug, enriched=enriched, seen_keys=seen, stats=stats, drift=[], list_complete=bool(listed),
    )


async def scan_every_day(
    sessions: Sessions, settings: Settings, clock: StoryClock, *, between: Callable[[int, int], Awaitable[None]] | None = None,
) -> None:
    """Every scan day in order. `between(after, before)` runs what the person did
    from one scan until the next, so the board's history and theirs interleave."""
    for number, day in enumerate(SCAN_DAYS):
        async with clock.at(clock.past(day, 7, 10)):
            await scan(sessions, settings, clock, day)
        if between is not None:
            following = SCAN_DAYS[number + 1] if number + 1 < len(SCAN_DAYS) else day + 1
            await between(day, following)
