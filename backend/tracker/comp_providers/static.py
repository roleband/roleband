"""Static fallback comp provider: reads the seed pay on each rung (`levels.pay`).

Always available, never fails, no network. The backstop when the stored rows
cannot resolve a company/band.

A seed sits on the rung the company row or its engineering ladder gives the
band (`levels.ladder.rung_for_band` with no family), so it is the reference
family's figure. A job of any other family reads it borrowed (`cross_family`),
and says so, as a borrowed stored row does; the resolver then prefers any
answer for the job's own family.
"""

from __future__ import annotations

from tracker.comp_providers.base import (
    BUILTIN,
    OUR_PAY_COUNTRY,
    CompContext,
    CompEstimate,
    CompProvider,
    company_name,
    family_stamp,
)
from tracker.levels.pay import level_label, seed_range
from tracker.taxonomy.comp_families import REFERENCE_FAMILY


class StaticCompProvider(CompProvider):
    name = "static"

    async def lookup(self, ctx: CompContext) -> CompEstimate | None:
        if ctx.country != OUR_PAY_COUNTRY:
            return None
        rng = seed_range(ctx.company, ctx.band)
        if rng is None:
            return None
        low, median, high = rng
        label = level_label(ctx.company, ctx.band)
        borrowed = ctx.family != REFERENCE_FAMILY
        # A borrowed answer names the family it read, as a stored row's does.
        kind = family_stamp("built-in estimate", REFERENCE_FAMILY) if borrowed else "(built-in estimate)"
        return CompEstimate(
            median=median,
            low=low,
            high=high,
            currency="USD",
            source=f"{company_name(ctx.company)} {label} {kind}",
            detail={"provider": self.name, "level": label, "family": REFERENCE_FAMILY, "borrowed": borrowed},
            provider=BUILTIN,
        )
