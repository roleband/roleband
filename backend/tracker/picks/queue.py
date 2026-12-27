"""The queue: the postings worth an assistant's judgment, as one query.

The queue is never stored. It is the open, visible roles the top picks scope
admits (`feed_filters`, read through `db/queries/jobs.apply_job_filters`: open,
in the top picks scope, at a followed company, not hidden, one row
per place set). The scope is the feed's own, apart from the Board's filters
(`picks/scope.py`). The queue narrows that set by what only this mode knows:

1. one posting per duplicate stack, the newest open one;
2. no posting whose case is closed: it, or another posting of its stack or
   place set, has a verdict for its current text (a trial takes every open
   one, judged or not);
3. no posting a checkable hard rule rules out.

A role that was already open when the mode was turned on is in the queue like
any other, so the first runs read the open roles as they stand, a day's limit
at a time. Routine runs under sustained load reserve places for older work.

A newer brief does not reopen every case. It takes a second look at the picks
the person has not reacted to, at recent near misses, and at recent postings
passed as no better than what the person holds.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, not_, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from tracker.company_store import off_board_company_slugs
from tracker.db.models import Favorite, Job, JobFeedback, PickRun, PickVerdict, Pursuit
from tracker.db.queries.jobs import apply_job_filters, listed_since
from tracker.lineage.counts import is_new_job_clause, place_set_member_in
from tracker.picks import scope as picks_scope
from tracker.picks.brief import BriefBody, Rule, checkable_rules
from tracker.picks.rules import excludes, ruled_out, unsettled
from tracker.picks.scope import PicksScope
from tracker.platform.local_zone import local_zone
from tracker.search.fit import fit_expr
from tracker.semantic.aim import aim_vector
from tracker.semantic.intent import build_intent_vector

#: How long a near miss, or a posting passed as no better, stays open to a
#: second look under a newer brief.
SECOND_LOOK_DAYS = 14
#: The days of arrivals the expected daily volume is read from.
VOLUME_DAYS = 21
#: The most postings a trial is handed.
TRIAL_CAP = 30

_JUDGED_JOB = aliased(Job)
#: A verdict's posting, read by its id. OFFSET 0 keeps the planner from joining
#: the verdicts to the postings, which reads every posting for each verdict
#: when its statistics say there are next to none.
_JUDGED = (
    select(_JUDGED_JOB.content_hash, _JUDGED_JOB.first_seen, _JUDGED_JOB.lineage_id)
    .where(_JUDGED_JOB.id == PickVerdict.job_id)
    .offset(0)
    .lateral("judged")
)


async def feed_filters(session: AsyncSession, scope: PicksScope | None = None) -> dict[str, Any]:
    """The open roles the feed reads, as `apply_job_filters` takes them: the
    top picks scope (`scope`, or the one stored) in place of the Board's."""
    return {"status": "open", **await _scope_filters(session, scope)}


async def _scope_filters(session: AsyncSession, scope: PicksScope | None) -> dict[str, Any]:
    """The feed's standing visibility, open or not: hidden companies and the scope."""
    return {
        "hidden": list(await off_board_company_slugs(session)),
        "scope_gate": await picks_scope.row_gate(session, scope),
    }


def _reacted(job_id: Any) -> ColumnElement[bool]:
    return or_(
        job_id.in_(select(Favorite.job_id)),
        job_id.in_(select(Pursuit.job_id)),
        job_id.in_(select(JobFeedback.job_id)),
    )


def closed_cases(active_version: int, now: datetime) -> Select[Any]:
    """Ids of the postings whose current text has a verdict that stands.

    A verdict made under an older brief stops standing where that brief's
    change could turn the answer: see the module's last paragraph."""
    recent = now - timedelta(days=SECOND_LOOK_DAYS)
    second_look = and_(
        PickVerdict.brief_version < active_version,
        or_(
            and_(PickVerdict.verdict == "pick", not_(_reacted(PickVerdict.job_id))),
            and_(PickVerdict.verdict == "near_miss", PickVerdict.created_at >= recent),
            and_(
                PickVerdict.verdict == "pass", PickVerdict.pass_code == "not_better", _JUDGED.c.first_seen >= recent,
            ),
        ),
    )
    return (
        select(PickVerdict.job_id)
        .select_from(PickVerdict)
        .join(_JUDGED, true())
        .where(
            PickVerdict.trial.is_(False),
            PickVerdict.superseded_at.is_(None),
            PickVerdict.content_hash == func.coalesce(_JUDGED.c.content_hash, ""),
            not_(second_look),
        )
    )


def _stood_in_for(filters: dict[str, Any]) -> Select[Any]:
    """Ids of the postings the feed admits that a newer one of their duplicate
    stack, also admitted, stands in for. A newer posting the feed does not
    admit (hidden, closed, outside the scope) never stands in for one it does.

    The stacks are ranked once per statement, over their own postings. A
    posting compared row by row with the admitted ones lets the planner pair
    every open posting with every other: it cannot tell how few of them share
    a stack, however fresh its statistics are."""
    newest_first = func.row_number().over(
        partition_by=Job.lineage_id, order_by=(func.coalesce(Job.lineage_seq, 0).desc(), Job.id.desc()),
    )
    ranked = (
        apply_job_filters(select(Job.id, newest_first.label("place")), filters)
        .where(Job.lineage_id.isnot(None))
        .correlate(None)
        .subquery("stack_ranked")
    )
    return select(ranked.c.id).where(ranked.c.place > 1)


def _case_closed(active_version: int, now: datetime) -> ColumnElement[bool]:
    closed = closed_cases(active_version, now)
    stacks = closed.with_only_columns(_JUDGED.c.lineage_id).where(_JUDGED.c.lineage_id.isnot(None))
    return or_(
        place_set_member_in(closed),
        # Without the first test a posting in no stack is neither closed nor open: NULL.
        and_(Job.lineage_id.isnot(None), Job.lineage_id.in_(stacks)),
    )


def candidates(
    filters: dict[str, Any], *, trial: bool, active_version: int, now: datetime,
) -> Select[Any]:
    """The postings an assistant would be asked about before any hard rule:
    steps 1 and 2 of the module's list."""
    stmt = apply_job_filters(select(Job), filters).where(Job.id.notin_(_stood_in_for(filters)))
    if trial:
        return stmt
    return stmt.where(not_(_case_closed(active_version, now)))


async def eligible_in_run(
    session: AsyncSession, run: PickRun, ids: list[int], *, body: BriefBody, now: datetime,
) -> Select[Any]:
    """Current queue eligibility for requested postings under the run's brief."""
    stmt = candidates(await feed_filters(session), trial=run.trial, active_version=run.brief_version, now=now)
    # Explicit by-ID browse filters bypass visibility and place-set collapse.
    return stmt.where(Job.id.in_(ids), not_(ruled_out(body)))


@dataclass(frozen=True)
class QueueCounts:
    #: Candidates no checkable rule rules out.
    waiting: int = 0
    ruled_out_by_rules: int = 0
    #: How many candidates each checkable rule rules out, by rule id. A posting
    #: two rules rule out counts under both.
    by_rule: dict[str, int] = field(default_factory=dict)
    #: Since when the longest-waiting candidate has waited for a judgment.
    oldest_waiting_since: datetime | None = None


async def counts(
    session: AsyncSession, stmt: Select[Any], body: BriefBody, *, since: datetime | None = None,
) -> QueueCounts:
    """What the rules of `body` leave of the candidates `stmt`, and what each
    removes. A role waits from when it was first seen, or from `since` (when
    the mode was turned on) if it was open before: a role open for months has
    not waited months for a judge that did not exist."""
    rules = checkable_rules(body)
    out = ruled_out(body)
    waiting_from = func.greatest(Job.first_seen, since) if since is not None else Job.first_seen
    # Counted over the candidates themselves. Joined back to the postings by id,
    # they could be read through again for each posting.
    row = (await session.execute(
        stmt.with_only_columns(
            func.count().filter(not_(out)),
            func.count().filter(out),
            func.min(waiting_from).filter(not_(out)),
            *(func.count().filter(excludes(rule)) for rule in rules),
        )
    )).one()
    return QueueCounts(
        waiting=row[0] or 0,
        ruled_out_by_rules=row[1] or 0,
        oldest_waiting_since=row[2],
        by_rule={str(rule.id): row[3 + index] or 0 for index, rule in enumerate(rules)},
    )


async def best_first(session: AsyncSession, stmt: Select[Any], body: BriefBody, *, limit: int) -> list[Job]:
    """The first `limit` candidates of `stmt` no rule of `body` rules out, best
    fit first. Without an intent to rank by, the newest listing comes first; a
    posting with no embedding is ranked last, never dropped."""
    if limit <= 0:
        return []
    kept = stmt.where(not_(ruled_out(body)))
    intent = await build_intent_vector(session, await aim_vector(session))
    order = [fit_expr(intent).desc().nullslast()] if intent is not None else []
    return list((await session.scalars(kept.order_by(*order, listed_since().desc(), Job.id.desc()).limit(limit))).all())


async def routine_order(
    session: AsyncSession, stmt: Select[Any], body: BriefBody, *, limit: int, counted: QueueCounts, now: datetime,
) -> list[Job]:
    """Keep good new matches moving while draining roles that have waited a day."""
    aged_before = now - timedelta(days=1)
    if (
        limit <= 0 or counted.waiting <= limit or counted.oldest_waiting_since is None
        or counted.oldest_waiting_since > aged_before
    ):
        return await best_first(session, stmt, body, limit=limit)

    overdue = list(await session.scalars(
        stmt.where(Job.first_seen <= aged_before, not_(ruled_out(body)))
        .order_by(Job.first_seen, Job.id)
        .limit(max(1, limit // 4))
    ))
    best = iter(await best_first(
        session, stmt.where(Job.id.notin_([job.id for job in overdue])), body, limit=limit - len(overdue),
    ))
    ordered: list[Job] = []
    for job in overdue:
        for _ in range(3):
            if (match := next(best, None)) is not None:
                ordered.append(match)
        ordered.append(job)
    ordered.extend(best)
    return ordered


async def rules_to_read(session: AsyncSession, body: BriefBody, job_ids: Collection[int]) -> dict[int, list[str]]:
    """For each posting of `job_ids`, the checkable rules of `body` it does not
    state enough to decide (`rules.unsettled`), by id in the brief's order: the
    judge reads its text against them. A posting every rule decided is left out."""
    rules = checkable_rules(body)
    if not rules or not job_ids:
        return {}
    rows = await session.execute(
        select(Job.id, *(unsettled(rule) for rule in rules)).where(Job.id.in_(list(job_ids)))
    )
    found = {row[0]: [str(rule.id) for rule, open_ in zip(rules, row[1:], strict=True) if open_] for row in rows}
    return {job_id: ids for job_id, ids in found.items() if ids}


@dataclass(frozen=True)
class RuledOut:
    #: Arrivals any checkable rule rules out.
    total: int
    #: Each checkable rule with the arrivals it rules out; a posting two rules
    #: rule out counts under both.
    by_rule: list[tuple[Rule, int]]


async def ruled_out_since(session: AsyncSession, body: BriefBody, since: datetime) -> RuledOut:
    """The roles in the top picks scope that arrived since `since` that the
    checkable rules of `body` rule out, so no assistant reads them. A role
    counts on the day it was first seen, whether or not it is still open."""
    rules = checkable_rules(body)
    if not rules:
        return RuledOut(total=0, by_rule=[])
    filters = await _scope_filters(session, None)
    arrivals = apply_job_filters(select(Job.id), filters).where(Job.first_seen >= since, is_new_job_clause())
    row = (await session.execute(
        select(
            func.count().filter(ruled_out(body)),
            *(func.count().filter(excludes(rule)) for rule in rules),
        ).select_from(Job).where(Job.id.in_(arrivals))
    )).one()
    return RuledOut(total=row[0] or 0, by_rule=[(rule, row[1 + index] or 0) for index, rule in enumerate(rules)])


async def kept_since(
    session: AsyncSession, body: BriefBody, since: datetime, *, scope: PicksScope | None = None,
) -> int:
    """The roles in the top picks scope (`scope`, or the one stored) first
    seen since `since` that no checkable rule of `body` rules out, open or
    not: what a stretch of arrivals leaves the judge."""
    filters = await _scope_filters(session, scope)
    arrivals = apply_job_filters(select(Job.id), filters).where(Job.first_seen >= since, is_new_job_clause())
    return int(await session.scalar(
        select(func.count()).select_from(Job).where(Job.id.in_(arrivals), not_(ruled_out(body)))
    ) or 0)


@dataclass(frozen=True)
class RuleShare:
    rule: str
    #: The share of arrivals this rule alone rules out, from 0 to 1.
    removes_share: float


@dataclass(frozen=True)
class Volume:
    """How many postings a day the rules leave for the judge, read from recent arrivals."""

    #: The median over the days that had arrivals; 0 when none arrived.
    expected_per_day: int
    busiest_day: int
    by_rule: list[RuleShare]


async def volume(
    session: AsyncSession, body: BriefBody, *, now: datetime, scope: PicksScope | None = None,
) -> Volume:
    """The roles in the top picks scope (`scope`, or the one stored) that
    arrived in the last `VOLUME_DAYS` days, counted per local day under the
    checkable rules of `body`. A role counts on the day it was first seen,
    whether or not it is still open."""
    filters = await _scope_filters(session, scope)
    since = now - timedelta(days=VOLUME_DAYS)
    arrivals = apply_job_filters(select(Job.id), filters).where(Job.first_seen >= since, is_new_job_clause())
    rules = checkable_rules(body)
    out = ruled_out(body)
    day = func.date(func.timezone(local_zone().key, Job.first_seen))
    rows = (await session.execute(
        select(
            day,
            func.count().filter(not_(out)),
            func.count(),
            *(func.count().filter(excludes(rule)) for rule in rules),
        ).select_from(Job).where(Job.id.in_(arrivals)).group_by(day)
    )).all()
    kept = [row[1] for row in rows]
    total = sum(row[2] for row in rows)
    return Volume(
        expected_per_day=round(median(kept)) if kept else 0,
        busiest_day=max(kept, default=0),
        by_rule=[
            RuleShare(str(rule.id), round(sum(row[3 + index] for row in rows) / total, 4) if total else 0.0)
            for index, rule in enumerate(rules)
        ],
    )
