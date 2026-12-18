"""First setup in the person's assistant: `radar.status`, `radar.draft.patch`
and `radar.start`.

A new install can be set up in a chat. The assistant asks, and saves each
answer as it comes (`radar.draft.patch`) into the first setup draft
(`tracker/scope/first_setup.py`), which the app shows landing and the walk by
hand carries on from. `radar.status` says what is saved and what the person
has already said, so any chat, in any assistant, carries on from the same
place. `radar.start` is the one commit, the chat's version of the walk's
Start: it writes the Board's filters and the pay floor from the draft as the
walk's Start does, follows the companies, and starts the first scan.

An assistant sets the Board's filters only here, once, on the person's yes:
every write is refused with `setup_finished` once the Board has saved filters,
by either way of setting up, and a call that names a routine run answers
`needs_the_person`. The lock is the engine's, not the assistant's manners:
every write here holds the draft's lock (`store.lock`), which every Board
save takes too. Later changes are the person's, in Profile.

The start is bound to the radar the person saw: the dry run answers the
draft's `revision`, and a start that names another one is refused, so a draft
another chat changed in the meantime is shown again before it starts.

Values are read as `vocabulary.list` reads them, strictly: one that names
nothing refuses the whole patch. A place may be any place the person can pick
in the walk, not only the tracked ones.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic.config import JsonDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, FieldChange, Said, last_caller
from tracker.agents.operations import following, vocabulary
from tracker.agents.operations.descriptor import (
    EngineEffects,
    NoInput,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.company_directory import directory_company
from tracker.company_discovery import COMPANY_DISCOVERY, connector_state
from tracker.company_store import CompanyError, ensure_builtins, get_tracked_companies
from tracker.db.models import TrackedCompany
from tracker.levels import LEVELS
from tracker.scope import first_setup as store
from tracker.scope.first_setup import ANSWERS, DECIDING, Answer, Draft
from tracker.scope.places import search_places, union_names
from tracker.settings_store import PAY_FLOOR_MAX, get_enabled_locations, set_pay_floor
from tracker.taxonomy.cities import fold
from tracker.taxonomy.domains import DOMAIN_GROUPS
from tracker.taxonomy.locations import canonical_location_slugs, location_names
from tracker.taxonomy.role_rows import named_pairs
from tracker.taxonomy.roles import all_slugs as all_family_slugs
from tracker.taxonomy.tracks import all_track_slugs
from tracker.workflows.company_follow import Applied, apply_selection

_CODE: JsonDict = {"x-text": "code"}
_IDENTIFIER: JsonDict = {"x-text": "identifier"}
_CONTENT: JsonDict = {"x-text": "content"}
_RECORD: JsonDict = {"x-text": "record"}
_EVERY_TIER: tuple[ToolTier, ...] = ("small", "standard", "full")
ALL = "all"
#: The work modes `all` names: answered, every one of them.
_EVERY_MODE = ("onsite", "remote", "hybrid")

#: The calls of first setup: the app's "which assistant called last" reads these.
SETUP_OPERATIONS = ("radar.status", "radar.draft.patch", "radar.start")

State = Literal["open", "under_way", "ready", "finished"]


# --- shapes ------------------------------------------------------------------ #


class LevelView(Shape):
    now: str = Field(json_schema_extra=_CODE)
    aim: str = Field(json_schema_extra=_CODE)


class PlacesView(Shape):
    include: list[str] = Field(json_schema_extra=_CODE)
    exclude: list[str] = Field(json_schema_extra=_CODE)
    #: Null when nothing was said about remote, hybrid or on-site.
    work_modes: list[str] | None = Field(json_schema_extra=_CODE)


class WorldView(Shape):
    #: Empty: every world.
    include: list[str] = Field(json_schema_extra=_CODE)
    exclude: list[str] = Field(json_schema_extra=_CODE)


class PayFloorView(Shape):
    #: Null when the person would rather not say.
    amount: int | None
    currency: str | None = Field(json_schema_extra=_CODE)


class CompaniesView(Shape):
    #: `well_known`, `listed` or `everything`.
    set: str = Field(json_schema_extra=_CODE)
    #: Companies the person named, as slugs.
    named: list[str] = Field(json_schema_extra=_IDENTIFIER)


class SaidView(Shape):
    #: The Top picks setup step it belongs to.
    about: str = Field(json_schema_extra=_CODE)
    text: str = Field(json_schema_extra=_CONTENT)


class DraftView(Shape):
    """The answers saved; null is not answered yet."""

    track: list[str] | None = Field(json_schema_extra=_CODE)
    level: LevelView | None
    places: PlacesView | None
    #: Role families; empty keeps every role.
    discipline: list[str] | None = Field(json_schema_extra=_CODE)
    world: WorldView | None
    pay_floor: PayFloorView | None
    companies: CompaniesView | None


class LastCall(Shape):
    host: str = Field(json_schema_extra=_CODE)
    at: datetime


class NamedCompany(Shape):
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    #: Following it needs the person's agreement, which `agreements` carries.
    needs_agreement: bool


class StartPreview(Shape):
    """What starting would do now, as a dry run of `radar.start` answers it."""

    #: Companies followed once started.
    following: int
    #: Empty while the person keeps public postings from assistants.
    named: list[NamedCompany]
    #: The set also follows every other company RoleBand can scan.
    directory: bool
    #: The texts the person agrees to with their yes to the radar, word for word.
    agreements: list[str] = Field(json_schema_extra=_RECORD)


class RadarStatus(Shape):
    #: `open` (nothing saved), `under_way`, `ready` (all seven saved) or
    #: `finished` (the Board has saved filters: nothing here may write).
    state: State = Field(json_schema_extra=_CODE)
    #: How first setup ended: `assistant`, `hand`, or null while it has not.
    finished_by: Literal["assistant", "hand"] | None = Field(json_schema_extra=_CODE)
    #: The seven answers, in the order they are asked.
    answers: list[str] = Field(json_schema_extra=_CODE)
    saved: list[str] = Field(json_schema_extra=_CODE)
    #: The first answer not saved yet, or `discipline` when a saved one is
    #: read by no saved track; null when none is left.
    next: str | None = Field(json_schema_extra=_CODE)
    draft: DraftView
    #: What the person said in passing that a later Top picks step uses, in their words.
    said: list[SaidView]
    #: The three answers that decide are saved and the Board is not set yet.
    can_start: bool
    #: The draft's answers as a digest; a start names the one the person approved.
    revision: str = Field(json_schema_extra=_IDENTIFIER)
    #: Once the radar can start, what starting would do, so the radar is shown
    #: for approval without a dry run; null before, and in the app's own reads.
    preview: StartPreview | None = None
    next_actions: list[NextAction] = Field(default_factory=list)


class DraftPatchInput(Shape):
    track: list[str] | None = Field(
        default=None, min_length=1, max_length=4,
        description="Career tracks (vocabulary.list kind track), or all.",
    )
    level_now: str | None = Field(
        default=None, min_length=1, max_length=40,
        description="The level the person holds now (vocabulary.list kind level_band). With level_aim.",
    )
    level_aim: str | None = Field(
        default=None, min_length=1, max_length=40,
        description="The level the person aims for; the same as level_now when they want no step up.",
    )
    places: list[str] | None = Field(
        default=None, min_length=1, max_length=50,
        description="Places to look, cities, regions or countries, by name or value.",
    )
    except_places: list[str] | None = Field(
        default=None, max_length=50, description="Places inside the chosen ones the person does not want.",
    )
    work_modes: list[str] | None = Field(
        default=None, min_length=1, max_length=3,
        description="Remote, hybrid or on-site as the person said (vocabulary.list kind workplace_type), or all.",
    )
    discipline: list[str] | None = Field(
        default=None, min_length=1, max_length=40,
        description="Role families (vocabulary.list kind family), or all for every role of the tracks.",
    )
    world: list[str] | None = Field(
        default=None, min_length=1, max_length=40,
        description="Worlds the person wants (vocabulary.list kind domain), or all.",
    )
    world_excluded: list[str] | None = Field(
        default=None, max_length=40, description="Worlds the person will not work in.",
    )
    pay_floor_amount: int | None = Field(
        default=None, gt=0, le=PAY_FLOOR_MAX, description="The yearly base pay a new job has to beat. With its currency.",
    )
    pay_floor_currency: str | None = Field(
        default=None, pattern="^[A-Za-z]{3}$", description="The pay floor's currency, as a three-letter code.",
    )
    pay_floor_declined: bool = Field(
        default=False, description="The person would rather not give a number: answered, and no floor is set.",
    )
    company_set: following.CompanySet | None = Field(
        default=None,
        description=(
            "well_known: the curated list (the default); listed: every company on RoleBand's lists; "
            "everything: those and every other company RoleBand can scan."
        ),
    )
    companies: list[str] | None = Field(
        default=None, max_length=50,
        description=(
            "Companies the person named, by name as they said it or by slug; replaces the named list. A name "
            "no company or several go by is refused with details.candidates."
        ),
    )
    said_about: store.SaidAbout | None = Field(
        default=None, description="The Top picks step a remark belongs to. With said.",
    )
    said: str | None = Field(
        default=None, min_length=1, max_length=store.SAID_CHARS,
        description="Something the person said in passing that a later Top picks step needs, in their words.",
    )
    clear: list[Answer] = Field(default_factory=list, max_length=7, description="Answers to take back to unanswered.")
    run: str | None = Field(
        default=None, max_length=24,
        description="The open routine run making this call. First setup is the person's: it is refused.",
    )

    @model_validator(mode="after")
    def _pairs(self) -> DraftPatchInput:
        if (self.level_now is None) != (self.level_aim is None):
            raise ValueError("level_now and level_aim travel together")
        if (self.pay_floor_amount is None) != (self.pay_floor_currency is None):
            raise ValueError("pay_floor_amount and pay_floor_currency travel together")
        if self.pay_floor_declined and self.pay_floor_amount is not None:
            raise ValueError("a declined pay floor names no amount")
        if (self.said is None) != (self.said_about is None):
            raise ValueError("said and said_about travel together")
        return self


class StartInput(Shape):
    dry_run: bool = Field(
        default=False,
        description="Answer what starting would write and the agreements it needs, and save nothing.",
    )
    agreements: list[str] = Field(
        default_factory=list, max_length=60,
        description="Each agreement text exactly as the person was shown it, sent only after their yes.",
    )
    if_revision: str | None = Field(
        default=None, min_length=1, max_length=64,
        description="The dry run's `revision`: the radar the person said yes to. Required to start.",
    )
    run: str | None = Field(
        default=None, max_length=24,
        description="The open routine run making this call. First setup is the person's: it is refused.",
    )


class StartResult(Shape):
    #: False for a dry run: nothing was saved.
    started: bool
    draft: DraftView
    #: Open roles on the Board once the filters are saved; null in a dry run.
    open_roles: int | None
    #: Companies followed once started.
    following: int
    #: Empty while the person keeps public postings from assistants.
    named: list[NamedCompany]
    #: The set also follows every other company RoleBand can scan.
    directory: bool
    #: The texts the person agrees to (a dry run) or agreed to (a start).
    agreements: list[str] = Field(json_schema_extra=_RECORD)
    #: The first scan was asked for.
    first_scan: bool
    #: The draft's revision this answer describes.
    revision: str = Field(json_schema_extra=_IDENTIFIER)
    next_actions: list[NextAction] = Field(default_factory=list)


RADAR_STATUS = OperationDescriptor(
    id="radar.status",
    summary=(
        "Where first setup stands: the answers saved, the next to ask, what the person already said, "
        "and whether the radar can start."
    ),
    input=NoInput,
    result=RadarStatus,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_EVERY_TIER,
    data_classes=("candidate",),
)

RADAR_DRAFT_PATCH = OperationDescriptor(
    id="radar.draft.patch",
    summary="Save first setup answers as they come; the Board is not touched until radar.start.",
    input=DraftPatchInput,
    result=RadarStatus,
    access="write",
    action_group="tuning_radar",
    idempotency="natural_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_EVERY_TIER,
    data_classes=("candidate",),
    examples=(
        {"track": ["management"], "level_now": "director_plus", "level_aim": "director_plus"},
        {"places": ["London"], "work_modes": ["remote", "hybrid"]},
        {"pay_floor_amount": 140000, "pay_floor_currency": "GBP"},
        {"companies": ["Google DeepMind", "Stripe"], "company_set": "well_known"},
        {"said_about": "rules", "said": "No gambling companies, ever."},
    ),
)

RADAR_START = OperationDescriptor(
    id="radar.start",
    summary=(
        "First setup's one commit, after the person's yes: write the Board's filters and pay floor from the "
        "draft, follow the companies, start the first scan. Refused once the Board has filters."
    ),
    input=StartInput,
    result=StartResult,
    access="write",
    action_group="tuning_radar",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    supports_dry_run=True,
    tool_tiers=_EVERY_TIER,
    data_classes=("candidate", "public_posting"),
    examples=(
        {"dry_run": True},
        {"if_revision": "3f2a9c1d0b7e4a65", "agreements": ["Follow the whole list?\n\n..."]},
    ),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (RADAR_STATUS, RADAR_DRAFT_PATCH, RADAR_START)


# --- refusals ------------------------------------------------------------------ #


def needs_the_person() -> OperationError:
    return OperationError(
        "needs_the_person",
        "First setup is the person's: a routine run never sets the radar. Ask them in a chat.",
        details={"field": "run"},
    )


def setup_finished() -> OperationError:
    return OperationError(
        "setup_finished",
        "The radar is already set, so first setup is over. Change its filters with radar.filters.patch, "
        "or carry on with Top picks.",
        next_actions=[NextAction(operation="radar.filters.get"), NextAction(operation="picks.status")],
    )


def collecting_disabled() -> OperationError:
    return OperationError(
        "writes_disabled",
        "Starting follows companies, and the person does not let assistants change which companies are "
        "followed. They can allow it in Settings; the radar alone is set by hand.",
        details={"group": "controlling_collection", "setting": "agent_access.groups.controlling_collection"},
    )


async def _open_for_setup(session: AsyncSession, run: str | None) -> None:
    """Refuse a routine run, take the lock, then refuse once the Board is set:
    the check runs under the lock, so a start or a save by hand that commits
    meanwhile is seen."""
    if run is not None:
        raise needs_the_person()
    await store.lock(session)
    if await store.board_configured(session):
        raise setup_finished()


# --- status ---------------------------------------------------------------------- #


def draft_view(draft: Draft) -> DraftView:
    return DraftView(
        track=list(draft.track) if draft.track is not None else None,
        level=LevelView(now=draft.level.now, aim=draft.level.aim) if draft.level else None,
        places=PlacesView(
            include=list(draft.places.include), exclude=list(draft.places.exclude),
            work_modes=list(draft.places.work_modes) if draft.places.work_modes is not None else None,
        ) if draft.places else None,
        discipline=list(draft.discipline) if draft.discipline is not None else None,
        world=WorldView(include=list(draft.world.include), exclude=list(draft.world.exclude)) if draft.world else None,
        pay_floor=PayFloorView(amount=draft.pay_floor.amount, currency=draft.pay_floor.currency)
        if draft.pay_floor else None,
        companies=CompaniesView(set=draft.companies.set, named=list(draft.companies.named))
        if draft.companies else None,
    )


async def status_of(session: AsyncSession, draft: Draft | None = None, *, preview: bool = False) -> RadarStatus:
    """Where first setup stands. `preview` adds what starting would do once
    the radar can start: the assistant shows it for approval, the app's own
    screen does not need it."""
    draft = draft if draft is not None else await store.read(session)
    finished = await store.board_configured(session)
    saved = draft.saved()
    state: State = (
        "finished" if finished else "ready" if len(saved) == len(ANSWERS) else "under_way" if saved else "open"
    )
    # A draft saved before the families were checked may pair one with a
    # track that reads none of its roles: it is asked again, not started.
    unfiled = bool(_unfiled(draft))
    can_start = not finished and not unfiled and all(answer in saved for answer in DECIDING)
    unanswered = ["discipline"] if unfiled else draft.unanswered()
    return RadarStatus(
        state=state,
        finished_by=("assistant" if draft.started_at is not None else "hand") if finished else None,
        answers=list(ANSWERS),
        saved=list(saved),
        next=unanswered[0] if unanswered and not finished else None,
        draft=draft_view(draft),
        said=[SaidView(about=item.about, text=item.text) for item in draft.said],
        can_start=can_start,
        revision=draft.revision(),
        preview=(await _start_plan(session, draft, seed=False)).preview if preview and can_start else None,
        next_actions=(
            [NextAction(operation="picks.status")] if finished
            else [NextAction(operation=RADAR_START.id, arguments={"dry_run": True})] if can_start
            else [NextAction(operation=RADAR_DRAFT_PATCH.id)]
        ),
    )


async def status(session: AsyncSession, *, preview: bool = False) -> RadarStatus:
    return await status_of(session, preview=preview)


def status_shown(result: RadarStatus, *, postings: bool) -> RadarStatus:
    """The status under the person's sharing, as `shown` gives a start's: no
    company is named, in the preview or in the draft."""
    if postings:
        return result
    update: dict[str, Any] = {}
    if result.preview is not None:
        update["preview"] = result.preview.model_copy(update={"named": []})
    if result.draft.companies is not None:
        update["draft"] = result.draft.model_copy(
            update={"companies": result.draft.companies.model_copy(update={"named": []})})
    return result.model_copy(update=update) if update else result


# --- the patch ----------------------------------------------------------------- #


async def _place_words(session: AsyncSession, draft: Draft) -> vocabulary.Vocabulary:
    """Every place the walk offers by name: the taxonomy's places, the
    tracked cities and the draft's own."""
    held = set(await get_enabled_locations(session))
    if draft.places:
        held |= set(draft.places.include) | set(draft.places.exclude)
    return vocabulary.Vocabulary.of("location", location_names(held))


def place_slugs(
    words: vocabulary.Vocabulary, values: list[str], unknown: list[vocabulary.Unknown], shared: list[dict[str, Any]],
) -> list[str]:
    """`values` as place slugs. A place's own value is taken as given. A city
    outside the taxonomy's names is found as the walk's place search finds it,
    by its exact name; a name several places share is never guessed: it goes
    to `shared` with each place it could be."""
    kept: list[str] = []
    for value in values:
        slug = words.value_of(value) or (value if canonical_location_slugs([value]) == [value] else None)
        if slug is None:
            wanted = fold(value)
            hits = [
                place for place in search_places(value, limit=10)["places"]
                if wanted in {fold(place["display"]), fold(place.get("matched_by") or "")}
            ]
            if len(hits) > 1:
                shared.append({
                    "value": value[:200],
                    "places": [
                        {"value": hit["slug"], "name": hit["display"], "where": hit.get("context")} for hit in hits
                    ],
                })
                continue
            slug = hits[0]["slug"] if hits else None
            if slug is None:
                union = next((
                    union for union in search_places(value, limit=10)["unions"]
                    if wanted in {fold(name) for name in union_names(union["slug"], union["display"])}
                ), None)
                if union is not None:
                    # A union stands for its member countries, as the walk picks them.
                    kept += [member for member in union["members"] if member not in kept]
                    continue
        if slug is None:
            unknown.append(vocabulary.Unknown("location", value))
        elif slug not in kept:
            kept.append(slug)
    return kept


def _every(values: list[str]) -> bool:
    return any(vocabulary.normalize(value) == ALL for value in values)


#: How many companies a refusal offers for each name it could not place.
_CANDIDATES = 5
#: Every match `companies.find` would rank: the directory lists matches in its
#: own order, so a limit taken before ranking can cut off the company whose
#: name it is ("Ki" after the names that start with it).
_EVERY_MATCH = 1_000_000


async def _named_companies(session: AsyncSession, values: list[str], *, postings: bool) -> list[str]:
    """Each value as the slug of a company the person can follow: a slug as
    given, else the one company whose own name or alias it is, as
    `companies.find` matches them. A value that names no such company, or
    several, refuses the patch with the candidates to ask about; a company
    whose site cannot be read is never one, as `companies.follow` refuses it.
    Names save the assistant a lookup per company while the person waits.
    While the person keeps public postings from assistants (`postings`
    false) the refusal names no company: a candidate is one they did not
    name, which `companies.find` would not show them either."""
    await ensure_builtins(session)
    tracked = {row.slug: row for row in await get_tracked_companies(session)}

    def followable(slug: str) -> bool:
        known = (slug in tracked and tracked[slug].visible) or (
            slug not in tracked and (slug in COMPANY_DISCOVERY or directory_company(slug) is not None)
        )
        return known and connector_state(slug, tracked.get(slug)) != "parked"

    kept: list[str] = []
    unknown: list[str] = []
    candidates: list[dict[str, Any]] = []
    for value in values:
        if followable(value):
            kept.append(value)
            continue
        found = (await following.search(session, value, limit=_EVERY_MATCH)).companies
        named = [hit for hit in found if hit.match in ("name", "alias")]
        exact = [hit for hit in named if hit.followable]
        if len(exact) == 1:
            kept.append(exact[0].slug)
            continue
        # The company the name is, when RoleBand cannot read it, is the
        # answer: a company whose name merely contains it is not offered.
        offered = exact or ([] if named else [hit for hit in found if hit.followable])
        unknown.append(value[:200])
        candidates.append({
            "value": value[:200],
            "companies": [{"slug": hit.slug, "name": hit.name} for hit in offered[:_CANDIDATES]],
        })
    if unknown and not postings:
        raise OperationError(
            "invalid_input",
            "No company the person can follow goes by these names, or more than one does. Ask the person "
            "for each one's full name.",
            details={"field": "companies", "unknown": unknown},
        )
    if unknown:
        raise OperationError(
            "invalid_input",
            "No company the person can follow goes by these names, or more than one does. Ask the person "
            "which of details.candidates they mean and send its slug; one with no candidates RoleBand "
            "cannot read.",
            details={"field": "companies", "unknown": unknown, "candidates": candidates},
        )
    return list(dict.fromkeys(kept))


async def patched(session: AsyncSession, draft: Draft, params: DraftPatchInput, *, postings: bool = True) -> Draft:
    """`draft` with the patch applied; refuses an unknown value, and changes nothing then.
    `postings` false: the person keeps public postings from assistants."""
    unknown: list[vocabulary.Unknown] = []
    changes: dict[str, Any] = {answer: None for answer in params.clear}
    if params.track is not None:
        changes["track"] = (
            all_track_slugs() if _every(params.track)
            else vocabulary.resolve(await vocabulary.load(session, "track"), params.track, unknown)
        )
    if params.level_now is not None and params.level_aim is not None:
        levels = vocabulary.Vocabulary.of("level_band", ((level.slug, level.display) for level in LEVELS))
        now, aim = (vocabulary.resolve(levels, [value], unknown) for value in (params.level_now, params.level_aim))
        if now and aim:
            changes["level"] = store.Level(now=now[0], aim=aim[0])
    if params.places is not None or params.except_places is not None or params.work_modes is not None:
        words = await _place_words(session, draft)
        current = draft.places
        shared: list[dict[str, Any]] = []
        include = place_slugs(words, params.places, unknown, shared) if params.places is not None else (
            list(current.include) if current else []
        )
        exclude = place_slugs(words, params.except_places, unknown, shared) if params.except_places is not None else (
            list(current.exclude) if current else []
        )
        if shared:
            raise OperationError(
                "invalid_input",
                "More than one place has this name. Ask the person which they mean, or name it by its value.",
                details={"field": "places", "reason": "shared_name", "names": shared},
            )
        modes = current.work_modes if current else None
        if params.work_modes is not None:
            modes = list(_EVERY_MODE) if _every(params.work_modes) else [
                mode for mode in vocabulary.resolve(
                    await vocabulary.load(session, "workplace_type"), params.work_modes, unknown,
                ) if mode != "unknown"
            ]
        if not include and not unknown:
            raise OperationError(
                "invalid_input", "Name the places first: places to look come before the ones to leave out.",
                details={"field": "places", "reason": "no_places"},
            )
        if include:
            changes["places"] = store.Places(include=include, exclude=exclude, work_modes=modes)
    if params.discipline is not None:
        changes["discipline"] = (
            [] if _every(params.discipline)
            else vocabulary.resolve(await vocabulary.load(session, "family"), params.discipline, unknown)
        )
    if params.world is not None or params.world_excluded is not None:
        domains = await vocabulary.load(session, "domain")
        current_world = draft.world
        include = (
            [] if params.world is not None and _every(params.world)
            else vocabulary.resolve(domains, params.world, unknown) if params.world is not None
            else list(current_world.include) if current_world else []
        )
        exclude = (
            vocabulary.resolve(domains, params.world_excluded, unknown) if params.world_excluded is not None
            else list(current_world.exclude) if current_world else []
        )
        changes["world"] = store.World(include=include, exclude=exclude)
    vocabulary.refuse_unknown(unknown)
    if params.pay_floor_declined:
        changes["pay_floor"] = store.PayFloor()
    elif params.pay_floor_amount is not None and params.pay_floor_currency is not None:
        changes["pay_floor"] = store.PayFloor(
            amount=params.pay_floor_amount, currency=params.pay_floor_currency.upper(),
        )
    if params.company_set is not None or params.companies is not None:
        current_companies = draft.companies or store.Companies()
        changes["companies"] = store.Companies(
            set=params.company_set or current_companies.set,
            named=(
                await _named_companies(session, params.companies, postings=postings)
                if params.companies is not None
                else list(current_companies.named)
            ),
        )
    if params.said is not None and params.said_about is not None:
        remark = store.Said(about=params.said_about, text=params.said.strip())
        said = list(draft.said)
        if remark not in said:
            if len(said) >= store.SAID_MAX:
                raise OperationError(
                    "invalid_input",
                    f"The draft keeps at most {store.SAID_MAX} remarks; Top picks asks about the rest itself.",
                    details={"field": "said", "reason": "too_many"},
                )
            said.append(remark)
        changes["said"] = said
    result = draft.model_copy(update=changes)
    # Families narrow the roles of a kind of work, so they have no meaning
    # before one is saved: the hand-off to the walk and the start both read
    # them per track, and would drop them otherwise.
    if result.track is None and result.discipline:
        if params.discipline is not None:
            raise OperationError(
                "invalid_input", "Save the kind of work first: the roles narrow a kind of work.",
                details={"field": "discipline", "reason": "no_track"},
            )
        result = result.model_copy(update={"discipline": None})
    # A family no chosen track files would be dropped at the start without a
    # word ("Product Management" under Management reads no product roles:
    # product managers of every level file under Product & Program), so the
    # radar shown would promise roles it never reads.
    if params.track is not None or params.discipline is not None:
        _refuse_unfiled(result)
    return result


def _unfiled(draft: Draft) -> list[dict[str, Any]]:
    """Each saved family no saved track files, with the tracks that would:
    the start drops it, so the radar would read none of its roles."""
    if not draft.track or not draft.discipline:
        return []
    filed = named_pairs()
    return [
        {"value": family, "tracks": sorted(track for track in all_track_slugs() if (track, family) in filed)}
        for family in draft.discipline if not any((track, family) in filed for track in draft.track)
    ]


def _refuse_unfiled(draft: Draft) -> None:
    if unfiled := _unfiled(draft):
        raise OperationError(
            "invalid_input",
            "No kind of work saved reads these roles. Save the kind of work details.unfiled names with them, "
            "or leave them out.",
            details={"field": "discipline", "reason": "unfiled", "unfiled": unfiled},
            next_actions=[NextAction(operation=RADAR_DRAFT_PATCH.id)],
        )


async def patch(
    session: AsyncSession, params: DraftPatchInput, *, postings: bool = True, now: datetime | None = None,
) -> RadarStatus:
    """Save the answers: the draft is read, merged and written under the
    lock, so a patch from another chat is never lost. Commits nothing: the
    caller's write commits the draft with its Activity entry."""
    await _open_for_setup(session, params.run)
    draft = await store.write(
        session, await patched(session, await store.read(session), params, postings=postings), now,
    )
    return await status_of(session, draft, preview=True)


@dataclass(frozen=True)
class PatchActivity:
    """What a patch lists on the Activity screen: the answers it saved."""

    async def before(self, session: AsyncSession) -> Draft:
        # Under the lock the patch takes, so the entry lists the change that commits.
        await store.lock(session)
        return await store.read(session)

    def entry(self, before: object, result: BaseModel) -> Changed:
        assert isinstance(before, Draft) and isinstance(result, RadarStatus)
        was = draft_view(before).model_dump(mode="json")
        now = result.draft.model_dump(mode="json")
        changes = tuple(
            FieldChange(answer, was[answer], now[answer]) for answer in ANSWERS if was[answer] != now[answer]
        )
        if len(result.said) != len(before.said):
            changes += (FieldChange("said", len(before.said), len(result.said)),)
        return Changed(Said("radar.draft_saved", "Saved first setup answers", {}), changes)


# --- the start ------------------------------------------------------------------- #


def board_request(draft: Draft) -> dict[str, Any]:
    """The settings save the walk's Start sends for these answers. Each chosen
    track keeps the families the discipline names that it files, and every
    role of it when it files none of them."""
    assert draft.track is not None and draft.level is not None and draft.places is not None
    filed = named_pairs()
    families = set(draft.discipline or ())
    answers = []
    for track in draft.track:
        own = sorted(family for family in families if (track, family) in filed)
        answers.append({"track": track, "roles": own or "any"})
    world = draft.world or store.World()
    return {
        "enabled_role_groups": all_family_slugs(),
        "enabled_seniority_bands": [],
        "enabled_role_tracks": list(draft.track),
        "enabled_location_groups": list(draft.places.include),
        "excluded_location_groups": list(draft.places.exclude),
        "enabled_domain_groups": list(world.include) or [group.slug for group in DOMAIN_GROUPS],
        "excluded_domain_groups": list(world.exclude),
        "role_answers": answers,
        "experience_stage": draft.level.now,
        "target_stage": draft.level.aim,
    }


#: Writes the Board's filters as the settings save does, without committing;
#: answers the save's answer and what it promoted.
BoardWriter = Callable[[dict[str, Any]], Awaitable[tuple[dict[str, Any], Any]]]


@dataclass
class StartOutcome:
    """What the route needs after the commit: the scans it asks for."""

    promotion: Any = None
    applied: list[Applied] = field(default_factory=list)
    agreed: list[TrackedCompany] = field(default_factory=list)
    directory: bool = False


async def _named_needs(
    session: AsyncSession, slugs: list[str], *, seed: bool = True,
) -> tuple[dict[str, TrackedCompany], list[NamedCompany], dict[str, str]]:
    """The roster, each named company with whether it needs agreeing to, and
    the agreement text of each that does. `seed` as `following.plan_set`."""
    if seed:
        await ensure_builtins(session)
    tracked = {row.slug: row for row in await get_tracked_companies(session)}
    named: list[NamedCompany] = []
    texts: dict[str, str] = {}
    for slug in slugs:
        row = tracked.get(slug)
        display = following.display_of(slug, row)
        needs = following.needs_of(slug, row)
        followed = row is not None and row.enabled
        named.append(NamedCompany(slug=slug, name=display, needs_agreement=needs.any and not followed))
        if needs.any and not followed:
            texts[slug] = following.agreement_text(display, walled=needs.walled, directed=needs.directed)
    return tracked, named, texts


@dataclass
class _StartPlan:
    tracked: dict[str, TrackedCompany]
    named: list[NamedCompany]
    named_texts: dict[str, str]
    plan: following.SetPlan
    needed: list[str]
    to_follow: set[str]
    preview: StartPreview


async def _start_plan(session: AsyncSession, draft: Draft, *, seed: bool = True) -> _StartPlan:
    """What starting from `draft` would follow and ask the person to agree to.
    `seed` false plans on the roster as stored, for the status's preview,
    which writes nothing."""
    companies = draft.companies or store.Companies()
    tracked, named, named_texts = await _named_needs(session, list(companies.named), seed=seed)
    _, plan = await following.plan_set(session, companies.set, seed=seed)
    needed = [*([plan.agreement] if plan.agreement else []), *named_texts.values()]
    following_now = int(await session.scalar(
        select(func.count()).select_from(TrackedCompany).where(TrackedCompany.enabled.is_(True))
    ) or 0)
    to_follow = set(plan.to_follow) | {item.slug for item in named if not (
        item.slug in tracked and tracked[item.slug].enabled
    )}
    return _StartPlan(
        tracked=tracked, named=named, named_texts=named_texts, plan=plan, needed=needed, to_follow=to_follow,
        preview=StartPreview(
            following=following_now + len(to_follow), named=named, directory=plan.directory, agreements=needed,
        ),
    )


def shown(result: StartResult, *, postings: bool) -> StartResult:
    """The answer under the person's sharing: while they keep public postings
    from assistants, no company is named in it, in `named` or in the draft;
    they are followed all the same. The agreement texts name a company in the
    words the person agrees to, and stay."""
    if postings:
        return result
    draft = result.draft
    if draft.companies is not None:
        draft = draft.model_copy(update={"companies": draft.companies.model_copy(update={"named": []})})
    return result.model_copy(update={"named": [], "draft": draft})


async def start(
    session: AsyncSession, params: StartInput, *, write_board: BoardWriter, outcome: StartOutcome,
    collecting: bool = True, now: datetime | None = None,
) -> StartResult:
    """Write the Board from the draft, follow its companies and mark it
    started; a dry run answers the same and writes nothing. Commits nothing:
    the caller's write commits all of it with its receipt and Activity entry,
    and asks for the scans after. `collecting` false refuses a start that
    would follow a company: the person keeps that change from assistants."""
    await _open_for_setup(session, params.run)
    now = now or datetime.now(UTC)
    draft = await store.read(session)
    missing = [answer for answer in DECIDING if answer not in draft.saved()]
    if missing:
        raise OperationError(
            "invalid_input",
            "The radar needs its kind of work, its level and its places before it can start. Ask for "
            "the ones missing and save them first.",
            details={"reason": "unanswered", "missing": missing},
            next_actions=[NextAction(operation=RADAR_DRAFT_PATCH.id)],
        )
    _refuse_unfiled(draft)
    companies = draft.companies or store.Companies()
    planned = await _start_plan(session, draft)
    tracked, named, named_texts, plan, needed = (
        planned.tracked, planned.named, planned.named_texts, planned.plan, planned.needed,
    )
    to_follow = planned.to_follow
    given = {text.strip() for text in params.agreements}
    revision = draft.revision()
    approve = {"if_revision": revision, **({"agreements": needed} if needed else {})}
    if (to_follow or plan.directory) and not collecting:
        raise collecting_disabled()
    if params.dry_run:
        return StartResult(
            started=False, draft=draft_view(draft), open_roles=None, following=planned.preview.following,
            named=named, directory=plan.directory, agreements=needed, first_scan=False, revision=revision,
            next_actions=[NextAction(operation=RADAR_START.id, arguments=approve)],
        )
    if params.if_revision is None:
        raise OperationError(
            "approval_required",
            "Starting needs the person's yes to the radar it writes. Show them the dry run's radar; only after "
            "their yes, call again with its `revision` as `if_revision`.",
            details={"field": "if_revision"},
            next_actions=[NextAction(operation=RADAR_START.id, arguments={"dry_run": True})],
        )
    if params.if_revision != revision:
        raise OperationError(
            "revision_conflict",
            "The answers changed after the person saw the radar. Show them the new one with a dry run, and "
            "start only after their yes to it.",
            details={"expected_revision": params.if_revision, "current_revision": revision},
            next_actions=[NextAction(operation=RADAR_START.id, arguments={"dry_run": True})],
        )
    if missing_texts := [text for text in needed if text not in given]:
        raise OperationError(
            "approval_required",
            "Starting follows companies that need the person's agreement. Show them each text in "
            "details.agreements exactly, with the radar; only after their yes, call again with them as `agreements`.",
            details={"agreements": missing_texts},
            next_actions=[NextAction(operation=RADAR_START.id, arguments=approve)],
        )
    if extra := sorted(given - set(needed)):
        raise OperationError(
            "invalid_input",
            "An agreement is not a text this start asks the person to agree to. Read them again with a dry run.",
            details={"field": "agreements", "unexpected": extra},
            next_actions=[NextAction(operation=RADAR_START.id, arguments={"dry_run": True})],
        )
    answer, outcome.promotion = await write_board(board_request(draft))
    if draft.pay_floor is not None and draft.pay_floor.amount is not None and draft.pay_floor.currency:
        await set_pay_floor(session, draft.pay_floor.amount, draft.pay_floor.currency)
    named_agreements = [
        following.agreed(slug, text) for slug, text in named_texts.items()
    ]
    named_slugs = {item.slug for item in named}
    try:
        if named_slugs:
            applied = await apply_selection(session, tracked, follow=named_slugs, agreements=named_agreements)
            outcome.applied.append(applied)
            outcome.agreed += [applied.tracked[agreement.slug] for agreement in named_agreements]
    except CompanyError as error:
        raise OperationError(
            "invalid_input", "A named company cannot be followed now.",
            details={"field": "companies", "reason": str(error)},
        ) from None
    # Planned again, as the named follows changed the roster; the companies
    # still needing agreement record the set's text the person agreed to.
    shown_text = plan.agreement
    roster, plan = await following.plan_set(session, companies.set)
    set_outcome = following.SetOutcome()
    await following.apply_set(session, roster, plan, following.set_agreed(plan, shown_text), set_outcome)
    if set_outcome.applied is not None:
        outcome.applied.append(set_outcome.applied)
        outcome.agreed += [set_outcome.applied.tracked[slug] for slug in set_outcome.agreed]
    outcome.directory = set_outcome.directory
    await store.write(session, draft.model_copy(update={"started_at": now}), now)
    followed = int(await session.scalar(
        select(func.count()).select_from(TrackedCompany).where(TrackedCompany.enabled.is_(True))
    ) or 0)
    return StartResult(
        started=True, draft=draft_view(draft), open_roles=int(answer.get("on_board", 0)), following=followed,
        named=named, directory=plan.directory, agreements=needed, first_scan=True, revision=revision,
        next_actions=[NextAction(operation="picks.status")],
    )


@dataclass(frozen=True)
class StartActivity:
    """What a start lists on the Activity screen: the Board written, and the
    texts the person agreed to."""

    async def before(self, session: AsyncSession) -> None:
        return None

    def entry(self, before: object, result: BaseModel) -> Changed:
        assert isinstance(result, StartResult)
        board = result.draft.model_dump(mode="json")
        return Changed(
            Said("radar.started", "Set the radar and started the first scan", {"following": result.following}),
            (
                *(FieldChange(answer, None, board[answer]) for answer in ANSWERS if board[answer] is not None),
                *((FieldChange("agreements", None, result.agreements),) if result.agreements else ()),
            ),
        )


# --- for the app ------------------------------------------------------------------ #


async def last_call(session: AsyncSession) -> LastCall | None:
    """The assistant that last called first setup, and when."""
    found = await last_caller(session, SETUP_OPERATIONS)
    return LastCall(host=found[0], at=found[1]) if found is not None else None
