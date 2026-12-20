"""An estimate prices a role by its own family, and says when it borrows.

The seed on a rung (`comp_providers.static`) is the reference family's figure.
A designer or a recruiter at a company whose dataset has a row for their own
family reads that row; a family with none reads the seed, labelled borrowed
(`cross_family`) as a borrowed stored row is. Borrowing is a label, never a
multiplier. An engineer is the control: the seed is its own family's figure,
unchanged and unlabelled.
"""

from __future__ import annotations

from functools import cache
from types import SimpleNamespace

import pytest

from tracker.analytics.comp_package import pay_level_index
from tracker.comp_providers.base import CompContext, stamped_family
from tracker.comp_providers.static import StaticCompProvider
from tracker.comp_providers.table import ReferenceTableProvider
from tracker.config import get_settings
from tracker.db.models import Job
from tracker.enrich.builtin_pay import BuiltinPayProvider, BuiltinPayRow, build_rows, index_rows
from tracker.enrich.comp import OURS, CompResolver
from tracker.enrich.enricher import annotate, build_enriched
from tracker.levels.pay import level_label, seed_range
from tracker.plugins import reestimate as reestimate_module
from tracker.plugins.reestimate import SourceInputs, reestimate
from tracker.schema import LevelBand, RawJob
from tracker.taxonomy.comp_families import REFERENCE_FAMILY

SENIOR = LevelBand.SENIOR
DESIGN = "design_ux"
RECRUITING = "people_recruiting"
TITLES = {
    REFERENCE_FAMILY: "Senior Software Engineer",
    DESIGN: "Senior Product Designer",
    RECRUITING: "Senior Technical Recruiter",
}
#: Planted so a figure read from the wrong row shows in the answer.
DESIGN_BASE = 123_456
BORROWED_LABEL = f"(built-in estimate, {REFERENCE_FAMILY})"


@cache
def _dataset():
    """Our dataset's rows, as a re-estimate reads them while built-in pay is on."""
    return index_rows(build_rows())


def _only_design():
    return index_rows([BuiltinPayRow("google", DESIGN, SENIOR.value, "base", DESIGN_BASE)])


def _ours(builtin) -> CompResolver:
    """Our resolver as a re-estimate builds it, with no stored rows: the state of
    a company no refresh has priced."""
    return SourceInputs(source=OURS, fingerprint="test", rows=[], builtin_pay=builtin).resolver()


async def _enriched(family: str, builtin):
    raw = RawJob(company="google", req_id=family, title=TITLES[family],
                 url=f"https://careers.example.test/{family}", locations=["Mountain View, CA, USA"])
    ann = annotate(raw)
    assert (ann.family, ann.band) == (family, SENIOR)
    return await build_enriched(raw, ann, _ours(builtin))


def _ctx(family: str | None) -> CompContext:
    return CompContext(company="google", band=SENIOR, family=family, location_group=None, country="US",
                       title="any title")


@pytest.mark.asyncio
@pytest.mark.parametrize("family", [DESIGN, RECRUITING])
async def test_a_role_whose_family_has_a_row_shows_that_familys_figure(family):
    """Google's dataset prices design and recruiting at Senior. The engineering
    rung's total answers too, borrowed, and is kept as a source, never the headline."""
    own = _dataset()[("google", family, SENIOR.value)]["base"].value
    _, seed, _ = seed_range("google", SENIOR)
    job = await _enriched(family, _dataset())
    assert (job.comp_component, job.comp_base_median, job.comp_median) == ("base", own, None)
    assert job.comp_provenance == "RoleBand estimated base"
    borrowed = [s for s in job.comp_sources if s["provider"] == "static"]
    assert [(s["median"], s["source"].endswith(BORROWED_LABEL)) for s in borrowed] == [(seed, True)]


@pytest.mark.asyncio
async def test_control_an_engineer_keeps_the_seed_total_unlabelled():
    low, median, high = seed_range("google", SENIOR)
    job = await _enriched(REFERENCE_FAMILY, _dataset())
    assert (job.comp_component, job.comp_low, job.comp_median, job.comp_high) == ("total", low, median, high)
    assert job.comp_provenance == f"Google {level_label('google', SENIOR)} (built-in estimate)"


@pytest.mark.asyncio
async def test_a_family_with_no_row_of_its_own_reads_the_seed_labelled_borrowed():
    low, median, high = seed_range("google", SENIOR)
    recruiter = await _enriched(RECRUITING, _only_design())
    assert (recruiter.comp_low, recruiter.comp_median, recruiter.comp_high) == (low, median, high)
    assert recruiter.comp_provenance.endswith(BORROWED_LABEL)
    designer = await _enriched(DESIGN, _only_design())
    assert (designer.comp_median, designer.comp_base_median) == (None, DESIGN_BASE)


@pytest.mark.asyncio
async def test_the_seed_names_its_family_and_borrowing_never_moves_the_figure():
    seed = StaticCompProvider()
    own, design, unknown = [await seed.lookup(_ctx(f)) for f in (REFERENCE_FAMILY, DESIGN, None)]
    assert own.detail["family"] == design.detail["family"] == unknown.detail["family"] == REFERENCE_FAMILY
    assert (own.borrowed, design.borrowed, unknown.borrowed) == (False, True, True)
    assert {(e.low, e.median, e.high) for e in (own, design, unknown)} == {seed_range("google", SENIOR)}


@pytest.mark.asyncio
@pytest.mark.parametrize("family", [REFERENCE_FAMILY, DESIGN, None])
async def test_the_family_a_provenance_names_is_read_back_and_marks_a_borrowed_figure(family):
    """A stored estimate keeps only the provenance, so the family it names is
    the one record of borrowing an offer's comparison reads."""
    stored = ReferenceTableProvider(pay_level_index([SimpleNamespace(
        company_slug="google", family=REFERENCE_FAMILY, band=SENIOR.value, level_label="L5", base_amount=250_000,
        tc_median=900_001, currency="USD", provider="example", as_of=None, country="US",
    )]))
    for provider in (stored, StaticCompProvider()):
        answer = await provider.lookup(_ctx(family))
        named = stamped_family(answer.source)
        assert answer.borrowed == (named is not None and named != family)
        # The seed answering its own family is the one answer that names none.
        assert named == (None if provider is not stored and family == REFERENCE_FAMILY else REFERENCE_FAMILY)


def test_a_provenance_naming_no_family_reads_as_none():
    for provenance in (None, "", "measured", "Google L5 (built-in estimate)", "Google L5 (not_a_family)", "Google (L5"):
        assert stamped_family(provenance) is None


@pytest.mark.asyncio
async def test_a_familys_own_base_leads_a_borrowed_total_from_any_tier():
    """A stored reference-family row answers a designer borrowed; the dataset's
    design base leads it, whatever the order. With no own-family answer the
    borrowed total still leads, and an answer of the same standing still yields
    to a total."""
    stored = ReferenceTableProvider(pay_level_index([SimpleNamespace(
        company_slug="google", family=REFERENCE_FAMILY, band=SENIOR.value, level_label="L5", base_amount=250_000,
        tc_median=900_001, currency="USD", provider="example", as_of=None, country="US",
    )]))
    design = BuiltinPayProvider(_only_design())
    for providers in ([stored, design], [design, stored]):
        primary, sources = await CompResolver(providers).resolve(_ctx(DESIGN))
        assert (primary.median, primary.base_median, primary.borrowed) == (None, DESIGN_BASE, False)
        assert len(sources) == 2
    alone, _ = await CompResolver([stored]).resolve(_ctx(DESIGN))
    assert (alone.median, alone.borrowed) == (900_001, True)
    unknown, _ = await CompResolver([design, stored, StaticCompProvider()]).resolve(_ctx(None))
    assert (unknown.median, unknown.borrowed) == (900_001, True)


@pytest.mark.asyncio
async def test_job_detail_shows_each_family_its_own_figure_or_a_borrowed_label(api_client, db_session, monkeypatch):
    """Through a re-estimate and `GET /api/jobs/{id}`, as a person reads it."""
    monkeypatch.setenv("ROLEBAND_BUILTIN_PAY", "true")
    get_settings.cache_clear()
    rows = [BuiltinPayRow("google", DESIGN, SENIOR.value, "base", DESIGN_BASE)]
    monkeypatch.setattr(reestimate_module, "cached_rows", lambda: rows)
    try:
        jobs = {
            family: Job(company="google", req_id=family, dedupe_key=f"google:{family}", title=title,
                        url=f"https://careers.example.test/{family}", level_band=SENIOR.value, family=family,
                        location_groups=["silicon_valley"], locations=["Mountain View, CA, USA"])
            for family, title in TITLES.items()
        }
        db_session.add_all(jobs.values())
        await db_session.commit()
        assert (await reestimate(db_session)).applied
        shown = {
            family: (await api_client.get(f"/api/jobs/{job.id}")).json() for family, job in jobs.items()
        }
    finally:
        get_settings.cache_clear()
    _, seed, _ = seed_range("google", SENIOR)
    design, recruiting, engineering = shown[DESIGN], shown[RECRUITING], shown[REFERENCE_FAMILY]
    assert (design["comp_median"], design["comp_base_median"]) == (None, DESIGN_BASE)
    assert recruiting["comp_median"] == seed and recruiting["comp_provenance"].endswith(BORROWED_LABEL)
    assert engineering["comp_median"] == seed
    assert engineering["comp_provenance"] == f"Google {level_label('google', SENIOR)} (built-in estimate)"
