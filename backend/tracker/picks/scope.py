"""The top picks scope: where the assistant looks, apart from the Board's filters.

The Board's scope decides what the person browses (`jobs.in_scope`); this
scope decides which of the roles RoleBand holds the picks feed reads
(`queue.feed_filters`), and which of the picks the Top picks list shows
(`api/routers/jobs.py`). Changing one never changes the other.

Until top picks first writes anything, the scope reads as the Board's, live
(`source` `board`). The first write that reads or sets it (`brief.patch`,
`picks.begin`, `picks.scope.patch`) stores a copy of the Board's scope as it
stands then (`source` `copied_from_board`), and from then on the two are
independent: narrowing the Board does not narrow the feed. A person whose
top picks predates this scope therefore keeps the feed the Board gave them.

The scope holds the Board's own axes, so a fresh copy admits exactly the
rows the Board shows: which roles of each kind (`RoleAnswer`), the levels,
whether a role with no stated level passes, the places and their excepted
places, the domains and the excluded ones. Work modes are its own: none
stored reads as every work mode. The learned per-company exclusions are not
copied; they are the person's lessons about a company and apply to both.

Followed companies, hidden companies and hidden roles stay shared. Collection
at followed companies can keep a posting for either scope
(`workflows/collection.py`).

Nothing here commits: the caller owns the transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, func
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.db.models import AppSetting, Job
from tracker.db.queries.scope import job_scope_expr, load_scope_exclusions
from tracker.db.repo import hold_scope_projection
from tracker.levels import all_band_slugs
from tracker.picks.lock import lock_picks
from tracker.schema import STATED_WORKPLACES, WorkplaceType
from tracker.scope.projection import saved_scope
from tracker.settings_store import delete_setting, get_top_picks_settings, set_setting_dict
from tracker.taxonomy import slug_history
from tracker.taxonomy.locations import all_location_group_slugs, canonical_location_slugs
from tracker.taxonomy.role_answers import RoleAnswer, dump_answers, parse_answers
from tracker.taxonomy.tracks import all_track_slugs

SCOPE_KEY = "top_picks_scope"
#: Every work mode the scope can name. `unknown` stands for every posting with no
#: one answer: one that does not state it, and one that contradicts itself.
WORK_MODES: tuple[str, ...] = (*(mode.value for mode in STATED_WORKPLACES), WorkplaceType.UNKNOWN.value)

Source = Literal["board", "copied_from_board"]


@dataclass(frozen=True)
class PicksScope:
    answers: tuple[RoleAnswer, ...]
    #: Level band slugs.
    levels: frozenset[str]
    include_unstated_level: bool
    places: frozenset[str]
    excepted_places: frozenset[str]
    domains: frozenset[str]
    excluded_domains: frozenset[str]
    #: None admits every work mode.
    work_modes: frozenset[str] | None
    source: Source
    copied_at: datetime | None = None
    changed_at: datetime | None = None
    #: 0 while nothing is stored; a change names the revision it read.
    revision: int = 0

    def filters(self) -> dict[str, Any]:
        """The scope's filter values, for comparing two scopes."""
        return {
            "roles": dump_answers(self.answers),
            "levels": sorted(self.levels),
            "include_unstated_level": self.include_unstated_level,
            "places": sorted(self.places),
            "excepted_places": sorted(self.excepted_places),
            "domains": sorted(self.domains),
            "excluded_domains": sorted(self.excluded_domains),
            "work_modes": None if self.work_modes is None else sorted(self.work_modes),
        }


async def board_scope(session: AsyncSession) -> PicksScope:
    """The Board's saved scope, as a picks scope that follows it."""
    axes, keywords = await saved_scope(session)
    _roles, bands, _tracks, locations, domains = axes
    return PicksScope(
        answers=tuple(keywords["answers"]),
        levels=frozenset(bands),
        include_unstated_level=bool(keywords["include_unstated_level"]),
        places=frozenset(locations),
        excepted_places=frozenset(keywords["excluded_locations"]),
        domains=frozenset(domains),
        excluded_domains=frozenset(keywords["excluded_domains"]),
        work_modes=None,
        source="board",
    )


def _when(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _strings(value: object) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return value


def _stored_scope(value: object) -> PicksScope | None:
    """The stored scope, or None when there is none or the engine cannot read
    it: an unreadable row reads as the Board's, which hides nothing the
    person browses."""
    if not isinstance(value, dict):
        return None
    levels, places = _strings(value.get("levels")), _strings(value.get("places"))
    excepted, domains = _strings(value.get("excepted_places")), _strings(value.get("domains"))
    excluded = _strings(value.get("excluded_domains"))
    modes = value.get("work_modes")
    revision = value.get("revision")
    unstated = value.get("include_unstated_level")
    if (
        levels is None or places is None or excepted is None or domains is None or excluded is None
        or not isinstance(value.get("roles"), list) or not isinstance(unstated, bool)
        or not isinstance(revision, int) or isinstance(revision, bool) or revision < 1
        or (modes is not None and _strings(modes) is None)
    ):
        return None
    bands = set(all_band_slugs())
    return PicksScope(
        answers=parse_answers(value["roles"]),
        levels=frozenset(slug for slug in slug_history.carry_forward("bands", levels) if slug in bands),
        include_unstated_level=unstated,
        places=frozenset(canonical_location_slugs(places)),
        excepted_places=frozenset(canonical_location_slugs(excepted)),
        domains=frozenset(domains),
        excluded_domains=frozenset(excluded),
        work_modes=None if modes is None else frozenset(mode for mode in modes if mode in WORK_MODES),
        source="copied_from_board",
        copied_at=_when(value.get("copied_at")),
        changed_at=_when(value.get("changed_at")),
        revision=revision,
    )


def _stored_value(scope: PicksScope) -> dict[str, Any]:
    return {
        **scope.filters(),
        "copied_at": scope.copied_at.isoformat() if scope.copied_at else None,
        "changed_at": scope.changed_at.isoformat() if scope.changed_at else None,
        "revision": scope.revision,
    }


async def _stored(session: AsyncSession) -> PicksScope | None:
    row = await session.get(AppSetting, SCOPE_KEY, populate_existing=True)
    return _stored_scope(row.value if row is not None else None)


async def read(session: AsyncSession) -> PicksScope:
    """The scope the feed reads now: the stored copy, else the Board's."""
    return await _stored(session) or await board_scope(session)


async def for_collection(session: AsyncSession) -> PicksScope | None:
    """The independently saved scope, while setting up or running Top picks."""
    if (await get_top_picks_settings(session)).state == "off":
        return None
    return await _stored(session)


async def hold_for_change(session: AsyncSession) -> None:
    """Take the picks lock, which every writer of the scope holds, then the
    Board's scope lock, which a Board save takes before it commits. Under
    both, a scope that follows the Board reads its axes from one save, never
    half of one, and stays as read until this transaction commits."""
    await lock_picks(session)
    await hold_scope_projection(session)


async def next_revision(session: AsyncSession) -> int:
    """The revision the next stored scope takes: one past every revision a
    scope has held, the floor a dropped one left included.

    A revision a caller read must never come to name another scope. Remove
    drops the stored copy and keeps its revision as a floor, so a change
    stated against the scope before a Remove is refused rather than applied
    to the copy a later setup makes."""
    floor = (await get_top_picks_settings(session)).scope_revision_floor
    stored = await _stored(session)
    return max(floor, stored.revision if stored is not None else 0) + 1


async def ensure_copied(session: AsyncSession, now: datetime) -> PicksScope:
    """The stored scope, storing a copy of the Board's first when there is
    none. Takes the picks lock: every writer of the scope holds it."""
    await lock_picks(session)
    stored = await _stored(session)
    if stored is not None:
        return stored
    await hold_for_change(session)
    copied = replace(
        await board_scope(session), source="copied_from_board", copied_at=now,
        revision=await next_revision(session),
    )
    await set_setting_dict(session, SCOPE_KEY, _stored_value(copied))
    return copied


async def forget(session: AsyncSession) -> int:
    """Drop the stored copy, so the scope follows the Board again, and say
    which revision it held, 0 with none.

    The person's removal of top picks takes this with the brief: the copy holds
    the places and levels they named during setup, and a setup after it starts
    from the Board as it stands then, which is what a first copy means. The
    caller keeps the revision as a floor (`next_revision`). Takes the picks
    lock, as every writer of the scope does.
    """
    await lock_picks(session)
    stored = await _stored(session)
    await delete_setting(session, SCOPE_KEY)
    return stored.revision if stored is not None else 0


async def as_saved(session: AsyncSession, scope: PicksScope, now: datetime) -> PicksScope:
    """`scope` as `save` stores it: a copy, at the revision the save gives it."""
    return replace(
        scope, source="copied_from_board", copied_at=scope.copied_at or now, changed_at=now,
        revision=await next_revision(session),
    )


async def save(session: AsyncSession, scope: PicksScope, now: datetime) -> PicksScope:
    """Store `scope` as the next revision. The caller holds `hold_for_change`
    and read the scope under it."""
    saved = await as_saved(session, scope, now)
    await set_setting_dict(session, SCOPE_KEY, _stored_value(saved))
    return saved


# --- what the scope admits --------------------------------------------------- #


def admitted_workplaces(work_modes: frozenset[str]) -> frozenset[str]:
    """The `workplace_type` values that pass a scope naming `work_modes`."""
    if WorkplaceType.UNKNOWN.value in work_modes:
        return work_modes | {WorkplaceType.UNCLEAR.value}
    return work_modes


def every_level() -> frozenset[str]:
    return frozenset(all_band_slugs())


def every_place() -> frozenset[str]:
    return frozenset(all_location_group_slugs())


def every_role() -> tuple[RoleAnswer, ...]:
    return tuple(RoleAnswer(track, None) for track in all_track_slugs())


def gate(
    scope: PicksScope, exclusions: frozenset[tuple[str, str, str]], model: Any = Job,
) -> ColumnElement[bool]:
    """Whether the scope admits a posting: the Board's gate
    (`job_scope_expr`) over the scope's own axes, then its work modes. Never
    NULL."""
    expr = job_scope_expr(
        [], sorted(scope.levels), [], sorted(scope.places), sorted(scope.domains), exclusions,
        excluded_domains=sorted(scope.excluded_domains), answers=scope.answers,
        excluded_locations=sorted(scope.excepted_places), include_unstated_level=scope.include_unstated_level,
        model=model,
    )
    if scope.work_modes is not None:
        expr = and_(expr, func.coalesce(model.workplace_type, WorkplaceType.UNKNOWN.value).in_(
            sorted(admitted_workplaces(scope.work_modes))
        ))
    return expr


async def row_gate(
    session: AsyncSession, scope: PicksScope | None = None,
) -> Callable[[Any], ColumnElement[bool]] | None:
    """The gate of `scope` (or of the scope the feed reads now) as a function
    of the row it asks, a posting or a peer of its place set; None while the
    scope follows the Board, whose own `jobs.in_scope` is then the gate."""
    scope = scope if scope is not None else await read(session)
    if scope.source == "board":
        return None
    exclusions = await load_scope_exclusions(session)
    return lambda entity: gate(scope, exclusions, entity)


async def feed_gate(session: AsyncSession, scope: PicksScope | None = None, model: Any = Job) -> ColumnElement[bool]:
    """The gate of `scope`, or of the scope the feed reads now, with the
    learned exclusions. A scope that follows the Board reads the Board's own
    projection (`jobs.in_scope`), so the feed is the Board's to the row until
    a copy is stored."""
    scope = scope if scope is not None else await read(session)
    if scope.source == "board" and model is Job:
        return Job.in_scope.is_(True)
    return gate(scope, await load_scope_exclusions(session), model)

