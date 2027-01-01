"""What your radar looks for, read once for a pass that gates postings.

The pipeline's ingest gate and the directory scan must ask the same
question of a posting, so they read the same filter from one place: the five
scope axes plus the learned team/department exclusions. Two copies of this
assembly would drift the first time an axis is added, and the directory scan
would then promote companies the pipeline goes on to keep nothing from.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass, replace
from enum import Enum

from sqlalchemy.ext.asyncio import AsyncSession

from tracker.company_store import off_board_company_slugs
from tracker.db.queries.scope import load_scope_exclusions
from tracker.enrich.enricher import Annotation, ScopeFilter, passes_filters
from tracker.lineage.moved import LeftBehind
from tracker.picks.scope import admitted_workplaces, for_collection
from tracker.schema import WorkplaceType
from tracker.settings_store import (
    get_enabled_bands,
    get_enabled_domains,
    get_enabled_locations,
    get_enabled_roles,
    get_enabled_tracks,
    get_excluded_domains,
    get_excluded_locations,
    get_include_unstated_level,
    get_role_answers,
)


async def load_scope_filter(session: AsyncSession) -> ScopeFilter:
    return ScopeFilter(
        enabled_bands=frozenset(await get_enabled_bands(session)),
        enabled_roles=frozenset(await get_enabled_roles(session)),
        enabled_tracks=frozenset(await get_enabled_tracks(session)),
        enabled_locations=frozenset(await get_enabled_locations(session)),
        enabled_domains=frozenset(await get_enabled_domains(session)),
        # Learned employer-vocabulary exclusions ride the scope so the ingest
        # gate and the saved-scope SQL project the same set.
        company_exclusions=await load_scope_exclusions(session),
        excluded_domains=frozenset(await get_excluded_domains(session)),
        answers=await get_role_answers(session),
        excluded_locations=frozenset(await get_excluded_locations(session)),
        include_unstated_level=await get_include_unstated_level(session),
    )


@dataclass(frozen=True)
class PicksCollectionFilter:
    scope: ScopeFilter
    work_modes: frozenset[str] | None
    hidden: frozenset[str]

    def admits(self, ann: Annotation, mode: WorkplaceType, *, read_place: bool = True) -> bool:
        # A page may name the work mode alongside its places.
        return (
            self.work_modes is None or mode in admitted_workplaces(self.work_modes)
            or (not read_place and mode == WorkplaceType.UNKNOWN)
        ) and passes_filters(ann, self.scope, read_place=read_place)


def picks_for(picks: PicksCollectionFilter | None, company: str) -> PicksCollectionFilter | None:
    """The top picks' scope as it reads `company`: none for a company hidden
    from the picks."""
    return None if picks is None or company in picks.hidden else picks


_NOTHING_LEFT = LeftBehind()


def listing_places(
    board: ScopeFilter, picks: PicksCollectionFilter | None, left_behind: LeftBehind = _NOTHING_LEFT
) -> frozenset[str]:
    """The places a listing read is asked to cover: the board's, those of the
    tracked roles the company's last board left behind, and the top picks' when
    their scope reads the company (`picks_for`). The one reading of
    it, for the read (`collection`) and for whoever must know what a read
    covers without making one (`posting_checks`)."""
    if picks is None:
        return board.enabled_locations | left_behind.places
    return board.enabled_locations | left_behind.places | picks.scope.enabled_locations


async def load_picks_collection_filter(session: AsyncSession, board: ScopeFilter) -> PicksCollectionFilter | None:
    picks = await for_collection(session)
    if picks is None:
        return None
    # Each scope keeps its own AND-combined filters. Only the source's list of
    # places to ask about is a union.
    scope = replace(
        board,
        answers=picks.answers,
        enabled_bands=picks.levels,
        include_unstated_level=picks.include_unstated_level,
        enabled_locations=picks.places,
        excluded_locations=picks.excepted_places,
        enabled_domains=picks.domains,
        excluded_domains=picks.excluded_domains,
    )
    if scope == board or not picks.answers or not picks.levels or not picks.places:
        return None
    return PicksCollectionFilter(scope, picks.work_modes, frozenset(await off_board_company_slugs(session)))


def _plain(value: object) -> object:
    if isinstance(value, (set, frozenset)):
        return sorted((_plain(item) for item in value), key=repr)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    return value


def scope_fingerprint(scope: ScopeFilter) -> str:
    """Which radar a check was made with, as a short stable key.

    Every axis that can ADMIT a posting is in it. The learned team/department
    exclusions are not: a rule only ever takes a posting away, so a check made
    before one cannot have missed a match, and one click of "not this team"
    must not cost a two-hour re-read of every board.
    """
    fields = {
        f.name: _plain(getattr(scope, f.name))
        for f in dataclasses.fields(scope) if f.name != "company_exclusions"
    }
    blob = json.dumps(fields, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]
