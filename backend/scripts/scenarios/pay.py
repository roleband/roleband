"""Every way a posting states pay, with what the app must read from it.

Each case becomes a posting of its own, so the sentence is met where a person
meets it: inside a full posting, beside a benefits list whose dollar amounts are
not pay. docs/pay.md owns the rules; this is the list of sentences a release is
checked against.

A case with a `gap` states what a reader of the sentence would say and the app
does not yet, and in `today` what the app reads instead. The check expects that
one wrong answer: it fails on any other, and when the answer turns right, so the
mark leaves in the change that closes the gap.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from scripts.scenarios.prose import Block

Period = Literal["year", "month", "hour", "unclear"]
Basis = Literal["base", "total", "unclear"]


@dataclass(frozen=True)
class Stated:
    """The band a posting states, as the app stores it."""

    low: float
    high: float
    currency: str = "USD"
    period: Period = "year"
    basis: Basis = "base"
    bonus: float | None = None


@dataclass(frozen=True)
class PayCase:
    id: str
    company_slug: str
    craft: str
    title: str
    place: str
    #: The posting's words about pay: a sentence, several, or blocks of its own.
    says: str | Sequence[Block]
    #: None: the posting states no pay the app may show.
    reads: Stated | None
    #: What the person sees on the posting's pay panel.
    shows: str
    #: Words the posting's page must carry.
    sees: tuple[str, ...] = ()
    gap: str | None = None
    #: What the app reads instead, for a case with a gap.
    today: Stated | None = None
    #: The whole posting is in the employer's own language.
    native: bool = False

    def blocks(self) -> list[Block]:
        if isinstance(self.says, str):
            return [("h", "Compensation"), ("p", self.says)]
        return list(self.says)


SF, SEATTLE, DC = "San Francisco, CA", "Seattle, WA", "Washington, DC"
AUSTIN, NYC, DENVER = "Austin, TX", "New York, NY", "Denver, CO"
LONDON, BERLIN, TORONTO = "London, United Kingdom", "Berlin, Germany", "Toronto, Canada"

PAY_CASES: tuple[PayCase, ...] = (
    # ---- a yearly base, in the forms employers write it ------------------- #
    PayCase(
        "base-range", "tarnwick-pay", "software", "Senior Software Engineer, Payouts", SF,
        "The annual base salary range for this role is $180,000 - $240,000, plus equity and benefits.",
        Stated(180000, 240000), "The stated base leads, with estimated bonus and equity added to a total.",
        ("$180K",),
    ),
    PayCase(
        "base-one-figure", "tarnwick-pay", "software", "Senior Software Engineer, Disputes", SF,
        "The base salary for this role is $215,000 per year.",
        Stated(215000, 215000), "One figure, never a range from the figure to itself.", ("$215K",),
    ),
    PayCase(
        "base-short-form", "novaquay-freight", "software", "Senior Software Engineer, Dispatch", AUSTIN,
        "Compensation: $170K - $210K",
        Stated(170000, 210000), "Thousands written as K read as thousands.",
    ),
    PayCase(
        "base-code-no-sign", "osprelle-robotics", "software", "Senior Software Engineer, Fleet Services", SEATTLE,
        "USA, WA, Seattle - 179,900.00 - 243,400.00 USD annually",
        Stated(179900, 243400), "A currency code after the amounts, cents and all.",
    ),
    PayCase(
        "base-lowest-to-highest-market", "corvane-systems", "software", "Senior Software Engineer, Sensor Platform", DENVER,
        "Base pay ranges from $133,900/year in our lowest geographic market up to $231,400/year in our highest "
        "geographic market. Pay is based on several factors including market location.",
        Stated(133900, 231400), "One wide band from the lowest market to the highest.",
    ),
    # ---- the words pay transparency laws ask for --------------------------- #
    PayCase(
        "law-california", "quillfern", "ml", "Staff Machine Learning Engineer, Evaluation", SF,
        "In accordance with California law, the expected salary range for this position is $255,000 - $310,000. The "
        "actual offer depends on experience, skills and location within the state.",
        Stated(255000, 310000), "The legal sentence reads as the pay it states.",
    ),
    PayCase(
        "law-new-york", "ardenfold", "product", "Senior Product Manager, Subscriptions", NYC,
        "Under the New York City Pay Transparency Law, Ardenfold is required to provide a reasonable estimate of the "
        "compensation range for this role. The good faith salary range is $160,000 - $200,000.",
        Stated(160000, 200000), "The same, and nothing estimated for an employer with no pay data.",
    ),
    PayCase(
        "law-colorado", "corvane-systems", "security", "Senior Security Engineer, Detection", DENVER,
        "Under the Colorado Equal Pay for Equal Work Act, the expected salary range is $152,000 - $186,000. Benefits "
        "include a 401(k) with matching contributions. Applications close when the role is filled.",
        Stated(152000, 186000), "The 401(k) beside the range is not read as pay.",
    ),
    PayCase(
        "law-washington", "osprelle-robotics", "product", "Senior Product Manager, Safety", SEATTLE,
        "The pay scale for this position is $155,000 - $195,000, eligible for bonus and equity.",
        Stated(155000, 195000), "Eligible for bonus and equity means the range is the base.",
    ),
    # ---- several bands in one posting --------------------------------------- #
    PayCase(
        "zones", "tarnwick-pay", "management", "Engineering Manager, Ledger", "Remote, United States",
        [("h", "Pay by location"),
         ("ul", ["US Zone A: $246,000 - $295,000", "US Zone B: $221,000 - $266,000",
                 "US Zone C: $197,000 - $236,000"])],
        Stated(246000, 295000), "The first zone is shown; the text below lists all three.",
    ),
    PayCase(
        "by-city", "novaquay-freight", "management", "Senior Engineering Manager, Marketplace", NYC,
        "For San Francisco based hires: $230,000 - $288,000. For New York based hires: $220,000 - $275,000. For "
        "Austin based hires: $200,000 - $250,000.",
        Stated(220000, 275000), "The band for the posting's own city, New York.",
    ),
    PayCase(
        "by-level", "osprelle-robotics", "software", "Staff Software Engineer, Motion Planning", SEATTLE,
        "The base salary range is 188,000 USD - 238,750 USD for Level 4, and 220,000 USD - 292,000 USD for Level 5.",
        Stated(188000, 238750), "The first level's band, never the two merged into one.",
    ),
    PayCase(
        "in-a-table", "corvane-systems", "program", "Senior Technical Program Manager, Resilience", DC,
        [("h", "Compensation"),
         ("p", "The range depends on where you work."),
         ("table", [("Location", "Annual base salary range"), ("Washington, DC", "$168,000 - $204,000"),
                    ("New York, NY", "$176,000 - $214,000"), ("Denver, CO", "$154,000 - $187,000")])],
        Stated(168000, 204000), "Read out of a table, for the posting's own city.",
    ),
    # ---- rates --------------------------------------------------------------- #
    PayCase(
        "hourly-range", "bluecask-analytics", "design", "Senior Product Designer, Contract", AUSTIN,
        "This is a twelve month contract. The hourly rate is $75 - $95 per hour.",
        Stated(75, 95, period="hour"), "The posted rate, with the full-time year worked out beside it.", ("/ hr",),
    ),
    PayCase(
        "hourly-cents", "novaquay-freight", "data", "Senior Data Scientist, Contract", AUSTIN,
        "Pay range: $68.25 - $84.50 an hour.",
        Stated(68.25, 84.5, period="hour"), "Cents are kept.", ("$68.25",),
    ),
    PayCase(
        "monthly", "wexcombe-labs", "software", "Senior Software Engineer, Garden Planner", NYC,
        "Salary: $12,000 - $15,000 per month.",
        Stated(12000, 15000, period="month"), "A monthly salary, not a very small yearly one.", ("/ mo",),
    ),
    PayCase(
        "weekly", "ardenfold", "design", "Staff Product Designer, Print", NYC,
        "The salary range is $4,000 - $5,200 per week.",
        None, "A weekly figure is not shown as pay: no unit the app can compare.",
    ),
    # ---- more than the base --------------------------------------------------- #
    PayCase(
        "base-plus-bonus", "corvane-systems", "product", "Senior Product Manager, Reporting", DC,
        "Base salary range: $150,000 - $190,000. Annual bonus target of 15%.",
        Stated(150000, 190000, bonus=0.15), "The stated 15% bonus replaces the estimated one.",
    ),
    PayCase(
        "base-bonus-equity-line", "tarnwick-pay", "product", "Staff Product Manager, Merchant Lending", SF,
        "US: $226,000 - $281,000 + 25% bonus target + equity + benefits",
        Stated(226000, 281000, bonus=0.25), "Base and bonus stated in one line, equity estimated.",
    ),
    PayCase(
        "bonus-of-salary", "tarnwick-pay", "data", "Senior Data Scientist, Fraud", SF,
        "Base salary: $180,000 - $220,000. Target bonus: 15% of base salary. New hires receive an equity grant of "
        "$200,000 in restricted stock.",
        Stated(180000, 220000, bonus=0.15), "Base, a stated 15% bonus, and a grant that is not mistaken for salary.",
        gap="The bonus is not read when the words are 'Target bonus: 15% of base salary'.",
        today=Stated(180000, 220000),
    ),
    PayCase(
        "total", "quillfern", "ml", "Principal Research Engineer, Alignment", SF,
        "The total compensation range is $480,000 - $620,000.",
        Stated(480000, 620000, basis="total"), "Posted total compensation, with no invented split.",
    ),
    PayCase(
        "total-target", "bluecask-analytics", "product", "Staff Product Manager, Forecasting", AUSTIN,
        "Total target compensation: $240,000 - $290,000 (base plus bonus).",
        Stated(240000, 290000, basis="total"), "A total, so never added to again.",
        gap="Read as base salary, so a bonus and equity are estimated on top of a total.",
        today=Stated(240000, 290000),
    ),
    PayCase(
        "ote", "bluecask-analytics", "sales", "Senior Account Executive, Restaurant Groups", AUSTIN,
        "On-target earnings (OTE): $240,000 - $300,000.",
        Stated(240000, 300000, basis="total"), "On-target earnings, base plus commission, not total pay.",
        ("On-target earnings",),
    ),
    PayCase(
        "base-beside-ote", "bluecask-analytics", "sales", "Principal Account Executive, Enterprise", AUSTIN,
        "Base salary range: $150,000 - $190,000. OTE range: $300,000 - $380,000.",
        Stated(150000, 190000), "The base is the pay shown; the OTE stays in the text.",
    ),
    PayCase(
        "ote-one-figure", "bluecask-analytics", "sales", "Senior Account Executive, Breweries", AUSTIN,
        "OTE: $260,000, uncapped.",
        Stated(260000, 260000, basis="total"), "One figure of on-target earnings.",
        gap="A single on-target figure is not read.",
    ),
    # ---- the posting leaves it open ------------------------------------------ #
    PayCase(
        "unclear-basis", "bluecask-analytics", "sales", "Staff Account Executive, Hotels", AUSTIN,
        "Pay Range: $190,000 - $250,000",
        Stated(190000, 250000, basis="unclear"), "Shown whole, saying the posting does not say what it covers.",
        ("doesn't say whether",),
    ),
    PayCase(
        "boilerplate-only", "tarnwick-pay", "program", "Staff Technical Program Manager, Data Residency", SF,
        "Tarnwick Pay provides pay transparency in line with applicable law. Pay depends on experience, skills and "
        "location, and your recruiter will share the range for your location during the process.",
        None, "No stated pay. The estimate alone, marked as one.",
    ),
    PayCase(
        "competitive", "osprelle-robotics", "software", "Senior Software Engineer, Simulation", SEATTLE,
        "We offer a competitive salary and meaningful equity.",
        None, "No stated pay. An estimated base, with bonus and equity unknown.", ("Estimated base",),
    ),
    PayCase(
        "open-top", "novaquay-freight", "software", "Staff Software Engineer, Pricing", AUSTIN,
        "Base salary starting at $200,000, depending on experience.",
        None, "Starting at is half a range, so it is left in the text and not shown as pay.",
    ),
    PayCase(
        "two-prices", "corvane-systems", "software", "Staff Software Engineer, Identity", DC,
        "Salary: $190,000 - $232,000. For candidates in the Washington metropolitan area the salary range is "
        "$205,000 - $246,000.",
        Stated(205000, 246000), "The band for the posting's own city, not the general one before it.",
        gap="'The Washington metropolitan area' is not read as Washington, DC, so the general band is shown.",
        today=Stated(190000, 232000),
    ),
    # ---- dollar amounts that are not pay --------------------------------------- #
    PayCase(
        "not-pay-perks", "ardenfold", "software", "Senior Software Engineer, Paywall", NYC,
        "Sign-on bonus of $20,000 - $40,000. Relocation support of $10,000 - $20,000. We match your 401(k) up to "
        "$10,000 per year.",
        None, "Sign-on, relocation and retirement amounts never become a salary.",
    ),
    PayCase(
        "not-pay-company-numbers", "novaquay-freight", "product", "Senior Product Manager, Carriers", AUSTIN,
        "We raised $240,000,000 last year and move 150,000 - 200,000 loads a month, worth $300,000,000 - "
        "$340,000,000.",
        None, "Funding, volumes and revenue never become a salary.",
    ),
    PayCase(
        "not-pay-stipend-first", "wexcombe-labs", "product", "Senior Product Manager, Community", NYC,
        "Phone stipend: $1,000 - $1,500 per month. Salary range: $150,000 - $180,000.",
        Stated(150000, 180000), "The salary wins over the stipend written before it.",
    ),
    # ---- other currencies and number styles -------------------------------------- #
    PayCase(
        "pounds", "lindenport", "software", "Senior Software Engineer, Savings", LONDON,
        "The salary range is £85,000 - £110,000, plus a discretionary bonus.",
        Stated(85000, 110000, "GBP"), "Pounds stay pounds; the pay filter compares them in dollars.", ("£85K",),
    ),
    PayCase(
        "pounds-short-form", "lindenport", "management", "Engineering Manager, Mortgages", LONDON,
        "Salary: £110k-£135k",
        Stated(110000, 135000, "GBP"), "Lower-case k, no spaces.",
    ),
    PayCase(
        "pounds-unmarked", "lindenport", "data", "Senior Data Scientist, Credit Risk", LONDON,
        "Pay Range: £80,000 - £104,000",
        Stated(80000, 104000, "GBP", basis="unclear"),
        "Outside the US and Canada an unmarked range is not assumed to be base.", ("doesn't say whether",),
    ),
    PayCase(
        "euros-german-numbers", "halvorsen-netz", "management", "Leiter Softwareentwicklung, Laststeuerung", BERLIN,
        "Gehaltsspanne: 104.800 € - 125.700 € brutto pro Jahr.",
        Stated(104800, 125700, "EUR", basis="unclear"), "Points group thousands, and the euro sign trails.", native=True,
    ),
    PayCase(
        "euros-english-text", "halvorsen-netz", "software", "Senior Software Engineer, Grid Forecasting", BERLIN,
        "Salary: EUR 78.000 - 96.000 gross per year",
        Stated(78000, 96000, "EUR"), "Seventy-eight thousand, not seventy-eight.",
    ),
    PayCase(
        "canadian-dollars", "novaquay-freight", "software", "Senior Software Engineer, Customs", TORONTO,
        "The range is CA$142,000 - CA$190,000.",
        Stated(142000, 190000, "CAD"), "Canadian dollars, never shown as US ones.",
    ),
    PayCase(
        "yuan-monthly", "yunqiao-cloud", "software", "高级软件工程师，排程引擎", "Shanghai, China",
        "薪资范围：CNY 45,000 - 65,000 每月，十五薪。",
        Stated(45000, 65000, "CNY", "month", "unclear"), "A monthly salary in yuan, in a Chinese posting.",
        gap="每月 is not read as a month, and no yearly salary is that small, so no pay is shown.", native=True,
    ),
    PayCase(
        "euros-spanish", "miralba-salud", "product", "Jefa de Producto, Seguimiento a Distancia", "Madrid, Spain",
        "Salario: 62.000 € - 78.000 € brutos anuales según experiencia.",
        Stated(62000, 78000, "EUR", basis="unclear"), "Euros in a Spanish posting.", native=True,
    ),
)
