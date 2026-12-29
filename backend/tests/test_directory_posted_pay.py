"""Our dataset keeps the stated ranges of directory companies, not only named ones.

A directory company has no ladder of its own: its posted range prices a level only
where the title states one the generic ladder reads, and from there it reaches the
built-in estimate like any named company's. A slug in neither list is never kept.
"""

from __future__ import annotations

import csv
import io
import shutil
from datetime import UTC, datetime

import pytest

from scripts import build_posted_pay
from tracker.comp_providers.base import CompContext
from tracker.company_directory import directory
from tracker.company_discovery import named_companies, posted_pay_companies
from tracker.db.models import Job
from tracker.enrich import level_pay
from tracker.enrich.builtin_pay import BuiltinPayProvider, build_rows, index_rows
from tracker.levels import atlas
from tracker.levels.pay import bonus_ratio_for
from tracker.pay_store.posted_pay import build
from tracker.platform import datasets
from tracker.schema import LevelBand

SWE = "software_engineering"
#: Directory companies with live boards in the shipped directory, none of them named.
DIRECTORY = ("verkada", "relativity-space")


def test_the_directory_companies_used_here_are_in_the_directory_and_not_named():
    for slug in DIRECTORY:
        assert slug in directory() and slug not in named_companies()


def test_posted_pay_covers_every_named_and_directory_company_and_nothing_else():
    covered = posted_pay_companies()
    assert named_companies() <= covered
    assert set(directory()) <= covered
    assert covered == named_companies() | set(directory())
    assert "no-such-company-anywhere" not in covered


def _job(req: str, company: str, title: str, low: int | None, high: int | None) -> Job:
    stated = low is not None
    return Job(company=company, req_id=req, dedupe_key=f"{company}:{req}", title=title,
               url=f"https://boards.example.test/{company}/{req}", level_band="senior", level_basis="generic",
               family=SWE, location_groups=["silicon_valley"], locations=["Hawthorne, CA, USA"], status="open",
               disclosed_base_min=low, disclosed_base_max=high,
               disclosed_currency="USD" if stated else None, disclosed_pay_basis="base" if stated else None,
               disclosed_pay_period="year" if stated else None, first_seen=datetime(2026, 11, 1, tzinfo=UTC))


@pytest.mark.asyncio
async def test_the_build_reads_a_directory_companys_stored_range_and_drops_an_unknown_slug(
        scratch_scope, db_session):
    db_session.add_all([
        _job("s1", "verkada", "Senior Software Engineer", 180_000, 230_000),
        _job("g1", "google", "Senior Software Engineer", 190_000, 260_000),
        _job("x1", "no-such-company-anywhere", "Senior Software Engineer", 150_000, 200_000),
        _job("s2", "verkada", "Senior Software Engineer, Platform", None, None),
    ])
    await db_session.commit()

    postings = await build_posted_pay._postings()
    built = build(postings, posted_pay_companies(), "2026-12-19")

    assert {r["company"] for r in built.rows} == {"verkada", "google"}
    assert built.dropped == {"company not covered": 1}
    verkada = next(r for r in built.rows if r["company"] == "verkada")
    assert (verkada["title"], verkada["base_min"], verkada["base_max"], verkada["n"]) == (
        "Senior Software Engineer", 180_000, 230_000, 1)
    # The named scope alone, as the build read before, would keep google only.
    assert {r["company"] for r in build(postings, named_companies(), "2026-12-19").rows} == {"google"}


def _grades(rows: list[dict]) -> list:
    text = atlas.posted_pay_text(rows)
    return level_pay.posted_title_grades(list(csv.DictReader(io.StringIO(text))))


def _posting(company: str, title: str, low: int = 180_000, high: int = 230_000, id: int = 1) -> dict:
    return {"id": id, "company": company, "title": title, "department": None, "team": None,
            "raw_level": None, "location_groups": ["silicon_valley"], "disclosed_currency": "USD",
            "disclosed_pay_basis": "base", "disclosed_pay_period": "year",
            "disclosed_base_min": low, "disclosed_base_max": high,
            "first_posted_at": None, "posted_at": None, "first_seen": datetime(2026, 11, 1, tzinfo=UTC)}


def test_a_directory_title_that_states_a_level_prices_it_on_the_generic_ladder():
    rows = build([_posting("verkada", "Senior Software Engineer")], posted_pay_companies(), "2026-12-19").rows
    grades = _grades(rows)
    assert [(g.company, g.family, g.band) for g in grades] == [("verkada", SWE, LevelBand.SENIOR)]


@pytest.mark.parametrize("title", [
    "Software Engineer",  # no level in the title
    "Senior / Staff Software Engineer",  # two levels
    "Lead Software Engineer",  # a role word, not a rung
])
def test_a_directory_title_that_states_no_single_level_prices_nothing(title):
    rows = build([_posting("relativity-space", title)], posted_pay_companies(), "2026-12-19").rows
    assert len(rows) == 1  # kept as evidence with its title
    assert _grades(rows) == []


@pytest.fixture
def atlas_copy(tmp_path):
    """The pinned atlas, copied so a test can add rows; the app reads it while the
    fixture lasts and its own copy again afterwards."""
    copy = tmp_path / "atlas"
    shutil.copytree(datasets.folder("atlas"), copy)
    level_pay.level_bases.cache_clear()
    with datasets.reading("atlas", copy):
        yield copy
    level_pay.level_bases.cache_clear()


def _add_posted(copy, rows: list[dict]) -> None:
    current = atlas.read_rows(atlas.POSTED_PAY)
    (copy / atlas.POSTED_PAY.file).write_text(atlas.posted_pay_text([*current, *rows]), encoding="utf-8")
    level_pay.level_bases.cache_clear()


def _unpriced_directory_company() -> str:
    """One the data holds no pay and no bonus policy for. Which companies those are changes
    with every data commit."""
    priced = {company for company, _, _ in level_pay.level_bases()}
    posted = {row["company"] for row in atlas.read_rows(atlas.POSTED_PAY)}
    unpriced = set(directory()) - named_companies() - priced - posted
    return min(slug for slug in unpriced if bonus_ratio_for(slug, LevelBand.SENIOR) is None)


@pytest.mark.asyncio
async def test_a_directory_company_gets_an_estimate_and_named_figures_do_not_move(atlas_copy):
    before = level_pay.level_bases()
    company = _unpriced_directory_company()
    provider = BuiltinPayProvider(index_rows(build_rows()))
    ctx = CompContext(company=company, band=LevelBand.SENIOR, family=SWE, location_group=None,
                      country="US", title="Senior Software Engineer")
    assert await provider.lookup(ctx) is None

    postings = [_posting(company, "Senior Software Engineer", 180_000, 230_000, id=1),
                _posting(company, "Senior Software Engineer, Avionics", 200_000, 250_000, id=2)]
    _add_posted(atlas_copy, build(postings, posted_pay_companies(), "2026-12-19").rows)

    after = level_pay.level_bases()
    found = after[(company, SWE, LevelBand.SENIOR)]
    assert found.posted is not None and found.filed is None
    assert (found.posted.base_min, found.posted.base_max, found.posted.ranges) == (180_000, 230_000, 2)
    assert {k: v for k, v in after.items() if k[0] != company} == before

    est = await BuiltinPayProvider(index_rows(build_rows())).lookup(ctx)
    assert est is not None and est.component == "base"
    assert est.base_median == found.base
    # No company policy states its bonus, so the estimate names a base and no total.
    assert est.median is None
