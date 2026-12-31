"""A board's salary field holds base pay unless the employer's words say more."""

from datetime import UTC, datetime

import pytest

from tracker.connectors.detail import structure_job_detail
from tracker.connectors.detail.ashby import AshbyDetailConnector
from tracker.connectors.detail.openai import OpenAIDetailConnector
from tracker.connectors.listing.ashby import _tiers
from tracker.connectors.listing.base import SchemaDriftDetector
from tracker.db.models import Job
from tracker.db.repo import _apply_fields
from tracker.pay_disclosure import derive_pay_basis, names_on_target_earnings
from tracker.pay_store.observations import postings
from tracker.pay_store.posted_pay import build
from tracker.schema import EnrichedJob, LevelBand, LevelConfidence, RawJob


def _amount(low, high) -> str:
    return f"${low // 1000}K" if low == high else f"${low // 1000}K – ${high // 1000}K"


def _tier(label="", low=250_000, high=300_000, title=None, note=None) -> dict:
    amount = _amount(low, high)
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
    _tier(note="Base + bonus (50/50 split)"),
    _tier(note="OTE 80/20"),
    _tier(note="$250K - $300K OTE"),
    _tier(note="60:40 base to variable split"),
    _tier("On Track Earnings"),
    _tier("On-Track-Earnings"),
    _tier("50% Base 50% Commission"),
    _tier("Base $125K OTE"),
    _tier("OTE $275,000"),
    _tier("OTE", title="Total Comp - US"),
    _tier("OTE - Consists of a 70/30 split."),
    _tier("(60/40 Split) NYC OTE $325-380k Anywhere else"),
    _tier(note="Range is OTE, with a 75% base / 25% variable split."),
    _tier(note="The on-target earnings are $250,000 - $300,000. The base pay offered may vary by location."),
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
    _tier("$500K OTE - Base"),
    _tier("$500K - $600K OTE, Base"),
    _tier("OTE - 500k-600k"),
    _tier("Total OTE 500K - Base Salary"),
    _tier("$500K-$600K (OTE):"),
    _tier("$250,000 - $300,000 + 15-30% OTE"),
    _tier("Base salary. Actual OTE will depend on individual performance."),
    _tier(title="OTE $500,000 - $600,000"),
    _tier(title="Actual OTE will depend on individual performance. Base salary:"),
    _tier(note="The on-target earnings for this role are $500,000 with a base salary of $250,000 - $300,000."),
    _tier(note="OTE is $300,000 - $600,000"),
    _tier(note="Range shown is base; OTE 50/50"),
    _tier(note="Base salary. OTE is double."),
    _tier(note="Hybrid 60/40 split"),
    _tier(note="Equity 50/50 split"),
    _tier(note="Signing bonus (50/50 split)"),
    _tier(title="Signing bonus, 50/50 split"),
    _tier(note="Signing bonus: 50/50 split between cash and stock, in addition to the base salary."),
    _tier(note="Base salary range: $250,000 - $300,000. Total compensation range: $500,000 - $600,000"),
])
def test_an_amount_beside_other_pay_stays_base(tier):
    band = _band(_payload(tier))
    assert band.pay_basis == "base"
    assert band.source_snippet == "$250K - $300K USD per year"


@pytest.mark.parametrize("payload", [
    _payload(_tier("Total compensation range")),
    _payload(_tier("Total compensation range", note="OTE: $500K - $600K")),
    _payload(_tier(note="Total compensation range: $250,000 - $300,000")),
    _payload(_tier(note="Total compensation range: $250,000 - $300,000. OTE: $500K - $600K")),
    _payload(_tier(note="Total compensation range: $250,000 - $300,000. OTE depends on performance.")),
    _payload(_tier(note="Range is total compensation: $250,000 - $300,000.")),
    _payload(_tier(), text="Range is total compensation: $250,000 - $300,000."),
    _payload(_tier(), text="Pay: $250,000 - $300,000. This range represents the total cash compensation."),
    _payload(_tier(), text="Total compensation range: $250,000 - $300,000."),
    _payload(_tier(), text="Total compensation range: $250,000 - $300,000. OTE: $500K - $600K."),
    _payload(_tier(), text="Total compensation range: $250,000 - $300,000. Our sellers beat OTE every quarter."),
])
def test_total_pay_the_employer_never_calls_on_target_is_not_quoted_as_such(payload):
    band = _band(payload)
    assert (band.pay_basis, band.source_snippet) == ("total", "Total compensation: $250K - $300K USD per year")


def test_a_label_in_a_unit_the_reader_does_not_know_still_names_pay_at_target():
    tier = _tier("OTE \u20b960L \u2013 \u20b980L", 6_000_000, 8_000_000, note="80/20 split")
    payload = _payload(tier)
    for part in (tier["components"][1], payload["compensation"]["summaryComponents"][0]):
        part["currencyCode"] = "INR"
    band = _band(payload)
    assert band.pay_basis == "total" and band.source_snippet.startswith("On-target earnings: ")


UNSETTLED = [
    _tier("Total Cash"), _tier("Total Target Cash"), _tier("Total Package"), _tier("Base + commission"),
    _tier("(Includes Base + Bonus)"), _tier("Total Earnings (Base + Bonus)"),
    # Its names contradict each other.
    _tier("Base Salary Range", title="The Compensation Range below represents On-Target Earnings (OTE)."),
    # It runs from base pay up to pay at target.
    _tier(note="Annual Target Compensation: $300K OTE, depending on experience."),
]


@pytest.mark.parametrize("tier", UNSETTLED)
def test_an_amount_that_may_hold_more_than_base_pay_is_unclear(tier):
    assert _band(_payload(tier)).pay_basis == "unclear"


def test_a_board_that_serves_no_tiers_is_read_from_its_summary():
    payload = _payload(_tier(), text="The OTE for this role is $250,000 - $300,000.")
    del payload["compensation"]["compensationTiers"]
    assert _band(payload).pay_basis == "total"
    payload["compensation"]["summaryComponents"][0]["summary"] = "Base Salary $250K – $300K"
    assert _band(payload).pay_basis == "base"


@pytest.mark.parametrize("text", ["$250,000 - $300,000 per 2 years", "$125,000 - $150,000 per year"])
def test_an_amount_for_two_years_is_recognised_as_stated_and_as_a_year_s_share(text):
    tier = _tier()
    payload = _payload(tier, text=f"On-target earnings of {text}.")
    for part in (tier["components"][1], payload["compensation"]["summaryComponents"][0]):
        part["interval"] = "2 YEAR"
    band = _band(payload)
    assert (band.base_min, band.base_max, band.pay_basis) == (125_000, 150_000, "total")


def _applied(payload: dict, *, title: str, family: str, **stored):
    """A job as the store keeps it once a scan has read `payload`."""
    job = Job(id=1, **stored)
    raw = RawJob(company="omni", req_id="1", title=title, url="https://jobs.ashbyhq.com/omni/1")
    structure_job_detail(raw, SchemaDriftDetector("ashby:omni"), payload=payload, source="ashby")
    change = _apply_fields(job, EnrichedJob(
        raw=raw, level_band=LevelBand.SENIOR, level_confidence=LevelConfidence.CONFIRMED,
        family=family, location_groups=["united_states"],
    ))
    return job, change


@pytest.mark.parametrize("tiers", [
    *([tier] for tier in UNSETTLED),
    [_tier("Base Salary", 100_000, 135_000), _tier("OTE", 200_000, 240_000)],
])
def test_an_unclear_amount_is_not_stored_as_base_pay_for_a_role_that_does_not_sell(tiers):
    job, _ = _applied(_payload(*tiers), title="Senior Software Engineer", family="software_engineering")
    assert job.disclosed_pay_basis == "unclear"
    assert job.disclosed_snippet.startswith("Base pay or total compensation: $")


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
    ("Salary: $250,000 - $300,000. Our AEs beat OTE every quarter.", "base"),
    ("Salary: $250,000 - $300,000<br>OTE: $500,000 - $600,000", "base"),
    ("Base Salary: $250,000 - $300,000<br>Commission: $250,000 - $300,000<br>OTE: $500,000 - $600,000", "base"),
    ("Salary: $250,000 - $300,000 + 50% OTE bonus", "base"),
    ("Compensation: $250-300K + OTE", "base"),
    ("Base salary: $110,000 - $130,000<br>OTE: $250,000 - $300,000", "total"),
    ("Pay: $250,000 - $300,000. This range is OTE.", "total"),
    ("Pay: $250,000 - $300,000 (70/30 base/variable split).", "total"),
    ("Pay: $250,000 - $300,000. Hybrid 60/40 split.", "base"),
    ("Pay: $250,000 - $300,000 plus equity (70/30 split).", "total"),
    ("The base salary range for this role is: $250,000-$300,000 USD with a 50/50 split for OTE.", "base"),
    ("Pay: $250,000 - $300,000. Total compensation range: $500,000 - $600,000.", "base"),
    ("Pay: $250,000 - $300,000. This range is not the total compensation.", "base"),
    ("Pay: $250,000 - $300,000. This range is one part of total compensation.", "base"),
    ("Compensation: $250K–$300K+ OTE (uncapped)", "total"),
    # The sign after each amount, and points between the thousands.
    ("On-target earnings (OTE): 250.000 € - 300.000 €", "total"),
    ("Base salary: 250.000 € - 300.000 €. OTE: 500.000 € - 600.000 €.", "base"),
    ("Base salary 200.000 € and 250.000 € - 300.000 € OTE", "total"),
])
def test_an_unlabelled_amount_is_what_the_posting_s_text_calls_it(text, basis):
    assert _band(_payload(_tier(), text=text)).pay_basis == basis


@pytest.mark.parametrize("text", [
    "Base salary 200.000 € and 300.000 € OTE",
    "We pay 200.000 € and OTE 300.000 €",
    "Fixed 200.000 € and 300.000 € on-target earnings.",
    "Base salary 200.000 € - OTE 300.000 €",
    "Base salary $200,000 - OTE $300,000",
])
def test_base_pay_and_pay_at_target_are_no_range(text):
    assert _band(_payload(_tier(low=300_000, high=300_000), text=text)).pay_basis == "total"


def test_a_job_stored_as_base_pay_is_corrected_when_its_posting_is_read_again():
    job, change = _applied(
        _payload(_tier("OTE")), title="Regional Sales Director", family="sales_business_development",
        disclosed_source="connector", disclosed_pay_basis="base",
        disclosed_base_min=250_000, disclosed_base_max=300_000)
    assert job.disclosed_pay_basis == "total" and job.disclosed_snippet.startswith("On-target earnings")
    assert not change.moved, "the employer changed nothing"


def test_openai_never_quotes_on_target_pay_as_a_base_range():
    assert _band(_payload(_tier("OTE")), OpenAIDetailConnector).source_snippet.startswith("On-target earnings: $250K")
    band = _band(_payload(_tier()), OpenAIDetailConnector)
    assert band.pay_basis == "base" and band.source_snippet.startswith("Base salary range: $250K")


# --------------------------------------------------------------------------- #
# The posted-pay dataset
# --------------------------------------------------------------------------- #


def _stored(*parts: dict) -> dict:
    """A posting stored while its band still read as base."""
    tiers = _tiers(_payload(*parts)["compensation"])
    facts = {"provider": "ashby", "compensation": {"tiers": [
        {"title": t.title, "additional_information": t.additional_information,
         "components": [{"type": c.type, "min": c.min, "max": c.max, "source_text": c.source_text} for c in t.components]} for t in tiers
    ]}}
    return {
        "id": 1, "company": "omni", "title": "Regional Sales Director",
        "family": "sales_business_development",
        "location_groups": ["united_states"], "disclosed_currency": "USD", "disclosed_pay_basis": "base",
        "disclosed_pay_period": "year", "disclosed_base_min": 250_000, "disclosed_base_max": 300_000,
        "disclosed_source": "connector", "first_seen": datetime(2026, 2, 1, tzinfo=UTC), "source_facts": facts,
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


def test_the_dataset_does_not_take_our_own_quote_for_the_employer_s_word():
    quote = "Base salary range: $250K - $300K USD per year"
    said = {"disclosed_snippet": quote, "description_text": f"Compensation\n{quote}\n\nAbout the role\nSell our product."}
    assert _built(_tier(), **said).rows == []
    engineer = {"family": "software_engineering", "title": "Senior Software Engineer"}
    assert len(_built(_tier(), **said, **engineer).rows) == 1
    said["description_text"] += "\n\nCompensation: $250,000 - $300,000 OTE + equity"
    assert _built(_tier(), **said, **engineer).rows == []


def test_the_dataset_keeps_the_employer_s_own_sentence_as_evidence():
    quote = "Base salary range: $250,000 - $300,000."
    said = {"disclosed_snippet": quote, "description_text": f"Sell our product.\n\n{quote}"}
    lever = {**_stored(_tier())["source_facts"], "provider": "lever"}
    assert len(_built(_tier(), **said, source_facts=lever).rows) == 1
    assert len(_built(_tier(), **said, disclosed_source="text").rows) == 1


def test_the_dataset_asks_the_tier_that_states_the_stored_range():
    base, target = _tier("Base Salary"), _tier("OTE", 500_000, 600_000)
    both = _stored(base, target)
    assert len(build([both], {"omni"}, "2026-12-29").rows) == 1
    swapped = _stored(_tier("OTE"), _tier("Base Salary", 100_000, 150_000))
    assert build([swapped], {"omni"}, "2026-12-29").rows == []


def test_the_dataset_asks_every_tier_a_board_s_summary_was_drawn_from():
    """The summary spans its tiers, so one that states the same ends is not alone in it."""
    wide, within = _tier("Base Salary"), _tier("OTE", 260_000, 280_000)
    assert build([_stored(wide, within)], {"omni"}, "2026-12-29").rows == []
    from_text = {**_stored(wide, within), "disclosed_source": "text"}
    assert len(build([from_text], {"omni"}, "2026-12-29").rows) == 1


def test_the_dataset_leaves_out_an_amount_its_text_calls_total_pay():
    """Text alone, at a role that does not sell, whose unmarked range is base pay."""
    engineer = {"source_facts": None, "disclosed_source": "text", "family": "software_engineering", "title": "Senior Engineer"}
    said = "The amount listed below is the total target cash compensation (TTCC) and includes base compensation"
    assert _built(_tier(), **engineer, description_text=f"Compensation\n{said}. $250,000 - $300,000 USD").rows == []
    assert len(_built(_tier(), **engineer, description_text="Compensation\n$250,000 - $300,000 USD").rows) == 1


def test_a_range_called_base_stays_so_beside_another_called_total_pay():
    said = "Base salary range: $250,000 - $300,000. The amount listed below is total compensation. $400,000 - $480,000."
    assert derive_pay_basis(said, [250_000, 300_000]).value == "base"
    text_only = {"source_facts": None, "disclosed_source": "text", "description_text": said}
    assert len(_built(_tier(), **text_only).rows) == 1
    alone = "The amount listed below is total compensation. $400,000 - $480,000."
    assert derive_pay_basis(alone, [400_000, 480_000]).value == "total"


def test_the_dataset_asks_a_tier_that_ends_in_cents():
    """The dataset keeps whole units; the tier is found by the range as stored."""
    parts = _tier("OTE", 250_000.5, 300_000.5), _tier("Base Salary", 260_000, 280_000)
    stored = _stored(*parts) | {"disclosed_base_min": 250_000.5, "disclosed_base_max": 300_000.5}
    assert build([stored], {"omni"}, "2026-12-29").rows == []
    [kept] = _built(_tier("Base Salary", 250_000.5, 300_000.5), disclosed_base_min=250_000.5, disclosed_base_max=300_000.5).rows
    assert (kept["base_min"], kept["base_max"]) == (250_000, 300_000)


@pytest.mark.parametrize("near", [(249_999, 300_001), (240_000, 275_000)])
def test_a_range_read_from_text_is_asked_of_the_tier_it_rounds_or_shares_money_with(near):
    def kept(*parts):
        return len(build([_stored(*parts) | {"disclosed_source": "text"}], {"omni"}, "2026-12-29").rows)

    far = (500_000, 600_000)
    assert kept(_tier("Base Salary", *near), _tier("OTE", *far)) == 1
    assert kept(_tier("OTE", *near), _tier("Base Salary", *far)) == 0


def test_a_rounded_tier_speaks_before_one_that_only_shares_money_with_the_range():
    parts = _tier("Base Salary", 249_999, 300_001), _tier("OTE", 290_000, 400_000)
    assert len(build([_stored(*parts) | {"disclosed_source": "text"}], {"omni"}, "2026-12-29").rows) == 1


def test_a_pay_observation_calls_a_range_base_only_where_its_words_do():
    kinds = {label: postings([{**_stored(_tier(label)), "last_seen": None, "locations": [], "location_cities": []}])[0][0]
             .pay_kind for label in ("OTE", "Base Salary")}
    assert kinds == {"OTE": "posted_range_unclear", "Base Salary": "posted_base_range"}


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


@pytest.mark.parametrize("text,basis", [
    ("The base salary range for this position is an on-target earning of $250,000 to $300,000.", "total"),
    ("We are targeting an On-Target-Earnings of ~$250,000 - $300,000 annually.", "total"),
    ("Total On-Target Compensation: $250,000 - $300,000 annually.", "total"),
    ("Base salary: $250,000 - $300,000. This role is not eligible for on-target compensation.", "base"),
    ("Base salary range: $250,000 - $300,000. On-target compensation: $500,000 - $600,000.", "base"),
])
def test_the_text_names_on_target_pay_in_the_words_employers_use(text, basis):
    assert derive_pay_basis(text, [250_000, 300_000]) == basis
