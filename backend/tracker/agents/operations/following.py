"""Finding, following and unfollowing companies, as the Companies screen does.

`companies.find` searches every company the person can follow, not only those
they follow (`companies.list`): the catalog, the companies already tracked and
the directory of every other board RoleBand can scan. A company the person hid
is not found, as in every other read.

`companies.follow` and `companies.unfollow` change the roster through the
screen's own transaction (`workflows.company_follow.apply_selection`), and the
route asks for the first scans after the commit, as the screen's route does.

A company whose careers site limits automated collection (walled), or that is
read only at the person's direction, is followed only with the person's
agreement, which RoleBand stores as the text they agreed to. The assistant asks
for it: `companies.follow` without one answers `approval_required` with the
agreement's text in `details.agreement`, the assistant shows the person that
text, and only on their yes sends it back as `agreement`. The text is the
follow dialog's, so an agreement given in chat says what one given in the app
says, and a text that differs from the one this engine shows is refused, so
nothing is recorded as agreed that the person was not shown.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, Field
from pydantic.config import JsonDict
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, FieldChange, Said
from tracker.agents.operations.descriptor import EngineEffects, OperationDescriptor, Shape, ToolTier
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.company_directory import directory_company, search_directory
from tracker.company_discovery import (
    COMPANY_DISCOVERY,
    company_direction,
    company_wall,
    connector_state,
    has_consented,
)
from tracker.company_store import (
    CONSENT_TEXT_MAX,
    CompanyError,
    ensure_builtins,
    get_tracked_companies,
    set_scan_on_schedule,
)
from tracker.db.models import TrackedCompany
from tracker.workflows.company_follow import Applied, apply_selection

_IDENTIFIER: JsonDict = {"x-text": "identifier"}
_CONTENT: JsonDict = {"x-text": "content"}
_RECORD: JsonDict = {"x-text": "record"}
_EVERY_TIER: tuple[ToolTier, ...] = ("small", "standard", "full")

DEFAULT_LIMIT = 10
MAX_LIMIT = 25
#: The language of the agreement text an assistant shows.
AGREEMENT_LOCALE = "en"

_Slug = Annotated[str, Field(min_length=1, max_length=200)]


# --- the agreement --------------------------------------------------------- #

#: The follow dialog's sentences (`dashboard/src/features/companies/followCopy.ts`,
#: pinned in `dashboard/src/copy/pinned.en.json`). They are the agreement, so
#: `test_agent_following.py` holds them equal to the dialog's English.
_TITLE = "Follow {display}?"
_WALLED = "Its careers site limits automated collection."
_DIRECTED = "Its careers site is scanned only at your direction."
_CHOICE = "By following, you choose to collect {display}'s public postings. Unfollow at any time to stop."


def agreement_text(display: str, *, walled: bool, directed: bool) -> str:
    """The text one company's follow dialog shows, as the dialog joins it:
    the title, the wall's sentence, the directed site's, then what following
    means, a blank line between each."""
    sentences = [_TITLE.format(display=display)]
    if walled:
        sentences.append(_WALLED)
    if directed:
        sentences.append(_DIRECTED)
    sentences.append(_CHOICE.format(display=display))
    return "\n\n".join(sentences)


@dataclass(frozen=True)
class _Needs:
    walled: bool
    directed: bool

    @property
    def any(self) -> bool:
        return self.walled or self.directed


def _needs(slug: str, row: TrackedCompany | None) -> _Needs:
    """What the person must agree to before this company is collected; nothing
    once they have agreed."""
    if has_consented(slug, row):
        return _Needs(False, False)
    return _Needs(company_wall(slug, row) is not None, company_direction(slug, row) is not None)


# --- companies.find --------------------------------------------------------- #


class CompanyFindInput(Shape):
    query: str = Field(
        min_length=2, max_length=100,
        description="Words of the company's name, as the person says it (case, spaces and punctuation set aside).",
    )
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Most companies to answer.")


class FoundCompany(Shape):
    #: What `companies.follow` and `companies.unfollow` take.
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    followed: bool
    #: False when RoleBand cannot read this company's careers site at all.
    followable: bool
    #: True when following it first needs the person's agreement, which
    #: `companies.follow` asks for.
    needs_agreement: bool


class CompanyFindResult(Shape):
    #: Companies matching, of which `companies` holds the best `limit`.
    total: int = Field(ge=0)
    companies: list[FoundCompany]


COMPANIES_FIND = OperationDescriptor(
    id="companies.find",
    summary="Find any company the person can follow by name, followed or not, with its slug and whether following needs their agreement.",
    input=CompanyFindInput,
    result=CompanyFindResult,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_EVERY_TIER,
    data_classes=("public_posting",),
    examples=({"query": "DeepMind"}, {"query": "stripe", "limit": 5}),
)


def _fold(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _match(needle: str, name: str, others: list[str]) -> int | None:
    """How well a company matches, best first: 0 its name is the query, 1 an
    alias or slug is, 2 a name starts with it, 3 one contains it; None when
    nothing does. "space x" is SpaceX before a company that lists SpaceX as
    an alias."""
    primary = _fold(name)
    folded = [primary, *(_fold(other) for other in others)]
    if primary == needle:
        return 0
    if needle in folded:
        return 1
    if any(each.startswith(needle) for each in folded):
        return 2
    if any(needle in each for each in folded):
        return 3
    return None


def _directory_rank(needle: str, name: str, board_token: str) -> int:
    """`_match` for a directory company; one found by its board address alone
    matches no name, so it comes last."""
    rank = _match(needle, name, [board_token])
    return 4 if rank is None else rank


def _found(slug: str, name: str, row: TrackedCompany | None) -> FoundCompany:
    return FoundCompany(
        slug=slug,
        name=name,
        followed=bool(row is not None and row.enabled),
        followable=connector_state(slug, row) != "parked",
        needs_agreement=_needs(slug, row).any,
    )


async def find(session: AsyncSession, params: CompanyFindInput) -> CompanyFindResult:
    """Best match first (`_match`); at the same match, a company RoleBand
    names (the catalog and the tracked rows) before the directory's, followed
    before not, then names A to Z and the directory in its own order, most
    linked first."""
    needle = _fold(params.query)
    if len(needle) < 2:
        return CompanyFindResult(total=0, companies=[])
    tracked = {row.slug: row for row in await get_tracked_companies(session)}
    hidden = {slug for slug, row in tracked.items() if not row.visible}
    named: list[tuple[int, FoundCompany]] = []
    for company in COMPANY_DISCOVERY.values():
        if company.slug in hidden:
            continue
        row = tracked.get(company.slug)
        name = row.display if row is not None else company.display
        rank = _match(needle, name, [company.display, company.slug, *company.aliases])
        if rank is not None:
            named.append((rank, _found(company.slug, name, row)))
    for slug, row in tracked.items():
        if slug in COMPANY_DISCOVERY or slug in hidden:
            continue
        rank = _match(needle, row.display, [slug])
        if rank is not None:
            named.append((rank, _found(slug, row.display, row)))
    named.sort(key=lambda hit: hit[1].name.casefold())

    seen = {hit.slug for _, hit in named} | hidden
    listed, listed_total = search_directory(params.query, limit=params.limit + len(seen))
    others: list[tuple[int, FoundCompany]] = [
        (
            _directory_rank(needle, company.display, company.board_token),
            _found(company.slug, company.display, tracked.get(company.slug)),
        )
        for company in listed if company.slug not in seen
    ]
    groups: tuple[list[tuple[int, FoundCompany]], ...] = (named, others)
    ranked: list[tuple[int, int, bool, int, FoundCompany]] = [
        (rank, source, not hit.followed, position, hit)
        for source, hits in enumerate(groups)
        for position, (rank, hit) in enumerate(hits)
    ]
    ranked.sort(key=lambda entry: entry[:4])
    # The directory counts the companies it shares with the named ones too.
    shared = sum(1 for company in listed if company.slug in seen)
    total = len(named) + max(listed_total - shared, len(others))
    return CompanyFindResult(total=total, companies=[entry[4] for entry in ranked[: params.limit]])


# --- companies.follow ------------------------------------------------------- #


class CompanyFollowInput(Shape):
    company: _Slug = Field(description="The company's slug, as companies.find returns it.")
    agreement: str | None = Field(
        default=None, min_length=1, max_length=CONSENT_TEXT_MAX, json_schema_extra=_RECORD,
        description=(
            "Only for a company that needs the person's agreement: the text from details.agreement of the "
            "approval_required answer, sent back exactly, and only after the person said yes to it."
        ),
    )
    scan_on_schedule: bool | None = Field(
        default=None,
        description=(
            "Only for a company read at the person's direction: true scans it on the regular schedule, "
            "false only when the person asks. Left out, a first follow scans on schedule and a later "
            "one keeps the choice made before."
        ),
    )


class CompanyFollowResult(Shape):
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    followed: bool
    #: False when it was already followed.
    changed: bool
    #: The agreement this call recorded, as the person was shown it; null
    #: when it recorded none.
    agreement: str | None = Field(json_schema_extra=_RECORD)
    #: False when RoleBand cannot read the company's careers site yet: it is
    #: followed, and its roles arrive once a reader exists for its site.
    readable: bool


COMPANIES_FOLLOW = OperationDescriptor(
    id="companies.follow",
    summary="Follow a company, so its open roles are collected; one that needs the person's agreement asks for it first.",
    input=CompanyFollowInput,
    result=CompanyFollowResult,
    access="write",
    action_group="controlling_collection",
    idempotency="natural_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_EVERY_TIER,
    data_classes=("public_posting",),
    examples=({"company": "stripe"}, {"company": "google-deepmind", "agreement": "Follow Google DeepMind?\n\n..."}),
)


class CompanyUnfollowInput(Shape):
    company: _Slug = Field(description="The company's slug, as companies.find or companies.list returns it.")


class CompanyUnfollowResult(Shape):
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    followed: bool
    #: False when it was not followed and nothing changed.
    changed: bool


COMPANIES_UNFOLLOW = OperationDescriptor(
    id="companies.unfollow",
    summary="Stop following a company: it is no longer scanned and its roles leave the radar; its history is kept.",
    input=CompanyUnfollowInput,
    result=CompanyUnfollowResult,
    access="write",
    action_group="controlling_collection",
    idempotency="natural_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_EVERY_TIER,
    data_classes=("public_posting",),
    examples=({"company": "stripe"},),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (COMPANIES_FIND, COMPANIES_FOLLOW, COMPANIES_UNFOLLOW)


def _not_found(slug: str) -> OperationError:
    return OperationError(
        "not_found",
        "No company the person can follow has this slug.",
        details={"company": slug},
        next_actions=[NextAction(operation=COMPANIES_FIND.id, arguments={"query": slug.replace("-", " ")})],
    )


async def _roster(session: AsyncSession, slug: str) -> tuple[dict[str, TrackedCompany], TrackedCompany | None]:
    """The roster as this write reads it, and the company's row. A company
    the person hid is not found, nor one no catalog, row or directory names."""
    await ensure_builtins(session)
    tracked = {row.slug: row for row in await get_tracked_companies(session)}
    row = tracked.get(slug)
    if row is not None and not row.visible:
        raise _not_found(slug)
    if row is None and slug not in COMPANY_DISCOVERY and directory_company(slug) is None:
        raise _not_found(slug)
    return tracked, row


def _display(slug: str, row: TrackedCompany | None) -> str:
    if row is not None:
        return row.display
    if slug in COMPANY_DISCOVERY:
        return COMPANY_DISCOVERY[slug].display
    listed = directory_company(slug)
    return listed.display if listed is not None else slug


@dataclass(frozen=True)
class _Agreed:
    """An agreement in the shape `apply_selection` records."""

    slug: str
    text: str
    locale: str
    scan_on_schedule: bool


@dataclass
class FollowOutcome:
    """What the route needs after the commit: the result, and what the
    selection changed, for the scans it asks for."""

    result: CompanyFollowResult | None = None
    applied: Applied | None = None
    agreed: bool = False


async def follow(session: AsyncSession, params: CompanyFollowInput, outcome: FollowOutcome) -> CompanyFollowResult:
    """Follow the company, recording the person's agreement first when it
    needs one. Fills `outcome` for the scans the route asks for after the
    commit. Commits nothing."""
    slug = params.company
    tracked, row = await _roster(session, slug)
    display = _display(slug, row)
    if connector_state(slug, row) == "parked":
        raise OperationError(
            "invalid_input",
            "RoleBand cannot read this company's careers site, so it cannot be followed.",
            details={"field": "company", "reason": "not_followable"},
        )
    needs = _needs(slug, row)
    directed = company_direction(slug, row) is not None
    if params.scan_on_schedule is False and not directed:
        raise OperationError(
            "invalid_input",
            "This company is scanned on the regular schedule once followed; only a company read at "
            "the person's direction can be scanned only when they ask.",
            details={"field": "scan_on_schedule", "reason": "scanned_on_schedule"},
        )
    agreements: list[_Agreed] = []
    if needs.any:
        expected = agreement_text(display, walled=needs.walled, directed=needs.directed)
        if params.agreement is None:
            raise OperationError(
                "approval_required",
                "Following this company needs the person's agreement. Show them details.agreement exactly; "
                "only if they agree, call again with it as `agreement`.",
                details={
                    "company": slug,
                    "agreement": expected,
                    "walled": needs.walled,
                    "directed": needs.directed,
                },
                next_actions=[NextAction(
                    operation=COMPANIES_FOLLOW.id, arguments={"company": slug, "agreement": expected},
                )],
            )
        if params.agreement.strip() != expected:
            raise OperationError(
                "invalid_input",
                "The agreement is not the text this company's follow asks the person to agree to. "
                "Show them details.agreement and send that.",
                details={"field": "agreement", "agreement": expected},
            )
        agreements.append(_Agreed(
            slug, expected, AGREEMENT_LOCALE,
            params.scan_on_schedule is not False if needs.directed else True,
        ))
    was_followed = bool(row is not None and row.enabled)
    try:
        applied = await apply_selection(session, tracked, follow={slug}, agreements=agreements)
    except CompanyError as error:
        raise OperationError(
            "invalid_input", "This company cannot be followed.",
            details={"field": "company", "reason": str(error)},
        ) from None
    followed = applied.tracked[slug]
    rescheduled = False
    # An agreement just recorded carries the choice; an older one keeps its
    # own unless the call names a new one.
    if directed and not agreements and params.scan_on_schedule is not None:
        rescheduled = followed.scan_on_schedule != params.scan_on_schedule
        followed = await set_scan_on_schedule(session, slug, params.scan_on_schedule)
    outcome.applied = applied
    outcome.agreed = bool(agreements)
    outcome.result = CompanyFollowResult(
        slug=slug,
        name=followed.display,
        followed=True,
        changed=not was_followed or rescheduled,
        agreement=agreements[0].text if agreements else None,
        readable=followed.status == "active" and bool(followed.adapter),
    )
    return outcome.result


async def unfollow(session: AsyncSession, params: CompanyUnfollowInput) -> CompanyUnfollowResult:
    """Stop following the company. Its row, postings and any agreement are
    kept, so following again restores it. Commits nothing."""
    slug = params.company
    tracked, row = await _roster(session, slug)
    applied = await apply_selection(session, tracked, follow=(), unfollow={slug})
    return CompanyUnfollowResult(
        slug=slug, name=_display(slug, row), followed=False, changed=slug in applied.unfollowed_now,
    )


# --- the Activity screen ---------------------------------------------------- #


@dataclass(frozen=True)
class FollowActivity:
    """What a follow or an unfollow lists on the Activity screen: the company,
    and, when the person agreed, the text they agreed to."""

    async def before(self, session: AsyncSession) -> None:
        return None

    def entry(self, before: object, result: BaseModel) -> Changed:
        if isinstance(result, CompanyFollowResult):
            return Changed(
                Said(
                    "company.followed", f"Followed {result.name}", {"company": result.slug, "name": result.name},
                ),
                (FieldChange("agreement", None, result.agreement),) if result.agreement is not None else (),
            )
        if isinstance(result, CompanyUnfollowResult):
            return Changed(Said(
                "company.unfollowed", f"Unfollowed {result.name}", {"company": result.slug, "name": result.name},
            ))
        raise TypeError(f"a follow answers a follow result, not {type(result).__name__}")
