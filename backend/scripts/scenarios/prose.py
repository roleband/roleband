"""What a posting says, and the markup it says it in.

Real postings run from sixty words to three thousand, most of them between six
hundred and fifteen hundred, and employers mark them up in ways that matter to
the app: true headings, bold text standing in for headings, escaped HTML, plain
lines, bullets typed by hand. `compose` writes the words for a craft at a
length, and `render` writes them in one of those shapes. The same key always
gives the same words.
"""

from __future__ import annotations

import html
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from scripts.scenarios.employers import Employer

#: One block of a posting: a heading, a paragraph, a list or a table's rows.
Block = tuple[Literal["h"], str] | tuple[Literal["p"], str] | tuple[Literal["ul"], Sequence[str]] | tuple[
    Literal["table"], Sequence[Sequence[str]]]


@dataclass(frozen=True)
class Craft:
    """What a posting for one kind of work says about the work and the person."""

    mission: tuple[str, ...]
    duties: tuple[str, ...]
    must: tuple[str, ...]
    nice: tuple[str, ...]


CRAFTS: dict[str, Craft] = {
    "software": Craft(
        mission=(
            "You will join the team that owns the services everything else here stands on. The work is part new "
            "systems, part careful surgery on ones that already carry real traffic, and you will be trusted with both.",
            "This team exists because three product groups kept building the same thing three ways. You will find the "
            "common shape, build it once, and make moving to it easier than staying put.",
        ),
        duties=(
            "Design, build and run backend services that handle tens of thousands of requests a second, and carry the "
            "pager for them one week in eight.",
            "Turn an unclear request into a written design with its trade-offs, and take it through review with the "
            "teams it affects.",
            "Find the slowest and least reliable parts of the platform with measurements rather than opinions, and fix "
            "them in the order that helps customers.",
            "Lead migrations that finish: dual writes, backfills, a comparison you trust, and the old path deleted.",
            "Review code so that the author learns something and the change gets better.",
            "Write the runbook before the incident, and the review after it.",
            "Work with product managers to cut scope without cutting the reason for the project.",
            "Mentor two or three engineers, formally or not, and help hire the next ones.",
            "Keep the build under ten minutes and the deploy boring.",
        ),
        must=(
            "7+ years of professional software engineering, with at least three owning services in production",
            "Strong command of one of Go, Python, Java or Rust, and the willingness to read the others",
            "Deep experience with relational databases such as PostgreSQL, including query plans, locking and schema "
            "changes under load",
            "A record of leading projects that crossed team boundaries and shipped",
            "Experience with distributed systems: retries, idempotency, ordering, and what happens when they are absent",
            "Clear writing. Most decisions here are made in documents",
        ),
        nice=(
            "Experience with Kafka or another event log at scale",
            "Hands-on work with Kubernetes, Terraform and AWS",
            "Time spent in a regulated industry, or on a system that was audited",
            "Contributions to an open source project that people depend on",
        ),
    ),
    "management": Craft(
        mission=(
            "You will lead two teams of six to eight engineers each, and through them a part of the product that "
            "customers notice within a minute when it stops. You will have good people, a real roadmap and a few "
            "decisions that have been waiting for you.",
        ),
        duties=(
            "Hire, coach and keep strong engineers, and deal early and kindly with it when something is not working.",
            "Set quarterly goals with your product and design partners, and say no to the fourth priority out loud.",
            "Hold the technical bar: read designs, ask the question nobody wants to ask, and know when to leave it to "
            "the team.",
            "Own delivery. When a date moves, the people waiting for it hear so from you first.",
            "Run an on-call rota that a parent of small children would accept.",
            "Grow the next two technical leads from inside the team.",
            "Represent engineering in planning with finance, legal and support.",
        ),
        must=(
            "4+ years managing software engineers, including at least one team you built from scratch",
            "A technical background deep enough to challenge an architecture and be thanked for it",
            "Experience with performance conversations at both ends of the range",
            "A track record of shipping with cross-functional partners over several quarters",
            "Comfort with ambiguity, and the habit of writing down what you decided and why",
        ),
        nice=(
            "Experience managing managers",
            "Background in payments, logistics or another domain where mistakes cost money the same day",
            "Having led a team through a reorganisation and kept most of it",
        ),
    ),
    "product": Craft(
        mission=(
            "You will own a product area end to end: the customers it serves, the problem it solves next, and the "
            "number that says whether it worked. The area is live, used daily, and has more good ideas than capacity.",
            "This is a new area with one large customer waiting and twenty more watching. You will decide what the "
            "first year looks like and what it leaves out.",
        ),
        duties=(
            "Spend part of every week with customers, and bring back what they did rather than what they said.",
            "Write the strategy for your area in two pages that engineering, design and sales all recognise.",
            "Turn it into a roadmap with a small number of bets, each with a way to know it failed.",
            "Define metrics with data science, and look at them before the review meeting, not in it.",
            "Work daily with an engineering lead and a designer, and protect their time.",
            "Take launches through legal, risk, support and marketing without surprises.",
            "Decide what to stop. Something should leave the product every quarter.",
        ),
        must=(
            "6+ years in product management, with products used by businesses or by millions of people",
            "Evidence of shipping something hard and staying long enough to see whether it worked",
            "Fluency with data: SQL you write yourself, experiments you can explain to a sceptic",
            "Written communication that shortens meetings",
            "Experience working directly with engineers on technically deep products",
        ),
        nice=(
            "Experience with APIs or developer products",
            "A background in design, engineering or support",
            "Experience pricing a product and changing the price later",
        ),
    ),
    "program": Craft(
        mission=(
            "You will run the programs that no single team can finish alone. Right now that means a data residency "
            "deadline that has a lawyer attached, and a reliability effort that needs one plan instead of five.",
        ),
        duties=(
            "Build one plan across engineering, security, legal and operations, and keep it true every week.",
            "Find the dependency that will hurt in two months and deal with it this month.",
            "Run reviews where decisions are made, recorded and not reopened.",
            "Track risks with owners and dates, and escalate while there is still time to act.",
            "Give leadership a status they can trust in under a minute.",
            "Improve how teams plan, starting with taking a meeting away.",
        ),
        must=(
            "7+ years leading technical programs across several engineering teams",
            "Enough technical depth to follow a design review and spot what was not said",
            "Experience with compliance or infrastructure programs that had a fixed external date",
            "A calm and direct style when a program is late",
        ),
        nice=(
            "An engineering background, or a degree in a technical field",
            "Experience with SOC 2, ISO 27001 or data residency requirements",
        ),
    ),
    "data": Craft(
        mission=(
            "You will be the first person teams turn to when a number matters. The team runs the experiment platform, "
            "owns the metrics the company steers by, and answers the questions behind the questions.",
        ),
        duties=(
            "Design and read experiments, including the ones where a clean randomisation is not possible.",
            "Build forecasts that people plan staffing around, and publish how wrong they were.",
            "Own the definitions of a handful of company metrics and defend them against improvement.",
            "Write SQL and Python that a colleague can rerun in a year.",
            "Present findings to product leaders in plain words, with the uncertainty left in.",
            "Work with data engineering on models that are tested, documented and fresh by seven in the morning.",
        ),
        must=(
            "5+ years in data science or a quantitative research role close to a product",
            "Strong SQL, and Python or R for analysis you share",
            "Solid grounding in causal inference and experiment design",
            "The habit of asking what decision an analysis will change before starting it",
        ),
        nice=(
            "Experience with Bayesian methods or time series forecasting",
            "An advanced degree in statistics, economics or a related field",
            "Experience with dbt, Airflow or Spark",
        ),
    ),
    "ml": Craft(
        mission=(
            "You will train, evaluate and ship the models behind the product. We care about the evaluation as much as "
            "the model: if we cannot tell that a change is better, it does not go out.",
        ),
        duties=(
            "Own models from the first baseline through training, evaluation, release and monitoring.",
            "Build evaluation sets that catch the failures customers report, with examples a model must refuse.",
            "Make training runs reproducible, and cheap enough that trying an idea is not an event.",
            "Work with infrastructure engineers on serving: batching, quantisation, latency budgets.",
            "Read the literature, reproduce what matters, and say plainly when it does not replicate.",
            "Explain model behaviour to people who will be blamed for it.",
        ),
        must=(
            "6+ years in machine learning, with models you shipped still running somewhere",
            "Fluency in Python and PyTorch, and comfort reading systems code",
            "Experience with large-scale training or serving on GPUs",
            "Judgement about data: where it came from, what it leaves out, who it leaves out",
        ),
        nice=(
            "Publications, or an open source project others build on",
            "Experience with retrieval, ranking or recommendation systems",
            "Experience with CUDA or model compilers",
        ),
    ),
    "security": Craft(
        mission=(
            "You will help keep hospitals, water utilities and public agencies running while someone is actively "
            "trying to stop them. The team builds detection, answers when it fires, and feeds what it learns back in.",
        ),
        duties=(
            "Threat-model new services with the engineers who build them, early enough to change the design.",
            "Write detections, measure how often they are wrong, and retire the ones nobody acts on.",
            "Lead response to incidents, and the honest conversation afterwards.",
            "Review identity, access and secrets across cloud accounts, and close what should not be open.",
            "Work with customers' own security staff, some of whom are one person with a second job.",
        ),
        must=(
            "6+ years in security engineering or incident response",
            "Active Secret clearance, or the ability to obtain one. U.S. citizenship is required by the contract",
            "Hands-on experience securing AWS or Azure at scale",
            "Python or Go for the tools you will write",
            "Willingness to travel up to 15% to customer sites",
        ),
        nice=(
            "OSCP, GCIH or CISSP certification",
            "Experience with operational technology or industrial control systems",
        ),
    ),
    "sales": Craft(
        mission=(
            "You will open and grow accounts with restaurant groups of twenty to three hundred venues. The product "
            "sells itself in week three; your job is to get everyone to week three.",
        ),
        duties=(
            "Build and work a territory of about 120 named accounts, from first call to signed agreement.",
            "Run discovery with operations and finance leaders, and write a business case they can present without you.",
            "Bring in solutions engineers, legal and leadership at the right moment and not before.",
            "Forecast accurately. A lost deal called early is worth more than a hopeful one.",
            "Hand accounts to customer success with everything you learned.",
        ),
        must=(
            "5+ years selling software to mid-sized companies, with a record of meeting quota",
            "Experience with six-figure deals and cycles of three to nine months",
            "Comfort on a restaurant floor at four in the afternoon as well as in a boardroom",
            "A Salesforce pipeline other people can read",
        ),
        nice=(
            "Hospitality experience, on either side of the pass",
            "Spanish, which a third of our customers speak at work",
        ),
    ),
    "design": Craft(
        mission=(
            "You will design the parts of the product people use with wet hands, bad light and a queue forming. The "
            "constraint is the interesting part.",
        ),
        duties=(
            "Lead design for a product area from research to the last pixel of the error state.",
            "Prototype in code or close to it, and test with people doing the actual job.",
            "Grow the design system, and argue for removing components as often as adding them.",
            "Write the words as well as the layout.",
        ),
        must=(
            "6+ years designing software products, with a portfolio that shows decisions and not only screens",
            "Experience running your own research",
            "Strong command of accessibility: keyboard, contrast, screen readers, motion",
        ),
        nice=("Experience with point-of-sale or field tools", "Front-end skills in React and CSS"),
    ),
}

#: Paragraphs that long postings carry after the role itself.
FINE_PRINT: tuple[tuple[str, str], ...] = (
    ("How we hire", "The process is four conversations over about three weeks: a call with a recruiter, a working "
     "session with the hiring manager, a half day with the team, and a talk with someone from another department. "
     "We tell you what each one is for in advance, we send the exercise at least three days ahead, and we give "
     "feedback to everyone who reaches the team stage."),
    ("Equal opportunity", "{name} is an equal opportunity employer. We consider qualified applicants without regard to "
     "race, colour, religion, sex, sexual orientation, gender identity, national origin, disability, age, veteran "
     "status or any other characteristic protected by law. We also consider applicants with arrest and conviction "
     "records, in line with the San Francisco Fair Chance Ordinance and similar laws."),
    ("Accommodations", "If you need an adjustment at any point in the process, an interpreter, more time, a different "
     "format, write to accommodations@careers.example and a person will answer within two working days. Asking has "
     "no effect on the decision."),
    ("Where you will work", "Teams meet in the office on Tuesdays and Thursdays and choose the rest. If you live more "
     "than fifty miles from an office we will talk about what remote looks like for this team before you spend time "
     "interviewing, not after."),
    ("Visa sponsorship", "We sponsor visas for this role and have done so for one in five people on the team. We will "
     "ask whether you need sponsorship now or in the future, only so that we can start the paperwork on time."),
    ("Beware of fraud", "We never ask for money, bank details or equipment purchases during hiring, and we only write "
     "from our own domain. If a message claiming to be from us looks wrong, it probably is. Please report it."),
    ("Privacy", "We keep application data for twelve months so that we can consider you for other roles, and delete it "
     "sooner if you ask. Interview notes are visible to the hiring team only. We do not use automated tools to reject "
     "applications."),
    ("Background checks", "An offer depends on a background check carried out by an outside provider, in line with "
     "local law. We look at what is relevant to the role, and you will see the report before we act on it."),
)

BENEFITS: tuple[str, ...] = (
    "Medical, dental and vision cover for you and your family, with premiums paid in full on the standard plan",
    "401(k) with a company match of up to $10,000 per year",
    "20 weeks of paid leave for every new parent",
    "25 days of holiday, and a week at the end of December when the office closes",
    "A learning budget of $1,500 to $3,000 a year, spent as you see fit",
    "Wellness stipend of $100 per month",
    "Commuter benefits, and a bicycle room with showers",
    "Donation matching up to $5,000 per year",
)


def compose(
    key: str, craft: str, employer: Employer, *, pay: Sequence[Block] = (), length: Literal["short", "usual", "long"] = "usual",
    opening: str | None = None, extra: Sequence[Block] = (),
) -> list[Block]:
    """The words of one posting: about fifty words, about eight hundred, or about two and a half thousand."""
    text, choose = CRAFTS[craft], random.Random(key)
    mission = opening or choose.choice(text.mission)
    if length == "short":
        return [("p", mission), ("p", choose.choice(text.duties)), *pay, *extra]

    blocks: list[Block] = [
        ("h", f"About {employer.name}"), *(("p", paragraph) for paragraph in employer.about),
        ("h", "The role"), ("p", mission),
        ("h", "What you will do"), ("ul", list(text.duties)),
        ("h", "Minimum qualifications"), ("ul", list(text.must)),
        ("h", "Preferred qualifications"), ("ul", list(text.nice)),
        *extra, *pay,
    ]
    fine_print = [FINE_PRINT[0], *choose.sample(FINE_PRINT[1:], 4)]
    if length == "long":
        for other in (name for name in CRAFTS if name != craft):
            about = CRAFTS[other]
            blocks += [("h", f"The people you will work with: {other}"), *(("p", one) for one in about.mission),
                       ("ul", [*about.duties, *about.must])]
        fine_print = list(FINE_PRINT)
    blocks += [("h", "Benefits"), ("ul", list(BENEFITS))]
    for heading, paragraph in fine_print:
        blocks += [("h", heading), ("p", paragraph.replace("{name}", employer.name))]
    return blocks


# --------------------------------------------------------------------------- #
# Markup
# --------------------------------------------------------------------------- #

def _table(rows: Sequence[Sequence[str]]) -> str:
    # Each cell holds a paragraph, which is what a table pasted from a document has.
    cells = ("".join(f"<td><p>{html.escape(cell)}</p></td>" for cell in row) for row in rows)
    return f"<table><tbody>{''.join(f'<tr>{row}</tr>' for row in cells)}</tbody></table>"


def headings(blocks: Sequence[Block]) -> str:
    """Real headings, paragraphs and lists."""
    out = []
    for block in blocks:
        if block[0] == "h":
            out.append(f"<h3>{html.escape(block[1])}</h3>")
        elif block[0] == "p":
            out.append(f"<p>{html.escape(block[1])}</p>")
        elif block[0] == "ul":
            out.append("<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in block[1]) + "</ul>")
        else:
            out.append(_table(block[1]))
    # Recorded postings keep a line between blocks far more often than not.
    return "\n".join(out)


def bold(blocks: Sequence[Block]) -> str:
    """Bold paragraphs where headings should be, under a layer of inline styles."""
    page = headings(blocks).replace("<h3>", '<p style="margin:0in"><strong><span style="font-size:11pt">')
    return page.replace("</h3>", "</span></strong></p>").replace("<li>", '<li style="font-family:Arial">')


def escaped(blocks: Sequence[Block]) -> str:
    """The whole page escaped once more, as some boards deliver it."""
    return html.escape(headings(blocks))


def plain(blocks: Sequence[Block]) -> str:
    """No markup at all: lines and blank lines."""
    out = []
    for block in blocks:
        if block[0] == "ul":
            out.append("\n".join(block[1]))
        elif block[0] == "table":
            out.append("\n".join("  ".join(row) for row in block[1]))
        else:
            out.append(block[1])
    return "\n\n".join(out)


def typed_bullets(blocks: Sequence[Block]) -> str:
    """One paragraph broken by hand, with bullets typed as characters and a heading's emoji."""
    marks = random.Random(len(blocks))
    out = []
    for block in blocks:
        if block[0] == "h":
            out.append(f"<br><b>{marks.choice('🌱🥕🧤🌦️🐝')} {html.escape(block[1])}</b><br>")
        elif block[0] == "p":
            out.append(f"{html.escape(block[1])}<br><br>")
        elif block[0] == "ul":
            out.append("".join(f"• {html.escape(item)}<br>" for item in block[1]))
        else:
            out.append(_table(block[1]))
    return f"<div>{''.join(out)}</div>"


def nested(blocks: Sequence[Block]) -> str:
    """Lists inside lists: every second item belongs to the one before it."""
    page = []
    for block in blocks:
        if block[0] != "ul":
            page.append(headings([block]))
            continue
        items = [html.escape(item) for item in block[1]]
        pairs = [items[at:at + 2] for at in range(0, len(items), 2)]
        page.append("<ul>" + "".join(
            f"<li>{pair[0]}" + (f"<ul><li>{pair[1]}</li></ul>" if len(pair) > 1 else "") + "</li>" for pair in pairs
        ) + "</ul>")
    return "\n".join(page)


SHAPES: dict[str, Callable[[Sequence[Block]], str]] = {
    "headings": headings, "bold": bold, "escaped": escaped, "plain": plain, "typed_bullets": typed_bullets,
    "nested": nested,
}


# --------------------------------------------------------------------------- #
# Postings written whole in another language
# --------------------------------------------------------------------------- #

def german(employer: Employer, pay: str) -> list[Block]:
    return [
        ("h", "Über uns"), *(("p", paragraph) for paragraph in employer.about),
        ("h", "Deine Aufgaben"),
        ("ul", ["Du leitest ein Team von acht Entwicklerinnen und Entwicklern, das die Laststeuerung unserer Netze baut "
                "und betreibt.",
                "Du planst gemeinsam mit der Leitstelle, was im nächsten Quartal gebaut wird, und was nicht.",
                "Du sorgst dafür, dass Bereitschaftsdienste fair verteilt und selten nötig sind.",
                "Du führst Einstellungsgespräche und entwickelst Kolleginnen und Kollegen weiter.",
                "Du verantwortest die Ablösung eines Altsystems, das seit 2009 zuverlässig läuft."]),
        ("h", "Dein Profil"),
        ("ul", ["Mehrjährige Erfahrung in der Führung von Softwareteams",
                "Fundierte Kenntnisse in Java oder Kotlin sowie in verteilten Systemen",
                "Erfahrung mit Systemen, bei denen ein Ausfall draußen auffällt",
                "Deutsch auf Niveau C1 und gutes Englisch"]),
        ("h", "Was wir bieten"),
        ("ul", ["30 Tage Urlaub und Gleitzeit ohne Kernarbeitszeit",
                "Zuschuss zum Deutschlandticket",
                "Betriebliche Altersvorsorge mit 20 % Zuschuss",
                "Zwei Tage im Büro, der Rest nach Absprache"]),
        ("p", pay),
        ("h", "Bewerbung"),
        ("p", "Schick uns deinen Lebenslauf und drei Sätze dazu, warum dich Stromnetze interessieren. Ein Anschreiben "
              "brauchen wir nicht. Bei gleicher Eignung werden schwerbehinderte Menschen bevorzugt berücksichtigt."),
    ]


def spanish(employer: Employer, pay: str) -> list[Block]:
    return [
        ("h", "Quiénes somos"), *(("p", paragraph) for paragraph in employer.about),
        ("h", "Qué harás"),
        ("ul", ["Definir la estrategia del seguimiento a distancia junto con el equipo clínico.",
                "Visitar cada mes al menos dos centros de salud y observar cómo se usa el producto de verdad.",
                "Priorizar la hoja de ruta con ingeniería y diseño, y explicar qué se queda fuera y por qué.",
                "Medir si los pacientes toman mejor su medicación, no solo si abren la aplicación.",
                "Coordinar los lanzamientos en España y México con legal y protección de datos."]),
        ("h", "Qué buscamos"),
        ("ul", ["Al menos seis años de experiencia en gestión de producto digital",
                "Experiencia en salud, seguros u otro sector regulado",
                "Soltura con datos: SQL básico y criterio para leer un experimento",
                "Español nativo e inglés fluido"]),
        ("h", "Qué ofrecemos"),
        ("ul", ["Contrato indefinido y horario flexible", "Seguro médico privado para ti y tu familia",
                "26 días laborables de vacaciones", "Teletrabajo tres días por semana"]),
        ("p", pay),
    ]


def chinese(employer: Employer, pay: str) -> list[Block]:
    return [
        ("h", "关于我们"), *(("p", paragraph) for paragraph in employer.about),
        ("h", "岗位职责"),
        ("ul", ["负责排程引擎的架构设计与开发，支撑两千家工厂的日常排产。",
                "主导核心服务的性能优化，保证早班开始前所有计划计算完成。",
                "与产品经理和工厂客户沟通，把车间里的实际问题变成可以上线的方案。",
                "参与代码评审，指导两到三名工程师成长。"]),
        ("h", "任职要求"),
        ("ul", ["计算机相关专业本科及以上学历，八年以上后端开发经验",
                "精通 Java 或 Go，熟悉 MySQL、Redis 和 Kafka",
                "有大规模分布式系统的设计和运维经验",
                "愿意每季度到工厂现场工作一周"]),
        ("h", "我们提供"),
        ("ul", ["五险一金按全额缴纳", "补充商业医疗保险，覆盖子女", "每年十五天带薪年假"]),
        ("p", pay),
    ]
