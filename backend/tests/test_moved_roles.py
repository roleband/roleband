"""A board found for a company moves it when it lists the very roles the
company left open, judged by duplicate detection's rules.

What must hold, each a plausible way to get it wrong:

1. **The pasted role matches.** The same title, places and text, close in
   meaning, is the company's role on its new board.
2. **A lookalike does not.** A namesake's role of the same title in its own
   words stays apart even when the embedding calls them close; so does the
   same text under another title, another level, another place, and a role
   with no text.
3. **The search uses it.** A small company whose board, found under its name,
   shares too few titles to move by count moves when one of its roles is
   there in the same words; a namesake with the same titles in other words, a
   board that cannot be read, and a model not provisioned yet leave it where
   it is.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest

from tests.factories import make_job
from tests.test_board_moves import (
    NOW,
    _board,
    _company,
    _empty_for,
    _fresh_run_ids,  # noqa: F401 - autouse: run ids start afresh per test
    _internet,
    _searched,
    unpaced,  # noqa: F401 - autouse: name guesses are not paced in tests
)
from tracker import board_relocate
from tracker.board_relocate import MovedBoard
from tracker.config import get_settings
from tracker.connectors.listing import base as listing_base
from tracker.enrich.enricher import annotate
from tracker.lineage.content_diff import signature_jaccard
from tracker.platform.drift import SchemaDriftDetector
from tracker.schema import RawJob
from tracker.semantic import provision
from tracker.semantic.provision import ModelNotReady
from tracker.workflows import moved_roles
from tracker.workflows.board_moves import follow_moved_boards
from tracker.workflows.moved_roles import MIN_WORD_OVERLAP, Role, board_role, matches

pytestmark = pytest.mark.usefixtures("no_escape")

TITLE = "Senior Data Engineer, Analytics Platform"
PLACE = "Berlin, Germany"

#: What the company wrote, pasted to its new board word for word.
THEIRS = (
    "Brightfield builds the forecasting platform that grocery chains use to plan fresh produce "
    "orders across thousands of stores. As a senior data engineer on the analytics platform team "
    "you own the pipelines that turn point of sale feeds, weather signals and supplier deliveries "
    "into the daily tables our planners and models depend on. You will design incremental "
    "ingestion in Python and dbt, run Airflow in production, tune Snowflake warehouses for cost, "
    "write data contracts with the product teams, and mentor two engineers. We value careful "
    "testing, written proposals, calm incident reviews and shipping small changes often. "
    "Requirements: five years building batch and streaming pipelines, strong SQL, experience with "
    "Kafka or Kinesis, and comfort explaining trade offs to analysts. Hybrid in Berlin, relocation "
    "support, learning budget, thirty vacation days."
)

#: A namesake's role of the same title, in its own words.
OTHERS = (
    "Join the payments reliability group at a fintech serving small merchants across Europe. "
    "This senior data engineer position maintains settlement reconciliation jobs written in Scala "
    "on Spark, operates our Databricks lakehouse, and partners with risk analysts on fraud "
    "features. Expect on call rotations, regulatory reporting deadlines, audits with external "
    "accountants and close work with treasury. Ideal candidates know Delta tables, Terraform, "
    "Kubernetes operators and GDPR obligations, and enjoy improving observability dashboards. "
    "Benefits include stock options, a gym subsidy, a yearly offsite and a home office allowance."
)


def _unit(cosine: float, dim: int) -> tuple[float, ...]:
    """A unit vector at `cosine` to the first axis."""
    return (cosine, math.sqrt(max(0.0, 1 - cosine * cosine)), *([0.0] * (dim - 2)))


def _raw(title: str = TITLE, text: str | None = THEIRS, place: str = PLACE, req: str = "as-1") -> RawJob:
    return RawJob(
        company="brightfield", req_id=req, title=title, url=f"https://jobs.example.test/{req}",
        locations=[place], description_html=f"<p>{text}</p>" if text else None,
    )


def _held(text: str = THEIRS, *, job_id: int = 7, dim: int = 8, **over) -> Role:
    annotation = annotate(_raw())
    fields = dict(
        title=TITLE, locations=[PLACE], location_groups=list(annotation.location_groups),
        description_text=text, family=annotation.family, level_band=annotation.band.value,
        embedding=_unit(1.0, dim), job_id=job_id,
    )
    fields.update(over)
    return Role(**fields)  # type: ignore[arg-type]


def _listed(raw: RawJob, cosine: float, dim: int = 8) -> Role:
    role = board_role(raw)
    assert role is not None
    return replace(role, embedding=_unit(cosine, dim))


# --------------------------------------------------------------------------- #
# 1-2. Which roles match
# --------------------------------------------------------------------------- #

def test_the_pasted_role_matches():
    (match,) = matches([_held()], [_listed(_raw(), 0.97)])
    assert match.job_id == 7 and match.title == TITLE
    assert match.word_overlap >= 0.95


@pytest.mark.parametrize(("listed", "held"), [
    # A namesake's role in its own words, which the embedding calls close.
    (lambda: _listed(_raw(text=OTHERS), 0.97), lambda: _held()),
    # The same text under another title of the same kind of work.
    (lambda: _listed(_raw(title="Senior Analytics Engineer, Data Platform"), 0.97), lambda: _held()),
    # The same role at another level.
    (lambda: _listed(_raw(title="Principal Data Engineer, Analytics Platform"), 0.97), lambda: _held()),
    # The same role in another city.
    (lambda: _listed(_raw(place="Austin, TX, USA"), 0.97), lambda: _held()),
    # Not close enough in meaning for the scorer to link it on its own.
    (lambda: _listed(_raw(), 0.5), lambda: _held()),
], ids=["namesake-words", "other-title", "other-level", "other-city", "far-apart"])
def test_a_lookalike_does_not_match(listed, held):
    assert matches([held()], [listed()]) == []


def test_the_word_bar_holds_where_the_embedding_alone_would_link():
    """Close enough in meaning to link on the embedding alone, but sharing
    under half the words: no match."""
    half = " ".join(THEIRS.split()[: len(THEIRS.split()) // 3]) + " " + OTHERS
    listed = _listed(_raw(text=half), 0.99)
    held = _held()
    assert signature_jaccard(listed.description_text, held.description_text) < MIN_WORD_OVERLAP
    assert matches([held], [listed]) == []


def test_a_pair_the_scorer_leaves_for_review_is_no_evidence():
    """Over the word bar, but the scorer itself demotes the pair to a person's
    review: what it would not link on its own moves nothing either."""
    words = THEIRS.split()
    listed = _listed(_raw(text=" ".join(words[:83])), 0.9)
    held = _held()
    assert MIN_WORD_OVERLAP <= signature_jaccard(listed.description_text, held.description_text) < 0.6
    assert matches([held], [listed]) == []


def test_a_role_with_no_text_is_no_evidence():
    assert board_role(_raw(text=None)) is None


# --------------------------------------------------------------------------- #
# 3. The search uses it
# --------------------------------------------------------------------------- #

SMALL = [TITLE, "Product Designer, Planning", "Account Executive, DACH"]


ACTIVE_TIER = "fp32"


async def _brightfield(db_session, *, tier: str = ACTIVE_TIER) -> None:
    """A three-role company whose page has listed nothing for four days, its
    roles still open as RoleBand last read them, embedded at `tier`."""
    binding_id = await _company(db_session, "brightfield", display="Brightfield", token="brightfield",
                                titles=SMALL, adapter="workable")
    await _empty_for(db_session, "brightfield", binding_id, days=4)
    annotation = annotate(_raw())
    dim = get_settings().embedding_dim
    db_session.add(make_job(
        "wk-1", company="brightfield", title=TITLE, locations=[PLACE],
        location_groups=list(annotation.location_groups), family=annotation.family,
        level_band=annotation.band.value, description_text=THEIRS, embedding=list(_unit(1.0, dim)),
        embedded_tier=tier, first_seen=NOW - timedelta(days=60), last_seen=NOW - timedelta(days=5),
    ))
    await db_session.commit()


def _ashby_job(raw: RawJob) -> dict:
    return {
        "id": raw.req_id, "title": raw.title, "location": raw.locations[0], "isListed": True,
        "jobUrl": raw.url, "descriptionHtml": raw.description_html,
    }


class _Encoder:
    def __init__(self, tier: str, cosine: float):
        self.tier, self.cosine = tier, cosine

    def encode(self, texts: list[str], *, kind: str = "document") -> list[list[float]]:
        return [list(_unit(self.cosine, get_settings().embedding_dim)) for _ in texts]


def _new_board(monkeypatch, roles: list[RawJob] | None, *, cosine: float = 0.97, model: bool = True,
               encoder_tier: str = ACTIVE_TIER) -> list[str]:
    """Ashby's posting API lists `roles` for the found board (None: it answers
    500), through the adapter's real read; the encoder, loaded at
    `encoder_tier` while the setting names ACTIVE_TIER, places each role at
    `cosine` to the held one. Returns the addresses the adapter asked."""
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if roles is None:
            return httpx.Response(500, json={"error": "unavailable"})
        return httpx.Response(200, json={"apiVersion": "1", "jobs": [_ashby_job(r) for r in roles]})

    def get_model() -> _Encoder:
        if not model:
            raise ModelNotReady("weights not provisioned")
        return _Encoder(encoder_tier, cosine)

    monkeypatch.setattr(listing_base, "make_tier_client",
                        lambda *a, **kw: httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(moved_roles, "get_model", get_model)
    monkeypatch.setattr(provision, "resolve_tier", lambda: ACTIVE_TIER)
    return asked


@pytest.mark.asyncio
async def test_a_small_company_whose_role_is_on_its_new_board_moves(db_session, monkeypatch):
    await _brightfield(db_session)
    asked = _new_board(monkeypatch, [_raw(), _raw(title="Office Manager", text=OTHERS, req="as-2")])

    # Under its name on Ashby: its three titles, too few to move by count.
    async with _internet({"brightfield": SMALL}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["brightfield -> ashby:brightfield"]
    assert await _board(db_session, "brightfield") == ("ashby", "brightfield")
    assert await _searched(db_session) == {}
    assert any("posting-api/job-board/brightfield" in url for url in asked), "the board was read in full"


@pytest.mark.parametrize(("roles", "model", "tier", "encoder_tier"), [
    ([_raw(text=OTHERS)], True, ACTIVE_TIER, ACTIVE_TIER),
    (None, True, ACTIVE_TIER, ACTIVE_TIER),
    ([_raw()], False, ACTIVE_TIER, ACTIVE_TIER),
    ([_raw()], True, "int8", ACTIVE_TIER),
    ([_raw()], True, ACTIVE_TIER, "int8"),
], ids=["namesake-same-titles-own-words", "board-unreadable", "model-not-ready", "held-at-another-tier",
        "encoder-still-at-the-old-tier"])
@pytest.mark.asyncio
async def test_without_its_own_role_the_small_company_stays(db_session, monkeypatch, roles, model, tier,
                                                            encoder_tier):
    await _brightfield(db_session, tier=tier)
    _new_board(monkeypatch, roles, model=model, encoder_tier=encoder_tier)

    async with _internet({"brightfield": SMALL}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["brightfield"]
    assert await _board(db_session, "brightfield") == ("workable", "brightfield")


# --------------------------------------------------------------------------- #
# 4. Reading the found board
# --------------------------------------------------------------------------- #

def _wanted(raw: RawJob) -> bool:
    return raw.title == TITLE


@pytest.mark.asyncio
async def test_a_source_read_only_at_its_users_direction_is_not_read(monkeypatch):
    """A move onto it needs the person's agreement; reading it unasked first
    would already be the automatic work they did not agree to."""
    asked: list[str] = []
    monkeypatch.setattr(listing_base, "make_tier_client", lambda *a, **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: asked.append(str(r.url)) or httpx.Response(500))))
    found = MovedBoard("workday", "brightfield.wd3.myworkdayjobs.com|External", None, None, 0, "page")

    assert await moved_roles.read_board_roles("brightfield", found, _wanted) is None
    assert asked == []


class _TextlessListing:
    """A source whose listing carries titles only, its text on each posting's
    own page, as SmartRecruiters' board or Workday's."""

    detail = "per_posting"

    def __init__(self, roles: list[RawJob]):
        self.roles, self.read = roles, []
        self.drift = SchemaDriftDetector("smartrecruiters:brightfield")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def fetch(self):
        for raw in self.roles:
            # Markup with nothing to read in it is no text either.
            yield replace(raw, description_html="<div class=\"job-ad\"> </div>")

    async def hydrate(self, raw: RawJob) -> None:
        self.read.append(raw.req_id)
        raw.description_html = next(r.description_html for r in self.roles if r.req_id == raw.req_id)


@pytest.mark.asyncio
async def test_a_role_its_listing_gives_no_text_is_read_on_its_own_page(monkeypatch):
    """Only the roles kept cost a request each, and no more than the cap."""
    roles = [_raw(title="Office Manager", text=OTHERS, req="sr-0")] + [
        _raw(req=f"sr-{n}") for n in range(1, moved_roles.MAX_HYDRATED + 6)
    ]
    source = _TextlessListing(roles)
    monkeypatch.setattr(board_relocate, "build_adapter", lambda *a, **kw: source)
    found = MovedBoard("smartrecruiters", "brightfield", None, None, 0, "name")

    kept = await moved_roles.read_board_roles("brightfield", found, _wanted)

    assert len(kept) == len(roles) - 1, "every role with the title is kept"
    assert "sr-0" not in source.read, "a role not kept is never read on its own page"
    assert len(source.read) == moved_roles.MAX_HYDRATED
    read = [raw for raw in kept if raw.req_id in source.read]
    assert all(signature_jaccard(board_role(raw).description_text, THEIRS) > 0.95 for raw in read)
    assert all(board_role(raw) is None for raw in kept if raw.req_id not in source.read)
