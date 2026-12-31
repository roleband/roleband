"""How employers write money, and what kind of pay they call it.

One definition (`pay_numbers`) serves every band pattern and the prefilter, so a
way of writing money is read everywhere or nowhere. Each case is a posting's own
wording, or the smallest edit of one; the controls are the shapes beside it that
must keep their reading.
"""

from __future__ import annotations

import pytest

from tracker.intelligence.prefilter import has_pay_pattern
from tracker.pay_disclosure import (
    FieldWords,
    PayBasis,
    basis_of_field,
    extract_grounded_band,
    settle_band,
)


def _read(text: str) -> tuple | None:
    # The prefilter runs first in the pass: a band it misses is never read.
    band = extract_grounded_band(text, text)
    if not band.disclosed:
        return None
    assert has_pay_pattern(text)
    return band.base_min, band.base_max, band.currency, band.pay_period.value


@pytest.mark.parametrize(("text", "band"), [
    ("Rémunération : 66 000€ à 85 000€ brut annuel (fixe) + variable", (66_000, 85_000, "EUR", "year")),
    ("Gehalt: 60.000 € - 80.000 € pro Jahr", (60_000, 80_000, "EUR", "year")),
    ("EUR 60.000 bis EUR 80.000", (60_000, 80_000, "EUR", "year")),
    ("Base Salary Range 425\u00a0000 zł—510\u00a0000 zł PLN", (425_000, 510_000, "PLN", "year")),
    ("Salary: CHF 120'000 - CHF 140\u2019000 per year", (120_000, 140_000, "CHF", "year")),
    ("Salaire : 60 - 85 K€", (60_000, 85_000, "EUR", "year")),
    ("Salary range ₹25,00,000 - ₹40,00,000", (2_500_000, 4_000_000, "INR", "year")),
    ("Compensation R$240K - R$350K BRL per year", (240_000, 350_000, "BRL", "year")),
    ("Salary: ¥8,000,000 - ¥12,000,000 per year", (8_000_000, 12_000_000, "JPY", "year")),
    ("Salary: ¥300,000 - ¥400,000 CNY per year", (300_000, 400_000, "CNY", "year")),
    ("Salary: 66 000,50 € - 85 000,00 € per year", (66_000.5, 85_000, "EUR", "year")),
    # A run of spaces before the sign, as a flattened table leaves it.
    ("Gehalt: 60.000  € - 80.000  €", (60_000, 80_000, "EUR", "year")),
    # A k written once, whatever stands between it and the low amount.
    ("Salary: $140 - $160K", (140_000, 160_000, "USD", "year")),
    ("Salary: AU$140 - AU$160K", (140_000, 160_000, "AUD", "year")),
    ("Salary: 60 € bis 80K €", (60_000, 80_000, "EUR", "year")),
])
def test_a_band_is_read_however_its_country_writes_it(text, band):
    assert _read(text) == band


@pytest.mark.parametrize(("text", "currency"), [
    ("Canada: $204000 - $209000 (CAD) + 20% bonus target", "CAD"),
    ("Pay range (CAD): $140,000 - $160,000 per year", "CAD"),
    ("Pay range (CAD): $140,000", "CAD"),
    ("Base salary (CAD) is $140,000 per year", "CAD"),
    ("Pay range (in AUD) $140,000 - $160,000 per year", "AUD"),
    ("Salary: AU$140,000 - AU$160,000 per year", "AUD"),
    ("Zone A: CA$142,000 - CA$190,000", "CAD"),
    # "a" is an article here, not Australia.
    ("We offer a $150,000 - $200,000 salary per year", "USD"),
    ("Toronto, Canada. Salary: $140,000 - $160,000 per year", "USD"),
])
def test_a_dollar_is_whose_the_posting_says(text, currency):
    assert _read(text)[2] == currency


@pytest.mark.parametrize(("text", "band"), [
    ("Monthly salary: SGD 6,000 - 8,000", (6_000, 8_000, "SGD", "month")),
    ("The gross monthly salary for this position ranges from 7,133€ to 10,033€", (7_133, 10_033, "EUR", "month")),
    ("Salary range: SGD 18,000 - 24,000 monthly", (18_000, 24_000, "SGD", "month")),
    ("Salary range: 18k - 24k SGD monthly", (18_000, 24_000, "SGD", "month")),
    # Another amount's "monthly" says nothing about this one.
    ("Annual salary: $18,000 - $24,000 plus $500 monthly allowance.", (18_000, 24_000, "USD", "year")),
    ("Annual salary: $18,000 - $24,000 plus $500 monthly pay supplement.", (18_000, 24_000, "USD", "year")),
    ("Annual salary: USD 18,000 - 24,000 plus 500 monthly.", (18_000, 24_000, "USD", "year")),
    # Paid monthly, stated by the year.
    ("Salary: $120,000 - $150,000, paid monthly", (120_000, 150_000, "USD", "year")),
    ("Annual salary: $90,000 - $120,000. Monthly wellness allowance.", (90_000, 120_000, "USD", "year")),
    ("Annual salary: $25,000 - $30,000 with monthly pay", (25_000, 30_000, "USD", "year")),
    ("Salary: $25,000 - $30,000 with semi-monthly pay", (25_000, 30_000, "USD", "year")),
    ("Annual salary: $25,000 with monthly pay", (25_000, 25_000, "USD", "year")),
    ("Annual salary: $25,000 - $30,000, monthly pay", (25_000, 30_000, "USD", "year")),
    # The controls: the amount's own unit, and a size no year can hold.
    ("Annual salary: $25,000 - $30,000", (25_000, 30_000, "USD", "year")),
    ("Salary: $25,000 - $30,000 monthly pay", (25_000, 30_000, "USD", "month")),
    ("Compensation: SGD 18,000 - 24,000 gross monthly salary", (18_000, 24_000, "SGD", "month")),
    ("Salary: €5,000 - €6,000 with monthly pay", (5_000, 6_000, "EUR", "month")),
    # "annual" about something else, and a joining word that is not the schedule's.
    ("14 days annual leave, SGD 18,000 - 24,000 gross monthly salary", (18_000, 24_000, "SGD", "month")),
    ("Yearly contract, SGD 18,000 - 24,000 gross monthly salary", (18_000, 24_000, "SGD", "month")),
    ("Annual salary review, SGD 18,000 - 24,000 gross monthly salary", (18_000, 24_000, "SGD", "month")),
    ("Salary: SGD 18,000 - 24,000 basic and fixed monthly salary", (18_000, 24_000, "SGD", "month")),
    ("Salary: SGD 18,000 - 24,000 with 13th monthly salary", (18_000, 24_000, "SGD", "month")),
])
def test_monthly_names_the_unit_only_of_its_own_amount(text, band):
    assert _read(text) == band


@pytest.mark.parametrize(("text", "band"), [
    ("Your base rate is 284.63 SEK/hour", (284.63, 284.63, "SEK", "hour")),
    ("The estimated base salary range for this position is 300,000 USD per year", (300_000, 300_000, "USD", "year")),
    ("Earn up to 500 SEK/hour", None),
    ("The base salary band for this role is grade 7 of 12", None),
])
def test_one_figure_is_read_with_a_code_as_with_a_sign(text, band):
    assert _read(text) == band


@pytest.mark.parametrize("text", [
    "You will lead a team of 100 200 people in 2 offices",
    "Offices at 10 000 Main Street and 12 000 Oak Avenue",
    "Founded in 2019 with 1 500 customers and 3 000 partners",
    "Call 030 123 456 - 030 123 789",
])
def test_numbers_that_are_no_money_state_no_pay(text):
    assert _read(text) is None


@pytest.mark.parametrize("plan", ["401(k)", "401k", "401 (k)", "403(b)", "457(b)", "401(a)"])
def test_a_retirement_plan_is_no_thousands_group_of_the_amount_before_it(plan):
    band = (18, 24, "USD", "hour")
    assert _read(f"Hourly rate: $18 - $24, {plan} match") == band
    assert _read(f"Hourly rate: $18 - $24 {plan} match") == band


@pytest.mark.parametrize(("text", "band"), [
    ("Salary: EUR 24 401 - EUR 30 403 per year", (24_401, 30_403, "EUR", "year")),
    ("Salary: 12 403 € a month", (12_403, 12_403, "EUR", "month")),
])
def test_an_amount_that_ends_like_a_plan_is_still_read_whole(text, band):
    assert _read(text) == band


#: The ways a posting writes 60,000 to 150,000 without a comma.
_MARKS = ["\u00a0", " ", "\u202f", ".", "'", "\u2019"]


@pytest.mark.parametrize("mark", [",", *_MARKS])
def test_one_end_of_a_range_is_no_figure_however_its_thousands_are_parted(mark):
    text = "Salary: EUR 60,000 for juniors to 80,000 for seniors"
    assert _read(text.replace(",", mark)) is None
    # The control: with no second amount the figure stands.
    assert _read(f"Salary: EUR 60{mark}000 for juniors") == (60_000, 60_000, "EUR", "year")


@pytest.mark.parametrize("share", [
    "0.125% - 0.250% equity", "plus 0.250% equity", "plus 1.125 % equity", "for a level 1 100% remote role",
    "plus 0.10% equity", "plus 0.125 points of equity",
])
def test_a_share_beside_a_figure_is_no_second_amount(share):
    assert _read(f"Compensation: $140,000 base salary, {share}") == (140_000, 140_000, "USD", "year")


# --- base or on-target


@pytest.mark.parametrize("mark", [",", *_MARKS])
def test_another_figures_on_target_name_is_not_the_bands_however_it_is_written(mark):
    def basis(text: str) -> str:
        text = text.replace("_", mark)
        band = extract_grounded_band(text, text)
        assert (band.base_min, band.base_max) == (60_000, 80_000)
        return band.pay_basis.value

    assert basis("Base salary 60_000 - 80_000 EUR, OTE 120_000 - 150_000 EUR") == "unclear"
    assert basis("OTE 60_000 - 80_000 EUR") == "total"


@pytest.mark.parametrize(("text", "basis"), [
    ("Salary range: $220,000 - $330,000 per year. This is the OTE range.", "total"),
    ("Salary range: $220,000 - $330,000 per year. This is the 2026 OTE range.", "total"),
    ("Salary range: $220,000 - $330,000 per year. This is the 2026-2027 OTE range.", "total"),
    # An amount the size of a year is one where its currency says so.
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is 2030 EUR.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is EUR 2030.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is €2030.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is 2030 - 2040 EUR.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is 2030 per month.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is 2030 monthly.", "unclear"),
    ("Pay range: €1,500 - €1,900 per month. With the bonus, OTE is 2030 gross.", "unclear"),
    ("Salary range: $150,000 - $180,000. This is the OTE range with 0.125% equity.", "total"),
])
def test_a_year_beside_an_on_target_name_is_no_other_figure(text, basis):
    band = extract_grounded_band(text, text)
    assert band.disclosed
    assert band.pay_basis.value == basis


@pytest.mark.parametrize("label", ["OTE", "2026 OTE"])
def test_a_salary_field_labelled_with_a_year_is_named_like_one_without(label):
    assert basis_of_field([FieldWords((label,), None, (200_000, 250_000))], [200_000, 250_000]).value == "total"


@pytest.mark.parametrize(("note", "own"), [
    ("OTE 2000 to 2500 EUR", (2_000, 2_500)),
    ("OTE 2000 - 2500", (2_000, 2_500)),
    ("OTE 1500 - 2000", (1_500, 2_000)),
    ("OTE EUR 2000 - 2040", (2_000, 2_040)),
    ("OTE, 0.125% equity", (200_000, 250_000)),
    ("2025 - 2026 OTE", (200_000, 250_000)),
])
def test_a_range_that_reaches_the_size_of_a_year_keeps_both_its_ends(note, own):
    assert basis_of_field([FieldWords((None,), note, own)], own).value == "total"


@pytest.mark.parametrize(("text", "basis"), [
    # Each amount stands on its own line, so the name beside one is not the other's.
    ("What you can expect\n$260k - $320k (uncapped) OTE\n\n$130k - $160k base\n\n"
     "10% bonus on all closed deals + 10% accelerator once you hit quota", "base"),
    ("$260k – $320k (uncapped) OTE\n$130k - 160k base", "base"),
    ("$130,000 - $160,000 base\n$260,000 - $320,000 OTE", "base"),
    ("$130k - $160k base + commission\n$260k - $320k OTE", "base"),
    ("$130k - $160k base, 50/50 split\n$260k - $320k OTE", "base"),
    ("$260k - $320k OTE (uncapped)\n\n$130k - $160k base (50/50 split)", "base"),
    ("USD 260,000 - 320,000 OTE\nUSD 130,000 - 160,000 per year (base salary)", "base"),
    # Nobody names the seller's own amount.
    ("$260k - $320k OTE\n\n$130k - $160k", "unclear"),
    # The controls: the name is this amount's, on its line, over it, or across a break in it.
    ("$260k - $320k base\n$130k - $160k OTE", "total"),
    ("OTE\n$130k - $160k\n$260k - $320k accelerated", "total"),
    ("$130k -\n$160k OTE", "total"),
    ("$130k - $160k\n50/50 split, $65k - $80k variable", "total"),
    ("$130k - $160k\n2026 OTE (base $65k - $80k)", "total"),
    # "Base" as one part of a sum, or of another thing, names no amount.
    ("$130k - $160k base + commission", "unclear"),
    ("$130k - $160k (base, bonus and equity)", "unclear"),
    ("$130k - $160k base, bonus, and equity", "unclear"),
    ("$130k - $160k base salary, bonus and equity", "unclear"),
    ("$130k - $160k base pay and target bonus", "unclear"),
    ("$130k - $160k base, signing bonus and equity", "unclear"),
    # The same amount called both is no stated base.
    ("$130k - $160k base\n$130k - $160k OTE", "total"),
    ("$130k - $160k base\n$130k - $160k OTE\n$260k - $320k OTE at 200%", "total"),
    ("Total package\n$130k - $160k including base, bonus, and equity", "total"),
    ("Base: $90k - $110k\n$130k - $160k including base and commission", "total"),
    ("$130k - $160k base\n$260k - $320k including base and commission", "base"),
    ("$130k - $160k, depending on your home base", "unclear"),
    # What is added to the amount leaves it the base.
    ("$130k - $160k base salary + meaningful equity", "base"),
])
def test_a_name_on_another_amounts_line_is_not_this_ones(text, basis):
    own = (130_000, 160_000)
    assert basis_of_field([FieldWords((None,), None, own)], own, text, unmarked=PayBasis.unclear).value == basis


@pytest.mark.parametrize(("text", "basis"), [
    ("Compensation for all engineers ranges from $100k - $500k including base and variable compensation targets.", "total"),
    ("Total Cash Compensation: $175,000 - $250,000 annually, including a base salary and annual performance bonus.", "total"),
    ("Compensation Range: $80,000-130,000/year (including base and bonus)", "total"),
    ("$300k-$400k total compensation including base salary, bonus, equity", "total"),
    ("The range is $160,000 to $225,000, which includes base salary and commission.", "total"),
    # The parts are the package's, or another amount's.
    ("Salary range: $200,000 - $275,000 USD. Our package includes base salary, equity and a bonus.", "unclear"),
    ("Salary ranges between USD 120,000 - 150,000 /year\nTotal compensation includes base salary, bonuses and equity.", "unclear"),
    ("Salary ranges between USD 120,000 - 150,000 /year Total compensation includes base salary, bonuses and equity.", "unclear"),
    ("Base salary range: $100,000 - $120,000. OTE: $200,000 - $240,000 including base and commission.", "base"),
    ("Pay range: $100,000 - $120,000. For sales roles: $200,000 - $240,000 including base and commission.", "unclear"),
    ("The pay is $150,000 - $190,000, including benefits.", "unclear"),
    # A part left out, or only possible, is not in the sum.
    ("The range is $150,000 - $190,000, which includes base salary, excluding bonus and equity.", "unclear"),
    ("The range is $150,000 - $190,000, which includes base salary, not including bonus or equity.", "unclear"),
    ("The range is $150,000 - $190,000, which includes base pay and does not include bonus.", "base"),
    ("Base salary: $150,000 - $190,000, including base salary, and you may be eligible for a bonus.", "base"),
    ("For sales roles, the range is $150,000 - $190,000 including base and commission.", "unclear"),
])
def test_an_amount_whose_parts_are_listed_beside_it_is_their_sum(text, basis):
    band = extract_grounded_band(text, text)
    assert band.disclosed
    assert band.pay_basis.value == basis


def test_a_sum_is_never_settled_as_base_by_convention():
    """A connector's band arrives with no basis, in a country whose bare ranges are base pay."""
    text = "Salary range: $100,000 - $500,000 including base and variable compensation."
    settled = settle_band("unclear", text, "software_engineering", "Engineer", (100_000, 500_000), country="US")
    assert settled.pay_basis == "total"
    alone = text.replace(" including base and variable compensation", "")
    assert settle_band("unclear", alone, "software_engineering", "Engineer", (100_000, 500_000), country="US").pay_basis == "base"


def test_a_bare_number_the_size_of_a_year_still_leaves_a_range_unread():
    assert _read("Salary: EUR 1950 per month for juniors to 2050 for seniors") is None


@pytest.mark.parametrize(("text", "basis"), [
    ("Base salary range: $150,000 - $190,000. OTE range: $300,000 - $380,000.", "base"),
    ("Base salary range: $150,000 - $190,000. This role is not eligible for OTE.", "base"),
    ("The typical starting salary range for this role is:\n$138,200 — $218,600 USD\n"
     "The typical starting On-Target Earnings (OTE) range for this role is:\n$184,200 — $291,400 USD", "unclear"),
    # The same figures but for the cents are another band.
    ("Base salary: $100,000 - $120,000. OTE: $100,000.00 - $120,000.50.", "base"),
    ("Base salary: $100,000 - $120,000. OTE: $100,000 - $120,000.50.", "base"),
    # The controls: the name is this band's, in its own spelling or another.
    ("The OTE Range is $220,000 - $290,000 for this role.", "total"),
    ("Pay Range (OTE Pay): $220,000 - $330,000", "total"),
    ("Compensation $150K - $200K USD per year. The estimated annual OTE for this role is $150,000 - $200,000.", "total"),
    ("Full-Time: $210,000 - $250,000 On Target Earnings annually.", "total"),
])
def test_on_target_names_only_its_own_figure(text, basis):
    band = extract_grounded_band(text, text)
    assert band.disclosed
    assert band.pay_basis.value == basis
