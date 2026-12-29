"""A board's salary field holds base pay unless the employer's words say more."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from scripts.bench_level_bands import base_pay_postings
from tracker.connectors.detail import structure_job_detail
from tracker.connectors.detail.ashby import AshbyDetailConnector
from tracker.connectors.detail.openai import OpenAIDetailConnector
from tracker.connectors.listing.ashby import _tiers
from tracker.connectors.listing.base import SchemaDriftDetector
from tracker.db.models import Job
from tracker.db.repo import _apply_fields
from tracker.pay_disclosure import derive_pay_basis, names_on_target_earnings
from tracker.pay_store.posted_pay import build
from tracker.schema import EnrichedJob, LevelBand, LevelConfidence, RawJob


def _tier(label="", low=250_000, high=300_000, title=None, note=None) -> dict:
    amount = f"${low // 1000}K – ${high // 1000}K"
    return {
        "title": title, "additionalInformation": note, "tierSummary": f"{label} {amount} • Offers Equity".strip(),
        "components": [
            {"summary": "Offers Equity", "compensationType": "EquityPercentage", "interval": "NONE",
             "currencyCode": None, "minValue": None, "maxValue": None},
            {"summary": f"{label} {amount}".strip(), "compensationType": "Salary", "interval": "1 YEAR",
             "currencyCode": "USD", "minValue": low, "maxValue": high},
        ],
    }


def _payload(*tiers: dict, text: str = "Sell our product.") -> dict:
    """The board's shape: its summary spans the tiers and drops every label."""
    amounts = [c for t in tiers for c in t["components"] if c["compensationType"] == "Salary"]
    low, high = min(c["minValue"] for c in amounts), max(c["maxValue"] for c in amounts)
    return {
        "descriptionHtml": f"<h3>About the role</h3><p>{text}</p>",
        "shouldDisplayCompensationOnJobPostings": True,
        "compensation": {
            "compensationTierSummary": f"${low // 1000}K – ${high // 1000}K • Offers Equity",
            "scrapeableCompensationSalarySummary": f"${low // 1000}K - ${high // 1000}K",
            "compensationTiers": list(tiers),
            "summaryComponents": [{"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "USD",
                                   "minValue": low, "maxValue": high}],
        },
    }


def _band(payload, connector=AshbyDetailConnector):
    return connector().parse_payload(payload).source_disclosed_comp


@pytest.mark.parametrize("tier", [
    _tier("On-Target Earnings"),
    _tier("OTE"),
    _tier("On Target Earnings (Base + Variable)"),
    _tier("NYC OTE Salary Range"),
    _tier(title="OTE"),
    _tier(title="Ranges are in OTE"),
    _tier(note="(50/50 split)"),
    _tier(note="OTE 80/20"),
    _tier(note="$250K - $300K OTE"),
    _tier(note="60:40 base to variable split"),
])
def test_an_amount_the_employer_calls_on_target_is_total_pay_and_its_quote_says_so(tier):
    result = AshbyDetailConnector().parse_payload(_payload(tier))
    band = result.source_disclosed_comp
    assert (band.base_min, band.base_max, band.pay_basis) == (250_000, 300_000, "total")
    assert band.source_snippet == "On-target earnings: $250K - $300K USD per year"
    # Job detail and the offer tools ask the stored text what a total is.
    assert names_on_target_earnings(result.sections[-1].content, [250_000, 300_000])


@pytest.mark.parametrize("tier", [
    _tier(),
    _tier("Base Salary"),
    _tier("Estimated Base Salary", note="OTE $500K - $600K"),
    _tier("Target Base Salary", note="50/50 split"),
    _tier("Base salary range (excluding commission)"),
    _tier("Base salary range (not OTE)"),
    _tier(note="Signing bonus: 50/50 split between cash and stock"),
    _tier(note="OTE: $500,000–$600,000"),
    _tier(note="50% OTE bonus"),
    _tier(note="Commission paid quarterly and uncapped"),
    _tier(title="San Francisco"),
])
def test_an_amount_beside_other_pay_stays_base(tier):
    band = _band(_payload(tier))
    assert band.pay_basis == "base"
    assert band.source_snippet == "$250K - $300K USD per year"


def test_total_pay_the_employer_never_calls_on_target_is_not_quoted_as_such():
    band = _band(_payload(_tier("Total compensation range")))
    assert (band.pay_basis, band.source_snippet) == ("total", "Total compensation: $250K - $300K USD per year")


@pytest.mark.parametrize("label", ["Total Cash", "Base + commission"])
def test_an_amount_that_adds_something_unsaid_is_unclear(label):
    assert _band(_payload(_tier(label))).pay_basis == "unclear"


def test_a_band_drawn_from_base_and_on_target_tiers_is_unclear():
    base, target = _tier(low=100_000, high=135_000, title="Base Pay"), _tier(low=200_000, high=240_000, title="OTE")
    band = _band(_payload(base, target))
    assert (band.base_min, band.base_max, band.pay_basis) == (100_000, 240_000, "unclear")
    assert _band(_payload(target, _tier("OTE", 210_000, 260_000))).pay_basis == "total"


@pytest.mark.parametrize("text,basis", [
    ("The OTE for this role is $250,000 - $300,000.", "total"),
    ("Pay: $125k base salary with $250,000 - $300,000 OTE.", "total"),
    ("Base $250,000-$300,000, OTE $500,000-$600,000.", "base"),
    ("The base salary range for this role is $250,000 to $300,000, and on-target earnings (OTE) are "
     "$500,000 to $600,000.", "base"),
    ("Our sellers beat their OTE.", "base"),
])
def test_an_unlabelled_amount_is_what_the_posting_s_text_calls_it(text, basis):
    assert _band(_payload(_tier(), text=text)).pay_basis == basis


def test_a_job_stored_as_base_pay_is_corrected_when_its_posting_is_read_again():
    job = Job(id=1, disclosed_source="connector", disclosed_pay_basis="base",
              disclosed_base_min=250_000, disclosed_base_max=300_000)
    raw = RawJob(company="omni", req_id="1", title="Regional Sales Director", url="https://jobs.ashbyhq.com/omni/1")
    structure_job_detail(raw, SchemaDriftDetector("ashby:omni"), payload=_payload(_tier("OTE")), source="ashby")
    change = _apply_fields(job, EnrichedJob(
        raw=raw, level_band=LevelBand.DIRECTOR_PLUS, level_confidence=LevelConfidence.CONFIRMED,
        family="sales_business_development", location_groups=["united_states"],
    ))
    assert job.disclosed_pay_basis == "total" and job.disclosed_snippet.startswith("On-target earnings")
    assert not change.moved, "the employer changed nothing"


def test_openai_never_quotes_on_target_pay_as_a_base_range():
    assert _band(_payload(_tier("OTE")), OpenAIDetailConnector).source_snippet.startswith("On-target earnings: $250K")
    band = _band(_payload(_tier()), OpenAIDetailConnector)
    assert band.pay_basis == "base" and band.source_snippet.startswith("Base salary range: $250K")


# --------------------------------------------------------------------------- #
# The posted-pay dataset
# --------------------------------------------------------------------------- #


def _stored(tier: dict) -> dict:
    """A posting stored while its band still read as base."""
    tiers = _tiers(_payload(tier)["compensation"])
    facts = {"compensation": {"tiers": [
        {"title": t.title, "additional_information": t.additional_information,
         "components": [{"type": c.type, "source_text": c.source_text} for c in t.components]} for t in tiers
    ]}}
    return {
        "id": 1, "company": "omni", "title": "Regional Sales Director",
        "family": "sales_business_development",
        "location_groups": ["united_states"], "disclosed_currency": "USD", "disclosed_pay_basis": "base",
        "disclosed_pay_period": "year", "disclosed_base_min": 250_000, "disclosed_base_max": 300_000,
        "first_seen": datetime(2026, 2, 1, tzinfo=UTC), "source_facts": facts,
    }


def _built(tier: dict, **changes):
    return build([{**_stored(tier), **changes}], {"omni"}, "2026-12-29")


def test_the_dataset_leaves_out_on_target_pay_stored_as_base():
    built = _built(_tier("On-Target Earnings"))
    assert (built.rows, dict(built.dropped)) == ([], {"not said to be base pay": 1})
    assert _built(_tier(note="50/50 split")).rows == []


def test_the_dataset_keeps_a_seller_s_amount_only_where_it_is_called_base():
    assert len(_built(_tier("Base Salary")).rows) == 1
    assert _built(_tier()).rows == []
    assert len(_built(_tier(), description_text="Base $250,000-$300,000, OTE $500,000-$600,000.").rows) == 1


def test_the_dataset_keeps_an_unlabelled_amount_of_a_role_that_does_not_sell():
    assert len(_built(_tier(), family="software_engineering", title="Senior Software Engineer").rows) == 1
    assert _built(_tier(), family=None, title="Account Lead").rows == []


@pytest.mark.parametrize("text,kept", [
    (None, 1),
    ("The base salary range is $250,000 - $300,000.", 1),
    ("Pay range: $250,000 - $300,000.", 1),
    ("Total On-Target Compensation: $250,000 - $300,000 annually.", 0),
    ("The annual base salary range is $250,000 - $300,000. For sales roles, the range provided is the "
     "role's On Target Earnings (OTE) range.", 0),
])
def test_a_posting_without_a_salary_field_is_kept_unless_its_text_calls_the_range_total(text, kept):
    assert len(_built(_tier(), source_facts=None, description_text=text).rows) == kept


def test_a_measured_pay_band_reads_only_ranges_said_to_be_base_pay():
    def posting(tier, **changes):
        row = {**_stored(tier), **changes}
        return SimpleNamespace(_mapping=row, **row)

    target, base = posting(_tier("OTE")), posting(_tier("Base Salary"))
    silent = posting(_tier(), disclosed_pay_basis=None, disclosed_base_min=None, disclosed_base_max=None)
    assert base_pay_postings([target, base, silent]) == [base, silent]


@pytest.mark.parametrize("text,basis", [
    ("The base salary range for this position is an on-target earning of $250,000 to $300,000.", "total"),
    ("We are targeting an On-Target-Earnings of ~$250,000 - $300,000 annually.", "total"),
    ("Total On-Target Compensation: $250,000 - $300,000 annually.", "total"),
    ("Base salary: $250,000 - $300,000. This role is not eligible for on-target compensation.", "base"),
    ("Base salary range: $250,000 - $300,000. On-target compensation: $500,000 - $600,000.", "base"),
])
def test_the_text_names_on_target_pay_in_the_words_employers_use(text, basis):
    assert derive_pay_basis(text, [250_000, 300_000]) == basis
