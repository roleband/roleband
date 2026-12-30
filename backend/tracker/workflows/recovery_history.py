"""Load recovery choices for current bindings before the collector starts."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.company_store import ScanTarget
from tracker.connectors.recipes.recovery import RecoveryRecipe
from tracker.db.models import Job, ProviderPressureState, ScrapeSourceRun, SourceBinding
from tracker.provider_pacing import service_pressure_key
from tracker.workflows.recovery import RecoveryPlan


async def load_service_holds(session: AsyncSession, targets: dict[str, ScanTarget]) -> dict[str, str]:
    if not targets:
        return {}
    scopes = {
        company: (cfg["adapter"], service_pressure_key(cfg["adapter"], cfg.get("board_token"), company))
        for company, cfg in targets.items()
    }
    keys = {key for pair in scopes.values() for key in pair}
    pressure = {
        row.pressure_key: row for row in await session.scalars(
            select(ProviderPressureState).where(ProviderPressureState.pressure_key.in_(keys)),
        )
    }
    holds: dict[str, str] = {}
    now = datetime.now(UTC)
    for company, (family_key, key) in scopes.items():
        family, service = pressure.get(family_key), pressure.get(key)
        if (family and family.state == "paused") or (service and service.state == "paused"):
            holds[company] = "collection is paused for this service"
        elif service and service.cooldown_until is not None and service.cooldown_until > now:
            holds[company] = "the service is cooling down until " + service.cooldown_until.isoformat()
    return holds


async def load_recovery(
    session: AsyncSession, targets: dict[str, ScanTarget], catalog: tuple[RecoveryRecipe, ...],
) -> dict[str, RecoveryPlan]:
    routes: dict[str, list[RecoveryRecipe]] = defaultdict(list)
    for recipe in catalog:
        if (target := targets.get(recipe.company)) and (
            target["adapter"], target.get("board_token"), target.get("board_region"),
        ) == (recipe.adapter, recipe.board_token, recipe.board_region):
            routes[recipe.company].append(recipe)
    supported = set(routes) | {name for name, cfg in targets.items() if cfg["adapter"] == "workday"}
    if not supported:
        return {}

    histories = await session.execute(
        select(SourceBinding.company_slug, ScrapeSourceRun.stats["recovery"])
        .join(ScrapeSourceRun, ScrapeSourceRun.binding_id == SourceBinding.id)
        .where(
            SourceBinding.company_slug.in_(supported),
            SourceBinding.status.in_(("stable", "reconciling")),
            ScrapeSourceRun.stats.has_key("recovery"),  # noqa: W601 - PostgreSQL JSONB operator
        )
        .ext(distinct_on(SourceBinding.company_slug))
        .order_by(SourceBinding.company_slug, ScrapeSourceRun.finished_at.desc(), ScrapeSourceRun.id.desc())
    )
    previous = {
        company: state for company, state in histories
        if isinstance(state, dict) and state.get("board_token") == targets[company].get("board_token")
    }

    identities: dict[str, list[tuple[str, str]]] = defaultdict(list)
    if routes:
        known = await session.execute(select(Job.company, Job.req_id, Job.url).where(
            Job.company.in_(routes), Job.status == "open",
        ))
        for company, req_id, url in known:
            identities[company].append((req_id, url))

    return {
        company: RecoveryPlan(
            candidates=tuple(routes[company]), previous=previous.get(company, {}),
            identities=tuple(identities[company]),
        )
        for company in supported
    }
