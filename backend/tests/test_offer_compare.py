"""An offer read against its role's pay: the one comparison the Pipeline and
the assistant's command share (`user_profile/offer_compare.py`).

What the posting states and what is estimated are compared apart; a figure of
another currency, period or basis is said to be so and never converted; a
missing figure is missing, never zero.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from tests.factories import make_job
from tracker.comp_providers.base import CompContext
from tracker.comp_providers.static import StaticCompProvider
from tracker.schema import LevelBand
from tracker.taxonomy.comp_families import REFERENCE_FAMILY
from tracker.user_profile.offer import OfferTerms
from tracker.user_profile.offer_compare import compare_offer, offer_figures

READ = datetime(2026, 11, 2, tzinfo=UTC)


def _terms(**over) -> OfferTerms:
    terms = {
        "company": "northwind", "listed": True, "base": 200_000, "bonus_pct": 10, "vehicle": "rsu",
        "grant_unit": "dollars", "grant": 400_000, "strike": None, "price": None, "vesting": None,
        "sign_on": [50_000, None],
    }
    return OfferTerms.model_validate({**terms, **over})


def _job(**over):
    """A staff role at Northwind whose posting states a yearly base band in dollars."""
    job = make_job("r1", company="northwind", **{
        "disclosed_base_min": 180_000, "disclosed_base_max": 220_000, "disclosed_currency": "USD",
        "disclosed_pay_basis": "base", "disclosed_pay_period": "year", "structured_at": READ,
        "level_basis": "stated", **over,
    })
    job.id = 41
    return job


#: The shown source's estimate for the role: a total, and a base beside it.
ESTIMATE = {
    "comp_low": 260_000, "comp_median": 300_000, "comp_high": 360_000, "comp_currency": "USD",
    "comp_provenance": "measured", "comp_base_low": 190_000, "comp_base_median": 210_000,
    "comp_base_high": 230_000, "comp_component": "total", "comp_provider": "levels", "comp_as_of": date(2026, 10, 1),
}


def _compare(terms=None, *, job=None, estimate=ESTIMATE, valuation=None, currency="USD"):
    return compare_offer(
        _terms() if terms is None else terms, currency,
        job=_job() if job is None else job, estimate=estimate, source="roleband", valuation=valuation,
    )


def test_an_offer_reads_by_the_year_with_its_grant_spread_over_the_schedule():
    figures = offer_figures(_terms(), "USD", None)
    assert (figures.base, figures.bonus, figures.equity) == (200_000, 20_000, 100_000)
    assert figures.total == 320_000
    # The sign-on is a one-off: shown, and in no total.
    assert figures.sign_on == 50_000
    assert figures.vesting_from == "assumed"


def test_a_back_loaded_schedule_counts_its_years_and_thirds_vest_the_whole_grant():
    assert offer_figures(_terms(vesting=[5, 15, 40, 40]), "USD", None).equity == 100_000
    assert offer_figures(_terms(vesting=[33, 33, 33]), "USD", None).equity == pytest.approx(400_000 / 3)
    assert offer_figures(_terms(vesting=[33, 33, 33]), "USD", None).vesting_from == "you"


def test_a_schedule_that_adds_to_more_than_the_grant_vests_the_grant_once():
    # 50% a year for four years: the grant over four years, never twice it.
    assert offer_figures(_terms(vesting=[50, 50, 50, 50]), "USD", None).equity == 100_000
    assert offer_figures(_terms(vesting=[100, 100]), "USD", None).equity == 200_000


def test_a_blank_bonus_or_grant_is_not_given_and_a_typed_zero_is_none():
    blank_bonus = offer_figures(_terms(bonus_pct=None), "USD", None)
    assert (blank_bonus.bonus, blank_bonus.total) == (None, None)
    blank_grant = offer_figures(_terms(grant=None), "USD", None)
    assert (blank_grant.equity, blank_grant.total) == (None, None)
    nothing_more = offer_figures(_terms(bonus_pct=0, grant=0), "USD", None)
    assert (nothing_more.bonus, nothing_more.equity, nothing_more.total) == (0, None, 200_000)


def test_equity_in_a_private_company_follows_the_valuation_the_person_tests():
    terms = _terms(listed=False, grant_unit="shares", grant=10_000, price=None, vesting=[25, 25, 25, 25])
    tested = offer_figures(terms, "USD", {"unit": "per_share", "grant_at": 40, "test_at": 60, "share_count": None})
    assert (tested.equity, tested.valued, tested.equity_missing) == (150_000, "entered", None)

    # Options are worth their price above the strike.
    options = _terms(listed=False, vehicle="options", grant_unit="shares", grant=10_000, strike=20, price=None)
    priced = offer_figures(options, "USD", {"unit": "company", "grant_at": 4e9, "test_at": None, "share_count": 1e8})
    assert (priced.equity, priced.valued) == (50_000, "priced")

    # A valuation tested at 0 values a dollar grant at 0, not at its grant price.
    zero = offer_figures(_terms(listed=False), "USD", {"unit": "per_share", "grant_at": 10, "test_at": 0, "share_count": None})
    assert zero.equity == 0

    # A kept valuation is in dollars: shares in euros take only a price typed with the offer.
    shares = _terms(listed=False, grant_unit="shares", grant=1_000, price=None)
    kept = {"unit": "per_share", "grant_at": 40, "test_at": 40, "share_count": None}
    assert offer_figures(shares, "EUR", kept).equity is None
    assert offer_figures(_terms(listed=False, grant_unit="shares", grant=1_000, price=30), "EUR", kept).equity == 7_500
    assert offer_figures(shares, "USD", kept).equity == 10_000

    # A price typed with the offer, and no valuation kept: the grant's price.
    typed = offer_figures(_terms(listed=False, grant_unit="shares", grant=10_000, price=40), "USD", None)
    assert (typed.equity, typed.valued) == (100_000, "priced")


@pytest.mark.parametrize("currency", ["GBP", "EUR"])
@pytest.mark.parametrize("kept", [{"unit": "per_share", "grant_at": 40, "test_at": 40, "share_count": None}, None],
                         ids=["valuation-kept", "none-kept"])
def test_shares_in_another_currency_than_dollars_need_a_price_per_share_not_a_valuation(currency, kept):
    """A kept valuation is in dollars and never values shares in another
    currency, so asking for one would ask for what is already kept, or for
    what could not help."""
    shares = _terms(listed=False, grant_unit="shares", grant=10_000, price=None, vesting=[25, 25, 25, 25])
    figures = offer_figures(shares, currency, kept)
    assert (figures.equity, figures.equity_missing, figures.total) == (None, "price", None)


def test_shares_in_dollars_are_valued_by_the_kept_valuation_and_without_one_ask_for_it():
    shares = _terms(listed=False, grant_unit="shares", grant=10_000, price=None, vesting=[25, 25, 25, 25])
    kept = {"unit": "per_share", "grant_at": 40, "test_at": 40, "share_count": None}
    valued = offer_figures(shares, "USD", kept)
    assert (valued.equity, valued.valued, valued.equity_missing) == (100_000, "entered", None)
    assert offer_figures(shares, "USD", None).equity_missing == "valuation"


@pytest.mark.parametrize(
    ("over", "valuation", "missing"),
    [
        ({"listed": False, "grant_unit": "shares"}, None, "valuation"),
        ({"listed": False, "grant_unit": "shares"}, {"unit": "company", "grant_at": 4e9, "test_at": 6e9, "share_count": None}, "share_count"),
        ({"listed": True, "grant_unit": "shares"}, None, "price"),
        ({"vehicle": "options", "grant_unit": "shares", "price": 30}, None, "strike"),
        # A share count so small that the price per share overflows values nothing, never an infinite grant.
        ({"listed": False, "grant_unit": "shares"}, {"unit": "company", "grant_at": 4e9, "test_at": 6e9, "share_count": 1e-320}, "share_count"),
        # Nor does a dollar grant priced so low that the tested value's ratio to it overflows.
        ({"listed": False, "grant_unit": "dollars"}, {"unit": "company", "grant_at": 1e-320, "test_at": 6e9, "share_count": None}, "valuation"),
    ],
    ids=["private-no-valuation", "company-valuation-no-shares", "listed-no-price", "options-no-strike",
         "company-valuation-overflowing-shares", "dollar-grant-overflowing-ratio"],
)
def test_a_grant_that_cannot_be_valued_says_what_it_lacks_and_leaves_the_total_out(over, valuation, missing):
    figures = offer_figures(_terms(**over), "USD", valuation)
    assert figures.equity_missing == missing
    assert figures.equity is None
    assert figures.total is None
    # The cash still reads, and the base is still compared.
    assert figures.base == 200_000
    assert _compare(_terms(**over), valuation=valuation).stated.status == "compared"


def test_the_stated_band_and_the_estimate_are_compared_apart_and_each_says_where_the_offer_falls():
    compared = _compare()

    assert compared.stated.status == "compared"
    assert compared.stated.ref == "job:41:stated"
    assert compared.stated.measure.figure == "base"
    assert (compared.stated.measure.position, compared.stated.measure.difference) == ("within", 0)

    estimated = compared.estimated
    assert (estimated.status, estimated.ref, estimated.provider) == ("compared", "job:41:estimate:roleband", "levels")
    assert (estimated.base.position, estimated.base.difference) == ("within", -10_000)
    assert (estimated.total.position, estimated.total.difference) == ("within", 20_000)
    assert (estimated.level, estimated.place) == ("staff", "US")


def test_a_band_of_total_pay_is_read_against_the_offers_total_never_its_base():
    compared = _compare(job=_job(disclosed_pay_basis="total", disclosed_base_min=330_000, disclosed_base_max=400_000))
    assert compared.stated.measure.figure == "total"
    assert compared.stated.measure.offer == 320_000
    assert compared.stated.measure.position == "below"


#: A seller's offer: base 160k and a 75% target (120k at target), and a 400k
#: grant over four years (100k a year): base and bonus 280k, total 380k.
SELLER = {"base": 160_000, "bonus_pct": 75, "grant": 400_000}


def _seller_job(sentence: str):
    text = (
        "Enterprise Account Executive\n\nYou will own a book of enterprise accounts and close new business.\n\n"
        f"{sentence}\n\nBenefits include health cover and a 401(k)."
    )
    return _job(title="Enterprise Account Executive", family="sales_business_development", description_text=text,
                disclosed_pay_basis="total", disclosed_base_min=250_000, disclosed_base_max=300_000,
                disclosed_snippet="$250,000 - $300,000")


def test_a_band_the_posting_calls_on_target_earnings_is_read_against_base_and_bonus_never_equity():
    job = _seller_job("The On Target Earnings (OTE) range for this role is $250,000 - $300,000.")
    compared = _compare(_terms(**SELLER), job=job)
    assert compared.offer.total == 380_000
    assert compared.stated.status == "compared"
    assert compared.stated.basis == "total"
    assert (compared.stated.measure.figure, compared.stated.measure.offer) == ("on_target", 280_000)
    assert (compared.stated.measure.position, compared.stated.measure.difference) == ("within", 5_000)

    # Without the bonus there is no on-target figure to read, whatever the grant.
    blank_bonus = _compare(_terms(**{**SELLER, "bonus_pct": None}), job=job).stated
    assert (blank_bonus.status, blank_bonus.measure.figure) == ("offer_figure_missing", "on_target")


def test_a_band_the_posting_calls_total_compensation_is_still_read_against_the_offers_total():
    job = _seller_job("The total compensation range for this role is $250,000 - $300,000.")
    stated = _compare(_terms(**SELLER), job=job).stated
    assert (stated.measure.figure, stated.measure.offer, stated.measure.position) == ("total", 380_000, "above")


def test_a_base_band_beside_an_on_target_name_stays_a_base_band():
    job = _seller_job("The On Target Earnings (OTE) range for this role is $250,000 - $300,000.")
    job.disclosed_pay_basis = "base"
    stated = _compare(_terms(**SELLER), job=job).stated
    assert (stated.measure.figure, stated.measure.offer, stated.measure.position) == ("base", 160_000, "below")


@pytest.mark.parametrize(
    ("over", "status"),
    [
        ({"disclosed_currency": "EUR"}, "currency_differs"),
        ({"disclosed_pay_period": "hour", "disclosed_base_min": 90, "disclosed_base_max": 110}, "period_differs"),
        ({"disclosed_pay_basis": "unclear"}, "basis_unclear"),
        ({"disclosed_base_min": None, "disclosed_base_max": None}, "not_stated"),
        ({"disclosed_base_min": None, "disclosed_base_max": None, "structured_at": None}, "not_read"),
    ],
    ids=["another-currency", "hourly-rate", "unclear-basis", "none-stated", "not-read"],
)
def test_a_posting_band_of_another_kind_is_said_to_be_so_and_never_placed(over, status):
    stated = _compare(job=_job(**over)).stated
    assert stated.status == status
    assert stated.measure is None or stated.measure.position is None
    # The estimate is its own evidence and is still compared.
    assert _compare(job=_job(**over)).estimated.status == "compared"


@pytest.mark.parametrize(
    ("low", "high", "offer", "position"),
    [(None, 220_000, 200_000, None), (None, 220_000, 230_000, "above"), (180_000, None, 170_000, "below"),
     (180_000, None, 200_000, None)],
    ids=["up-to-under", "up-to-over", "from-under", "from-over"],
)
def test_a_range_with_one_edge_has_no_middle_and_places_only_past_its_edge(low, high, offer, position):
    measure = _compare(_terms(base=offer), job=_job(disclosed_base_min=low, disclosed_base_max=high)).stated.measure
    assert (measure.middle, measure.difference, measure.position) == (None, None, position)


def test_an_estimate_in_another_currency_keeps_its_figures_but_places_nothing():
    estimated = _compare(estimate={**ESTIMATE, "comp_currency": "GBP"}).estimated
    assert estimated.status == "currency_differs"
    assert estimated.total.middle == 300_000
    assert estimated.total.position is None and estimated.base.position is None


def test_an_offer_in_another_currency_than_both_is_compared_with_neither():
    compared = _compare(currency="CAD")
    assert (compared.stated.status, compared.estimated.status) == ("currency_differs", "currency_differs")


def test_missing_pay_evidence_is_said_and_never_read_as_zero():
    compared = _compare(estimate={name: None for name in ESTIMATE}, job=_job(disclosed_base_min=None, disclosed_base_max=None))
    assert compared.stated.status == "not_stated"
    assert compared.estimated.status == "no_estimate"
    assert compared.estimated.base is None and compared.estimated.total is None


def test_an_estimate_for_a_level_that_is_a_guess_is_not_this_roles_level():
    estimated = _compare(job=_job(level_basis="none")).estimated
    assert estimated.status == "level_unplaced"
    assert estimated.base is None and estimated.total is None


@pytest.mark.asyncio
async def test_an_estimate_borrowed_from_another_family_keeps_its_ranges_and_places_nothing():
    # The seed's own provenance for a role of no family: the reference family's figure.
    seed = await StaticCompProvider().lookup(CompContext(
        company="google", band=LevelBand.STAFF, family=None, location_group=None, country="US", title="any title",
    ))
    assert seed is not None
    borrowed = {**ESTIMATE, "comp_provenance": seed.source}

    recruiter = _compare(job=_job(family="people_recruiting"), estimate=borrowed).estimated
    assert recruiter.status == "family_borrowed"
    assert (recruiter.base.middle, recruiter.total.middle) == (210_000, 300_000)
    assert recruiter.base.position is None and recruiter.total.position is None
    assert recruiter.base.offer is None and recruiter.total.offer is None
    # The family's own figure, and one that names no family, are compared.
    engineer = _compare(job=_job(family=REFERENCE_FAMILY), estimate=borrowed).estimated
    assert engineer.status == "compared" and engineer.base.position is not None
    own = {**ESTIMATE, "comp_provenance": "Google L6 estimated median (people_recruiting)"}
    assert _compare(job=_job(family="people_recruiting"), estimate=own).estimated.status == "compared"


def test_an_offer_with_no_base_is_missing_the_figure_and_not_below_every_range():
    compared = _compare(_terms(base=None))
    assert compared.stated.status == "offer_figure_missing"
    assert compared.estimated.status == "offer_figure_missing"
    assert compared.estimated.total.position is None


def test_an_offer_on_no_application_has_no_evidence_and_unreadable_terms_no_figures():
    loose = compare_offer(_terms(), "USD", job=None, estimate=None, source="roleband", valuation=None)
    assert (loose.stated.status, loose.estimated.status) == ("no_role", "no_role")
    unreadable = compare_offer(None, "USD", job=_job(), estimate=ESTIMATE, source="roleband", valuation=None)
    assert unreadable.offer is None
    assert (unreadable.stated.status, unreadable.estimated.status) == ("offer_figure_missing", "offer_figure_missing")
