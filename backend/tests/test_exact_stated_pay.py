"""Stated pay is exact to the cent, from the posting's words to every reader.

A rate loses real money when its cents go: $30.91 an hour kept as $30 is $1,900
less over a full-time year, and a rate usually comes with no yearly figure that
would give the loss away. Whole amounts are the control throughout: they read,
store, print and fingerprint as the integers they are.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, select, text, update

from tests.factories import make_job
from tracker.agents.operations.search import stated_pay
from tracker.analytics.comp_package import build_job_package
from tracker.api.schemas.jobs import CompRange, PostedBase
from tracker.api.serializers.jobs import disclosed_comp, posted_base
from tracker.connectors.detail.amazon import AmazonDetailConnector
from tracker.connectors.detail.ashby import AshbyDetailConnector
from tracker.db.models import Job
from tracker.db.pay_band import apply_band
from tracker.db.queries.jobs import base_pay
from tracker.intelligence_runtime.disclosed_comp import correct_pay_periods
from tracker.levels.pay_grades import PAY_GRADES, grade_for_pay
from tracker.lineage import detect
from tracker.notifications import classify_event
from tracker.pay_disclosure import extract_grounded_band
from tracker.pay_numbers import as_quoted, exact, explicit_amount, per_year
from tracker.schema import (
    AccessSurface,
    CompComponent,
    CompensationFacts,
    CompTier,
    RetrievalState,
    SourceJobFacts,
)
from tracker.workflows.posting_pages import page_band

READ = datetime(2026, 9, 1, tzinfo=UTC)
HOURLY = "Pay Transparency: the pay range for this role is $30.91 - $54.18 per hour."
MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "b3e7d5a9c1f4_exact_stated_pay.py"


# --- the amount


@pytest.mark.parametrize(("raw", "suffix", "amount"), [
    ("30.91", None, 30.91), ("18.5", None, 18.5), ("1,234.56", None, 1234.56),
    ("22.4038", None, 22.4),  # past the cent, no employer pays it
    ("150,000.00", None, 150_000), ("104.800", None, 104_800),
    ("64.1", "k", 64_100), ("2.01", "M", 2_010_000),  # 64,099 and 2,009,999 from a binary product
])
def test_an_amount_is_what_the_posting_wrote(raw, suffix, amount):
    read = explicit_amount(raw, suffix)
    assert read == amount and type(read) is type(amount)


def test_no_amount_in_thousands_loses_a_dollar():
    assert [k for k in range(200, 9_000) if explicit_amount(f"{k / 10}", "k") != k * 100] == []


def test_a_full_time_year_is_the_exact_product():
    off = [
        cents for cents in range(700, 100_000)
        if abs(per_year(exact(Decimal(cents) / 100), 2_080) - Decimal(cents) * 2_080 / 100) > Decimal("0.5")
    ]
    assert off == []


# --- the readers of a posting


def test_the_text_reader_keeps_the_cents():
    band = extract_grounded_band(HOURLY, HOURLY)
    assert (band.base_min, band.base_max, band.pay_period.value) == (30.91, 54.18, "hour")


def test_a_structured_field_keeps_the_cents_and_says_them():
    payload = {"compensation": {"summaryComponents": [{
        "compensationType": "Salary", "minValue": 45.5, "maxValue": 60, "currencyCode": "USD", "interval": "1 HOUR",
    }]}}
    band = AshbyDetailConnector().parse_payload(payload).source_disclosed_comp
    assert (band.base_min, band.base_max) == (45.5, 60)
    assert "$45.50 - $60" in band.source_snippet


def test_amazon_s_listed_range_keeps_the_cents():
    payload = {
        "description": "Lead the team.", "basic_qualifications": "- 10 years",
        "preferred_qualifications": (
            "- More years\n\nThe base salary range for this position is listed below. It depends on location.\n\n"
            "USA, WA, Seattle - 129,300.50 - 223,600.00 USD annually"
        ),
    }
    band = AmazonDetailConnector().parse_payload(payload, payload["description"]).source_disclosed_comp
    assert (band.base_min, band.base_max) == (129_300.5, 223_600)


# --- the column


async def _add(db_session, key: str, low, high, **fields) -> Job:
    job = make_job(key, structured_at=READ, **{
        "disclosed_base_min": low, "disclosed_base_max": high, "disclosed_currency": "USD",
        "disclosed_pay_period": "hour", "disclosed_pay_basis": "base", "disclosed_source": "text", **fields,
    })
    db_session.add(job)
    await db_session.commit()
    await db_session.refresh(job)
    return job


@pytest.mark.asyncio
async def test_an_amount_comes_back_as_it_was_stored(db_session):
    rate = await _add(db_session, "rate", 30.91, 54.18)
    salary = await _add(db_session, "salary", 150_000, 200_000, disclosed_pay_period="year")
    assert (rate.disclosed_base_min, rate.disclosed_base_max) == (30.91, 54.18)
    assert (salary.disclosed_base_min, type(salary.disclosed_base_min)) == (150_000, int)
    assert await db_session.scalar(select(Job.req_id).where(Job.disclosed_base_min == 30.91)) == "rate"


@pytest.mark.asyncio
async def test_a_foreign_salary_is_still_sized_by_its_small_exchange_rate(db_session):
    """A yen is worth less than a cent: bound as an amount, its rate would be
    zero or a cent, and the band would fit no yearly size."""
    await _add(db_session, "tokyo", 12_000_000, 15_000_000, disclosed_currency="JPY", disclosed_pay_period="year")
    await _add(db_session, "austin", 150_000.5, 200_000, disclosed_pay_period="year")
    shown = dict((await db_session.execute(select(Job.req_id, base_pay()))).tuples().all())
    # Shown in yen, so it compares with nothing: never with the estimate instead.
    assert shown == {"tokyo": None, "austin": 150_000.5}
    dollars = Job.disclosed_base_min * 0.0067
    assert round(await db_session.scalar(select(dollars).where(Job.req_id == "tokyo"))) == 80_400


@pytest.mark.asyncio
async def test_the_migration_changes_no_stored_amount_and_going_back_only_drops_cents(db_session):
    await _add(db_session, "rate", 30.91, 54.18)
    await _add(db_session, "salary", 150_000, None, disclosed_pay_period="year")
    spec = importlib.util.spec_from_file_location("exact_stated_pay", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    async def run(step: str) -> list[tuple[str, str | None, str | None]]:
        def apply(connection) -> None:
            with Operations.context(MigrationContext.configure(connection)):
                getattr(module, step)()

        await (await db_session.connection()).run_sync(apply)
        return [tuple(row) for row in await db_session.execute(text(
            "SELECT req_id, disclosed_base_min::text, disclosed_base_max::text FROM jobs ORDER BY req_id"
        ))]

    try:
        assert await run("downgrade") == [("rate", "30", "54"), ("salary", "150000", None)]
        assert await run("upgrade") == [("rate", "30.00", "54.00"), ("salary", "150000.00", None)]
    finally:
        await db_session.rollback()


@pytest.mark.asyncio
async def test_a_whole_amount_fingerprints_as_it_did_before_it_could_hold_cents(db_session):
    """The key names every input of the lineage check, so a new spelling of the
    same amount would send every posting through it again."""
    job = await _add(db_session, "salary", 150_000, 200_000, disclosed_pay_period="year")
    spelled = await db_session.scalar(
        select(func.concat(func.trim_scale(Job.disclosed_base_min), "|", func.trim_scale(Job.disclosed_base_max)))
    )
    assert spelled == "150000|200000"
    before = await db_session.scalar(select(detect.lineage_input_key()).where(Job.id == job.id))
    await db_session.execute(update(Job).values(disclosed_base_min=150_000.01))
    assert await db_session.scalar(select(detect.lineage_input_key()).where(Job.id == job.id)) != before


# --- the bands stored before


@pytest.mark.parametrize(("stored", "quote", "restored"), [
    ((30, 54), "USA, OR, Boardman - 30.91 - 54.18 USD hourly", [30.91, 54.18]),
    ((27, 48), "Canton - 27.00 - 48.00 USD hourly, Boardman - 27.98 - 48.99 USD hourly", [27, 48]),  # stated whole
    ((30, 54), "$30.25 - $54.00 in Ohio, $30.75 - $54.00 in Texas", [30, 54]),  # which one is not known
    ((64_099, 80_000), "$64.1K - $80K per year", [64_100, 80_000]),
    ((90_000, 110_000), "$180,000 - $220,000 per 2 years", [90_000, 110_000]),
    ((150_000, None), None, [150_000, None]),
])
def test_a_cut_band_reads_as_its_quote_only_where_the_quote_leaves_no_doubt(stored, quote, restored):
    assert as_quoted(stored, quote) == restored


PAGE_FACTS = SourceJobFacts(
    provider="greenhouse", access_surface=AccessSurface.PUBLIC_API, tenant_identity="acme", posting_id="1",
    compensation=CompensationFacts(state=RetrievalState.PRESENT, tiers=[CompTier(title="Base Pay", components=[
        CompComponent(type="pay", min=15.65, max=22.0, currency="USD", interval="hour"),
    ])]),
).as_dict()


@pytest.mark.asyncio
async def test_the_pass_restores_stored_cents_once_and_leaves_every_other_band(db_session):
    await _add(db_session, "text", 30, 54, disclosed_snippet=HOURLY)
    await _add(db_session, "connector", 97_431, 120_000, disclosed_snippet="$97,431.35 - $120,000.00",
               disclosed_pay_period="year", disclosed_source="connector")
    await _add(db_session, "page", 15, 22, disclosed_source="page", source_facts=PAGE_FACTS)
    await _add(db_session, "moved", 18, 25, disclosed_source="page", source_facts=PAGE_FACTS)
    await _add(db_session, "whole", 45, 60, disclosed_snippet="$45 - $60 per hour")

    first = await correct_pay_periods(db_session, page_band)
    await db_session.commit()
    assert first == {"candidates": 3, "relabelled": 0, "amounts_fixed": 3, "kept": 0}
    db_session.expire_all()
    rows = {job.req_id: job for job in await db_session.scalars(select(Job))}
    assert {key: (job.disclosed_base_min, job.disclosed_base_max) for key, job in rows.items()} == {
        "text": (30.91, 54.18), "connector": (97_431.35, 120_000), "page": (15.65, 22),
        "moved": (18, 25), "whole": (45, 60),
    }
    assert {key: job.disclosed_source for key, job in rows.items()}["connector"] == "connector"
    assert (await correct_pay_periods(db_session, page_band))["candidates"] == 0


# --- history and notices


def _write(low, high, quote: str, *, over: tuple | None, over_quote: str | None = None):
    job = make_job("role", disclosed_source="connector" if over else None)
    if over:
        job.disclosed_base_min, job.disclosed_base_max = over
        job.disclosed_snippet, job.disclosed_currency, job.disclosed_pay_period = over_quote, "USD", "hour"
    return apply_band(
        job,
        {"disclosed_base_min": low, "disclosed_base_max": high, "disclosed_currency": "USD",
         "disclosed_pay_period": "hour", "disclosed_pay_basis": "base", "disclosed_snippet": quote},
        source="connector", version="v", now=READ, place_key="",
    )


def test_a_band_that_only_regains_its_cents_has_not_moved():
    change = _write(30.91, 54.18, "$30.91 - $54.18", over=(30, 54), over_quote="$30.91 - $54.18")
    assert not change.moved


def test_a_raise_of_cents_moves_the_band_and_is_told():
    change = _write(18.75, 22.75, "$18.75 - $22.75", over=(18.25, 22.25), over_quote="$18.25 - $22.25")
    assert change.moved
    detail = json.loads(json.dumps({"disclosed_base": change.event_detail()}))
    notice = classify_event("changed", detail, make_job("role", title="Technician"), True)
    assert notice.category == "comp_up"
    assert "$18.25-$22.25" in notice.body and "$18.75-$22.75" in notice.body


def test_a_raise_from_a_cut_band_is_told_from_the_amount_the_employer_stated():
    change = _write(32.5, 55, "$32.50 - $55", over=(30, 54), over_quote="$30.91 - $54.18")
    assert change.moved
    assert change.event_detail()["from"] | {"currency": None, "period": None} == {
        "min": 30.91, "max": 54.18, "currency": None, "period": None,
    }


def test_a_salary_that_moves_by_cents_rings_no_bell():
    side = {"max": None, "currency": "USD", "period": "year"}
    detail = {"disclosed_base": {"from": {"min": 97_431, **side}, "to": {"min": 97_431.35, **side}}}
    assert classify_event("changed", detail, make_job("role", total_days_open=1), True).category not in ("comp_up", "comp_down")


# --- what is shown


def test_every_answer_carries_the_cents_as_plain_numbers():
    job = make_job(
        "rate", structured_at=READ, disclosed_base_min=30.91, disclosed_base_max=54, disclosed_currency="USD",
        disclosed_pay_period="hour", disclosed_pay_basis="base", disclosed_source="text",
    )
    assert json.loads(PostedBase(**posted_base(job)).model_dump_json())["min"] == 30.91
    # A whole end stays an integer on the wire, never 54.0.
    assert '"max":54,' in PostedBase(**posted_base(job)).model_dump_json()
    assert stated_pay(job) == "30.91-54 USD/hour base"
    package = build_job_package(
        company="amazon", band="senior", family="data_center", comp_low=None, comp_median=None, comp_high=None,
        comp_provenance=None, disclosed=disclosed_comp(job), baselines={},
    )
    assert package["stated"] == {"low": 30.91, "high": 54}
    assert package["yearly_base"] == {"low": 64_293, "high": 112_320}
    assert CompRange(**package["stated"]).low == 30.91


def test_a_salary_with_cents_still_names_its_measured_grade():
    """The measured ranges are kept in whole units; the cents name no other grade."""
    grade = PAY_GRADES[0]
    exact_range = (grade.base_min + 0.35, grade.base_max + 0.4)
    assert grade_for_pay(grade.company, grade.family, *exact_range, grade.year) == grade_for_pay(
        grade.company, grade.family, grade.base_min, grade.base_max, grade.year,
    )
