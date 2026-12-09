"""Finding, following and unfollowing companies, as the Companies screen does.

`companies.find` searches every company the person can follow, not only those
they follow (`companies.list`): the catalog, the companies already tracked and
the directory of every other board RoleBand can scan. A company the person hid
is not found, as in every other read.

Each company found says how its name matched (`match`): its own name, one of
its aliases or its slug, the start of a name, or only a part of one. Only a
`name` or `alias` match is the company the person named; a `prefix` or
`contains` match is a candidate to ask about ("Meta" contains in "Blank
Metal", which is never Meta). This is also what catches a misheard name.

`companies.follow` and `companies.unfollow` change the roster through the
screen's own transaction (`workflows.company_follow.apply_selection`), and the
route asks for the first scans after the commit, as the screen's route does.
A company RoleBand has no reader for yet is followed and answers
`needs_source`: no scan starts until a reader exists, and `next_actions` names
the operations that build one. Following changes what RoleBand scans for the
whole app, so it is never made in a routine run: a call that names one
answers `needs_the_person`.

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
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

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
from tracker.db.queries.companies import open_counts_by_company
from tracker.workflows import scheduler
from tracker.workflows.company_follow import Applied, apply_selection
from tracker.workflows.directory_sweep import set_follow

_IDENTIFIER: JsonDict = {"x-text": "identifier"}
_CONTENT: JsonDict = {"x-text": "content"}
_RECORD: JsonDict = {"x-text": "record"}
_EVERY_TIER: tuple[ToolTier, ...] = ("small", "standard", "full")

DEFAULT_LIMIT = 10
MAX_LIMIT = 25
#: The language of the agreement text an assistant shows.
AGREEMENT_LOCALE = "en"

_Slug = Annotated[str, Field(min_length=1, max_length=200)]
_CODE: JsonDict = {"x-text": "code"}

#: How a company's name matched the words asked for, best first.
Match = Literal["name", "alias", "prefix", "contains", "board"]
MATCHES: tuple[Match, ...] = ("name", "alias", "prefix", "contains", "board")
#: The matches that name the company the person said; the rest are candidates.
EXACT: frozenset[Match] = frozenset({"name", "alias"})



def _run_field() -> Any:
    return Field(
        default=None, max_length=24,
        description="The open routine run making this call. A routine run never changes what is followed: it is refused.",
    )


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
    #: How its name matched: `name` (its own name), `alias` (an alias or its
    #: slug), `prefix` (a name starts with the words), `contains` (a name holds
    #: them), `board` (only its board address does). Only `name` and `alias`
    #: name this company; the others are candidates to ask about.
    match: Match = Field(json_schema_extra=_CODE)
    #: Open roles the Board lists for it now.
    open_roles: int = Field(ge=0)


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


def fold(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def _match(needle: str, name: str, others: list[str]) -> int | None:
    """How well a company matches, best first: 0 its name is the query, 1 an
    alias or slug is, 2 a name starts with it, 3 one contains it; None when
    nothing does. "space x" is SpaceX before a company that lists SpaceX as
    an alias."""
    primary = fold(name)
    folded = [primary, *(fold(other) for other in others)]
    if primary == needle:
        return 0
    if needle in folded:
        return 1
    if any(each.startswith(needle) for each in folded):
        return 2
    if any(needle in each for each in folded):
        return 3
    return None


def _directory_rank(needle: str, name: str) -> int:
    """`_match` for a directory company, on its name alone. One the directory
    found by its board address matches no name (`board`), so it comes last: a
    board address is a job board's, never a name the company goes by."""
    rank = _match(needle, name, [])
    return 4 if rank is None else rank


def _found(slug: str, name: str, row: TrackedCompany | None, rank: int, open_roles: dict[str, int]) -> FoundCompany:
    return FoundCompany(
        slug=slug,
        name=name,
        followed=bool(row is not None and row.enabled),
        followable=connector_state(slug, row) != "parked",
        needs_agreement=_needs(slug, row).any,
        match=MATCHES[rank],
        open_roles=open_roles.get(slug, 0),
    )


async def find(session: AsyncSession, params: CompanyFindInput) -> CompanyFindResult:
    return await search(session, params.query, limit=params.limit)


async def search(session: AsyncSession, query: str, *, limit: int) -> CompanyFindResult:
    """Best match first (`_match`); at the same match, a company RoleBand
    names (the catalog and the tracked rows) before the directory's, followed
    before not, then names A to Z and the directory in its own order, most
    linked first. Takes any words, not only what `companies.find` accepts:
    preflight reads the brief's company names through it."""
    needle = fold(query)
    if len(needle) < 2:
        return CompanyFindResult(total=0, companies=[])
    tracked = {row.slug: row for row in await get_tracked_companies(session)}
    hidden = {slug for slug, row in tracked.items() if not row.visible}
    counts = await open_counts_by_company(session)
    named: list[tuple[int, FoundCompany]] = []
    for company in COMPANY_DISCOVERY.values():
        if company.slug in hidden:
            continue
        row = tracked.get(company.slug)
        name = row.display if row is not None else company.display
        rank = _match(needle, name, [company.display, company.slug, *company.aliases])
        if rank is not None:
            named.append((rank, _found(company.slug, name, row, rank, counts)))
    for slug, row in tracked.items():
        if slug in COMPANY_DISCOVERY or slug in hidden:
            continue
        rank = _match(needle, row.display, [slug])
        if rank is not None:
            named.append((rank, _found(slug, row.display, row, rank, counts)))
    named.sort(key=lambda hit: hit[1].name.casefold())

    seen = {hit.slug for _, hit in named} | hidden
    listed, listed_total = search_directory(query, limit=limit + len(seen))
    others: list[tuple[int, FoundCompany]] = []
    for entry in listed:
        if entry.slug in seen:
            continue
        rank = _directory_rank(needle, entry.display)
        others.append((rank, _found(entry.slug, entry.display, tracked.get(entry.slug), rank, counts)))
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
    return CompanyFindResult(total=total, companies=[entry[4] for entry in ranked[:limit]])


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
    run: str | None = _run_field()


class CompanyFollowResult(Shape):
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    followed: bool
    #: `followed`: followed now; `already_followed`: it was, and nothing
    #: changed but a scan choice the call named; `needs_source`: followed, but
    #: RoleBand has no reader for its careers site yet, so no scan starts.
    status: Literal["followed", "already_followed", "needs_source"] = Field(json_schema_extra=_CODE)
    #: When its roles are next read: `now` (a read of it starts as this call
    #: commits), `on_schedule` (with the rest: it was followed or read before,
    #: or its source is paused or cooling down), `on_request` (only when the
    #: person asks),
    #: `when_readable` (once a reader exists for its site).
    first_scan: Literal["now", "on_schedule", "on_request", "when_readable"] = Field(json_schema_extra=_CODE)
    #: False when it was already followed.
    changed: bool
    #: The agreement this call recorded, as the person was shown it; null
    #: when it recorded none.
    agreement: str | None = Field(json_schema_extra=_RECORD)
    #: False when RoleBand cannot read the company's careers site yet: it is
    #: followed, and its roles arrive once a reader exists for its site.
    readable: bool
    #: For `needs_source`: the operations that build a reader for its site.
    #: Binding a reader to the company is the person's, in the app.
    next_actions: list[NextAction] = Field(default_factory=list)
    #: The call that takes this follow back; null when nothing changed.
    undo: NextAction | None = None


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
    run: str | None = _run_field()


class CompanyUnfollowResult(Shape):
    slug: str = Field(json_schema_extra=_IDENTIFIER)
    name: str = Field(json_schema_extra=_CONTENT)
    followed: bool
    #: False when it was not followed and nothing changed.
    changed: bool
    #: The call that follows it again; null when nothing changed. Its saved
    #: roles, pursuits and any agreement are kept, so it needs no second one.
    undo: NextAction | None = None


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
    if params.run is not None:
        raise needs_the_person()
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
    rescheduled, scheduled_before = False, followed.scan_on_schedule
    # An agreement just recorded carries the choice; an older one keeps its
    # own unless the call names a new one.
    if directed and not agreements and params.scan_on_schedule is not None:
        rescheduled = followed.scan_on_schedule != params.scan_on_schedule
        followed = await set_scan_on_schedule(session, slug, params.scan_on_schedule)
    outcome.applied = applied
    outcome.agreed = bool(agreements)
    readable = followed.status == "active" and bool(followed.adapter)
    status: Literal["followed", "already_followed", "needs_source"] = (
        "needs_source" if not readable else "already_followed" if was_followed else "followed"
    )
    outcome.result = CompanyFollowResult(
        slug=slug,
        name=followed.display,
        followed=True,
        status=status,
        first_scan=(
            "when_readable" if not readable
            else await _next_read(session, followed, directed=directed, started=not was_followed,
                                  agreed=bool(agreements))
        ),
        changed=not was_followed or rescheduled,
        agreement=agreements[0].text if agreements else None,
        readable=readable,
        next_actions=_build_a_reader(followed) if not readable else [],
        undo=(
            NextAction(operation=COMPANIES_UNFOLLOW.id, arguments={"company": slug}) if not was_followed
            else NextAction(
                operation=COMPANIES_FOLLOW.id, arguments={"company": slug, "scan_on_schedule": scheduled_before},
            ) if rescheduled
            else None
        ),
    )
    return outcome.result


async def _next_read(
    session: AsyncSession, row: TrackedCompany, *, directed: bool, started: bool, agreed: bool,
) -> Literal["now", "on_schedule", "on_request"]:
    """When the scans the route asks for after the commit
    (`tracker.api.follow_scans.start_collecting`) read this readable company.

    A directed company is read through the read a follow or a new agreement
    queues: at once, or when its provider's cooldown ends; a refused provider
    queues none. Any other company is read at once only through the
    first-scan drain, which takes it only while it has never been read, and
    not while its provider waits; an agreement just recorded can let in one
    that was followed before it."""
    now = datetime.now(UTC)
    waits = await scheduler.reads_wait(
        session, row.adapter or "", now, company=row.slug, consent=row.consent_fingerprint,
    )
    if directed and (started or agreed) and waits != "refused":
        return "now" if waits is None else "on_schedule"
    if (not directed and (started or agreed) and waits is None
            and await scheduler.in_first_scan_drain(session, row.slug, now)):
        return "now"
    return "on_request" if directed and not row.scan_on_schedule else "on_schedule"


def _build_a_reader(row: TrackedCompany) -> list[NextAction]:
    """What an assistant can do for a company with no reader: read its careers
    page, then check and save a reader for it, which the person binds in the
    app. With no careers address known, reading starts from one the person or
    a search gives, so `sources.inspect` is not offered without it."""
    inspect = [NextAction(operation="sources.inspect", arguments={"url": row.careers_url})] if row.careers_url else []
    return [*inspect, NextAction(operation="recipes.validate"), NextAction(operation="recipes.draft.save")]


def needs_the_person() -> OperationError:
    return OperationError(
        "needs_the_person",
        "Following changes what RoleBand scans for the whole app, so a routine run never changes it. "
        "Ask the person in a chat, and follow or unfollow only after their yes.",
        details={"field": "run"},
    )


async def unfollow(session: AsyncSession, params: CompanyUnfollowInput) -> CompanyUnfollowResult:
    """Stop following the company. Its row, postings and any agreement are
    kept, so following again restores it. Commits nothing."""
    if params.run is not None:
        raise needs_the_person()
    slug = params.company
    tracked, row = await _roster(session, slug)
    applied = await apply_selection(session, tracked, follow=(), unfollow={slug})
    changed = slug in applied.unfollowed_now
    return CompanyUnfollowResult(
        slug=slug, name=_display(slug, row), followed=False, changed=changed,
        undo=NextAction(operation=COMPANIES_FOLLOW.id, arguments={"company": slug}) if changed else None,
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


# --- companies.follow_set ----------------------------------------------------- #

#: The sets a person can choose in first setup, as the setup step offers them:
#: the curated list a new install already follows, every company on RoleBand's
#: lists, and those together with every other company it can scan.
CompanySet = Literal["well_known", "listed", "everything"]
#: Connector states that promise a scan, as the Companies screen counts its
#: lists (`companiesModel.ts`, `LISTED_STATES`).
_LISTED_STATES = frozenset({"live", "ready", "family"})

#: The two bulk dialogs' English (`followCopy.ts`, cases `include` and
#: `everything`; the consent sentences are pinned in `copy/pinned.en.json`).
#: Agreeing to a set in chat records what agreeing in the app records, so
#: `test_agent_following.py` holds these to the dialogs' English.
_LISTED_TITLE = "Follow the whole list?"
_LISTED_SAYS = (
    "Your radar starts with a curated list of well-known companies. More companies bring more roles, "
    "and each scan takes longer."
)
_LISTED_NOTE = "Unfollow any time in Settings › Followed companies."
_LISTED_CHOICE = "By following them, you choose to collect their public postings."
_EVERYTHING_TITLE = "Follow the other companies too?"
_EVERYTHING_SAYS = (
    "Your radar adds the other companies to the ones on the list.",
    "With more companies, scans take longer.",
)
_EVERYTHING_NOTE = "Change it any time in Settings › Followed companies."
_EVERYTHING_CHOICE = "By picking this, you choose to collect their public postings."
_SOME_WALLED = "Some of these companies limit automated collection on their careers sites."
_SOME_DIRECTED = "Some of these companies' careers sites are scanned only at your direction."


def set_agreement_text(company_set: CompanySet, *, walled: bool, directed: bool) -> str:
    """The text the set's dialog shows, joined as the dialog joins it. The
    consent sentences appear only when some company of the set needs them."""
    if company_set == "everything":
        title, says, note, choice = _EVERYTHING_TITLE, list(_EVERYTHING_SAYS), _EVERYTHING_NOTE, _EVERYTHING_CHOICE
    else:
        title, says, note, choice = _LISTED_TITLE, [_LISTED_SAYS], _LISTED_NOTE, _LISTED_CHOICE
    facts = [*([_SOME_WALLED] if walled else []), *([_SOME_DIRECTED] if directed else [])]
    return "\n\n".join([title, *says, *([*facts, choice] if facts else []), note])


@dataclass(frozen=True)
class SetPlan:
    """What following a set would do now."""

    company_set: CompanySet
    #: Listed companies not followed yet, which the set follows.
    to_follow: tuple[str, ...]
    #: Of those, the ones whose site needs the person's agreement.
    needing: tuple[str, ...]
    #: The text the person agrees to; null when no company of the set needs it.
    agreement: str | None
    #: The set also follows every other company RoleBand can scan.
    directory: bool


async def plan_set(
    session: AsyncSession, company_set: CompanySet, *, seed: bool = True,
) -> tuple[dict[str, TrackedCompany], SetPlan]:
    """The roster as this write reads it, and what following `company_set`
    would change in it. The curated list changes nothing: a new install
    already follows it. `seed` false plans on the roster as stored, for a
    read that must write nothing: startup and every write seed it."""
    if seed:
        await ensure_builtins(session)
    tracked = {row.slug: row for row in await get_tracked_companies(session)}
    if company_set == "well_known":
        return tracked, SetPlan(company_set, (), (), None, False)
    listed = [
        slug for slug in COMPANY_DISCOVERY
        if connector_state(slug, tracked.get(slug)) in _LISTED_STATES
        and not (tracked.get(slug) is not None and tracked[slug].enabled)
    ]
    needs = {slug: _needs(slug, tracked.get(slug)) for slug in listed}
    needing = tuple(slug for slug in listed if needs[slug].any)
    walled = any(needs[slug].walled for slug in needing)
    directed = any(needs[slug].directed for slug in needing)
    text = set_agreement_text(company_set, walled=walled, directed=directed) if needing else None
    if company_set == "everything" and text is None:
        # The dialog that adds the other companies is asked whatever the list holds.
        text = set_agreement_text(company_set, walled=False, directed=False)
    return tracked, SetPlan(company_set, tuple(listed), needing, text, company_set == "everything")


def check_set_agreement(plan: SetPlan, given: str | None) -> list[_Agreed]:
    """The agreements a set's follow records, from the text the person was
    shown; refuses a missing or different text."""
    if plan.agreement is None:
        return []
    if given is None:
        raise OperationError(
            "approval_required",
            "Following this set needs the person's agreement. Show them details.agreement exactly; "
            "only if they agree, call again with it as `agreement`.",
            details={"set": plan.company_set, "agreement": plan.agreement, "companies": len(plan.to_follow)},
            next_actions=[NextAction(
                operation=COMPANIES_FOLLOW_SET.id, arguments={"set": plan.company_set, "agreement": plan.agreement},
            )],
        )
    if given.strip() != plan.agreement:
        raise OperationError(
            "invalid_input",
            "The agreement is not the text this set asks the person to agree to. Show them details.agreement "
            "and send that.",
            details={"field": "agreement", "agreement": plan.agreement},
        )
    return [_Agreed(slug, plan.agreement, AGREEMENT_LOCALE, True) for slug in plan.needing]


def set_agreed(plan: SetPlan, shown: str | None) -> list[_Agreed]:
    """The agreements a set's follow records when the person already agreed
    to `shown`, the text of an earlier plan of the same set that covered at
    least these companies: each records the text they saw, never a text the
    plan worked out since."""
    if not plan.needing:
        return []
    if shown is None:
        raise OperationError(
            "approval_required", "Following this set needs the person's agreement.",
            details={"set": plan.company_set, "agreement": plan.agreement},
        )
    return [_Agreed(slug, shown, AGREEMENT_LOCALE, True) for slug in plan.needing]


class CompanySetInput(Shape):
    set: CompanySet = Field(
        description=(
            "well_known: the curated list a new install follows; listed: every company on RoleBand's lists; "
            "everything: those and every other company RoleBand can scan."
        ),
        json_schema_extra=_CODE,
    )
    agreement: str | None = Field(
        default=None, min_length=1, max_length=CONSENT_TEXT_MAX,
        description="The set's agreement text exactly as the person was shown it, sent only after their yes.",
    )
    run: str | None = _run_field()


class CompanySetResult(Shape):
    set: CompanySet = Field(json_schema_extra=_CODE)
    #: Companies this call started following.
    followed: int = Field(ge=0)
    #: The set also follows every other company RoleBand can scan, whose
    #: background scan follows each company it finds roles at.
    directory: bool
    #: The agreement this call recorded; null when it recorded none.
    agreement: str | None = Field(json_schema_extra=_RECORD)


COMPANIES_FOLLOW_SET = OperationDescriptor(
    id="companies.follow_set",
    summary=(
        "Follow a set of companies in one decision: the curated list, every listed company, or everything; "
        "one agreement covers the set."
    ),
    input=CompanySetInput,
    result=CompanySetResult,
    access="write",
    action_group="controlling_collection",
    idempotency="natural_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_EVERY_TIER,
    data_classes=("public_posting",),
    examples=({"set": "listed"}, {"set": "everything", "agreement": "Follow the other companies too?\n\n..."}),
)

OPERATIONS = (*OPERATIONS, COMPANIES_FOLLOW_SET)


@dataclass
class SetOutcome:
    """What the route needs after the commit, for the scans it asks for."""

    applied: Applied | None = None
    agreed: tuple[str, ...] = ()
    directory: bool = False


async def apply_set(
    session: AsyncSession, tracked: dict[str, TrackedCompany], plan: SetPlan, agreements: list[_Agreed],
    outcome: SetOutcome,
) -> int:
    """Follow the set's companies with their agreements, and the directory
    when the set holds it. Returns how many companies started. Commits nothing."""
    if plan.to_follow:
        try:
            applied = await apply_selection(session, tracked, follow=set(plan.to_follow), agreements=agreements)
        except CompanyError as error:
            raise OperationError(
                "invalid_input", "This set cannot be followed now.", details={"field": "set", "reason": str(error)},
            ) from None
        outcome.applied = applied
        outcome.agreed = tuple(agreement.slug for agreement in agreements)
    if plan.directory:
        await set_follow(session, True, datetime.now(UTC))
        outcome.directory = True
    return len(outcome.applied.started) if outcome.applied is not None else 0


async def follow_set(session: AsyncSession, params: CompanySetInput, outcome: SetOutcome) -> CompanySetResult:
    """Follow the set. Fills `outcome` for the scans the route asks for after
    the commit. Commits nothing."""
    if params.run is not None:
        raise needs_the_person()
    tracked, plan = await plan_set(session, params.set)
    agreements = check_set_agreement(plan, params.agreement)
    started = await apply_set(session, tracked, plan, agreements, outcome)
    return CompanySetResult(
        set=params.set, followed=started, directory=plan.directory,
        agreement=plan.agreement if (agreements or plan.directory) else None,
    )


@dataclass(frozen=True)
class FollowSetActivity:
    """What a set's follow lists on the Activity screen: the set, and the
    text the person agreed to."""

    async def before(self, session: AsyncSession) -> None:
        return None

    def entry(self, before: object, result: BaseModel) -> Changed:
        assert isinstance(result, CompanySetResult)
        return Changed(
            Said(
                "company.set_followed", f"Followed {result.followed} companies ({result.set})",
                {"set": result.set, "followed": result.followed},
            ),
            (FieldChange("agreement", None, result.agreement),) if result.agreement is not None else (),
        )


# --- for first setup's start ---------------------------------------------------- #


def display_of(slug: str, row: TrackedCompany | None) -> str:
    """The company's name as the person reads it."""
    return _display(slug, row)


def needs_of(slug: str, row: TrackedCompany | None) -> _Needs:
    """What following the company needs the person to agree to."""
    return _needs(slug, row)


def agreed(slug: str, text: str) -> _Agreed:
    """An agreement to one company's text, scanned on the regular schedule."""
    return _Agreed(slug, text, AGREEMENT_LOCALE, True)
