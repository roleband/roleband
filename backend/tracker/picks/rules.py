"""The checkable hard rules, as conditions over a posting.

A checkable rule rules a posting out only on a field the posting states. A
posting that does not state the field (no pay band, no placed level, a work
mode that is unknown or unclear, no place) is never ruled out by that rule: it goes to the
judge. Every condition here is therefore false, never NULL, for such a
posting, so negating it keeps the row. `unsettled` names those postings, so
the judge reads their text against the rule the engine could not apply.

Pay rules read the employer's own stated band, never an estimate, and only a
band with an upper bound, stated per year in the rule's currency.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement, and_, case, false, func, not_, or_, true

from tracker.db.models import Job
from tracker.db.queries.scope import unplaced_level_expr
from tracker.pay_numbers import USD_PER_UNIT
from tracker.pay_period import SIZE_CLASSES
from tracker.picks.brief import (
    AvoidCompanies,
    BriefBody,
    MinBase,
    MinLevel,
    MinTotal,
    Places,
    Rule,
    WorkModes,
    checkable_rules,
)
from tracker.schema import LEVEL_BAND_ORDER, STATED_WORKPLACES

#: The smallest amount a yearly band holds, in US dollars (`pay_period`).
_YEARLY_FLOOR = next(floor for period, floor, _ceiling in SIZE_CLASSES if period.value == "year")


def _states_work_mode(entity: Any) -> ColumnElement[bool]:
    return entity.workplace_type.in_([mode.value for mode in STATED_WORKPLACES])


def _stated_top(entity: Any, basis: str, currency: str) -> ColumnElement[Any]:
    """The top of the posting's stated yearly band on `basis`, or NULL when it
    states none in `currency`. A band with no top ("from $150,000", or a
    figure stored only as its minimum) rules nothing out: the judge reads it."""
    top = entity.disclosed_base_max
    # The floor is in US dollars; the band is in `currency`, sized as `size_classes` sizes it.
    yearly_floor = _YEARLY_FLOOR / USD_PER_UNIT.get(currency, 1.0)
    return case(
        (
            and_(
                entity.disclosed_pay_basis == basis,
                func.upper(entity.disclosed_currency) == currency,
                or_(
                    entity.disclosed_pay_period == "year",
                    # A band with no stored period reads yearly when only a year can hold it.
                    and_(entity.disclosed_pay_period.is_(None), top >= yearly_floor),
                ),
            ),
            top,
        ),
        else_=None,
    )


def _excludes(check: Any, entity: Any) -> ColumnElement[Any]:
    if isinstance(check, MinBase):
        return _stated_top(entity, "base", check.currency) < check.amount
    if isinstance(check, MinTotal):
        return _stated_top(entity, "total", check.currency) < check.amount
    if isinstance(check, Places):
        elsewhere = and_(
            func.cardinality(entity.location_groups) > 0,
            not_(entity.location_groups.op("&&", is_comparison=True)(list(check.places))),
        )
        # With remote allowed, only a posting that states it is not remote is out.
        stated_not_remote = and_(_states_work_mode(entity), entity.workplace_type != "remote")
        return and_(elsewhere, stated_not_remote) if check.remote_ok else elsewhere
    if isinstance(check, WorkModes):
        return and_(_states_work_mode(entity), entity.workplace_type.notin_(list(check.modes)))
    if isinstance(check, MinLevel):
        order = case(LEVEL_BAND_ORDER, value=entity.level_band, else_=None)
        return and_(not_(unplaced_level_expr(entity)), order < LEVEL_BAND_ORDER[check.level])
    if isinstance(check, AvoidCompanies):
        return entity.company.in_(list(check.companies))
    raise TypeError(f"not a checkable form: {type(check).__name__}")


def _settles(check: Any, entity: Any) -> ColumnElement[Any]:
    """Whether the posting states what `check` reads, so `_excludes` decided it
    either way. Mirrors `_excludes` case by case: a posting it keeps only for
    want of a field is one this leaves unsettled."""
    if isinstance(check, MinBase):
        return _stated_top(entity, "base", check.currency).is_not(None)
    if isinstance(check, MinTotal):
        return _stated_top(entity, "total", check.currency).is_not(None)
    if isinstance(check, Places):
        placed = func.cardinality(entity.location_groups) > 0
        if not check.remote_ok:
            return placed
        inside = entity.location_groups.op("&&", is_comparison=True)(list(check.places))
        # Placed elsewhere, it is in or out by its work mode, which it may not
        # state; stated remote, it is in wherever it is placed, or with no place.
        return or_(entity.workplace_type == "remote", and_(placed, or_(inside, _states_work_mode(entity))))
    if isinstance(check, WorkModes):
        return _states_work_mode(entity)
    if isinstance(check, MinLevel):
        order = case(LEVEL_BAND_ORDER, value=entity.level_band, else_=None)
        return and_(not_(unplaced_level_expr(entity)), order.is_not(None))
    if isinstance(check, AvoidCompanies):
        return true()
    raise TypeError(f"not a checkable form: {type(check).__name__}")


def unsettled(rule: Rule, entity: Any = Job) -> ColumnElement[Any]:
    """Whether checkable `rule` left the posting to the judge because the
    posting does not state what the rule reads: true or false, never NULL."""
    if rule.check is None:
        raise ValueError(f"rule {rule.id} is judged, not checkable")
    return not_(func.coalesce(_settles(rule.check, entity), false()))


def excludes(rule: Rule, entity: Any = Job) -> ColumnElement[Any]:
    """Whether `rule` rules the posting out: true or false, never NULL."""
    if rule.check is None:
        raise ValueError(f"rule {rule.id} is judged, not checkable")
    return func.coalesce(_excludes(rule.check, entity), false())


def ruled_out(body: BriefBody, entity: Any = Job) -> ColumnElement[Any]:
    """Whether any checkable rule of `body` rules the posting out."""
    rules = checkable_rules(body)
    return or_(*(excludes(rule, entity) for rule in rules)) if rules else false()
