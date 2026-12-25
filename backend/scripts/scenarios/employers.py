"""The invented employers, and the pay ladder each one is given.

No scenario puts words in a real employer's mouth: every company here is made
up, its careers pages live under `.invalid`, and nothing can scan it. Each has
one habit real postings show (a pay zone table, headings that are only bold
text, a German page), so a reader meets the variety across employers, as they
would on a real board.

The ladders are our own pay rows for these companies, entered the way a person
would enter them, which is what lets the estimate, the split and the caution
appear beside invented postings.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: Reserved by RFC 2606: an address under it can never reach a real site.
HOST = "https://jobs.example.invalid"

ENG, EM, PM, DS = "software_engineering", "engineering_management", "product_management", "data_science"


@dataclass(frozen=True)
class Rung:
    """One level's pay in one family. No stock or bonus means only the base is known."""

    family: str
    band: str
    label: str
    base: int
    stock: int | None = None
    bonus: int | None = None


@dataclass(frozen=True)
class Employer:
    slug: str
    name: str
    city: str
    #: Two paragraphs in the employer's own voice, opening every posting of theirs.
    about: tuple[str, str]
    headcount: int
    color: str
    #: A ticker makes the company public, with a price history for the stock screens.
    ticker: str | None = None
    price: float = 0.0
    ladder: tuple[Rung, ...] = field(default=())
    country: str = "US"
    currency: str = "USD"
    #: The day it moved its careers page: its roles are listed again under new
    #: numbers, and nothing reads the old page any more.
    moved: int | None = None


def _ladder(*bands: tuple[str, str, int, int, int]) -> tuple[Rung, ...]:
    """An engineering ladder with stock and bonus, and the management and product
    ladders most companies pay slightly above it."""
    rungs = [Rung(ENG, band, label, base, stock, bonus) for band, label, base, stock, bonus in bands]
    rungs += [Rung(EM, band, f"M{label[-1]}", round(base * 1.06), round(stock * 1.1), bonus)
              for band, label, base, stock, bonus in bands[1:]]
    rungs += [Rung(PM, band, f"P{label[-1]}", round(base * 0.97), round(stock * 0.9), bonus)
              for band, label, base, stock, bonus in bands]
    return tuple(rungs)


EMPLOYERS: tuple[Employer, ...] = (
    Employer(
        "tarnwick-pay", "Tarnwick Pay", "San Francisco, CA",
        ("Tarnwick Pay moves money for small businesses: card payments at the counter, payouts the same evening, "
         "and a ledger the owner can read. Two hundred thousand shops in eleven countries close their day with us.",
         "We are 3,400 people, listed since 2021, and still run the ledger as one team would: every engineer can "
         "read every service, and nobody ships a change to a balance without a second pair of eyes."),
        3400, "#0f6b5c", ticker="TRNW", price=84.2,
        ladder=_ladder(("senior", "E5", 206000, 118000, 26000), ("staff", "E6", 248000, 210000, 42000),
                       ("principal", "E7", 296000, 380000, 66000), ("director_plus", "E8", 330000, 520000, 90000)),
    ),
    Employer(
        "osprelle-robotics", "Osprelle Robotics", "Seattle, WA",
        ("Osprelle Robotics builds arms that load and unload trucks. Our machines work beside people in forty "
         "warehouses, through dust, cold and the week before the holidays.",
         "We are 620 people across Seattle and Austin, privately held, and close enough to the hardware that most "
         "software engineers have had grease on a laptop."),
        620, "#b4511f",
        # Base only: the estimate knows the salary and says bonus and equity are unknown.
        ladder=(Rung(ENG, "senior", "S3", 191000), Rung(ENG, "staff", "S4", 226000),
                Rung(PM, "senior", "P3", 184000), Rung("hardware_engineering", "senior", "H3", 188000)),
    ),
    Employer(
        "quillfern", "Quillfern", "San Francisco, CA",
        ("Quillfern makes writing tools for people who are paid to be precise: lawyers, translators, technical "
         "writers. Our models suggest; the writer decides; the document keeps a record of both.",
         "We are 210 people. Research and product sit in the same room, and a paper that does not reach the editor "
         "within two quarters is a paper we got wrong."),
        210, "#5b3fa8",
        ladder=_ladder(("senior", "L4", 232000, 160000, 0), ("staff", "L5", 284000, 310000, 0),
                       ("principal", "L6", 340000, 560000, 0)),
    ),
    Employer(
        "corvane-systems", "Corvane Systems", "Washington, DC",
        ("Corvane Systems keeps public services running when someone is trying to stop them. We watch networks for "
         "hospitals, water utilities and three federal agencies.",
         "We are 1,900 people with offices in Washington, Denver and New York. Much of the work is quiet, and we "
         "like it that way."),
        1900, "#1d3f72", ticker="CRVN", price=41.65,
        ladder=_ladder(("senior", "IC4", 178000, 52000, 18000), ("staff", "IC5", 212000, 88000, 27000),
                       ("principal", "IC6", 246000, 140000, 38000)),
    ),
    Employer(
        "bluecask-analytics", "Bluecask Analytics", "Austin, TX",
        ("Bluecask Analytics tells restaurants and bars what tomorrow will look like: how many covers, which kegs, "
         "how many people on the floor. Nine thousand venues open the app before they open the doors.",
         "We are 480 people, most of them in Austin. Half of us have worked a Friday night service, and it shows in "
         "what we build."),
        480, "#16557f",
    ),
    Employer(
        "lindenport", "Lindenport", "London, United Kingdom",
        ("Lindenport is a savings bank without branches. A million people in the UK keep a rainy-day pot with us, "
         "and we lend against it to first-time buyers.",
         "We are 850 people in London and Leeds, regulated, profitable, and proud of how boring our outages have "
         "become."),
        850, "#7a2f3d", country="GB", currency="GBP",
        ladder=(Rung(ENG, "senior", "G6", 98000, 22000, 9000), Rung(ENG, "staff", "G7", 126000, 40000, 14000)),
    ),
    Employer(
        "halvorsen-netz", "Halvorsen Netz", "Berlin, Germany",
        ("Halvorsen Netz betreibt Stromnetze in Norddeutschland und entwickelt die Software, die sie im "
         "Gleichgewicht hält. Wenn der Wind dreht, merken das zuerst unsere Systeme.",
         "Wir sind 1.100 Menschen in Berlin, Hamburg und Kiel. Bei uns arbeiten Leitstelle und Entwicklung Tür an "
         "Tür, und beide Seiten wissen, wie sich ein Störfall anfühlt."),
        1100, "#20614a", country="DE", currency="EUR",
    ),
    Employer(
        "miralba-salud", "Miralba Salud", "Madrid, Spain",
        ("Miralba Salud conecta a pacientes crónicos con su equipo médico entre visita y visita. Trescientas "
         "clínicas en España y México siguen cada día a sus pacientes con nuestra plataforma.",
         "Somos 340 personas en Madrid, Valencia y Ciudad de México. Aquí las decisiones de producto se toman "
         "con una enfermera en la sala."),
        340, "#a83b57", country="ES", currency="EUR",
    ),
    Employer(
        "yunqiao-cloud", "Yunqiao Cloud", "Shanghai, China",
        ("云桥科技为中小制造企业提供生产排程和质量追溯的云服务。"
         "目前有两千多家工厂每天用我们的系统安排班次、跟踪物料。",
         "我们在上海、苏州和新加坡共有六百人。"
         "工程师每季度至少去一次工厂，看看自己写的代码在车间里是什么样子。"),
        600, "#2f7fb5", country="CN", currency="CNY",
    ),
    Employer(
        "wexcombe-labs", "Wexcombe Labs", "New York, NY",
        ("Wexcombe Labs is eleven people building a planner for community gardens. We raised a seed round in the "
         "spring and spent the summer with our hands in the soil.",
         "Everyone here talks to gardeners every week. If that sounds like a distraction, we are probably not for "
         "you."),
        11, "#4c7a2a",
    ),
    Employer(
        "ardenfold", "Ardenfold", "New York, NY",
        ("Ardenfold publishes the software behind nine hundred local newspapers: the page, the paywall and the "
         "printing slot at two in the morning.",
         "We are 260 people in New York and Chicago. Deadlines here are real, and so is the coffee."),
        260, "#3a3a3a",
    ),
    Employer(
        "novaquay-freight", "Novaquay Freight", "Austin, TX",
        ("Novaquay Freight finds a truck for a load in under four minutes. Behind that sit forty thousand carriers, "
         "a map of every loading dock we have ever argued with, and a pricing model we retrain nightly.",
         "We are 730 people in Austin, Atlanta and Toronto, and we answer our own support line one day a quarter."),
        730, "#c07a12",
        ladder=_ladder(("senior", "N4", 184000, 64000, 22000), ("staff", "N5", 221000, 118000, 31000)),
    ),
    Employer(
        "fennimore-tools", "Fennimore Tools", "Chicago, IL",
        ("Fennimore Tools rents out diggers, drills and scaffolding, and builds the software that knows where each "
         "one is and when it last had its oil changed.",
         "We are 540 people in Chicago and Denver. The yard opens at six; the engineers, mercifully, do not."),
        540, "#8a6d1c", moved=-8,
    ),
)

BY_SLUG = {employer.slug: employer for employer in EMPLOYERS}
