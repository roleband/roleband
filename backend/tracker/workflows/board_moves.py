"""Follow a company to its new careers page without asking, when the evidence
leaves no doubt.

A company that moves its roles to another job board leaves one of two traces
at the old address: the page is gone (`board_missing`), or the page stays up
and lists nothing. The second looks exactly like a company that is not hiring,
so it never rings (`notifications/coverage.py`). This pass looks for the new
page behind both and moves the company itself, so the person neither hears of
the empty page nor loses the roles that moved.

Which companies are searched (`wants_search`, `due`):

- read by this run, followed, scanned automatically, and not built in (a
  built-in's board is set in code);
- whose page is gone, or has listed nothing for `EMPTY_DAYS` after listing
  roles before. A short empty spell is a company between openings. Gone pages
  are left alone while most of one provider's boards are gone at once
  (`binding_attention.missing_burst`): that is the provider, not the companies;
- not searched within `SEARCH_AGAIN_AFTER`, so a company not hiring for months
  is asked about weekly, not on every run; at most `MAX_PER_RUN` a run, the
  longest unsearched first.

What moves (`board_relocate.moves_on_its_own`): a board the company's own
careers page turns out to be, whose roles overlap what RoleBand read there, or
a board that page links to, or found under the company's name, that repeats
most of what the company last listed. Where
the titles fall short, a board either way that lists one of the very roles
the company left open, judged by duplicate detection's rules
(`workflows.moved_roles`), moves it too: a small company cannot pass a title
count. Anything weaker moves nothing, and neither does another company's board
the careers page links to (`company_store.company_on_board`); a gone page keeps
its Coverage notice, where the person can still accept a suggestion.

A move is `company_store.record_board_move`, the write the person's own answer
makes: the old binding retires, the new one closes nothing until it is read in
full, the old board's postings then close by the ordinary rule, and a role the
company listed again is linked to its old posting as a repost (`lineage`). The
new board is first read by the next scan, not straight away as after the
person's answer. A move onto a source that needs the person's agreement is not
made here, nor one for a company whose board changed while it was searched.

Each company commits on its own, so a killed run keeps the moves it made.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.board_relocate import MovedBoard, find_moved_board, moves_on_its_own
from tracker.company_store import (
    CompanyError,
    company_on_board,
    is_builtin,
    record_board_move,
    require_consent_to_follow,
)
from tracker.config import get_settings
from tracker.db.models import AppSetting, TrackedCompany
from tracker.db.queries.binding_attention import CAUSE_BOARD_MISSING, missing_burst
from tracker.db.queries.companies import last_listed_titles, last_read_titles
from tracker.notifications.coverage import coverage_report, generate_coverage_notifications
from tracker.platform.safe_fetch import public_client
from tracker.workflows.moved_roles import held_roles, role_matches

logger = logging.getLogger(__name__)

#: `app_settings` key: {slug: ISO time of the last search}. Engine state, not
#: a setting: an entry goes once its company moved, or once its week is out
#: and the company no longer needs a search.
SEARCHED_KEY: Final = "board_moves_searched"

#: Days a page must list nothing, after listing roles, before it is searched.
EMPTY_DAYS: Final = 3.0

SEARCH_AGAIN_AFTER: Final = timedelta(days=7)

#: Each search is a few paced requests per job board family.
MAX_PER_RUN: Final = 10


@dataclass(frozen=True)
class Searchable:
    slug: str
    display: str
    adapter: str | None
    board_token: str | None
    board_region: str | None
    careers_url: str | None


def wants_search(item: Mapping, *, burst: bool = False) -> bool:
    """Whether a coverage report item is a company whose roles may have moved.
    `burst`: most of one provider's boards are gone at once."""
    if not item["automatic"] or is_builtin(item["company"]):
        return False
    if item["cause"] == CAUSE_BOARD_MISSING:
        return not burst
    days_empty = item.get("days_empty")
    return (
        item.get("empty_since") is not None
        and (item.get("listed_before") or 0) > 0
        and days_empty is not None
        and days_empty >= EMPTY_DAYS
    )


def due(slugs: list[str], searched: Mapping[str, datetime], now: datetime) -> list[str]:
    """The slugs to search this run: never searched first, then the longest
    unsearched, leaving out any searched within `SEARCH_AGAIN_AFTER`."""
    floor = datetime.min.replace(tzinfo=UTC)
    waiting = [s for s in slugs if s not in searched or now - searched[s] >= SEARCH_AGAIN_AFTER]
    return sorted(waiting, key=lambda s: (searched.get(s, floor), s))[:MAX_PER_RUN]


def _read_searched(value: object) -> dict[str, datetime]:
    out: dict[str, datetime] = {}
    if isinstance(value, dict):
        for slug, stamp in value.items():
            try:
                out[str(slug)] = datetime.fromisoformat(str(stamp))
            except ValueError:
                continue
    return out


async def _searched(session: AsyncSession) -> dict[str, datetime]:
    # The run's session keeps objects across commits: read the row as stored.
    row = await session.get(AppSetting, SEARCHED_KEY, populate_existing=True)
    return _read_searched(row.value if row is not None else None)


async def _save_searched(session: AsyncSession, searched: Mapping[str, datetime]) -> None:
    value = {slug: stamp.isoformat() for slug, stamp in sorted(searched.items())}
    stmt = pg_insert(AppSetting).values(key=SEARCHED_KEY, value=value)
    await session.execute(stmt.on_conflict_do_update(index_elements=[AppSetting.key], set_={"value": value}))


async def _move(session: AsyncSession, company: Searchable, found: MovedBoard, now: datetime) -> bool:
    """Write the move, unless the company's board changed while it was
    searched or the new source needs the person's agreement."""
    try:
        async with session.begin_nested():
            row = await session.get(TrackedCompany, company.slug, populate_existing=True, with_for_update=True)
            if row is None or (row.adapter, row.board_token, row.board_region) != (
                company.adapter, company.board_token, company.board_region,
            ):
                logger.info("board moves: %s changed while it was searched; left as it is", company.slug)
                return False
            moved = await record_board_move(
                session, company.slug, adapter=found.adapter, board_token=found.board_token,
                board_region=found.board_region, now=now,
            )
            if moved and row.enabled:
                require_consent_to_follow(row)
    except CompanyError as exc:
        logger.info("board moves: %s not moved to %s:%s: %s",
                    company.slug, found.adapter, found.board_token, exc)
        return False
    return moved


async def _search_one(
    session: AsyncSession, slug: str, http: httpx.AsyncClient, now: datetime,
) -> tuple[str, MovedBoard | None]:
    """Search one company and move it if the board found is beyond doubt.
    Returns "moved", "suggested" (found, not moved) or "nothing"."""
    row = await session.get(TrackedCompany, slug, populate_existing=True)
    if row is None:
        return "nothing", None
    company = Searchable(
        slug, row.display or slug, row.adapter, row.board_token, row.board_region, row.careers_url,
    )
    ever_read = await last_read_titles(session, slug)
    last_listed = await last_listed_titles(session, slug)
    held = await held_roles(session, slug)
    # The search is network: no transaction stays open across it.
    await session.commit()
    found = await find_moved_board(
        slug=slug, display=company.display, adapter=company.adapter,
        board_token=company.board_token, board_region=company.board_region, careers_url=company.careers_url,
        known=ever_read, client=http,
    )
    if found is None:
        return "nothing", None
    if found.found_by == "page":
        # A careers page can link to a parent's board. Moving there would show
        # all of the parent's roles under this company, so it is suggested.
        owner = await company_on_board(
            session, slug, company.display, adapter=found.adapter, board_token=found.board_token,
            board_region=found.board_region,
        )
        await session.commit()
        if owner is not None:
            logger.info("board moves: %s:%s is %s's board; left for the person who follows %s",
                        found.adapter, found.board_token, owner, slug)
            return "suggested", found
    if not moves_on_its_own(found, board=found.titles, last_listed=last_listed, ever_read=ever_read):
        # A board another guess matched exactly (`rivalled`) is not the
        # company's on any evidence read there: the roles it lists again would
        # be the other board's just as well, so it is not read either.
        matched = (
            await role_matches(slug, found, held)
            if found.found_by in ("page", "name") and not found.rivalled else []
        )
        if not matched:
            return "suggested", found
        logger.info("board moves: %s:%s lists %d of the roles %s left open (%s)",
                    found.adapter, found.board_token, len(matched), slug,
                    ", ".join(m.title for m in matched[:3]))
    if not await _move(session, company, found, now):
        return "suggested", found
    return "moved", found


async def follow_moved_boards(
    session: AsyncSession,
    *,
    companies: Collection[str] | None = None,
    now: datetime | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict:
    """Search the companies whose roles may have moved and follow the ones
    found beyond doubt. `companies`: only these (the ones a run read); None
    for every followed company. Returns what it did, for the run's pass
    summary."""
    now = now or datetime.now(UTC)
    items, _outage = await coverage_report(session, now)
    burst = missing_burst(items)
    wanted = {item["company"] for item in items if wants_search(item, burst=burst)}
    # A search time is kept until its week is out even for a company not
    # wanted now: one that lists roles for a day, or whose provider is having a
    # burst, must not come back as never searched.
    searched = {
        slug: at for slug, at in (await _searched(session)).items()
        if slug in wanted or now - at < SEARCH_AGAIN_AFTER
    }
    in_run = wanted if companies is None else wanted & set(companies)
    slugs = due(sorted(in_run), searched, now)
    summary: dict = {"searched": [], "moved": [], "suggested": [], "failed": []}
    if not slugs:
        await _save_searched(session, searched)
        await session.commit()
        return summary

    async def search(http: httpx.AsyncClient) -> None:
        for slug in slugs:
            try:
                outcome, found = await _search_one(session, slug, http, now)
            except Exception as exc:  # noqa: BLE001 - one company's failure never stops the others
                await session.rollback()
                logger.warning("board moves: searching %s failed: %s", slug, exc, exc_info=True)
                outcome, found = "failed", None
            summary["searched"].append(slug)
            searched[slug] = now
            if outcome == "moved" and found is not None:
                summary["moved"].append(f"{slug} -> {found.adapter}:{found.board_token}")
                searched.pop(slug, None)
                logger.info("board moves: followed %s to %s:%s (found by %s)",
                            slug, found.adapter, found.board_token, found.found_by)
            elif outcome in ("suggested", "failed"):
                summary[outcome].append(slug)
            await _save_searched(session, searched)
            await session.commit()

    if client is not None:
        await search(client)
    else:
        async with public_client(user_agent=get_settings().scraper_user_agent) as http:
            await search(http)
    if summary["moved"]:
        # A moved company's Coverage notice, if it had one, goes now.
        await generate_coverage_notifications(session, now=now)
        await session.commit()
    return summary
