"""`picks.preflight`: the final check of top picks, in the engine's numbers.

One read compares the brief (the draft during setup, else the active one)
with the top picks scope, the followed companies and the open roles, and
answers typed issues with exact counts: the assistant presents them and never
computes them. It works at any step of setup.

An issue is something the person may want changed; `issues` is empty when the
brief and the scope agree. A note (`board_differs`) is information only and
never an issue. Issues are ranked by `affects`, the open roles each concerns,
most first.

What the brief would accept is read only from what it states in a form the
engine reads one way: its checked rules (`min_level`, `places`, `work_modes`),
the baseline's level and above when no rule sets a lowest level, a role kind
named in `targets.kinds` or as a whole pull (matched exactly, as
`vocabulary.list` spells it), and the roles the person marked wanted or close.
A sentence only reading can judge is never guessed at; `rule_could_be_checked`
suggests a check only for the few rule shapes that read one way, and the
person decides.

Counts are roles, never picks, and are those of `picks.scope.get`: open roles
the scope and the brief's checked rules let through, judged or not, one per
place set and duplicate stack. Nothing here writes.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError
from pydantic.config import JsonDict
from sqlalchemy import not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.operations import following, vocabulary
from tracker.agents.operations import picks_scope as scope_ops
from tracker.agents.operations.descriptor import (
    EngineEffects,
    NoInput,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction
from tracker.agents.operations.following import FoundCompany
from tracker.agents.operations.picks_scope import Filter, ScopeCounts, ScopePatchInput
from tracker.db.models import Job
from tracker.levels import UNSTATED_LEVEL, all_band_slugs
from tracker.picks import brief as briefs
from tracker.picks import queue
from tracker.picks import scope as store
from tracker.picks.brief import (
    DEFAULT_BUDGET,
    BriefBody,
    Check,
    MinBase,
    MinLevel,
    MinTotal,
    Places,
    Rule,
    WorkModes,
)
from tracker.picks.rules import ruled_out
from tracker.picks.scope import WORK_MODES, PicksScope
from tracker.schema import LEVEL_BAND_ORDER, UNPLACED_BASIS_VALUES
from tracker.taxonomy.locations import LOCATION_GROUPS

_CODE: JsonDict = {"x-text": "code"}
_CONTENT: JsonDict = {"x-text": "content"}
_TIERS: tuple[ToolTier, ...] = ("standard", "full")

#: Roles the judge reads for each pick the budget asks for. Fewer, and a
#: month's picks are chosen from too few roles to be the best of anything.
ROLES_PER_PICK = 10
#: The arrivals `new_per_week` is averaged over.
ARRIVAL_WEEKS = 4
#: Roles named as examples of an issue, at most.
EXAMPLES = 3
#: Candidates answered for a company name that names no one company.
CANDIDATES = 5


# --- shapes ------------------------------------------------------------------ #


class _Issue(Shape):
    #: The open roles this issue concerns; issues are ranked by it.
    affects: int = Field(ge=0)


class FilterExcludesWanted(_Issue):
    """The scope leaves out open roles the brief would accept. `affects` is
    how many more open roles the scope would let through with `values`."""

    kind: Literal["filter_excludes_wanted"] = Field(json_schema_extra=_CODE)
    filter: Filter = Field(json_schema_extra=_CODE)
    #: The values outside the scope that the brief points at.
    values: list[str] = Field(json_schema_extra=_CODE)
    #: What in the brief points at them: rule ids, `baseline`, `targets`,
    #: pull ids, `examples`.
    rests_on: list[str] = Field(json_schema_extra=_CODE)
    #: Up to three roles the change would let through; null while the
    #: person does not share postings.
    examples: list[int] | None = None
    #: The change as a dry run: show its counts, ask, then send it without `dry_run`.
    fix: NextAction


class RuleConflictsScope(_Issue):
    """A checked rule and the scope disagree: the rule rules out every role
    the filter lets through. `affects` is the open roles the rule rules out."""

    kind: Literal["rule_conflicts_scope"] = Field(json_schema_extra=_CODE)
    rule: str = Field(json_schema_extra=_CODE)
    filter: Filter = Field(json_schema_extra=_CODE)
    rule_values: list[str] = Field(json_schema_extra=_CODE)
    scope_values: list[str] = Field(json_schema_extra=_CODE)


class TargetNotFollowed(_Issue):
    """A company the brief targets that RoleBand does not scan. `affects` is
    its open roles RoleBand holds."""

    kind: Literal["target_not_followed"] = Field(json_schema_extra=_CODE)
    #: The name as the brief gives it.
    name: str = Field(json_schema_extra=_CONTENT)
    company: str = Field(json_schema_extra=_CODE)
    #: False when RoleBand cannot read the company's careers site at all, so
    #: following it is refused.
    followable: bool
    #: Ask first: following changes what RoleBand scans for the whole app.
    #: Null when the company is not followable.
    fix: NextAction | None


class CompanyUnresolved(_Issue):
    """A name in `targets.companies` (`target_unresolved`) or `targets.avoid`
    (`avoid_unresolved`) that names no company, or several, by its name or an
    alias. `candidates` are the nearest companies, to ask the person about."""

    kind: Literal["target_unresolved", "avoid_unresolved"] = Field(json_schema_extra=_CODE)
    name: str = Field(json_schema_extra=_CONTENT)
    #: Null while the person does not share postings and companies.
    candidates: list[FoundCompany] | None = None


class RuleCouldBeChecked(_Issue):
    """A rule the judge reads whose words fit a check the engine applies.
    `affects` is the open roles the check would rule out before any judge
    reads them. The person decides; the change is a `brief.patch` of the rule."""

    kind: Literal["rule_could_be_checked"] = Field(json_schema_extra=_CODE)
    rule: str = Field(json_schema_extra=_CODE)
    text: str = Field(json_schema_extra=_CONTENT)
    #: The check, as a rule's `check` in `brief.patch` takes it.
    check: dict[str, Any]


class Removal(Shape):
    #: A scope filter, or null when a rule removes them.
    filter: Filter | None = Field(json_schema_extra=_CODE)
    rule: str | None = Field(json_schema_extra=_CODE)
    #: Open roles opening that filter, or dropping that rule, would add.
    roles: int = Field(ge=0)


class LowVolume(_Issue):
    """Fewer roles than the ceiling the person set could fill: the open roles
    now and four weeks of arrivals fall short of `needed`. `affects` is the
    shortfall. Not raised before setup writes a brief.

    It is not a fault and not a reason to lower the bar. A ceiling is what the
    person will read at most, so falling short of it only means most periods
    hold fewer picks than that. Say what their bar leaves and let them decide."""

    kind: Literal["low_volume"] = Field(json_schema_extra=_CODE)
    open_roles: int = Field(ge=0)
    #: Roles a week the scope and the checked rules leave over recent arrivals.
    new_per_week: int = Field(ge=0)
    #: Roles a month the ceiling would need read: its monthly rate times `ROLES_PER_PICK`.
    needed: int = Field(ge=0)
    #: The filter or rule that removes the most open roles, when one does.
    removes_most: Removal | None


class LevelUnstatedDropped(_Issue):
    """The scope leaves out roles that state no level. `affects` is how many
    open roles it leaves out."""

    kind: Literal["level_unstated_dropped"] = Field(json_schema_extra=_CODE)
    fix: NextAction


Issue = Annotated[
    FilterExcludesWanted | RuleConflictsScope | TargetNotFollowed | CompanyUnresolved | RuleCouldBeChecked
    | LowVolume | LevelUnstatedDropped,
    Field(discriminator="kind"),
]

#: Ranks issues that affect as many roles.
KIND_ORDER = (
    "filter_excludes_wanted", "rule_conflicts_scope", "level_unstated_dropped", "low_volume",
    "target_not_followed", "target_unresolved", "avoid_unresolved", "rule_could_be_checked",
)


class BoardDiffers(Shape):
    """Information, never a problem: the scope and the Board differ on
    `filters`, so picks may come from roles the person does not browse, or
    the Board shows roles top picks does not read."""

    kind: Literal["board_differs"] = Field(json_schema_extra=_CODE)
    filters: list[str] = Field(json_schema_extra=_CODE)


class PreflightResult(Shape):
    #: The brief read: `draft` during setup, else `active`; `none` before setup writes one.
    brief: Literal["draft", "active", "none"] = Field(json_schema_extra=_CODE)
    #: The scope's revision, which a `fix` names in `if_revision`.
    scope_revision: int = Field(ge=0)
    counts: ScopeCounts
    #: What to raise with the person, most roles first; empty when the brief and the scope agree.
    issues: list[Issue]
    #: Information only: never counted as an issue.
    notes: list[BoardDiffers]


PICKS_PREFLIGHT = OperationDescriptor(
    id="picks.preflight",
    summary=(
        "Check the brief against where top picks looks, the followed companies and the open roles: typed "
        "issues with exact counts and ready fixes, empty when they agree. Read only; any step of setup."
    ),
    input=NoInput,
    result=PreflightResult,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_TIERS,
    data_classes=("candidate", "public_posting"),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (PICKS_PREFLIGHT,)


# --- what the brief would accept ---------------------------------------------- #


def _at_or_above(level: str) -> list[str]:
    return [band for band in all_band_slugs() if LEVEL_BAND_ORDER[band] >= LEVEL_BAND_ORDER[level]]


def _checks[C: (MinLevel, Places, WorkModes)](body: BriefBody, form: type[C]) -> list[tuple[Rule, C]]:
    return [(rule, rule.check) for rule in briefs.checkable_rules(body) if isinstance(rule.check, form)]


async def _examples(session: AsyncSession, body: BriefBody) -> list[Job]:
    ids = [example.job for example in body.examples or [] if example.reaction in ("wanted", "close")]
    if not ids:
        return []
    return list((await session.scalars(select(Job).where(Job.id.in_(ids)).order_by(Job.id))).all())


class _Wanted:
    """Per filter, the values the brief points at, each with what in the
    brief points at it, in the order the brief names them."""

    def __init__(self) -> None:
        self.values: dict[Filter, dict[str, dict[str, None]]] = {name: {} for name in scope_ops.FILTERS}
        self.roles: dict[tuple[str, str | None], dict[str, None]] = {}

    def add(self, name: Filter, values: list[str], because: str) -> None:
        for value in values:
            self.values[name].setdefault(value, {})[because] = None

    def add_role(self, track: str, family: str | None, because: str) -> None:
        self.roles.setdefault((track, family), {})[because] = None


async def _wanted(session: AsyncSession, body: BriefBody, examples: list[Job]) -> _Wanted:
    wanted = _Wanted()
    lowest = _checks(body, MinLevel)
    if lowest:
        rule, level = max(lowest, key=lambda pair: LEVEL_BAND_ORDER[pair[1].level])
        wanted.add("levels", _at_or_above(level.level), str(rule.id))
    elif body.baseline is not None and body.baseline.level in LEVEL_BAND_ORDER:
        wanted.add("levels", _at_or_above(body.baseline.level), "baseline")
    for rule, places in _checks(body, Places):
        wanted.add("places", list(places.places), str(rule.id))
        if places.remote_ok:
            wanted.add("work_modes", ["remote"], str(rule.id))
    for rule, modes in _checks(body, WorkModes):
        wanted.add("work_modes", list(modes.modes), str(rule.id))

    tracks, families = await vocabulary.load(session, "track"), await vocabulary.load(session, "family")
    named: list[tuple[str, str]] = [(kind, "targets") for kind in (body.targets.kinds if body.targets else [])]
    named += [(pull.text, str(pull.id)) for pull in body.pulls or []]
    kinds: dict[str, str] = {}
    for words, because in named:
        if (track := tracks.value_of(words)) is not None:
            wanted.add_role(track, None, because)
        elif (family := families.value_of(words)) is not None:
            kinds[family] = because
    if kinds:
        # A family is wanted on every track it has open roles on.
        rows = (await session.execute(
            select(Job.track, Job.family).where(Job.status == "open", Job.family.in_(list(kinds))).distinct()
        )).all()
        for track, family in rows:
            if track and family is not None:
                wanted.add_role(track, family, kinds[family])

    for job in examples:
        if job.track and job.family:
            wanted.add_role(job.track, job.family, "examples")
        if job.level_band in LEVEL_BAND_ORDER and (job.level_basis or "generic") not in UNPLACED_BASIS_VALUES:
            wanted.add("levels", [job.level_band], "examples")
        wanted.add("places", [slug for slug in job.location_groups or [] if slug in LOCATION_GROUPS], "examples")
        if job.workplace_type in WORK_MODES and job.workplace_type != "unknown":
            wanted.add("work_modes", [job.workplace_type], "examples")
    return wanted


def _admits_role(scope: PicksScope, track: str, family: str | None) -> bool:
    for answer in scope.answers:
        if answer.track == track:
            return answer.families is None or (family is not None and family in answer.families)
    return False


@dataclass(frozen=True)
class _Widening:
    params: ScopePatchInput
    #: What in the brief points at the values it adds.
    rests_on: list[str]


def _because(reasons: list[dict[str, None]]) -> list[str]:
    return list(dict.fromkeys(reason for each in reasons for reason in each))


def _widening(scope: PicksScope, wanted: _Wanted, words: scope_ops.Vocabularies) -> dict[Filter, _Widening]:
    """Per filter, the change that adds the wanted values the scope leaves
    out, only those `picks.scope.patch` accepts."""
    changes: dict[Filter, _Widening] = {}
    roles: dict[str, list[str] | None] = {}
    role_reasons: list[dict[str, None]] = []
    for (track, family), reasons in wanted.roles.items():
        if _admits_role(scope, track, family) or words.track.value_of(track) is None:
            continue
        role_reasons.append(reasons)
        if family is None:
            roles[track] = None
        elif roles.get(track, []) is not None:
            roles.setdefault(track, []).append(family)  # type: ignore[union-attr]
    if roles:
        changes["roles"] = _Widening(ScopePatchInput(
            if_revision=scope.revision, dry_run=True,
            add_roles=[
                scope_ops.RoleChange(track=track, families=None if families is None else sorted(families))
                for track, families in roles.items()
            ],
        ), _because(role_reasons))
    levels = [value for value in wanted.values["levels"] if value not in scope.levels]
    if levels:
        changes["levels"] = _Widening(
            ScopePatchInput(if_revision=scope.revision, dry_run=True, add_levels=levels),
            _because([wanted.values["levels"][value] for value in levels]),
        )
    places = [
        value for value in wanted.values["places"]
        if value not in scope.places and words.location.value_of(value) is not None
    ]
    if places:
        changes["places"] = _Widening(
            ScopePatchInput(if_revision=scope.revision, dry_run=True, add_places=places),
            _because([wanted.values["places"][value] for value in places]),
        )
    modes = [value for value in wanted.values["work_modes"] if scope.work_modes is not None and value not in scope.work_modes]
    if modes:
        changes["work_modes"] = _Widening(
            ScopePatchInput(if_revision=scope.revision, dry_run=True, add_work_modes=modes),
            _because([wanted.values["work_modes"][value] for value in modes]),
        )
    return changes


def _added(name: Filter, params: ScopePatchInput) -> list[str]:
    """The values a widening adds; a role as `track`, or `track:family`."""
    if name == "roles":
        return [
            change.track if family is None else f"{change.track}:{family}"
            for change in params.add_roles for family in (change.families or [None])  # type: ignore[list-item]
        ]
    return {"levels": params.add_levels, "places": params.add_places, "work_modes": params.add_work_modes}[name]


def _stored_as_copy(scope: PicksScope) -> PicksScope:
    """A changed scope counted as stored: one that follows the Board reads
    the Board's own flags, which a change never moves."""
    return replace(scope, source="copied_from_board")


def _fix(params: ScopePatchInput) -> NextAction:
    return NextAction(
        operation=scope_ops.PICKS_SCOPE_PATCH.id,
        arguments=params.model_dump(mode="json", exclude_defaults=True) | {"if_revision": params.if_revision},
    )


async def _gained(
    session: AsyncSession, before: PicksScope, after: PicksScope, body: BriefBody, now: datetime,
) -> list[int]:
    """Up to `EXAMPLES` open roles `after` lets through that `before` does not."""
    stmt = queue.candidates(await queue.feed_filters(session, after), trial=True, active_version=0, now=now)
    old = await store.feed_gate(session, before)
    stmt = stmt.where(not_(old), not_(ruled_out(body))).with_only_columns(Job.id).order_by(Job.id).limit(EXAMPLES)
    return list((await session.scalars(stmt)).all())


async def _filter_issues(
    session: AsyncSession, scope: PicksScope, body: BriefBody, base: int, now: datetime, *, postings: bool,
) -> list[FilterExcludesWanted]:
    wanted = await _wanted(session, body, await _examples(session, body))
    words = await scope_ops.vocabularies(session, scope)
    issues: list[FilterExcludesWanted] = []
    for name, widening in _widening(scope, wanted, words).items():
        params = widening.params
        after = _stored_as_copy(scope_ops.changed_scope(scope, params, words))
        more = (await scope_ops.queue_counts(session, after, body, now)).waiting - base
        if more <= 0:
            continue
        issues.append(FilterExcludesWanted(
            kind="filter_excludes_wanted", affects=more, filter=name, values=_added(name, params),
            rests_on=widening.rests_on,
            examples=await _gained(session, scope, after, body, now) if postings else None, fix=_fix(params),
        ))
    return issues


# --- rules and the scope ------------------------------------------------------ #


def _conflicts(scope: PicksScope, body: BriefBody, counted: queue.QueueCounts) -> list[RuleConflictsScope]:
    """Rules that rule out every stated value the scope admits. A checked rule
    lets a role that states no level, or an unknown work mode, through to the
    judge, so a scope that admits only those never conflicts."""
    issues: list[RuleConflictsScope] = []
    every = counted.waiting + counted.ruled_out_by_rules
    for rule in briefs.checkable_rules(body):
        check, removes = rule.check, counted.by_rule.get(str(rule.id), 0)
        if isinstance(check, MinLevel):
            if scope.levels and not any(LEVEL_BAND_ORDER[band] >= LEVEL_BAND_ORDER[check.level] for band in scope.levels):
                issues.append(RuleConflictsScope(
                    kind="rule_conflicts_scope", affects=removes, rule=str(rule.id), filter="levels",
                    rule_values=[check.level], scope_values=scope_ops.filters_of(scope).levels,
                ))
        elif isinstance(check, WorkModes):
            stated = None if scope.work_modes is None else scope.work_modes - {"unknown"}
            if stated and not set(check.modes) & stated:
                issues.append(RuleConflictsScope(
                    kind="rule_conflicts_scope", affects=removes, rule=str(rule.id), filter="work_modes",
                    rule_values=list(check.modes), scope_values=sorted(scope.work_modes or ()),
                ))
        elif isinstance(check, Places) and removes and removes == every:
            # Places nest (a metro inside a country), so only the roles tell
            # whether the rule's places and the scope's meet.
            issues.append(RuleConflictsScope(
                kind="rule_conflicts_scope", affects=removes, rule=str(rule.id), filter="places",
                rule_values=list(check.places), scope_values=sorted(scope.places),
            ))
    return issues


_MONEY = re.compile(r"(?:\$|usd\s?)\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k)?\b|\b(\d{2,3}(?:\.\d+)?)\s?k\b", re.I)
_FLOOR = re.compile(r"\b(?:at least|minimum|min|no less than|floor|or more|and up|or above|above|over)\b|\+|>=?", re.I)
_CONDITION = re.compile(r"\b(?:if|unless|when|except|depending|but)\b", re.I)
_LEVEL_WORDS = {"intern": "intern", "entry": "entry", "junior": "entry", "mid": "mid", "senior": "senior",
                "staff": "staff", "principal": "principal", "director": "director_plus", "director+": "director_plus"}
_LEVEL = re.compile(
    r"\b(?:at least|minimum|min|no lower than)\s+(?P<a>director\+?|[a-z]+)\b"
    r"|\b(?P<b>director\+?|[a-z]+)(?:\s*\+|\s+(?:or|and)\s+(?:above|up|higher|more senior))", re.I,
)
_REMOTE_ONLY = re.compile(r"\b(?:remote[- ]only|only remote|fully remote|100% remote)\b", re.I)
#: A dollar sign with a country's letters against it (A$, C$, NZ$): another
#: currency's dollar. Without this, "A$" would read as the article "a" beside
#: a US dollar figure.
_PREFIXED_DOLLAR = re.compile(r"[^\W\d_]\$")


def _amount(match: re.Match[str]) -> int:
    figure = match.group(1) or match.group(3)
    thousands = bool(match.group(2)) or bool(match.group(3))
    value = float(figure.replace(",", ""))
    return int(value * 1000) if thousands else int(value)


#: The words a rule may hold beside the phrase its check reads ("senior or
#: above", "at least $200k", "remote only"). Any other word ("for", "in
#: London", "no startups", a second level) narrows the rule or adds to it, so
#: the check would decide only part of what the rule says.
_ANY_REST = frozenset({"a", "an", "of", "only", "role", "roles", "job", "jobs", "position", "positions"})
_LEVEL_REST = _ANY_REST | {"level", "levels"}
_BASE_WORDS = frozenset({"base", "salary"})
_TOTAL_WORDS = frozenset({"total", "tc", "comp", "compensation", "package", "ote"})
_PAY_REST = _ANY_REST | _BASE_WORDS | _TOTAL_WORDS | {"per", "year", "yearly", "annual", "pay", "usd"}


def _rest(text: str, spans: list[tuple[int, int]]) -> set[str]:
    """The words of `text` outside `spans`."""
    parts, at = [], 0
    for start, end in sorted(spans):
        parts.append(text[at:start])
        at = max(at, end)
    parts.append(text[at:])
    return set(re.findall(r"[a-z]+", " ".join(parts).casefold()))


def suggested_check(text: str) -> Check | None:
    """A check for a rule whose words read one way only, or None. A rule
    with a condition ("if", "unless"), a word beyond its check's phrase, or a
    currency the check would not keep is never one: its words decide only
    part of the roles it names, or decide them in another currency."""
    if (
        _CONDITION.search(text)
        or _PREFIXED_DOLLAR.search(text)
        or any(unicodedata.category(ch) == "Sc" and ch != "$" for ch in text)
    ):
        return None
    if (remote := _REMOTE_ONLY.search(text)) is not None:
        return WorkModes(form="work_modes", modes=["remote"]) if _rest(text, [remote.span()]) <= _ANY_REST else None
    levels = [
        (found.span(), _LEVEL_WORDS[word.casefold()])
        for found in _LEVEL.finditer(text) for word in (found.group("a") or found.group("b"),)
        if word.casefold() in _LEVEL_WORDS
    ]
    money = list(_MONEY.finditer(text))
    if len({level for _, level in levels}) == 1 and not money:
        if _rest(text, [span for span, _ in levels]) <= _LEVEL_REST:
            return MinLevel(form="min_level", level=levels[0][1])
        return None
    floors = [found.span() for found in _FLOOR.finditer(text)]
    if len(money) != 1 or levels or not floors or _amount(money[0]) < 10_000:
        return None
    rest = _rest(text, [money[0].span(), *floors])
    base, total = bool(rest & _BASE_WORDS), bool(rest & _TOTAL_WORDS)
    if not rest <= _PAY_REST or base == total:
        return None
    try:
        if base:
            return MinBase(form="min_base", amount=_amount(money[0]))
        return MinTotal(form="min_total", amount=_amount(money[0]))
    except ValidationError:
        # A figure beyond what a checked rule holds.
        return None


async def _suggestions(
    session: AsyncSession, scope: PicksScope, body: BriefBody, now: datetime,
) -> list[RuleCouldBeChecked]:
    issues: list[RuleCouldBeChecked] = []
    for rule in briefs.judged_rules(body):
        check = suggested_check(rule.text)
        if check is None:
            continue
        alone = BriefBody(rules=[Rule(id=rule.id, text=rule.text, check=check)])
        removes = (await scope_ops.queue_counts(session, scope, alone, now)).ruled_out_by_rules
        issues.append(RuleCouldBeChecked(
            kind="rule_could_be_checked", affects=removes, rule=str(rule.id), text=rule.text,
            check=check.model_dump(mode="json"),
        ))
    return issues


# --- companies ---------------------------------------------------------------- #


async def _resolved(session: AsyncSession, name: str) -> tuple[FoundCompany | None, list[FoundCompany]]:
    """The one company `name` names by its name or an alias, else None with
    the nearest candidates."""
    if len(following.fold(name)) < 2:
        return None, []
    found = (await following.find(session, following.CompanyFindInput(query=name, limit=CANDIDATES))).companies
    exact = [company for company in found if company.match in following.EXACT]
    named = [company for company in exact if company.match == "name"] or exact
    if len(named) == 1:
        return named[0], found
    return None, found


async def _company_issues(
    session: AsyncSession, body: BriefBody, *, postings: bool,
) -> list[TargetNotFollowed | CompanyUnresolved]:
    if body.targets is None:
        return []
    issues: list[TargetNotFollowed | CompanyUnresolved] = []
    for name in body.targets.companies:
        company, candidates = await _resolved(session, name)
        if company is None:
            issues.append(CompanyUnresolved(kind="target_unresolved", affects=0, name=name, candidates=candidates if postings else None,
            ))
        elif not company.followed:
            follow = NextAction(operation=following.COMPANIES_FOLLOW.id, arguments={"company": company.slug})
            issues.append(TargetNotFollowed(
                kind="target_not_followed", affects=company.open_roles, name=name, company=company.slug,
                followable=company.followable, fix=follow if company.followable else None,
            ))
    for name in body.targets.avoid:
        company, candidates = await _resolved(session, name)
        if company is None:
            issues.append(CompanyUnresolved(kind="avoid_unresolved", affects=0, name=name, candidates=candidates if postings else None,
            ))
    return issues


# --- volume ------------------------------------------------------------------- #


async def _low_volume(
    session: AsyncSession, scope: PicksScope, body: BriefBody, counted: queue.QueueCounts, now: datetime,
    *, budget: briefs.Budget,
) -> LowVolume | None:
    arrived = await queue.kept_since(session, body, now - timedelta(weeks=ARRIVAL_WEEKS), scope=scope)
    needed = budget.per_month * ROLES_PER_PICK
    supply = counted.waiting + arrived
    if supply >= needed:
        return None
    opened: dict[Filter, PicksScope] = {
        "roles": replace(scope, answers=store.every_role()),
        "levels": replace(scope, levels=store.every_level(), include_unstated_level=True),
        "places": replace(scope, places=store.every_place()),
        "work_modes": replace(scope, work_modes=None),
    }
    removals: list[Removal] = []
    for rule in briefs.checkable_rules(body):
        if not counted.by_rule.get(str(rule.id)):
            continue
        # A role two rules rule out counts under both in `by_rule`; only a
        # recount without the rule says what dropping it adds.
        rest = [other for other in body.rules or [] if other.id != rule.id]
        without = body.model_copy(update={"rules": rest})
        more = (await scope_ops.queue_counts(session, scope, without, now)).waiting - counted.waiting
        if more > 0:
            removals.append(Removal(filter=None, rule=str(rule.id), roles=more))
    for name, wider in opened.items():
        if wider.filters() == scope.filters():
            continue
        more = (await scope_ops.queue_counts(session, _stored_as_copy(wider), body, now)).waiting - counted.waiting
        if more > 0:
            removals.append(Removal(filter=name, rule=None, roles=more))
    return LowVolume(
        kind="low_volume", affects=needed - supply, open_roles=counted.waiting,
        new_per_week=round(arrived / ARRIVAL_WEEKS),
        needed=needed, removes_most=max(removals, key=lambda removal: removal.roles, default=None),
    )


async def _unstated_dropped(
    session: AsyncSession, scope: PicksScope, body: BriefBody, base: int, now: datetime,
) -> LevelUnstatedDropped | None:
    if scope.include_unstated_level:
        return None
    wider = _stored_as_copy(replace(scope, include_unstated_level=True))
    more = (await scope_ops.queue_counts(session, wider, body, now)).waiting - base
    if more <= 0:
        return None
    params = ScopePatchInput(if_revision=scope.revision, dry_run=True, add_levels=[UNSTATED_LEVEL])
    return LevelUnstatedDropped(kind="level_unstated_dropped", affects=more, fix=_fix(params))


# --- the check ---------------------------------------------------------------- #


async def preflight(session: AsyncSession, *, postings: bool = True, now: datetime | None = None) -> PreflightResult:
    """The check. With `postings` false (the person does not share postings
    and companies) an issue answers no example roles and no candidate
    companies; its counts and fixes stay."""
    now = now or datetime.now(UTC)
    draft = await briefs.draft(session)
    row = draft or await briefs.active(session)
    body = briefs.body_of(row)
    scope = await store.read(session)
    counted = await scope_ops.queue_counts(session, scope, body, now)
    base = counted.waiting

    issues: list[Issue] = []
    issues += await _filter_issues(session, scope, body, base, now, postings=postings)
    issues += _conflicts(scope, body, counted)
    if (unstated := await _unstated_dropped(session, scope, body, base, now)) is not None:
        issues.append(unstated)
    # Before setup writes a brief there is no budget to fall short of; a brief
    # that names none asks for the default, as picks does.
    if row is not None and (
        low := await _low_volume(session, scope, body, counted, now, budget=body.budget or DEFAULT_BUDGET)
    ) is not None:
        issues.append(low)
    issues += await _company_issues(session, body, postings=postings)
    issues += await _suggestions(session, scope, body, now)
    issues.sort(key=lambda issue: (-issue.affects, KIND_ORDER.index(issue.kind)))

    differs = scope_ops.differs(scope, await store.board_scope(session))
    return PreflightResult(
        brief="none" if row is None else "draft" if draft is not None else "active",
        scope_revision=scope.revision,
        counts=await scope_ops.counts_of(session, scope, body, now),
        issues=issues,
        notes=[BoardDiffers(kind="board_differs", filters=differs)] if differs else [],
    )

