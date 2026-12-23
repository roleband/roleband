"""How a save of what the Board shows begins and ends.

A save that changes one part of the scope (a team rule, an accepted
suggestion) is `begin_scope_save`, its own writes, `finish_scope_save`. The
settings save carries every axis itself and answers with more, so it does the
same steps in `routers/settings.write_board_scope`.

A save that can widen the scope promotes the postings a sync already read
(`scope.promotion.promote_on_save`) and queues a sync of the companies it
admitted from, so their descriptions, pay and derivations follow within one
scheduler tick. Queued, not started: the always-on dispatcher collects due
work, and a save that spawned processes would reach every test that drives
it. A company read only at its user's direction is left to them
(`scheduler.queue_promoted_reconciliation`).
Promotion runs before the save's commit, the queue after it; neither can
fail the save.
"""

from __future__ import annotations

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from tracker.scope import first_setup
from tracker.scope.projection import recompute_saved_scope
from tracker.scope.promotion import PromotionResult, promote_on_save
from tracker.workflows.scheduler import queue_promoted_reconciliation

logger = logging.getLogger(__name__)


async def begin_scope_save(session: AsyncSession) -> None:
    """Take first setup's lock, before the save reads what it changes. Every
    Board save holds it, so what this one read cannot be replaced before it
    commits, and neither save writes back what the other changed."""
    await first_setup.lock(session)


async def finish_scope_save(session: AsyncSession) -> dict:
    """Re-project, promote, commit and queue the follow-up. The keys every
    scope save answers with."""
    in_scope_changed = await recompute_saved_scope(session)
    promotion = await promote_after_save(session)
    await session.commit()
    await queue_follow_up(session, promotion)
    return {"in_scope_changed": in_scope_changed, **promotion_fields(promotion)}


async def promote_after_save(session: AsyncSession) -> PromotionResult:
    """Promote before the save commits, so its Board count includes the rows."""
    return await promote_on_save(session)


async def queue_follow_up(session: AsyncSession, result: PromotionResult) -> None:
    """After the save's commit: make the promoted companies due now.

    `queue_promoted_reconciliation` commits by itself (it queues as `/api/sync`
    does), so it runs only once the save is whole. A failure costs nothing but
    time: the rows are on the Board, and the scheduler's own cadence reaches them.
    """
    if not result.companies:
        return
    try:
        await queue_promoted_reconciliation(session, list(result.companies))
    except Exception:  # noqa: BLE001 - the save is already committed
        await session.rollback()
        logger.warning("could not queue the follow-up scan for %s", result.companies, exc_info=True)


def promotion_fields(result: PromotionResult) -> dict:
    """What a save promoted, as it answers."""
    return {"promoted": result.promoted, "promotion_pending": result.pending}
