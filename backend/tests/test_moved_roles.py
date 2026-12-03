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
from tracker.config import get_settings
from tracker.enrich.enricher import annotate
from tracker.lineage.content_diff import signature_jaccard
from tracker.schema import RawJob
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


async def _brightfield(db_session) -> None:
    """A three-role company whose page has listed nothing for four days, its
    roles still open as RoleBand last read them."""
    binding_id = await _company(db_session, "brightfield", display="Brightfield", token="brightfield",
                                titles=SMALL, adapter="workable")
    await _empty_for(db_session, "brightfield", binding_id, days=4)
    annotation = annotate(_raw())
    dim = get_settings().embedding_dim
    db_session.add(make_job(
        "wk-1", company="brightfield", title=TITLE, locations=[PLACE],
        location_groups=list(annotation.location_groups), family=annotation.family,
        level_band=annotation.band.value, description_text=THEIRS, embedding=list(_unit(1.0, dim)),
        first_seen=NOW - timedelta(days=60), last_seen=NOW - timedelta(days=5),
    ))
    await db_session.commit()


def _new_board(monkeypatch, roles: list[RawJob] | None, *, cosine: float = 0.97, model: bool = True) -> None:
    """The found board lists `roles` (None: it cannot be read); the model
    places each at `cosine` to the held role."""
    async def read(slug, found):
        return roles

    def embed(texts):
        if not model:
            raise ModelNotReady("weights not provisioned")
        return [list(_unit(cosine, get_settings().embedding_dim)) for _ in texts]

    monkeypatch.setattr(moved_roles, "read_board_roles", read)
    monkeypatch.setattr(moved_roles, "embed_texts", embed)


@pytest.mark.asyncio
async def test_a_small_company_whose_role_is_on_its_new_board_moves(db_session, monkeypatch):
    await _brightfield(db_session)
    _new_board(monkeypatch, [_raw(), _raw(title="Office Manager", text=OTHERS, req="as-2")])

    # Under its name on Ashby: its three titles, too few to move by count.
    async with _internet({"brightfield": SMALL}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == ["brightfield -> ashby:brightfield"]
    assert await _board(db_session, "brightfield") == ("ashby", "brightfield")
    assert await _searched(db_session) == {}


@pytest.mark.parametrize(("roles", "model"), [
    ([_raw(text=OTHERS)], True),
    (None, True),
    ([_raw()], False),
], ids=["namesake-same-titles-own-words", "board-unreadable", "model-not-ready"])
@pytest.mark.asyncio
async def test_without_its_own_role_the_small_company_stays(db_session, monkeypatch, roles, model):
    await _brightfield(db_session)
    _new_board(monkeypatch, roles, model=model)

    async with _internet({"brightfield": SMALL}) as client:
        summary = await follow_moved_boards(db_session, now=NOW, client=client)

    assert summary["moved"] == [] and summary["suggested"] == ["brightfield"]
    assert await _board(db_session, "brightfield") == ("workable", "brightfield")
