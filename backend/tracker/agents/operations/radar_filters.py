"""`radar.filters.get` and `radar.filters.patch`: the Board's own filters,
changed by an assistant for the person.

The radar's filters are what the person browses on the Board: the kinds of
role, the level span, the places and the places excepted inside them, and the
worlds and the vetoed ones. The pay floor is read and changed with them, but
hides no role: each role's pay is read against it. Once first setup is over an
assistant changes them as the person's Settings screen does, for a request of
the person's or a task they set up, scheduled ones included; nothing asks
again. Each change is a list of values to add and remove per filter, so it
never replaces a whole filter by accident.

A change is saved through the Settings save itself (`write_board`, the
router's `write_board_scope`): the same normalisation, the same re-projection
of each role's `in_scope` and the same promotion, under first setup's lock,
so a change and a save by hand never interleave. Levels are the span between
the person's two level markers, as the Settings screen sends them: a level
change moves the markers, or the next save by hand would put the old span
back.

The revision is a digest of every value a change can touch, so a save by
hand moves it without any stored counter. A change on another revision is
refused; every change answers the change that puts the values back, and the
Activity screen lists each filter before and after.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel, Field, model_validator
from pydantic.config import JsonDict
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, FieldChange, Said
from tracker.agents.operations import first_setup, picks_scope, vocabulary
from tracker.agents.operations.descriptor import (
    EngineEffects,
    NoInput,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.company_store import off_board_company_slugs
from tracker.db.queries.jobs import open_in_scope_count_stmt
from tracker.levels import UNSTATED_LEVEL
from tracker.picks import scope as picks_store
from tracker.picks.scope import PicksScope
from tracker.schema import band_slug
from tracker.scope import first_setup as first_setup_store
from tracker.scope.axes import derive_stage_span
from tracker.settings_store import (
    PAY_FLOOR_MAX,
    clear_pay_floor,
    get_pay_floor,
    get_persona_profile,
    set_pay_floor,
    set_persona_profile,
)
from tracker.taxonomy.domains import all_slugs as all_domain_slugs
from tracker.taxonomy.locations import location_names
from tracker.taxonomy.place_scope import excepted_under
from tracker.taxonomy.role_answers import dump_answers, projection

_CODE: JsonDict = {"x-text": "code"}
_TIERS: tuple[ToolTier, ...] = ("standard", "full")
ALL = picks_scope.ALL
#: The filters a change names, in the order a view lists them.
FILTERS: tuple[str, ...] = (
    "roles", "level", "places", "excepted_places", "domains", "excluded_domains", "pay_floor",
)
_MANY = 1_000


# --- shapes ------------------------------------------------------------------ #


class LevelSpan(Shape):
    """The person's two level markers: where they are and where they aim. The
    Board holds every level between them."""

    now: str = Field(min_length=1, max_length=80, json_schema_extra=_CODE)
    aim: str = Field(min_length=1, max_length=80, json_schema_extra=_CODE)


class RadarPayFloor(Shape):
    amount: int = Field(
        ge=1, le=PAY_FLOOR_MAX, description="The lowest yearly base pay worth a look, in whole units.",
    )
    currency: str = Field(
        min_length=3, max_length=3, pattern="^[A-Za-z]{3}$", description="Its ISO 4217 code, such as USD.",
        json_schema_extra=_CODE,
    )


class RadarFilterValues(Shape):
    roles: list[picks_scope.RoleChoice]
    #: Null when the person never placed both markers: `levels` is then the saved set.
    level: LevelSpan | None
    #: The level bands the Board holds; `unstated` when a role that states no level passes.
    levels: list[str] = Field(json_schema_extra=_CODE)
    places: list[str] = Field(json_schema_extra=_CODE)
    #: Places left out inside the included ones.
    excepted_places: list[str] = Field(json_schema_extra=_CODE)
    domains: list[str] = Field(json_schema_extra=_CODE)
    excluded_domains: list[str] = Field(json_schema_extra=_CODE)
    #: Hides no role: each role's pay is read against it.
    pay_floor: RadarPayFloor | None


class RadarFilters(Shape):
    #: The revision a change names in `if_revision`: a digest of every value it can touch.
    revision: str = Field(json_schema_extra=_CODE)
    filters: RadarFilterValues
    #: Open roles on the Board now, one per place set.
    open_roles: int = Field(ge=0)


class RadarFiltersPatchInput(Shape):
    if_revision: str = Field(
        min_length=1, max_length=64, description="The revision of the radar's filters you read (radar.filters.get).",
    )
    add_roles: list[picks_scope.RoleChange] = Field(
        default_factory=list, max_length=20, description="Kinds of role to add.",
    )
    remove_roles: list[picks_scope.RoleChange] = Field(
        default_factory=list, max_length=20, description="Kinds of role to remove.",
    )
    level: LevelSpan | None = Field(
        default=None,
        description="Where the person is and where they aim (vocabulary.list kind level_band); the Board holds "
                    "every level between. Left out: as it is.",
    )
    levels: list[str] | None = Field(
        default=None, max_length=12,
        description="The level bands the Board holds, exactly, when they are not one span. It takes the person's "
                    "two level markers off, so prefer level. Not with level. Left out: as it is.",
    )
    include_unstated_level: bool | None = Field(
        default=None, description="Whether a role that states no level passes. Left out: as it is.",
    )
    add_places: list[str] = Field(
        default_factory=list, max_length=_MANY, description="Places to add (vocabulary.list kind location), or all.",
    )
    remove_places: list[str] = Field(default_factory=list, max_length=_MANY, description="Places to remove.")
    add_excepted_places: list[str] = Field(
        default_factory=list, max_length=_MANY,
        description="Places to leave out inside an included place, such as one city of a country.",
    )
    remove_excepted_places: list[str] = Field(
        default_factory=list, max_length=_MANY, description="Excepted places to take back in.",
    )
    add_domains: list[str] = Field(
        default_factory=list, max_length=40, description="Worlds to add (vocabulary.list kind domain), or all.",
    )
    remove_domains: list[str] = Field(default_factory=list, max_length=40, description="Worlds to remove.")
    add_excluded_domains: list[str] = Field(
        default_factory=list, max_length=40, description="Worlds to veto: their roles never show.",
    )
    remove_excluded_domains: list[str] = Field(
        default_factory=list, max_length=40, description="Vetoed worlds to allow again.",
    )
    pay_floor: RadarPayFloor | None = Field(default=None, description="The pay floor to set. Left out: as it is.")
    clear_pay_floor: bool = Field(default=False, description="Remove the pay floor. Not with pay_floor.")
    dry_run: bool = Field(default=False, description="Answer the change and its counts, and save nothing.")

    @model_validator(mode="after")
    def _one_floor(self) -> RadarFiltersPatchInput:
        if self.pay_floor is not None and self.clear_pay_floor:
            raise ValueError("pay_floor and clear_pay_floor cannot both be given")
        return self


class RadarFiltersChange(Shape):
    #: False for a dry run, and for a change that changed nothing.
    saved: bool
    #: The filters this change changes.
    changed: list[str] = Field(json_schema_extra=_CODE)
    #: The filters after the change: as saved, or for a dry run as they would be.
    radar: RadarFilters
    #: Open roles on the Board before the change.
    before_open_roles: int = Field(ge=0)
    #: `radar.open_roles` less `before_open_roles`: more is positive.
    more_open_roles: int
    #: The change that puts the values back as they were, once this one is saved.
    undo: NextAction | None


RADAR_FILTERS_GET = OperationDescriptor(
    id="radar.filters.get",
    summary=(
        "Read the radar's filters, what the person browses on the Board: kinds of role, levels, places and "
        "worlds, with the revision a change names and the open roles they let through. The pay floor is read "
        "and changed here too; it hides no role, and each role's pay is read against it."
    ),
    input=NoInput,
    result=RadarFilters,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
)

RADAR_FILTERS_PATCH = OperationDescriptor(
    id="radar.filters.patch",
    summary=(
        "Change the radar's filters for the person by adding or removing kinds of role, places or worlds, "
        "moving the level span or setting the pay floor, as the Settings screen saves them; a dry run answers "
        "the counts first, and every change answers its undo."
    ),
    input=RadarFiltersPatchInput,
    result=RadarFiltersChange,
    access="write",
    action_group="tuning_radar",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
    supports_dry_run=True,
    examples=(
        {"if_revision": "3f2a9c1d0b7e4a65", "add_places": ["Berlin"], "dry_run": True},
        {"if_revision": "3f2a9c1d0b7e4a65", "level": {"now": "senior", "aim": "staff"},
         "pay_floor": {"amount": 180000, "currency": "USD"}},
    ),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (RADAR_FILTERS_GET, RADAR_FILTERS_PATCH)


# --- reading ----------------------------------------------------------------- #


@dataclass(frozen=True)
class Radar:
    """The values a change can touch, as saved."""

    scope: PicksScope
    #: The person's level markers, or None when they never placed both.
    stages: tuple[str, str] | None
    pay_floor: tuple[int, str] | None

    def revision(self) -> str:
        values = {**self.scope.filters(), "stages": self.stages, "pay_floor": self.pay_floor}
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


async def read(session: AsyncSession) -> Radar:
    profile = await get_persona_profile(session) or {}
    now, aim = profile.get("experience_stage"), profile.get("target_stage")
    floor = await get_pay_floor(session)
    return Radar(
        scope=await picks_store.board_scope(session),
        stages=(band_slug(now), band_slug(aim)) if isinstance(now, str) and isinstance(aim, str) else None,
        pay_floor=(int(floor["amount"]), str(floor["currency"])) if floor else None,
    )


async def open_roles(session: AsyncSession) -> int:
    """Open in-scope roles the visible Board holds, as the Settings save counts them."""
    hidden = await off_board_company_slugs(session)
    return int(await session.scalar(open_in_scope_count_stmt(hidden)) or 0)


def values_of(radar: Radar) -> RadarFilterValues:
    shown = picks_scope.filters_of(radar.scope)
    return RadarFilterValues(
        roles=shown.roles,
        level=LevelSpan(now=radar.stages[0], aim=radar.stages[1]) if radar.stages else None,
        levels=shown.levels,
        places=shown.places,
        excepted_places=sorted(radar.scope.excepted_places),
        domains=sorted(radar.scope.domains),
        excluded_domains=sorted(radar.scope.excluded_domains),
        pay_floor=RadarPayFloor(amount=radar.pay_floor[0], currency=radar.pay_floor[1]) if radar.pay_floor else None,
    )


async def view_of(session: AsyncSession, radar: Radar) -> RadarFilters:
    return RadarFilters(revision=radar.revision(), filters=values_of(radar), open_roles=await open_roles(session))


async def get(session: AsyncSession) -> RadarFilters:
    return await view_of(session, await read(session))


# --- changing ---------------------------------------------------------------- #


#: Writes the Board's filters as the settings save does, without committing;
#: answers the save's answer and what it promoted.
BoardWriter = Callable[[dict[str, Any]], Awaitable[tuple[dict[str, Any], Any]]]


@dataclass
class PatchOutcome:
    """What the settings save promoted, for the router to follow up once the
    change has committed."""

    promotion: Any = None


def _refuse_empty(empty: list[str]) -> None:
    if empty:
        raise OperationError(
            "invalid_input",
            "This change leaves a filter with no value, so the Board would show no role. Keep at least one value.",
            details={"reason": "empty_filter", "filters": empty},
        )


def _is_all(value: str) -> bool:
    return vocabulary.normalize(value) == ALL


def _set(
    current: frozenset[str], add: list[str], remove: list[str], *, resolve: Callable[[list[str]], list[str]],
    every: frozenset[str] | None,
) -> frozenset[str]:
    """`current` less what `remove` names, with what `add` names. `all` opens
    the filter to `every`, and only where it has one."""
    if any(_is_all(value) for value in remove) or (every is None and any(_is_all(value) for value in add)):
        raise OperationError(
            "invalid_input", "All opens a filter to every value: it is only added, and only to places and worlds.",
            details={"reason": "all_not_here"},
        )
    removed = resolve(remove)
    added = resolve([value for value in add if not _is_all(value)])
    opened = every if every is not None and any(_is_all(value) for value in add) else frozenset()
    return frozenset((set(current) - set(removed)) | set(added) | set(opened))


async def changed_radar(session: AsyncSession, current: Radar, params: RadarFiltersPatchInput) -> Radar:
    """`current` with the change applied. Refuses an unknown value, a name
    several places share, an excepted place outside every included one, and a
    change that leaves a filter empty."""
    unknown: list[vocabulary.Unknown] = []
    scope = current.scope
    if params.add_roles or params.remove_roles:
        try:
            roles_only = picks_scope.changed_scope(scope, picks_scope.ScopePatchInput(
                if_revision=0, add_roles=params.add_roles, remove_roles=params.remove_roles,
            ), await picks_scope.vocabularies(session, scope))
        except OperationError as refused:
            if refused.details.get("reason") == "empty_filter":
                _refuse_empty(["roles"])
            raise
        scope = replace(scope, answers=roles_only.answers)

    held = set(scope.places) | set(scope.excepted_places)
    place_words = vocabulary.Vocabulary.of("location", location_names(held))
    shared: list[dict[str, Any]] = []

    def places(values: list[str]) -> list[str]:
        return first_setup.place_slugs(place_words, values, unknown, shared)

    included = _set(scope.places, params.add_places, params.remove_places, resolve=places,
                    every=picks_store.every_place())
    excepted = _set(scope.excepted_places, params.add_excepted_places, params.remove_excepted_places,
                    resolve=places, every=None)
    if shared:
        raise OperationError(
            "invalid_input",
            "More than one place has this name. Ask the person which they mean, or name it by its value.",
            details={"field": "places", "reason": "shared_name", "names": shared},
        )

    domain_words = await vocabulary.load(session, "domain")

    def domains(values: list[str]) -> list[str]:
        return vocabulary.resolve(domain_words, values, unknown)

    worlds = _set(scope.domains, params.add_domains, params.remove_domains, resolve=domains,
                  every=frozenset(all_domain_slugs()))
    vetoed = _set(scope.excluded_domains, params.add_excluded_domains, params.remove_excluded_domains,
                  resolve=domains, every=None)

    stages, levels = current.stages, scope.levels
    if params.level is not None and params.levels is not None:
        raise OperationError(
            "invalid_input", "Name the level span or the exact levels, not both.",
            details={"field": "levels", "reason": "level_and_levels"},
        )
    band_words = await vocabulary.load(session, "level_band")
    if params.levels is not None:
        bands = vocabulary.resolve(band_words, params.levels, unknown)
        if UNSTATED_LEVEL in bands:
            raise OperationError(
                "invalid_input", "Whether a role that states no level passes is include_unstated_level.",
                details={"field": "levels", "reason": "unstated_is_no_marker"},
            )
        if not bands and not unknown:
            _refuse_empty(["level"])
        stages, levels = None, frozenset(bands)
    if params.level is not None:
        marks = [band_words.value_of(params.level.now), band_words.value_of(params.level.aim)]
        unknown += [
            vocabulary.Unknown("level_band", value)
            for value, mark in zip((params.level.now, params.level.aim), marks, strict=True) if mark is None
        ]
        if UNSTATED_LEVEL in marks:
            raise OperationError(
                "invalid_input", "A level marker is a stated level; whether unstated passes is its own choice.",
                details={"field": "level", "reason": "unstated_is_no_marker"},
            )
        now, aim = marks
        if now is not None and aim is not None:
            stages = (now, aim)
            levels = frozenset(derive_stage_span(now, aim))
    unstated = scope.include_unstated_level if params.include_unstated_level is None else params.include_unstated_level

    vocabulary.refuse_unknown(unknown)
    _refuse_empty([name for name, value in (("places", included), ("domains", worlds)) if not value])
    if outside := sorted(excepted - set(excepted_under(set(included), list(excepted)))):
        raise OperationError(
            "invalid_input",
            "An excepted place leaves out part of an included place, and these lie in none. Add the place they "
            "are part of, or leave them out of the change.",
            details={"field": "excepted_places", "reason": "outside_every_place", "places": outside},
        )

    floor = current.pay_floor
    if params.clear_pay_floor:
        floor = None
    elif params.pay_floor is not None:
        floor = (params.pay_floor.amount, params.pay_floor.currency.upper())
    return Radar(
        scope=replace(
            scope, levels=levels, include_unstated_level=unstated, places=included, excepted_places=excepted,
            domains=worlds, excluded_domains=vetoed,
        ),
        stages=stages,
        pay_floor=floor,
    )


def changed_filters(before: Radar, after: Radar) -> list[str]:
    old, new = before.scope.filters(), after.scope.filters()
    differs = {
        "roles": old["roles"] != new["roles"],
        "level": (before.stages != after.stages or old["levels"] != new["levels"]
                  or old["include_unstated_level"] != new["include_unstated_level"]),
        "places": old["places"] != new["places"],
        "excepted_places": old["excepted_places"] != new["excepted_places"],
        "domains": old["domains"] != new["domains"],
        "excluded_domains": old["excluded_domains"] != new["excluded_domains"],
        "pay_floor": before.pay_floor != after.pay_floor,
    }
    return [name for name in FILTERS if differs[name]]


def board_request(radar: Radar) -> dict[str, Any]:
    """The settings save the Settings screen would send for these values."""
    scope = radar.scope
    tracks, roles = projection(scope.answers)
    request: dict[str, Any] = {
        "enabled_role_groups": roles,
        "enabled_seniority_bands": sorted(scope.levels),
        "enabled_role_tracks": tracks,
        "enabled_location_groups": sorted(scope.places),
        "excluded_location_groups": sorted(scope.excepted_places),
        "enabled_domain_groups": sorted(scope.domains),
        "excluded_domain_groups": sorted(scope.excluded_domains),
        "role_answers": dump_answers(scope.answers),
        "include_unstated_level": scope.include_unstated_level,
    }
    if radar.stages is not None:
        request["experience_stage"], request["target_stage"] = radar.stages
    return request


def undo_of(before: Radar, after: Radar, revision: str) -> dict[str, Any]:
    """The arguments of the change that turns `after` back into `before`."""
    arguments: dict[str, Any] = {"if_revision": revision}
    roles = picks_scope.undo_of(before.scope, after.scope)
    for key in ("add_roles", "remove_roles"):
        if key in roles:
            arguments[key] = roles[key]
    if before.stages != after.stages or before.scope.levels != after.scope.levels:
        if before.stages is not None:
            arguments["level"] = {"now": before.stages[0], "aim": before.stages[1]}
        else:
            # A Board without markers holds its bands as saved, not always one
            # span: they come back exactly, and the markers come off again.
            arguments["levels"] = sorted(before.scope.levels - {UNSTATED_LEVEL})
    if before.scope.include_unstated_level != after.scope.include_unstated_level:
        arguments["include_unstated_level"] = before.scope.include_unstated_level
    pairs = {
        "places": (before.scope.places, after.scope.places),
        "excepted_places": (before.scope.excepted_places, after.scope.excepted_places),
        "domains": (before.scope.domains, after.scope.domains),
        "excluded_domains": (before.scope.excluded_domains, after.scope.excluded_domains),
    }
    for name, (was, now) in pairs.items():
        if add := sorted(was - now):
            arguments[f"add_{name}"] = add
        if remove := sorted(now - was):
            arguments[f"remove_{name}"] = remove
    if before.pay_floor != after.pay_floor:
        if before.pay_floor is None:
            arguments["clear_pay_floor"] = True
        else:
            arguments["pay_floor"] = {"amount": before.pay_floor[0], "currency": before.pay_floor[1]}
    return arguments


def setup_not_finished() -> OperationError:
    return OperationError(
        "invalid_input",
        "The radar has no filters yet: first setup sets them. Finish first setup with the person, then change them.",
        details={"reason": "setup_not_finished"},
        next_actions=[NextAction(operation=first_setup.RADAR_STATUS.id)],
    )


async def _write(session: AsyncSession, current: Radar, radar: Radar, write_board: BoardWriter) -> Any:
    """Save `radar` through the settings save; answers what the save promoted.
    The pay floor is written only when it changes, so a change of the other
    filters never puts back a floor the person saved meanwhile."""
    _answer, promotion = await write_board(board_request(radar))
    if current.stages is not None and radar.stages is None:
        # The settings save never takes the markers off; exact levels do.
        profile = await get_persona_profile(session) or {}
        await set_persona_profile(
            session, {key: value for key, value in profile.items() if key not in ("experience_stage", "target_stage")},
        )
    if radar.pay_floor != current.pay_floor:
        if radar.pay_floor is None:
            await clear_pay_floor(session)
        else:
            await set_pay_floor(session, *radar.pay_floor)
    return promotion


async def patch(
    session: AsyncSession, params: RadarFiltersPatchInput, *, write_board: BoardWriter, outcome: PatchOutcome,
) -> RadarFiltersChange:
    """Apply the change through the settings save, or answer it without
    saving for a dry run. Commits nothing: the caller's write commits the
    filters, the receipt and the Activity entry together."""
    await first_setup_store.lock(session)
    if not await first_setup_store.board_configured(session):
        raise setup_not_finished()
    current = await read(session)
    revision = current.revision()
    if params.if_revision != revision:
        raise OperationError(
            "revision_conflict",
            "The radar's filters changed after you read them. Read them again and make the change on what is "
            "there now.",
            details={"expected_revision": params.if_revision, "current_revision": revision},
            next_actions=[NextAction(operation=RADAR_FILTERS_GET.id)],
        )
    wanted = await changed_radar(session, current, params)
    before_open = await open_roles(session)
    if not changed_filters(current, wanted):
        return RadarFiltersChange(
            saved=False, changed=[], radar=await view_of(session, current), before_open_roles=before_open,
            more_open_roles=0, undo=None,
        )
    if params.dry_run:
        # The save itself, rolled back: what it would store and count, with
        # no second normalisation to drift from it.
        savepoint = await session.begin_nested()
        try:
            await _write(session, current, wanted, write_board)
            after = await read(session)
            view = await view_of(session, after)
        finally:
            await savepoint.rollback()
        return RadarFiltersChange(
            saved=False, changed=changed_filters(current, after), radar=view, before_open_roles=before_open,
            more_open_roles=view.open_roles - before_open, undo=None,
        )
    outcome.promotion = await _write(session, current, wanted, write_board)
    after = await read(session)
    view = await view_of(session, after)
    return RadarFiltersChange(
        saved=True, changed=changed_filters(current, after), radar=view, before_open_roles=before_open,
        more_open_roles=view.open_roles - before_open,
        undo=NextAction(operation=RADAR_FILTERS_PATCH.id, arguments=undo_of(current, after, view.revision)),
    )


@dataclass(frozen=True)
class RadarFiltersActivity:
    """What a change of the radar's filters lists on the Activity screen:
    each filter's values before and after."""

    async def before(self, session: AsyncSession) -> RadarFilterValues:
        # Under first setup's lock, as the change itself reads them: the
        # values listed as before are its base.
        await first_setup_store.lock(session)
        return values_of(await read(session))

    def entry(self, before: object, result: BaseModel) -> Changed:
        if not isinstance(result, RadarFiltersChange) or not isinstance(before, RadarFilterValues):
            raise TypeError("a radar filters change answers RadarFiltersChange")
        after = result.radar.filters
        changes = tuple(
            FieldChange(f"radar.{name}", _listed(before, name), _listed(after, name))
            for name in result.changed
        )
        english = (
            "Changed your radar's filters: " + ", ".join(name.replace("_", " ") for name in result.changed)
            if result.changed else "Left your radar's filters as they were"
        )
        return Changed(Said("radar.filters.changed", english, {"changed": list(result.changed)}), changes)


def _listed(values: RadarFilterValues, name: str) -> object:
    # A level change can move the markers, the bands or only whether a role
    # stating no level passes: all three are listed, so before and after
    # differ in what changed.
    if name == "level":
        return {"level": _shown(values.level), "levels": list(values.levels)}
    return _shown(getattr(values, name))


def _shown(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [item.model_dump(mode="json") if isinstance(item, BaseModel) else item for item in value]
    return value
