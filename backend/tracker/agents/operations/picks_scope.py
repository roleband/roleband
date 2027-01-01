"""`picks.scope.get` and `picks.scope.patch`: where top picks looks.

The top picks scope is the feed's own, apart from the Board's filters
(`tracker/picks/scope.py`): roles of each kind, levels, places and work modes.
Changing it never changes what the person browses, and the Board's filters
never narrow it once it is stored.

A change is a list of values to add and to remove per filter, so it never
replaces a whole filter by accident; `"all"` opens a filter to every value.
Values are read strictly from `vocabulary.list`: one that names nothing
refuses the whole change. A change that would leave a filter empty is refused:
an empty filter admits no role at all.

Only the person decides where top picks looks. A change that names a routine
run answers `needs_the_person`; a chat with the person shows them the change
with its dry run and makes it only after their yes. The engine cannot tell
whether a person is present, so this holds the routine to its contract and is
no security boundary.

Counts are roles, never picks: the open roles the scope and the brief's checked
rules let through now, the roles a day they left recently, and the postings
RoleBand read that the scope admits but holds only in its posting inventory
(`not_collected`), awaiting admission.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, FieldChange, Said
from tracker.agents.operations import vocabulary
from tracker.agents.operations.descriptor import (
    CODE,
    EngineEffects,
    NoInput,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.receipts import RevisionConflict
from tracker.company_store import off_board_company_slugs
from tracker.db.models import PostingInventory
from tracker.levels import UNSTATED_LEVEL, all_band_slugs
from tracker.picks import brief as briefs
from tracker.picks import queue
from tracker.picks import scope as store
from tracker.picks.brief import BriefBody
from tracker.picks.scope import WORK_MODES, PicksScope
from tracker.schema import WorkplaceType
from tracker.scope.promotion import not_held_stmt, promote_picks_on_save
from tracker.settings_store import get_enabled_locations, get_top_picks_settings
from tracker.taxonomy.locations import location_names
from tracker.taxonomy.role_answers import RoleAnswer
from tracker.taxonomy.role_rows import named_pairs
from tracker.taxonomy.roles import all_slugs as all_family_slugs
from tracker.taxonomy.tracks import all_track_slugs

_TIERS: tuple[ToolTier, ...] = ("standard", "full")
#: The value that opens a filter to every value.
ALL = "all"

Filter = Literal["roles", "levels", "places", "work_modes"]
#: The filters a change names, in the order a view lists them.
FILTERS: tuple[Filter, ...] = ("roles", "levels", "places", "work_modes")


# --- shapes ------------------------------------------------------------------ #


class RoleChoice(Shape):
    """One kind of role the scope holds: a track, and the role families of it."""

    track: str = Field(json_schema_extra=CODE)
    #: Null holds every family of this kind, those added to the taxonomy later too.
    families: list[str] | None = Field(json_schema_extra=CODE)


class ScopeFilters(Shape):
    roles: list[RoleChoice]
    #: Level bands; `unstated` when a role that states no level passes.
    levels: list[str] = Field(json_schema_extra=CODE)
    places: list[str] = Field(json_schema_extra=CODE)
    #: Null admits every work mode.
    work_modes: list[str] | None = Field(json_schema_extra=CODE)


class CopiedAlong(Shape):
    """The Board's other filters, copied with the scope and applied as the
    Board applies them. Not changed through this operation."""

    excepted_places: list[str] = Field(json_schema_extra=CODE)
    domains: list[str] = Field(json_schema_extra=CODE)
    excluded_domains: list[str] = Field(json_schema_extra=CODE)


class ScopeCounts(Shape):
    """Roles, never picks."""

    #: Open roles the scope and the brief's checked rules let through now,
    #: judged or not: one per place set and duplicate stack.
    open_roles: int = Field(ge=0)
    #: Roles a day the scope and the checked rules left over recent arrivals:
    #: the median day.
    expected_per_day: int = Field(ge=0)
    #: Roles the routine reads a day at most.
    daily_cap: int
    over_daily_cap: bool
    #: Postings a recent scan saw that fit these filters and still await admission.
    not_collected: int = Field(ge=0)


class ScopeView(Shape):
    #: `board`: nothing is stored yet, so the scope is the Board's as it is
    #: now and follows it. `copied_from_board`: stored, and independent.
    source: Literal["board", "copied_from_board"] = Field(json_schema_extra=CODE)
    copied_at: datetime | None
    changed_at: datetime | None
    #: The revision a change names in `if_revision`; 0 while nothing is stored.
    revision: int = Field(ge=0)
    filters: ScopeFilters
    copied_along: CopiedAlong
    #: The filters whose values differ from the Board's now: picks may come
    #: from roles the person does not browse, or the reverse.
    board_differs: list[str] = Field(json_schema_extra=CODE)
    counts: ScopeCounts


class RoleChange(Shape):
    track: str = Field(
        min_length=1, max_length=80,
        description="A track, as vocabulary.list kind track names it, or all (add only) for every role of every kind.",
    )
    families: list[str] | None = Field(
        default=None, min_length=1, max_length=40,
        description="Role families of this track. Left out: the whole track, every family of it. Not with all.",
    )


_Values = list[str]
#: The most places one change names: every place of the taxonomy and the
#: tracked cities, so the undo of opening places to `all` fits in one change.
PLACES_MAX = 1_000


class ScopeChangeInput(Shape):
    """A change of where top picks looks, as values added and removed."""

    if_revision: int = Field(ge=0, description="The revision of the scope you read (picks.scope.get).")
    add_roles: list[RoleChange] = Field(default_factory=list, max_length=20, description="Kinds of role to add.")
    remove_roles: list[RoleChange] = Field(default_factory=list, max_length=20, description="Kinds of role to remove.")
    add_levels: _Values = Field(
        default_factory=list, max_length=20,
        description="Level bands to add (vocabulary.list kind level_band; unstated for roles with no stated level), or all.",
    )
    remove_levels: _Values = Field(default_factory=list, max_length=20, description="Level bands to remove.")
    add_places: _Values = Field(
        default_factory=list, max_length=PLACES_MAX,
        description="Places to add (vocabulary.list kind location), or all.",
    )
    remove_places: _Values = Field(default_factory=list, max_length=PLACES_MAX, description="Places to remove.")
    add_work_modes: _Values = Field(
        default_factory=list, max_length=5,
        description="Work modes to add (vocabulary.list kind workplace_type), or all.",
    )
    remove_work_modes: _Values = Field(default_factory=list, max_length=5, description="Work modes to remove.")
    dry_run: bool = Field(default=False, description="Answer the change and its counts, and save nothing.")


class ScopePatchInput(ScopeChangeInput):
    run: str | None = Field(
        default=None, max_length=24,
        description="The open routine run making this change. A routine run may not change the scope: it is refused.",
    )


class ScopeChange(Shape):
    #: False for a dry run, and for a change that changed nothing.
    saved: bool
    #: The filters this change changes.
    changed: list[str] = Field(json_schema_extra=CODE)
    #: The scope after the change: as stored, or for a dry run as it would be.
    scope: ScopeView
    #: The counts before the change.
    before: ScopeCounts
    #: `scope.counts.open_roles` less `before.open_roles`: more is positive.
    more_open_roles: int
    #: The change that puts the scope's values back as they were, once this
    #: one is saved. A scope that followed the Board stays a stored copy: the
    #: undo restores its values, and the Board's later changes no longer reach it.
    undo: NextAction | None


PICKS_SCOPE_GET = OperationDescriptor(
    id="picks.scope.get",
    summary=(
        "Read where top picks looks: its own roles, levels, places and work modes, apart from the Board's "
        "filters, with the open roles they let through and where they differ from the Board."
    ),
    input=NoInput,
    result=ScopeView,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
)

PICKS_SCOPE_PATCH = OperationDescriptor(
    id="picks.scope.patch",
    summary=(
        "Change where top picks looks by adding or removing roles, levels, places or work modes; the Board "
        "stays as it is. Only with the person, after their yes; a dry run answers the counts first."
    ),
    input=ScopePatchInput,
    result=ScopeChange,
    access="write",
    action_group="tuning_radar",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
    supports_dry_run=True,
    expects_revision=True,
    examples=(
        {"if_revision": 1, "add_levels": ["senior", "staff"], "dry_run": True},
        {"if_revision": 1, "add_roles": [{"track": "management", "families": ["engineering_management"]}],
         "add_places": ["all"]},
    ),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (PICKS_SCOPE_GET, PICKS_SCOPE_PATCH)


# --- reading ----------------------------------------------------------------- #


def filters_of(scope: PicksScope) -> ScopeFilters:
    levels = [band for band in all_band_slugs() if band in scope.levels]
    if scope.include_unstated_level:
        levels.append(UNSTATED_LEVEL)
    families = all_family_slugs()
    return ScopeFilters(
        roles=[
            RoleChoice(
                track=answer.track,
                families=None if answer.families is None else [slug for slug in families if slug in answer.families],
            )
            for answer in scope.answers
        ],
        levels=levels,
        places=sorted(scope.places),
        work_modes=None if scope.work_modes is None else [mode for mode in WORK_MODES if mode in scope.work_modes],
    )


def differs(scope: PicksScope, board: PicksScope) -> list[str]:
    """The filters on which `scope` and the Board's scope differ."""
    mine, theirs = scope.filters(), board.filters()
    named = {
        "roles": ("roles",), "levels": ("levels", "include_unstated_level"), "places": ("places",),
        "work_modes": ("work_modes",), "excepted_places": ("excepted_places",), "domains": ("domains",),
        "excluded_domains": ("excluded_domains",),
    }
    return [name for name, keys in named.items() if any(mine[key] != theirs[key] for key in keys)]


async def writing_brief(session: AsyncSession) -> BriefBody:
    """The brief whose rules the counts apply: the draft during setup, else the active one."""
    return briefs.body_of(await briefs.draft(session) or await briefs.active(session))


async def not_collected(session: AsyncSession, scope: PicksScope, now: datetime) -> int:
    gate = await store.feed_gate(session, scope, PostingInventory)
    stmt = not_held_stmt(gate, now=now)
    hidden = list(await off_board_company_slugs(session))
    if hidden:
        stmt = stmt.where(PostingInventory.company.notin_(hidden))
    return int(await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0)


async def queue_counts(session: AsyncSession, scope: PicksScope, body: BriefBody, now: datetime) -> queue.QueueCounts:
    """The open roles `scope` lets through, judged or not, under the checked
    rules of `body`: one per place set and duplicate stack."""
    stmt = queue.candidates(await queue.feed_filters(session, scope), trial=True, active_version=0, now=now)
    return await queue.counts(session, stmt, body)


async def counts_of(session: AsyncSession, scope: PicksScope, body: BriefBody, now: datetime) -> ScopeCounts:
    """What `scope` lets through under the checked rules of `body`."""
    counted = await queue_counts(session, scope, body, now)
    volume = await queue.volume(session, body, now=now, scope=scope)
    cap = (await get_top_picks_settings(session)).daily_cap
    return ScopeCounts(
        open_roles=counted.waiting, expected_per_day=volume.expected_per_day, daily_cap=cap,
        over_daily_cap=volume.expected_per_day > cap, not_collected=await not_collected(session, scope, now),
    )


async def view_of(
    session: AsyncSession, scope: PicksScope, *, body: BriefBody, now: datetime, board: PicksScope | None = None,
) -> ScopeView:
    board = board or await store.board_scope(session)
    return ScopeView(
        source=scope.source, copied_at=scope.copied_at, changed_at=scope.changed_at, revision=scope.revision,
        filters=filters_of(scope),
        copied_along=CopiedAlong(
            excepted_places=sorted(scope.excepted_places), domains=sorted(scope.domains),
            excluded_domains=sorted(scope.excluded_domains),
        ),
        board_differs=differs(scope, board),
        counts=await counts_of(session, scope, body, now),
    )


async def get(session: AsyncSession, *, now: datetime | None = None) -> ScopeView:
    now = now or datetime.now(UTC)
    return await view_of(session, await store.read(session), body=await writing_brief(session), now=now)


# --- changing ---------------------------------------------------------------- #


#: The scope's work modes by every name. "Unclear" names `unknown`, which admits
#: both (`picks.scope.WORK_MODES`).
_WORK_MODE_NAMES = [
    *((mode, vocabulary.WORKPLACE_NAMES[mode]) for mode in WORK_MODES),
    (WorkplaceType.UNKNOWN.value, vocabulary.WORKPLACE_NAMES[WorkplaceType.UNCLEAR.value]),
]


@dataclass
class Vocabularies:
    track: vocabulary.Vocabulary
    family: vocabulary.Vocabulary
    level_band: vocabulary.Vocabulary
    location: vocabulary.Vocabulary
    workplace_type: vocabulary.Vocabulary


async def vocabularies(session: AsyncSession, scope: PicksScope) -> Vocabularies:
    # The places a person can name: the Board's tracked cities and the scope's own.
    places = set(await get_enabled_locations(session)) | set(scope.places)
    return Vocabularies(
        track=await vocabulary.load(session, "track"),
        family=await vocabulary.load(session, "family"),
        level_band=await vocabulary.load(session, "level_band"),
        location=vocabulary.Vocabulary.of("location", location_names(places)),
        workplace_type=vocabulary.Vocabulary.of("workplace_type", _WORK_MODE_NAMES),
    )


def _values(
    words: vocabulary.Vocabulary, values: list[str], unknown: list[vocabulary.Unknown], *, add: bool,
) -> tuple[list[str], bool]:
    """The slugs `values` name, and whether they say `all` (accepted only when adding)."""
    every = add and any(vocabulary.normalize(value) == ALL for value in values)
    named = [value for value in values if not (add and vocabulary.normalize(value) == ALL)]
    return vocabulary.resolve(words, named, unknown), every


def _roles(
    answers: tuple[RoleAnswer, ...], params: ScopePatchInput, words: Vocabularies, unknown: list[vocabulary.Unknown],
) -> tuple[RoleAnswer, ...]:
    """The answers after the change: removals first, then additions, so a
    change can replace a track's families by removing the track and adding it
    back."""
    held: dict[str, frozenset[str] | None] = {answer.track: answer.families for answer in answers}
    # The pairs the classifier files (`taxonomy/role_rows.py`, held against
    # `enrich/track.py` by its tests): an added family must be one of its
    # track's, and a whole track narrowed by a removal keeps only its own.
    filed = named_pairs()
    stray: list[tuple[str, str]] = []
    for change in params.remove_roles:
        tracks = vocabulary.resolve(words.track, [change.track], unknown)
        families = (
            None if change.families is None else frozenset(vocabulary.resolve(words.family, change.families, unknown))
        )
        for track in tracks:
            if track not in held:
                continue
            if families is None:
                del held[track]
                continue
            current = held[track]
            whole = frozenset(family for filed_track, family in filed if filed_track == track)
            kept = (current if current is not None else whole) - families
            if kept:
                held[track] = kept
            else:
                del held[track]
    for change in params.add_roles:
        if vocabulary.normalize(change.track) == ALL:
            if change.families is not None:
                raise OperationError(
                    "invalid_input",
                    "Track all adds every role of every kind, so it takes no families. Name a track to add "
                    "families of it.",
                    details={"field": "add_roles", "reason": "all_takes_no_families"},
                )
            held = dict.fromkeys(all_track_slugs())
            continue
        tracks = vocabulary.resolve(words.track, [change.track], unknown)
        families = (
            None if change.families is None else frozenset(vocabulary.resolve(words.family, change.families, unknown))
        )
        for track in tracks:
            stray += [(track, family) for family in sorted(families or ()) if (track, family) not in filed]
            if track in held and held[track] is None:
                continue
            if families is None:
                held[track] = None
            else:
                held[track] = (held.get(track) or frozenset()) | families
    if stray:
        raise OperationError(
            "invalid_input",
            "Each kind of role is filed under the tracks that hold it, and this change names one under a track "
            "that never holds it, so it would match no role. Name it under its own track.",
            details={
                "field": "add_roles", "reason": "family_not_in_track",
                "pairs": [{"track": track, "family": family} for track, family in stray],
            },
        )
    return tuple(RoleAnswer(track, held[track]) for track in all_track_slugs() if track in held)


def changed_scope(current: PicksScope, params: ScopePatchInput, words: Vocabularies) -> PicksScope:
    """`current` with the change applied. Refuses an unknown value, and a
    change that leaves a filter empty."""
    unknown: list[vocabulary.Unknown] = []
    answers = _roles(current.answers, params, words, unknown)

    levels = set(current.levels)
    unstated = current.include_unstated_level
    removed, _ = _values(words.level_band, params.remove_levels, unknown, add=False)
    added, every = _values(words.level_band, params.add_levels, unknown, add=True)
    levels -= set(removed)
    unstated = unstated and UNSTATED_LEVEL not in removed
    if every:
        levels, unstated = set(all_band_slugs()), True
    levels |= {level for level in added if level != UNSTATED_LEVEL}
    unstated = unstated or UNSTATED_LEVEL in added

    places = set(current.places)
    removed, _ = _values(words.location, params.remove_places, unknown, add=False)
    added, every = _values(words.location, params.add_places, unknown, add=True)
    places = (places - set(removed)) | set(added) | (set(store.every_place()) if every else set())

    modes = set(current.work_modes) if current.work_modes is not None else set(WORK_MODES)
    removed, _ = _values(words.workplace_type, params.remove_work_modes, unknown, add=False)
    added, every = _values(words.workplace_type, params.add_work_modes, unknown, add=True)
    modes = (modes - set(removed)) | set(added)
    work_modes = None if every or modes >= set(WORK_MODES) else frozenset(modes)

    vocabulary.refuse_unknown(unknown)
    # Unstated passes beside a stated level, never alone: with no level the
    # gate admits no role, whatever unstated says.
    empty = [
        name for name, value in (("roles", answers), ("levels", levels), ("places", places),
                                 ("work_modes", work_modes is None or work_modes))
        if not value
    ]
    if empty:
        raise OperationError(
            "invalid_input",
            "This change leaves a filter with no value, so top picks would read no role. Keep at least one "
            "value, and for levels at least one stated level.",
            details={"reason": "empty_filter", "filters": empty},
        )
    return replace(
        current, answers=answers, levels=frozenset(levels), include_unstated_level=unstated,
        places=frozenset(places), work_modes=work_modes,
    )


def changed_filters(before: PicksScope, after: PicksScope) -> list[str]:
    old, new = before.filters(), after.filters()
    keys = {"roles": ("roles",), "levels": ("levels", "include_unstated_level"), "places": ("places",),
            "work_modes": ("work_modes",)}
    return [name for name in FILTERS if any(old[key] != new[key] for key in keys[name])]


def undo_of(before: PicksScope, after: PicksScope) -> dict[str, object]:
    """The arguments of the change that turns `after` back into `before`."""
    arguments: dict[str, object] = {"if_revision": after.revision}
    was = {answer.track: answer.families for answer in before.answers}
    now = {answer.track: answer.families for answer in after.answers}
    remove_roles = [{"track": track} for track in now if track not in was or was[track] != now[track]]
    add_roles = [
        {"track": track} if families is None else {"track": track, "families": sorted(families)}
        for track, families in was.items() if track not in now or now[track] != families
    ]
    old_levels = set(before.levels) | ({UNSTATED_LEVEL} if before.include_unstated_level else set())
    new_levels = set(after.levels) | ({UNSTATED_LEVEL} if after.include_unstated_level else set())
    old_modes = set(before.work_modes) if before.work_modes is not None else set(WORK_MODES)
    new_modes = set(after.work_modes) if after.work_modes is not None else set(WORK_MODES)
    pairs = {
        "roles": (add_roles, remove_roles),
        "levels": (sorted(old_levels - new_levels), sorted(new_levels - old_levels)),
        "places": (sorted(before.places - after.places), sorted(after.places - before.places)),
        "work_modes": (
            [ALL] if before.work_modes is None and after.work_modes is not None else sorted(old_modes - new_modes),
            sorted(new_modes - old_modes),
        ),
    }
    for name, (add, remove) in pairs.items():
        if add:
            arguments[f"add_{name}"] = add
        if remove:
            arguments[f"remove_{name}"] = remove
    return arguments


def needs_the_person() -> OperationError:
    return OperationError(
        "needs_the_person",
        "Only the person changes where top picks looks. In a chat with them, show the change with its dry run "
        "and make it only after their yes; a routine run never makes it.",
        details={"field": "run"},
        next_actions=[NextAction(operation=PICKS_SCOPE_GET.id)],
    )


async def patch(session: AsyncSession, params: ScopePatchInput, *, now: datetime | None = None) -> ScopeChange:
    """Apply the change, or answer it without saving for a dry run. Commits
    nothing: the caller's write commits the scope, the receipt and the
    Activity entry together."""
    if params.run is not None:
        raise needs_the_person()
    now = now or datetime.now(UTC)
    await store.hold_for_change(session)
    current = await store.read(session)
    if params.if_revision != current.revision:
        raise RevisionConflict(expected=params.if_revision, current=current.revision)
    after = changed_scope(current, params, await vocabularies(session, current))
    changed = changed_filters(current, after)
    body = await writing_brief(session)
    before = await counts_of(session, current, body, now)
    saved = bool(changed) and not params.dry_run
    if saved:
        after = await store.save(session, after, now)
        await promote_picks_on_save(session)
    elif changed:
        # As the save would store it: a copy, counted as stored and never as
        # the Board's, at the revision and times the save would give it.
        after = await store.as_saved(session, after, now)
    view = await view_of(session, after, body=body, now=now)
    return ScopeChange(
        saved=saved, changed=changed, scope=view, before=before,
        more_open_roles=view.counts.open_roles - before.open_roles,
        undo=NextAction(operation=PICKS_SCOPE_PATCH.id, arguments=undo_of(current, after)) if saved else None,
    )


@dataclass(frozen=True)
class ScopeActivity:
    """What a change of the scope lists on the Activity screen: each filter's
    values before and after."""

    async def before(self, session: AsyncSession) -> ScopeFilters:
        # The change runs in this transaction: under the same locks it reads
        # the same scope, so the values listed as before are its base.
        await store.hold_for_change(session)
        return filters_of(await store.read(session))

    def entry(self, before: object, result: BaseModel) -> Changed:
        if not isinstance(result, ScopeChange) or not isinstance(before, ScopeFilters):
            raise TypeError("a scope change answers ScopeChange")
        after = result.scope.filters
        changes = tuple(
            FieldChange(f"scope.{name}", _shown(getattr(before, name)), _shown(getattr(after, name)))
            for name in result.changed
        )
        english = (
            "Changed where your top picks look: " + ", ".join(name.replace("_", " ") for name in result.changed)
            if result.changed else "Left where your top picks look as it was"
        )
        return Changed(Said("picks.scope.changed", english, {"changed": list(result.changed)}), changes)


def _shown(value: object) -> object:
    if isinstance(value, list):
        return [item.model_dump(mode="json") if isinstance(item, BaseModel) else item for item in value]
    return value
