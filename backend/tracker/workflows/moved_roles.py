"""Whether a board found for a company lists the very roles the company left
behind, judged by duplicate detection's own rules.

`board_relocate.moves_on_its_own` judges a found board by its titles alone,
and a small company cannot pass its name bar: four titles, all of both sides,
are still too few to tell it from a namesake. The roles themselves can. A
company that moves its careers page pastes the same text into the new one; a
namesake listing the same title writes its own. So the found board is read
with its descriptions, and each role whose title is one the company left open
is scored against that posting by `lineage.score.score_pair`, the rule that
links a repost to its predecessor, built by `lineage.detect.pair_candidate`.

A role matches only when:

- the scorer links the pair on its own (`auto`), past every gate it applies:
  family, level band, places, title grade;
- the titles are the same; and
- the descriptions share at least `MIN_WORD_OVERLAP` of their words. Across
  companies, postings of one title stay far below it; a pasted copy sits
  near all of it.

One such role is evidence enough for the move. The read stores nothing, its
pay is not compared (no stated band from the new board takes part), and a
board that cannot be read, a source policy that refuses it, a source read only
at its user's direction (which a move onto it needs their agreement for
anyway), or an embedding model not provisioned yet answer no roles: the move
then rests on its titles as before. A source whose listing carries no text
(`detail = "per_posting"`) has its same-title roles read one by one, at most
`MAX_HYDRATED` of them.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.board_relocate import MovedBoard
from tracker.connectors import build_adapter
from tracker.connectors.detail.base import sections_to_text
from tracker.db.models import Job
from tracker.enrich.enricher import annotate
from tracker.lineage.detect import pair_candidate, thresholds_from_settings
from tracker.lineage.normalize import title_key, titles_equal
from tracker.lineage.score import score_pair
from tracker.platform.clock import SourceClock
from tracker.platform.util import html_to_text
from tracker.schema import RawJob
from tracker.semantic.embed import get_model
from tracker.semantic.provision import ModelNotReady
from tracker.source_policy import collection_access, direction_wait

logger = logging.getLogger(__name__)

#: Share of description words a role must have in common with the posting it
#: continues.
MIN_WORD_OVERLAP = 0.5

#: Roles read from a found board, at most: a moved company's roles are on it
#: whole, and a board larger than this is no small company's.
MAX_ROLES_READ = 500

#: Same-title roles read one by one, at most, from a source whose listing
#: carries no text.
MAX_HYDRATED = 25

#: Seconds one board read may take, and may go without progress.
READ_SECONDS = 90.0
STALL_SECONDS = 30.0


@dataclass(frozen=True)
class Role:
    """One side of a pair, in the shape `pair_candidate` reads: a posting the
    company left open, or a role read from the found board."""

    title: str
    locations: list[str]
    location_groups: list[str]
    description_text: str | None
    family: str | None
    level_band: str
    embedding: tuple[float, ...] | None = None
    tier: str | None = None
    job_id: int | None = None
    disclosed_base_min: float | None = None
    disclosed_base_max: float | None = None
    disclosed_currency: str | None = None
    disclosed_pay_period: str | None = None


@dataclass(frozen=True)
class RoleMatch:
    job_id: int
    title: str
    cosine: float
    word_overlap: float


async def held_roles(session: AsyncSession, slug: str) -> list[Role]:
    """The company's open postings that can be compared: embedded, with
    text, each with the model tier that embedded it."""
    rows = (await session.scalars(
        select(Job).where(
            Job.company == slug, Job.status == "open",
            Job.embedding.isnot(None), Job.description_text.isnot(None),
        )
    )).all()
    return [
        Role(
            title=job.title, locations=list(job.locations or []),
            location_groups=list(job.location_groups or []), description_text=job.description_text,
            family=job.family, level_band=job.level_band,
            embedding=None if job.embedding is None else tuple(float(x) for x in job.embedding),
            tier=job.embedded_tier, job_id=job.id,
            disclosed_base_min=job.disclosed_base_min, disclosed_base_max=job.disclosed_base_max,
            disclosed_currency=job.disclosed_currency, disclosed_pay_period=job.disclosed_pay_period,
        )
        for job in rows
    ]


def _text(raw: RawJob) -> str | None:
    return sections_to_text(raw.description_sections) or html_to_text(raw.description_html)


async def read_board_roles(
    slug: str, found: MovedBoard, wanted: Callable[[RawJob], bool],
) -> list[RawJob] | None:
    """The found board's roles `wanted` keeps, read the way a scan reads them,
    or None when the board may not or cannot be read. A role its listing gives
    no text is read on its own page where the source has one."""
    access = collection_access(found.adapter, company=slug)
    if access.denied or access.walled or direction_wait(found.adapter, slug, None) is not None:
        return None
    now = time.monotonic()
    clock = SourceClock(stall_seconds=STALL_SECONDS, hard_deadline=now + READ_SECONDS)
    listed: dict[str, RawJob] = {}
    try:
        adapter = build_adapter(
            slug, found.adapter, board_token=found.board_token, board_region=found.board_region, deadline=clock,
        )
        async with adapter:
            async for raw in adapter.fetch():
                clock.progress()
                listed.setdefault(raw.dedupe_key(), raw)
                if len(listed) >= MAX_ROLES_READ:
                    break
            kept = [raw for raw in listed.values() if wanted(raw)]
            if adapter.detail == "per_posting":
                for raw in [raw for raw in kept if not _text(raw)][:MAX_HYDRATED]:
                    await adapter.hydrate(raw)
                    clock.progress()
    except Exception as exc:  # noqa: BLE001 - an unreadable board is no evidence, never a failed search
        logger.info("board moves: %s:%s could not be read for %s: %s",
                    found.adapter, found.board_token, slug, exc)
        return None
    return kept


def board_role(raw: RawJob) -> Role | None:
    """A role read from the found board, classified as a stored posting is;
    None when it carries no text to compare."""
    text = _text(raw)
    if not text:
        return None
    annotation = annotate(raw)
    return Role(
        title=raw.title, locations=list(raw.locations), location_groups=list(annotation.location_groups),
        description_text=text, family=annotation.family, level_band=annotation.band.value,
    )


def _same_title(title: str, places: list[str], held: Sequence[Role]) -> bool:
    key = title_key(title, places)
    return any(titles_equal(key, title_key(h.title, h.locations)) for h in held)


def _gated(new: Role, prior: Role) -> bool:
    """The gates `fetch_candidates` applies in SQL."""
    groups_new, groups_prior = set(new.location_groups), set(prior.location_groups)
    return (
        new.family == prior.family
        and new.level_band == prior.level_band
        and (bool(groups_new & groups_prior) or (not groups_new and not groups_prior))
    )


def matches(held: Sequence[Role], listed: Sequence[Role]) -> list[RoleMatch]:
    """The held postings a listed role continues, by the rule above. Each
    listed role carries its embedding."""
    cfg = thresholds_from_settings()
    found: dict[int, RoleMatch] = {}
    for index, new in enumerate(listed):
        if new.embedding is None:
            continue
        for prior in held:
            if prior.embedding is None or prior.job_id is None or not _gated(new, prior):
                continue
            cosine = sum(a * b for a, b in zip(new.embedding, prior.embedding, strict=True))
            candidate = pair_candidate(
                new, prior, job_id=-(index + 1), prior_job_id=prior.job_id, cosine=cosine,
                concurrent=False, gap_days=None, prior_lineage_size=1,
            )
            verdict = score_pair(candidate, cfg)
            overlap = candidate.word_overlap
            if (
                verdict.decision == "auto" and candidate.title_equal
                and overlap is not None and overlap >= MIN_WORD_OVERLAP
            ):
                best = found.get(prior.job_id)
                if best is None or cosine > best.cosine:
                    found[prior.job_id] = RoleMatch(prior.job_id, prior.title, cosine, overlap)
    return sorted(found.values(), key=lambda m: m.job_id)


def _encode(texts: list[str]) -> tuple[list[list[float]], str]:
    """The vectors and the tier of the encoder that produced them, read from
    that one encoder: the cached encoder keeps its tier until it is reset, so
    the tier the setting names now may not be the one it encodes with."""
    model = get_model()
    return model.encode(texts, kind="document"), model.tier


async def role_matches(slug: str, found: MovedBoard, held: Sequence[Role]) -> list[RoleMatch]:
    """The postings the company left open that the found board lists again.
    Network and model work only: no database session is held across it. A held
    posting embedded at another tier than the listed roles sits in another
    vector space, and is no evidence until the embedding pass re-embeds it."""
    if not held:
        return []
    raws = await read_board_roles(slug, found, lambda raw: _same_title(raw.title, list(raw.locations), held))
    if not raws:
        return []
    listed = [role for raw in raws if (role := board_role(raw)) is not None]
    if not listed:
        return []
    try:
        vectors, tier = await asyncio.to_thread(
            _encode, [f"{role.title}\n{role.description_text or ''}" for role in listed],
        )
    except ModelNotReady:
        logger.info("board moves: no embedding model yet; %s is judged by its titles", slug)
        return []
    embedded = [replace(role, embedding=tuple(vector)) for role, vector in zip(listed, vectors, strict=True)]
    return matches([role for role in held if role.tier == tier], embedded)
