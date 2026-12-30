"""Find where a company's careers page moved.

A board that answers 404 at its own address is gone, and the company is
usually still hiring somewhere else: it moved to another ATS, or renamed its
board on the same one. A scan alone can only say "Couldn't scan". This module
answers "where did it go?" so the Coverage notice can offer the new page.

Where it looks, in order:

1. **The company's own careers page**, when one is stored. The page is the
   company's word, so a verified board behind it needs no other evidence
   (`board_resolve.read_page`). A board the page only links to is weaker:
   a page links to partners and parents too. It is offered, but a board found
   by name that shows more of the company's roles is the answer instead.
   Whether the board is another company's is the caller's to say
   (`company_store.company_on_board`).
2. **The same name on the families keyed by a name**: Ashby, Greenhouse,
   Workable, Lever and SmartRecruiters, whose board address is a token like
   `hex` or `hightouch-inc` (SmartRecruiters reads it in any case). Where a
   family's probe lists the whole board, the probe's answer is the board's
   titles. Where it proves only that the board is there (Lever asks for one
   posting, SmartRecruiters counts its first groups), a board that answers is
   then read the way a scan reads it (`read_listing`), at most
   `MAX_ROLES_READ` roles, so a guess on any family is judged on the same
   evidence.

A guessed board is somebody's live board, and a wrong-but-live board is the
quiet failure: it would pass every gate a scan has. So a guess
must SHOW it is the same company: its roles must overlap the titles RoleBand
last read at the company (`shared_titles`). A guessed name can be a stale
board of the same name listing a role or two, while the company's real board
lists the roles RoleBand read before the move. Where two guesses show exactly
as much, neither has shown it: the winner would be the order the guesses were
tried in, so the pass suggests one and moves nothing.

Every address asked here is a provider's own board route, which is a listing
request: `source_policy.may_ask_board` decides it, so a search nobody started
never reaches a source read only at its user's direction.

Nothing here writes. It suggests; the person confirms, and the API re-verifies
the board before `company_store.record_board_move` writes the move. A
suggestion strong enough to need no one (`moves_on_its_own`) is written by the
background pass instead (`workflows/board_moves.py`). Every
fetch goes through `platform.safe_fetch`, the one public-only fetch path.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

import httpx

from tracker.ats_detect import BoardAddress, DetectedBoard, board_address, detect_ats
from tracker.board_resolve import PROBE_MAX_BYTES, board_answers, read_page
from tracker.company_directory import name_words
from tracker.connectors import ADAPTER_REGISTRY, build_adapter
from tracker.connectors.detail.base import sections_to_text
from tracker.platform.clock import SourceClock
from tracker.platform.ratelimit import RateLimiterPool
from tracker.platform.safe_fetch import BlockedDestination, fetch_public
from tracker.platform.util import html_to_text
from tracker.schema import BoardRegion, RawJob
from tracker.source_policy import may_ask_board

logger = logging.getLogger(__name__)

__all__ = [
    "AUTO_MOVE_MIN_SHARED",
    "BoardListing",
    "GUESS_FAMILIES",
    "MAX_ROLES_READ",
    "MovedBoard",
    "board_titles",
    "check_address",
    "find_moved_board",
    "found_board",
    "moves_on_its_own",
    "read_listing",
    "shared_titles",
    "token_guesses",
]

#: Families whose board address is a name-like token, so a company's name
#: can be tried on them and the board found read and compared.
GUESS_FAMILIES: tuple[str, ...] = ("ashby", "greenhouse", "workable", "lever", "smartrecruiters")

#: Roles read from one board whose family's probe does not list it whole: a
#: moved company's roles are on it whole, and a board larger than this is no
#: small company's.
MAX_ROLES_READ = 500

#: Seconds one such read may take, and may go without progress.
READ_SECONDS = 90.0
STALL_SECONDS = 30.0

#: Endings tenants add to a taken name: Hightouch is Ashby `hightouch-inc`.
_SUFFIXES = ("", "-inc", "hq")
#: Board tokens are short ASCII names; anything else is no address to try.
_TOKEN = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")

FoundBy = Literal["page", "name", "address"]

#: Titles a board guessed from the name must share with what the company last
#: listed before RoleBand follows it there without asking. Higher than
#: `shared_titles`' own bar: a suggestion can be declined, a quiet move is
#: only ever found by its wrong roles, and a large company's history holds
#: every common title a namesake lists.
AUTO_MOVE_MIN_SHARED = 5


@dataclass(frozen=True)
class MovedBoard:
    """A board that answered, and why RoleBand thinks it is the company's."""

    adapter: str
    board_token: str
    board_region: str | None
    #: Roles the board lists now; None when it was not counted in full (its
    #: family cannot be read here, or only part of it was read).
    roles: int | None
    #: Of those, titles RoleBand last read at the company.
    shared: int
    #: `page`: the company's careers page names it. `name`: guessed from the
    #: company's name, and its roles overlap. `address`: the person gave it.
    found_by: FoundBy
    #: The titles read there; None when its family cannot be read here.
    titles: tuple[str, ...] | None = field(default=None, repr=False)
    #: False when the titles are some of the board, not all of it
    #: (`BoardListing.complete`).
    complete: bool = True
    #: True when another guessed board was exactly as like the company. No
    #: guess then moves it on its own: the two claims are equal, and which one
    #: this is was decided by the order the guesses were tried in.
    rivalled: bool = False
    #: True when the careers page is not this board but links to it.
    linked: bool = False

    def suggestion(self) -> dict[str, object]:
        """What a person is shown: the board and the evidence, not the read."""
        return {
            "adapter": self.adapter, "board_token": self.board_token, "board_region": self.board_region,
            "roles": self.roles, "shared": self.shared, "found_by": self.found_by,
        }


@dataclass(frozen=True)
class BoardListing:
    """The roles one read of a board returned."""

    roles: list[RawJob]
    #: False when the read stopped at `MAX_ROLES_READ`, or the source lost
    #: part of the listing on the way (a page that failed, rows it could not
    #: build): the roles are then some of the board, not all of it.
    complete: bool


def token_guesses(slug: str, display: str, board_token: str | None) -> list[str]:
    """Board addresses a company of this name plausibly uses, most likely first."""
    bases: list[str] = []

    def add(value: str) -> None:
        value = value.strip().casefold()
        if value and value not in bases and _TOKEN.fullmatch(value):
            bases.append(value)

    words, core = name_words(display)
    add(board_token or "")
    add(slug)
    add("".join(words))
    add("-".join(words))
    if core and core != words:
        add("".join(core))
        add("-".join(core))
    guesses: list[str] = []
    for base in bases:
        for suffix in _SUFFIXES:
            guess = f"{base}{suffix}"
            if guess not in guesses and _TOKEN.fullmatch(guess):
                guesses.append(guess)
    return guesses


def board_titles(payload: object) -> list[str] | None:
    """The role titles a family's board answer lists, or None if it lists none
    RoleBand can read. Ashby, Greenhouse and Workable answer `{"jobs": [...]}`
    with a `title` each; Lever a bare array with `text`."""
    rows = payload if isinstance(payload, list) else (
        payload.get("jobs") if isinstance(payload, dict) else None
    )
    if not isinstance(rows, list):
        return None
    titles = [str(row.get("title") or row.get("text") or "") for row in rows if isinstance(row, dict)]
    return [title for title in titles if title.strip()]


def _norm(title: str) -> str:
    return " ".join(title.casefold().split())


def shared_titles(known: Iterable[str], found: Iterable[str]) -> int:
    """How many of a board's titles RoleBand last read at the company, or 0 when
    that is too few to say it is the company's board.

    At least half the smaller set must match, and at least two titles unless
    RoleBand only ever saw one: one common title ("Software Engineer") on a
    one-role board is a coincidence, not an identity.
    """
    mine = {_norm(title) for title in known if title.strip()}
    theirs = {_norm(title) for title in found if title.strip()}
    if not mine or not theirs:
        return 0
    shared = len(mine & theirs)
    if shared < max(1, math.ceil(min(len(mine), len(theirs)) / 2)):
        return 0
    if shared < 2 and len(mine) > 1:
        return 0
    return shared


async def read_listing(
    slug: str, board: DetectedBoard, wanted: Callable[[RawJob], bool] | None = None, *, read_text: int = 0,
) -> BoardListing | None:
    """The board's roles (those `wanted` keeps), read the way a scan reads
    them and storing nothing, or None when the board may not or cannot be read.

    Not read: a source policy refuses or walls, or one read only at its
    user's direction (a move onto it needs their agreement, and reading it
    unasked would already be the automatic work they did not agree to). Where
    the listing gives a kept role no text and the source has a page per
    posting, up to `read_text` of them are read there.
    """
    # The one rule, asked as a pass nobody started: a board read here is
    # evidence for a move the company's user has not agreed to yet, so a
    # source read only at their direction is left to them (`may_ask_board`).
    if not may_ask_board(board.adapter, slug, person_asked=False):
        return None
    clock = SourceClock(stall_seconds=STALL_SECONDS, hard_deadline=time.monotonic() + READ_SECONDS)
    listed: dict[str, RawJob] = {}
    capped = False
    try:
        adapter = build_adapter(
            slug, board.adapter, board_token=board.board_token,
            board_region=board.region.value if board.region else None, deadline=clock,
        )
        async with adapter:
            async for raw in adapter.fetch():
                clock.progress()
                listed.setdefault(raw.dedupe_key(), raw)
                if len(listed) >= MAX_ROLES_READ:
                    capped = True
                    break
            # The same three bounds a scan is judged by
            # (`workflows/collection_types.judge_listing`): our own ceiling,
            # the adapter's own page ceiling, and what the adapter says it
            # lost. An adapter that stops at its ceiling leaves the listing
            # valid on purpose, so only `truncated` reports that bound, and a
            # part of a board must never pass for the whole: the move rule
            # asks what share of the board it recognises, which a short
            # listing flatters. `getattr` because adapters are duck-typed here
            # (test fakes, recipe bridges), as `judge_listing` reads it.
            complete = (
                not capped
                and not bool(getattr(adapter, "truncated", False))
                and adapter.drift.listing_complete
            )
            kept = [raw for raw in listed.values() if wanted is None or wanted(raw)]
            if read_text and adapter.detail == "per_posting":
                textless = [raw for raw in kept if not _has_text(raw)]
                for raw in textless[:read_text]:
                    await adapter.hydrate(raw)
                    clock.progress()
    except Exception as exc:  # noqa: BLE001 - an unreadable board is no evidence, never a failed search
        logger.info("board relocation: %s:%s could not be read for %s: %s",
                    board.adapter, board.board_token, slug, exc)
        return None
    return BoardListing(kept, complete)


def _has_text(raw: RawJob) -> bool:
    """Whether a listed role carries readable text, not only empty markup."""
    return bool(sections_to_text(raw.description_sections) or html_to_text(raw.description_html))


async def _read_board(
    board: DetectedBoard, client: httpx.AsyncClient, *, slug: str,
) -> tuple[list[str], bool] | None:
    """The titles one board lists, and whether they are all of it: its family's
    probe answer where that is the whole board, else a read of a board the
    probe finds there, which stops at `MAX_ROLES_READ`."""
    probe = getattr(ADAPTER_REGISTRY.get(board.adapter), "board_probe", None)
    if probe is None or probe.method != "GET" or probe.sitemap is not None:
        return None
    if probe.read_count is not None or not probe.counts_whole_board:
        if not await board_answers(board, client):
            return None
        listing = await read_listing(slug, board)
        if listing is None:
            return None
        return [raw.title for raw in listing.roles], listing.complete
    region = board.region.value if board.region else None
    try:
        answer = await fetch_public(client, probe.url_for(board.board_token, region), max_bytes=PROBE_MAX_BYTES)
    except (BlockedDestination, httpx.HTTPError, ValueError):
        return None
    if answer.status != 200 or answer.truncated:
        return None
    try:
        titles = board_titles(json.loads(answer.text))
    except ValueError:
        return None
    return None if titles is None else (titles, True)


def _probe_delay(family: str) -> float:
    """Seconds between two guesses on one family, as its scans are paced."""
    return ADAPTER_REGISTRY[family].pacing_delay()


async def _from_page(
    url: str, *, slug: str, current: BoardAddress, known: list[str],
    client: httpx.AsyncClient, found_by: FoundBy, person_asked: bool,
) -> MovedBoard | None:
    """The verified board a URL names (its address or its page), unless it is
    the board the company already reads.

    The page at `url` is the company's own address, stored as its careers
    page, and reading it is how a move off a source is found at all: it is
    fetched whoever asked. What `may_ask_board` governs is the provider's own
    board route, the listing surface a verification request lands on.
    """
    board, linked = detect_ats(url), False
    if board is not None and not (
        may_ask_board(board.adapter, slug, person_asked=person_asked)
        and await board_answers(board, client)
    ):
        board = None
    if board is None:
        reading = await read_page(
            url, slug=slug, client=client, person_asked=person_asked, moved_from=current,
        )
        board, linked = reading.board, reading.linked
    if board is None or board_address(*board) == current:
        return None
    read = await _read_board(board, client, slug=slug)
    titles = read[0] if read is not None else None
    return MovedBoard(
        adapter=board.adapter,
        board_token=board.board_token,
        board_region=board.region.value if board.region else None,
        roles=len(titles) if titles is not None and read is not None and read[1] else None,
        shared=shared_titles(known, titles or []),
        found_by=found_by,
        titles=tuple(titles) if titles is not None else None,
        complete=read[1] if read is not None else True,
        linked=linked,
    )


async def check_address(
    url: str, *, slug: str, adapter: str | None, board_token: str | None,
    known: list[str], client: httpx.AsyncClient, board_region: str | None = None,
) -> MovedBoard | None:
    """The board behind an address the person gave, verified, or None.

    The person's word is the identity here, as when they add a company by its
    careers page: no title overlap is required, only a board that
    answers and that policy lets RoleBand read. They are waiting on the
    answer, so a board on a user-directed source is asked.
    """
    return await _from_page(
        url, slug=slug, current=board_address(adapter, board_token, board_region), known=known,
        client=client, found_by="address", person_asked=True,
    )


async def find_moved_board(
    *,
    slug: str,
    display: str,
    adapter: str | None,
    board_token: str | None,
    careers_url: str | None,
    known: list[str],
    client: httpx.AsyncClient,
    board_region: str | None = None,
    person_asked: bool = False,
) -> MovedBoard | None:
    """Where the company's careers page went, or None if RoleBand cannot tell.

    `known` is every title RoleBand last read at the company; with none, a
    guessed board cannot show it is the company's, so only the company's own
    page can answer.

    `person_asked` is True where the person started this search and is waiting
    on it; it decides whether a board on a user-directed source may be asked
    at all (`may_ask_board`). It is False by default, so the background pass
    leaves such a board alone until its user chooses it.
    """
    current = board_address(adapter, board_token, board_region)
    linked: MovedBoard | None = None
    if careers_url:
        found = await _from_page(
            careers_url, slug=slug, current=current, known=known, client=client, found_by="page",
            person_asked=person_asked,
        )
        if found is not None and not found.linked:
            return found
        linked = found
    if not known:
        return linked

    lanes = {
        family: [
            DetectedBoard(family, token, None)
            for token in token_guesses(slug, display, board_token)
            if board_address(family, token, None) != current
        ]
        for family in GUESS_FAMILIES
        if family in ADAPTER_REGISTRY and may_ask_board(family, slug, person_asked=person_asked)
    }
    guesses = [board for boards in lanes.values() for board in boards]
    # One lane per family, side by side: within a lane the guesses go one at a
    # time on the family's own pacer, the one a scan of that family waits on,
    # so a search never sends a provider a burst while it is being paced.
    pacers = RateLimiterPool()

    async def lane(
        family: str, boards: list[DetectedBoard],
    ) -> list[tuple[DetectedBoard, tuple[list[str], bool] | None]]:
        pacer = pacers.get(family, _probe_delay(family))
        read = []
        for board in boards:
            await pacer.wait()
            read.append((board, await _read_board(board, client, slug=slug)))
        return read

    best: MovedBoard | None = None
    best_rank: tuple[int, int] = (0, 0)
    rivalled = False
    answered = await asyncio.gather(*(lane(family, boards) for family, boards in lanes.items()))
    for board, read in (pair for lane_read in answered for pair in lane_read):
        if read is None or not read[0]:
            continue
        titles, complete = read
        shared = shared_titles(known, titles)
        if not shared:
            continue
        candidate = MovedBoard(
            board.adapter, board.board_token, None, len(titles) if complete else None, shared, "name",
            titles=tuple(titles), complete=complete,
        )
        rank = (shared, len(titles))
        # Which guess wins is the order the families and tokens happen to be
        # tried in, so two boards this alike are not one answer: whichever came
        # first, the other is as good a claim on the company.
        if best is None or rank > best_rank:
            best, best_rank, rivalled = candidate, rank, False
        elif rank == best_rank:
            rivalled = True
    if linked is not None and (best is None or linked.shared >= best.shared):
        return linked
    if best is None:
        logger.info("board relocation: nothing found for %s over %d guesses", slug, len(guesses))
        return None
    if rivalled:
        logger.info("board relocation: %s:%s is one of two boards equally like %s; left for the person",
                    best.adapter, best.board_token, slug)
        return replace(best, rivalled=True)
    return best


def found_board(found: MovedBoard) -> DetectedBoard:
    """The board a search found, in the shape the readers take."""
    region = BoardRegion(found.board_region) if found.board_region else None
    return DetectedBoard(found.adapter, found.board_token, region)


def _distinct(titles: Iterable[str]) -> set[str]:
    return {_norm(title) for title in titles if title.strip()}


def moves_on_its_own(
    found: MovedBoard, *, board: Iterable[str] | None, last_listed: Iterable[str], ever_read: Iterable[str],
) -> bool:
    """Whether a found board is the company's beyond reasonable doubt, so the
    move needs no one's word.

    `board` is the titles the found board lists now (None when its family
    cannot be read here: nothing to check, so no move). `last_listed` is what
    the company listed at its last read that found roles; `ever_read` every
    title RoleBand has read there.

    - `page`: the company's own careers page is the board. It must list
      roles that overlap what RoleBand read there (`shared_titles`): a careers
      page can name a parent's, a sister company's or a region's board.
    - `page`, where the page only links to the board (`linked`), and `name`:
      no proof of whose board it is, so its roles must be. At least `AUTO_MOVE_MIN_SHARED` titles must be on both
      the board and the company's last listing, and they must be half of each:
      a namesake lists a few common titles, a company that moved lists most of
      the roles it listed before. A board read only in part (up to
      `MAX_ROLES_READ`, the adapter's own page ceiling, or with a page lost)
      cannot show half of itself, so it never moves on a guess. Neither does a
      guess another guess matched exactly (`rivalled`): two equal claims are
      no answer, and the share of the board each shows says nothing about
      which of them is the company's.
    - `address`: the person's own answer, never a background one.
    """
    if board is None:
        return False
    theirs = _distinct(board)
    if not theirs:
        return False
    if found.found_by == "page" and not found.linked:
        return shared_titles(ever_read, theirs) > 0
    if found.found_by in ("page", "name"):
        if not found.complete or found.rivalled:
            return False
        mine = _distinct(last_listed)
        shared = len(mine & theirs)
        return shared >= AUTO_MOVE_MIN_SHARED and 2 * shared >= len(mine) and 2 * shared >= len(theirs)
    return False
