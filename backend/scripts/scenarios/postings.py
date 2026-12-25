"""Every posting on the invented boards, and what happens to each over two months.

A posting is described once, with the days it was listed, edited and taken down;
`on_board` answers what a scan would read on any one day. The scans then do
their own work: closing what they stop seeing, counting a repost, pairing two
listings of one role. Nothing here states an outcome.

Days count from the day the workspace is built: 0 is today, -30 a month ago.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from scripts.scenarios.employers import BY_SLUG, HOST
from scripts.scenarios.pay import AUSTIN, DC, DENVER, LONDON, NYC, PAY_CASES, SEATTLE, SF
from scripts.scenarios.prose import SHAPES, Block, chinese, compose, german, spanish
from scripts.seed_synthetic import SYNTHETIC_PREFIX
from tracker.schema import (
    AccessSurface,
    ApplicationFormFacts,
    RawJob,
    RetrievalState,
    SourceDisclosedComp,
    SourceJobFacts,
    WorkplaceType,
)

#: The days a scan ran: weekly at first, daily in the last week.
SCAN_DAYS: tuple[int, ...] = (-58, -50, -43, -36, -29, -22, -17, -13, -10, -8, -6, -5, -4, -3, -2, -1, 0)
FIRST_SCAN, LAST_SCAN = SCAN_DAYS[0], SCAN_DAYS[-1]

#: How each employer marks up its careers pages.
HOUSE_SHAPE: dict[str, str] = {
    "tarnwick-pay": "headings", "osprelle-robotics": "bold", "quillfern": "headings", "corvane-systems": "nested",
    "bluecask-analytics": "escaped", "lindenport": "headings", "halvorsen-netz": "headings",
    "miralba-salud": "headings", "yunqiao-cloud": "headings", "wexcombe-labs": "typed_bullets",
    "ardenfold": "plain", "novaquay-freight": "bold", "fennimore-tools": "typed_bullets",
}

ONSITE, HYBRID, REMOTE = WorkplaceType.ONSITE, WorkplaceType.HYBRID, WorkplaceType.REMOTE


@dataclass(frozen=True)
class Edit:
    """A change the employer made to a listed posting, from a day on."""

    day: int
    title: str | None = None
    pay: str | None = None
    #: The date the employer now gives as the posting date.
    posted: int | None = None


@dataclass(frozen=True)
class Posting:
    #: Stable: the requisition number and every reference to the posting use it.
    key: str
    company_slug: str
    craft: str
    title: str
    places: tuple[str, ...]
    #: The first and last day the board lists it. No last day: it is open today.
    listed: int
    gone: int | None = None
    #: The day it returned under the same requisition number.
    back: int | None = None
    #: The date the employer gives, when it is not the day it was listed.
    posted: int | None = None
    pay: Sequence[Block] = ()
    team: str | None = "Platform"
    workplace: WorkplaceType = HYBRID
    length: Literal["short", "usual", "long"] = "usual"
    shape: str | None = None
    #: The words come from another posting's key: the same text, listed again.
    words_of: str | None = None
    #: Text of its own in place of the composed one.
    text: str | None = None
    extra: Sequence[Block] = ()
    edits: tuple[Edit, ...] = field(default=())
    #: Pay the employer's system states in a field of its own, not in the text.
    pay_field: SourceDisclosedComp | None = None
    #: The whole posting is in the employer's own language.
    native: bool = False
    #: What its application form asks for.
    form: ApplicationFormFacts | None = None

    @property
    def req_id(self) -> str:
        return f"{SYNTHETIC_PREFIX}{self.key.upper()}"

    def on_board(self, day: int) -> bool:
        if day < self.listed:
            return False
        if self.gone is None or day <= self.gone:
            return True
        return self.back is not None and day >= self.back

    def as_of(self, day: int) -> Posting:
        """The posting as the board shows it on a day, edits applied."""
        shown = self
        for edit in self.edits:
            if day >= edit.day:
                shown = replace(
                    shown, title=edit.title or shown.title, posted=edit.posted if edit.posted is not None else shown.posted,
                    pay=[("h", "Compensation"), ("p", edit.pay)] if edit.pay else shown.pay,
                )
        return shown

    def html(self) -> str:
        if self.text is not None:
            return self.text
        employer = BY_SLUG[self.company_slug]
        own_language = {"DE": german, "ES": spanish, "CN": chinese}.get(employer.country)
        if self.native and own_language:
            blocks = own_language(employer, str(next((block[1] for block in self.pay if block[0] == "p"), "")))
        else:
            blocks = compose(self.words_of or self.key, self.craft, employer, pay=self.pay, length=self.length, extra=self.extra)
            if own_language:
                # Its words about itself are not in English, so an English posting
                # of its opens with the role.
                blocks = blocks[3:]
        return SHAPES[self.shape or HOUSE_SHAPE[self.company_slug]](blocks)

    def raw(self, posted_at: datetime) -> RawJob:
        """What the board's own feed says about the posting."""
        return RawJob(
            company=self.company_slug,
            req_id=self.req_id,
            title=self.title,
            url=f"{HOST}/{self.company_slug}/{self.req_id}",
            locations=list(self.places),
            department={"software": "Engineering", "management": "Engineering", "ml": "Research",
                        "security": "Security", "sales": "Sales", "design": "Design", "data": "Data",
                        "program": "Program Management"}.get(self.craft, "Product"),
            team=self.team,
            description_html=self.html() or None,
            workplace_type=self.workplace,
            posted_at=posted_at,
            source_facts=SourceJobFacts(
                provider="scenario", access_surface=AccessSurface.PUBLIC_API, tenant_identity=self.company_slug,
                posting_id=self.req_id, application_form=self.form,
            ) if self.form else None,
        )


# --------------------------------------------------------------------------- #
# One posting for each pay sentence
# --------------------------------------------------------------------------- #

def _pay_postings() -> list[Posting]:
    """Listed on staggered days over the last month, so the list is not one block."""
    return [
        Posting(
            f"pay-{case.id}", case.company_slug, case.craft, case.title, (case.place,),
            listed=-1 - (number * 7) % 27, pay=case.blocks(),
            workplace=REMOTE if case.place.startswith("Remote") else HYBRID, native=case.native,
        )
        for number, case in enumerate(PAY_CASES)
    ]


# --------------------------------------------------------------------------- #
# Postings chosen for what they look like or what happens to them
# --------------------------------------------------------------------------- #

_BASE = "The annual base salary range for this role is $198,000 - $244,000, plus equity and benefits."


def _pay(sentence: str) -> tuple[Block, ...]:
    return (("h", "Compensation"), ("p", sentence))


_LONG_TITLE = (
    "Senior Staff Software Engineer, Distributed Settlement Infrastructure and Reconciliation Tooling "
    "(Core Ledger, EMEA and North America Overlap Hours)"
)
_UNBROKEN = "https://jobs.example.invalid/handbook/" + "engineering-principles-and-practices-" * 6 + "2026"

#: Paragraphs an employer adds when it writes a posting anew.
_REWRITTEN: tuple[tuple[Block, ...], ...] = (
    (("h", "What the first months look like"),
     ("p", "You will spend the opening weeks shadowing dispatch, then pick one failing workflow and rebuild it with "
           "the people who use it. By spring we expect a design the neighbouring teams have argued with and signed, "
           "a prototype running beside the old path, and a clear view of what to throw away.")),
    (("h", "Why we are hiring again"),
     ("p", "The person who held this seat now leads the neighbouring group, so you inherit a healthy codebase, a "
           "patient teammate two desks over, and an unfinished argument about caching that you are welcome to settle. "
           "We rewrote this page because the scope grew: expect more ownership and fewer meetings than before.")),
    (("h", "This seat"),
     ("p", "This seat looks after offline editing and conflict resolution: what should happen when two writers change "
           "one paragraph on two trains, lose signal in the same tunnel and both press save. You will pair with a "
           "linguist, ship behind a switch, and watch real drafts merge before anyone calls the work finished.")),
)

SPECIAL: tuple[Posting, ...] = (
    # ---- text ---------------------------------------------------------------- #
    Posting("text-long", "quillfern", "ml", "Staff Research Engineer, Document Models", (SF,), -9, length="long",
            pay=_pay("The annual base salary range for this role is $270,000 - $330,000, plus equity.")),
    Posting("text-short", "wexcombe-labs", "software", "Staff Software Engineer, Maps", (NYC,), -4, length="short",
            pay=(("p", "Salary: $185,000 - $210,000 a year."),)),
    Posting("text-none", "ardenfold", "software", "Senior Software Engineer, Printing", (NYC,), -7, text=""),
    Posting("text-unbroken", "tarnwick-pay", "software", _LONG_TITLE, (SF, NYC, LONDON), -3,
            pay=_pay(_BASE), extra=(("h", "Read before you apply"), ("p", _UNBROKEN))),
    # ---- level ----------------------------------------------------------------- #
    Posting("level-not-stated", "ardenfold", "software", "Software Engineer", (NYC,), -12, team="Editor",
            pay=_pay("The annual base salary range for this role is $130,000 - $170,000.")),
    Posting("level-intern", "tarnwick-pay", "software", "Software Engineering Intern, Summer 2027", (SF,), -6,
            team="University", pay=_pay("The hourly rate for this internship is $52 - $58 per hour.")),
    Posting("level-junior", "novaquay-freight", "software", "Junior Software Engineer, Load Board", (AUSTIN,), -14,
            pay=_pay("The annual base salary range for this role is $98,000 - $118,000.")),
    Posting("level-principal", "tarnwick-pay", "software", "Principal Software Engineer, Ledger", (SF, SEATTLE), -11,
            pay=_pay("The annual base salary range for this role is $268,000 - $332,000, plus equity.")),
    Posting("level-director", "tarnwick-pay", "management", "Director of Engineering, Merchant Platform", (SF,), -16,
            pay=_pay("The annual base salary range for this role is $300,000 - $365,000, plus equity.")),
    Posting("pay-above-level", "corvane-systems", "software", "Senior Software Engineer, Special Projects", (DC,), -8,
            pay=_pay("The annual base salary range for this role is $310,000 - $395,000.")),
    Posting("pay-field-only", "quillfern", "software", "Senior Software Engineer, Editor", (SF,), -5,
            pay_field=SourceDisclosedComp(
                base_min=218000, base_max=262000, currency="USD", pay_basis="base",
                pay_period="year", source_snippet=None, confidence="high")),
    # ---- place ------------------------------------------------------------------- #
    Posting("place-many", "tarnwick-pay", "software", "Staff Software Engineer, Developer Platform",
            (SF, NYC, SEATTLE, AUSTIN, DENVER, "Chicago, IL", "Boston, MA", "Toronto, Canada", LONDON), -10,
            pay=_pay("The annual base salary range for this role is $232,000 - $288,000, plus equity.")),
    Posting("place-remote", "novaquay-freight", "product", "Staff Product Manager, Pricing",
            ("Remote, United States",), -2, workplace=REMOTE,
            pay=_pay("The annual base salary range for this role is $205,000 - $240,000.")),
    Posting("place-unstated-mode", "corvane-systems", "software", "Staff Software Engineer, Telemetry", (DC,), -15,
            workplace=WorkplaceType.UNKNOWN, team=None,
            pay=_pay("The annual base salary range for this role is $198,000 - $228,000.")),
    # ---- what a scan finds over time ------------------------------------------------ #
    Posting("new-today", "tarnwick-pay", "product", "Senior Product Manager, Payouts", (SF,), 0, pay=_pay(
        "The annual base salary range for this role is $188,000 - $226,000, plus equity.")),
    Posting("open-for-months", "bluecask-analytics", "product", "Senior Product Manager, Integrations", (AUSTIN,),
            FIRST_SCAN, posted=-151, edits=(Edit(-29, posted=-29),),
            pay=_pay("The annual base salary range for this role is $150,000 - $175,000.")),
    Posting("closed", "tarnwick-pay", "software", "Senior Software Engineer, Card Issuing", (SF,), -50, gone=-10,
            pay=_pay(_BASE)),
    Posting("missed-once", "novaquay-freight", "software", "Senior Software Engineer, Carrier App", (AUSTIN,), -22,
            gone=-1),
    Posting("reopened", "osprelle-robotics", "software", "Senior Software Engineer, Perception", (SEATTLE,), -50,
            gone=-22, back=-4),
    Posting("repost-first", "novaquay-freight", "software", "Staff Software Engineer, Routing", (AUSTIN,), -58,
            gone=-36, pay=_pay("The annual base salary range for this role is $208,000 - $249,000.")),
    Posting("repost-second", "novaquay-freight", "software", "Staff Software Engineer, Routing", (AUSTIN,), -17,
            gone=-13, words_of="repost-first", extra=_REWRITTEN[0],
            pay=_pay("The annual base salary range for this role is $208,000 - $249,000.")),
    Posting("repost-third", "novaquay-freight", "software", "Staff Software Engineer, Routing", (AUSTIN,), -5,
            words_of="repost-first", extra=_REWRITTEN[1],
            pay=_pay("The annual base salary range for this role is $208,000 - $249,000.")),
    Posting("repost-same-words", "osprelle-robotics", "software", "Staff Software Engineer, Grippers", (SEATTLE,), -50,
            gone=-22, pay=_pay("The annual base salary range for this role is $214,000 - $252,000.")),
    Posting("repost-same-words-again", "osprelle-robotics", "software", "Staff Software Engineer, Grippers", (SEATTLE,),
            -6, words_of="repost-same-words",
            pay=_pay("The annual base salary range for this role is $214,000 - $252,000.")),
    Posting("maybe-duplicate-a", "corvane-systems", "program", "Principal Technical Program Manager, Federal", (DC,),
            -29, pay=_pay("The annual base salary range for this role is $205,000 - $248,000.")),
    Posting("maybe-duplicate-b", "corvane-systems", "program", "Principal Technical Program Manager, Federal", (DC,),
            -6, words_of="maybe-duplicate-a", team=None, extra=_REWRITTEN[0],
            pay=_pay("The annual base salary range for this role is $205,000 - $248,000.")),
    *(Posting(f"same-role-{city.split(',')[0].lower().replace(' ', '-')}", "tarnwick-pay", "data",
              "Staff Data Scientist, Pricing", (city,), -8, words_of="same-role", team="Pricing",
              pay=_pay("The annual base salary range for this role is $224,000 - $271,000, plus equity."))
      for city in (SF, NYC, SEATTLE)),
    Posting("related-core", "quillfern", "software", "Staff Software Engineer, Collaboration", (SF,), -10,
            words_of="related", team="Collaboration", pay=_pay(
                "The annual base salary range for this role is $262,000 - $318,000, plus equity.")),
    Posting("related-sync", "quillfern", "software", "Staff Software Engineer, Collaboration", (SF,), -9,
            words_of="related", team="Collaboration", extra=_REWRITTEN[2],
            pay=_pay("The annual base salary range for this role is $262,000 - $318,000, plus equity.")),
    Posting("related-near-title", "quillfern", "product", "Senior Product Manager, Comments", (SF,), -12,
            words_of="near", team="Collaboration",
            pay=_pay("The annual base salary range for this role is $214,000 - $258,000, plus equity.")),
    Posting("related-near-title-too", "quillfern", "product", "Senior Product Manager, Shared Comments", (SF,), -7,
            words_of="near", team="Collaboration", extra=_REWRITTEN[2],
            pay=_pay("The annual base salary range for this role is $214,000 - $258,000, plus equity.")),
    Posting("edited-pay", "tarnwick-pay", "management", "Senior Engineering Manager, Risk", (SF,), -29, edits=(
        Edit(-5, pay="The annual base salary range for this role is $262,000 - $318,000, plus equity."),),
            pay=_pay("The annual base salary range for this role is $240,000 - $290,000, plus equity.")),
    Posting("edited-title", "corvane-systems", "product", "Senior Product Manager, Alerts", (DC,), -36, edits=(
        Edit(-8, title="Staff Product Manager, Alerts"),),
            pay=_pay("The annual base salary range for this role is $172,000 - $206,000.")),
    # ---- postings the person's own search runs through -------------------------------- #
    Posting("search-saved", "quillfern", "product", "Senior Product Manager, Review Tools", (SF, NYC), -6,
            form=ApplicationFormFacts(state=RetrievalState.PRESENT, required=5, written=2, choices=1, asks_expected_pay=True),
            pay=_pay("The annual base salary range for this role is $214,000 - $258,000, plus equity.")),
    Posting("search-saved-plain", "ardenfold", "management", "Engineering Manager, Layout", (NYC,), -9,
            pay=_pay("The good faith salary range for this role is $185,000 - $215,000.")),
    Posting("search-researching", "osprelle-robotics", "management", "Senior Engineering Manager, Controls", (SEATTLE,), -11,
            pay=_pay("The annual base salary range for this role is $225,000 - $270,000.")),
    Posting("search-drafting", "tarnwick-pay", "software", "Staff Software Engineer, Ledger Tooling", (SF,), -12,
            pay=_pay("The annual base salary range for this role is $232,000 - $288,000, plus equity.")),
    Posting("search-networking", "quillfern", "management", "Engineering Manager, Inference", (SF,), -13,
            pay=_pay("The annual base salary range for this role is $280,000 - $330,000, plus equity.")),
    Posting("search-applied-fresh", "corvane-systems", "software", "Staff Software Engineer, Alert Routing", (DC,), -10,
            pay=_pay("The annual base salary range for this role is $198,000 - $234,000.")),
    Posting("search-applied-quiet", "bluecask-analytics", "data", "Staff Data Scientist, Demand", (AUSTIN,), -43,
            pay=_pay("The annual base salary range for this role is $185,000 - $220,000.")),
    Posting("search-applied-twice", "novaquay-freight", "management", "Senior Engineering Manager, Pricing", (AUSTIN,),
            -43, pay=_pay("The annual base salary range for this role is $225,000 - $268,000.")),
    Posting("search-applied-closed", "osprelle-robotics", "software", "Staff Software Engineer, Fleet Safety", (SEATTLE,),
            -36, gone=-6, pay=_pay("The annual base salary range for this role is $215,000 - $256,000.")),
    Posting("search-applied-pay-raised", "tarnwick-pay", "software", "Staff Software Engineer, Settlement", (SF,), -36,
            edits=(Edit(-4, pay="The annual base salary range for this role is $246,000 - $305,000, plus equity."),),
            pay=_pay("The annual base salary range for this role is $228,000 - $280,000, plus equity.")),
    Posting("search-applied-agent", "novaquay-freight", "software", "Senior Software Engineer, Billing", (AUSTIN,), -17,
            pay=_pay("The annual base salary range for this role is $176,000 - $208,000.")),
    Posting("search-interview-today", "tarnwick-pay", "management", "Engineering Manager, Checkout", (SF,), -36,
            pay=_pay("The annual base salary range for this role is $238,000 - $286,000, plus equity.")),
    Posting("search-interview-loop", "quillfern", "software", "Principal Software Engineer, Editor Core", (SF,), -43,
            pay=_pay("The annual base salary range for this role is $310,000 - $372,000, plus equity.")),
    Posting("search-interview-undated", "corvane-systems", "management", "Senior Engineering Manager, Response", (NYC,),
            -29, pay=_pay("The annual base salary range for this role is $205,000 - $248,000.")),
    Posting("search-interview-outcome", "lindenport", "software", "Staff Software Engineer, Payments", (LONDON,), -36,
            pay=_pay("The salary range is £112,000 - £140,000, plus a discretionary bonus.")),
    Posting("search-interview-proposals", "osprelle-robotics", "product", "Staff Product Manager, Warehouse", (SEATTLE,),
            -29, pay=_pay("The annual base salary range for this role is $205,000 - $245,000.")),
    Posting("search-offer-public", "tarnwick-pay", "software", "Staff Software Engineer, Risk Platform", (SF,), -58,
            pay=_pay("The annual base salary range for this role is $232,000 - $288,000, plus equity.")),
    Posting("search-offer-private", "quillfern", "software", "Staff Software Engineer, Search", (SF,), -58,
            pay=_pay("The annual base salary range for this role is $268,000 - $322,000, plus equity.")),
    Posting("search-offer-pounds", "lindenport", "management", "Senior Engineering Manager, Savings", (LONDON,), -50,
            pay=_pay("The salary range is £128,000 - £155,000, plus a discretionary bonus.")),
    Posting("search-accepted", "novaquay-freight", "software", "Staff Software Engineer, Matching", (AUSTIN,), -58,
            pay=_pay("The annual base salary range for this role is $210,000 - $252,000.")),
    Posting("search-declined", "bluecask-analytics", "software", "Staff Software Engineer, Integrations", (AUSTIN,), -58,
            pay=_pay("The annual base salary range for this role is $190,000 - $225,000.")),
    Posting("search-withdrawn", "corvane-systems", "software", "Principal Software Engineer, Federal", (DC,), -50,
            pay=_pay("The annual base salary range for this role is $232,000 - $280,000.")),
    Posting("search-rejected", "quillfern", "ml", "Staff Machine Learning Engineer, Suggestions", (SF,), -50,
            pay=_pay("The annual base salary range for this role is $272,000 - $330,000, plus equity.")),
    Posting("search-role-closed", "osprelle-robotics", "software", "Senior Software Engineer, Diagnostics", (SEATTLE,),
            -43, gone=-13),
    Posting("search-removed", "ardenfold", "software", "Staff Software Engineer, Content Tools", (NYC,), -29,
            pay=_pay("The good faith salary range for this role is $180,000 - $215,000.")),
    # Fennimore Tools moved its careers page on day -8. Three roles went on: one with a
    # new paragraph, one word for word, and one so different that only its title says so.
    Posting("search-moved", "fennimore-tools", "data", "Staff Data Scientist, Utilisation", ("Chicago, IL",), -43,
            gone=-9, pay=_pay("The annual base salary range for this role is $198,000 - $236,000.")),
    Posting("search-moved-to", "fennimore-tools", "data", "Staff Data Scientist, Utilisation", ("Chicago, IL",), -8,
            words_of="search-moved", extra=_REWRITTEN[0], pay=_pay("The annual base salary range for this role is $198,000 - $236,000.")),
    Posting("search-moved-same-words", "fennimore-tools", "software", "Staff Software Engineer, Tracking", ("Chicago, IL",),
            -43, gone=-9, pay=_pay("The annual base salary range for this role is $192,000 - $228,000.")),
    Posting("search-moved-same-words-to", "fennimore-tools", "software", "Staff Software Engineer, Tracking",
            ("Chicago, IL",), -8, words_of="search-moved-same-words",
            pay=_pay("The annual base salary range for this role is $192,000 - $228,000.")),
    Posting("search-may-have-moved", "fennimore-tools", "product", "Senior Product Manager, Yard", ("Chicago, IL",), -43,
            gone=-9, pay=_pay("The annual base salary range for this role is $158,000 - $186,000.")),
    Posting("search-may-have-moved-to", "fennimore-tools", "program", "Senior Product Manager, Yard", (DENVER,), -8),
    # The person stops following this employer, so nothing checks the posting any more.
    Posting("search-unfollowed", "miralba-salud", "management", "Engineering Manager, Clinic Platform", ("Madrid, Spain",), -36,
            pay=_pay("Salary: EUR 70.000 - 88.000 gross per year")),
)


# --------------------------------------------------------------------------- #
# The rest of the boards
# --------------------------------------------------------------------------- #

_RANKS = ("Senior", "Staff", "Principal")
_ROLES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("software", "Software Engineer", ("Storage", "Notifications", "Mobile", "Observability", "Data Platform", "Internal Tools")),
    ("software", "Site Reliability Engineer", ("Production", "Networking")),
    ("ml", "Machine Learning Engineer", ("Ranking", "Forecasting")),
    ("data", "Data Engineer", ("Warehouse", "Streaming")),
    ("data", "Data Scientist", ("Growth", "Operations")),
    ("product", "Product Manager", ("Onboarding", "Billing", "Mobile", "Analytics")),
    ("management", "Engineering Manager", ("Infrastructure", "Growth")),
    ("program", "Technical Program Manager", ("Infrastructure", "Launches")),
    ("security", "Security Engineer", ("Cloud", "Applications")),
)
#: Rough yearly base by rank; each posting varies it a little.
_WORTH = {"Senior": 184000, "Staff": 222000, "Principal": 262000}


def _filler(count: int) -> list[Posting]:
    """Ordinary postings, so lists scroll, charts have a shape and filters have
    something to leave out. Two in three state pay, as US boards roughly do."""
    choose = random.Random(20261224)
    places = {"tarnwick-pay": (SF, NYC), "osprelle-robotics": (SEATTLE, AUSTIN), "quillfern": (SF, NYC),
              "corvane-systems": (DC, DENVER, NYC), "bluecask-analytics": (AUSTIN,), "ardenfold": (NYC, "Chicago, IL"),
              "novaquay-freight": (AUSTIN, "Atlanta, GA")}
    every = [(slug, rank, role, area) for slug in places for role in _ROLES for area in role[2] for rank in _RANKS]
    postings = []
    for number, (slug, rank, (craft, role, _), area) in enumerate(choose.sample(every, count)):
        listed = FIRST_SCAN if choose.random() < 0.45 else choose.randrange(-52, 1)
        gone = choose.choice((None, None, None, listed + choose.randrange(9, 40)))
        low = round(_WORTH[rank] * choose.uniform(0.9, 1.08), -3)
        stated = _pay(f"The annual base salary range for this role is ${low:,.0f} - ${low * 1.2:,.0f}, plus equity.")
        postings.append(Posting(
            f"board-{number:03d}", slug, craft, f"{rank} {role}, {area}", (choose.choice(places[slug]),),
            listed=listed, gone=gone if gone is not None and gone < -2 else None,
            posted=listed - choose.randrange(1, 60) if listed == FIRST_SCAN else None,
            pay=stated if number % 3 else (), team=area, workplace=choose.choice((ONSITE, HYBRID, HYBRID, REMOTE)),
        ))
    return postings


#: Ordinary postings beside the scenarios.
FILLER = 90

POSTINGS: tuple[Posting, ...] = (*SPECIAL, *_pay_postings(), *_filler(FILLER))
BY_KEY = {posting.key: posting for posting in POSTINGS}
