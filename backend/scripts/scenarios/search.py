"""Two months of one person's job search, beat by beat.

Robin Castellan starts looking on day -57 and today holds two offers, five
interviews in progress and a few applications gone quiet. Each story follows
one role; together they put the pipeline in every state a person can meet.
Days count back from today, and a beat dated today happens before now.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from scripts.scenarios import documents as docs
from scripts.scenarios.assistant import CV_NOTES, Assistant
from scripts.scenarios.clock import StoryClock
from scripts.scenarios.documents import File
from scripts.scenarios.person import Beat, Person, Story, When
from scripts.scenarios.postings import POSTINGS

CALL = "https://meet.example.invalid/"


def _cv(name: str, focus: str, *, long: bool = False, form: str = "pdf") -> File:
    lines = docs.cv("Staff Software Engineer", focus=[focus], long=long)
    make = {"pdf": docs.pdf, "docx": docs.docx, "odt": docs.odt, "rtf": docs.rtf, "md": docs.markdown, "txt": docs.plain}
    return File(f"{name}.{form}", make[form](lines))


def _letter(employer: str, title: str, why: str, *, form: str = "pdf") -> File:
    lines = docs.letter(employer, title, why)
    make = {"pdf": docs.pdf, "docx": docs.docx, "md": docs.markdown, "txt": docs.plain}
    return File(f"Cover letter, {employer}.{form}", make[form](lines))


BASE_CV = _cv("Robin Castellan CV", "Ledgers, payments and the migrations between them.", long=True)

LONG_NOTE = """## What I know so far

The team is **nine people**, two of them new since the summer. They own the settlement path end to end, which is \
rarer than it sounds.

- On-call is one week in seven, and Priya said the pager went off twice last month
- They are moving off a shared database; the date has slipped once
- The director reads every design document, and comments on most

## What to ask

1. Who decides when the two priorities collide?
2. What happened to the person who had this seat?
3. What would make you say, a year from now, that this went well?

A line with no spaces, as pasted from a calendar: \
https://meet.example.invalid/j/98237498273498?pwd=c2NlbmFyaW8td29ya3NwYWNlLWxvbmctdW5icm9rZW4tdG9rZW4
"""


def beats(clock: StoryClock) -> list[Beat]:
    """Every beat of the search, in the order they were written."""
    book: list[Beat] = []
    P = Person

    def role(key: str) -> Story:
        return Story(book, key)

    # ---- considering ---------------------------------------------------------- #
    role("search-saved").on(-3, 21, P.star)
    role("pay-pounds").on(-3, 21, P.star, minute=2)
    (role("search-saved-plain").on(-4, 8, P.star)
     .on(-4, 8, P.note, "Looks interesting. Check the team size before going further.", minute=5))

    # ---- researching ------------------------------------------------------------ #
    (role("search-researching").on(-6, 19, P.star).on(-5, 9, P.move, "researching", priority=4)
     .on(-5, 9, P.step, "Read the last two papers from the controls group", When(-1), minute=5)
     .on(-5, 9, P.step, "Ask Dana who runs the Seattle office", When(3), minute=6)
     .on(-5, 9, P.step, "Draft questions about field failures", minute=7))
    (role("search-drafting").on(-7, 20, P.star).on(-6, 20, P.move, "researching", priority=5)
     .on(-2, 21, P.attach, "cv", _cv("Robin Castellan CV, Ledger", "Split one ledger into five with no reconciliation break."))
     .on(-2, 22, P.attach, "letter", _letter("Tarnwick Pay", "Staff Software Engineer, Ledger Tooling",
                                             "Your engineers can read every service; I would like to help keep that true.",
                                             form="docx"))
     .on(-2, 22, P.step, "Read the letter once more and send", When(0), minute=10))
    (role("search-networking").on(-9, 18, P.star).on(-8, 18, P.move, "researching")
     .on(-6, 12, P.move, "networking", priority=3)
     .on(-6, 12, P.comment, "Sam used to work with the hiring manager and offered an introduction.", minute=4)
     .on(-5, 17, P.attach, "cv", File("Robin Castellan CV (blank).pdf", docs.pdf([])))
     .on(-5, 17, P.step, "Coffee with Sam", When(1, 8, 30), minute=5))

    # ---- applied ------------------------------------------------------------------ #
    (role("search-applied-fresh").on(-7, 18, P.star).on(-6, 18, P.move, "researching")
     .on(-3, 20, P.attach, "cv", _cv("Robin Castellan CV, Corvane", "Quiet systems: pages per week from 41 to 6."))
     .on(-3, 20, P.attach, "letter", _letter("Corvane Systems", "Staff Software Engineer, Alert Routing",
                                             "I like systems whose best week is one nobody mentions."), minute=5)
     .on(-3, 21, P.move, "applied", priority=3))
    (role("search-applied-quiet").on(-40, 9, P.star).on(-39, 9, P.move, "researching")
     .on(-37, 21, P.attach, "cv", _cv("Robin_Castellan_CV_v7_FINAL_final_with_the_forecasting_project_and_two_page_layout_"
                                      "for_Bluecask_Analytics_Staff_Data_Scientist_Demand", "Forecasts people staffed against.",
                                      form="docx"))
     .on(-37, 21, P.move, "applied", minute=10))
    (role("search-applied-twice").on(-41, 9, P.star).on(-40, 9, P.move, "researching")
     .on(-38, 20, P.attach, "cv", _cv("Robin Castellan CV, first", "Led nine engineers.", form="odt"))
     .on(-38, 20, P.move, "applied", minute=5)
     .on(-18, 9, P.comment, "The recruiter asked for a version that says more about pricing.")
     .on(-17, 21, P.attach, "cv", _cv("Robin Castellan CV, pricing", "Fee lookups out of the posting path.", form="rtf"))
     .on(-17, 21, P.attach, "letter", _letter("Novaquay Freight", "Senior Engineering Manager, Pricing",
                                              "Four minutes to find a truck is a pricing problem.", form="md"), minute=5)
     .on(-17, 21, P.send, minute=10)
     .on(-4, 9, P.attach, "cv", _cv("Robin Castellan CV, third", "For the hiring manager.", form="txt"))
     .on(-4, 9, P.step, "Write to the hiring manager directly", When(5), minute=5))
    (role("search-applied-closed").on(-34, 9, P.star).on(-33, 9, P.move, "researching")
     .on(-30, 20, P.attach, "cv", _cv("Robin Castellan CV, Osprelle", "On-call a parent would accept."))
     .on(-30, 20, P.move, "applied", minute=5)
     .on(-6, 9, P.step, "Ask the recruiter whether the seat was filled", When(-2)))
    (role("search-applied-pay-raised").on(-30, 9, P.star).on(-28, 9, P.move, "researching")
     .on(-20, 20, P.attach, "cv", _cv("Robin Castellan CV, Settlement", "31 daily closes, no breaks."))
     .on(-20, 20, P.move, "applied", minute=5, priority=4)
     .on(-6, 9, P.step, "Follow up if there is no reply", When(6)))
    role("search-applied-agent").on(-12, 9, P.star).on(-11, 9, P.move, "researching")
    (role("search-removed").on(-24, 9, P.star).on(-22, 9, P.move, "researching").on(-21, 20, P.move, "applied")
     .on(-9, 9, P.note, "They want someone in the office five days.").on(-9, 9, P.remove, minute=5))
    # All three went on to Fennimore's new careers page.
    for key in ("search-moved", "search-moved-same-words", "search-may-have-moved"):
        (role(key).on(-30, 10, P.star).on(-29, 10, P.move, "researching").on(-25, 20, P.move, "applied")
         .on(-7, 9, P.step, "Check the posting is still up", When(8)))
    role("search-unfollowed").on(-20, 10, P.star).on(-19, 10, P.move, "researching", priority=2)

    # ---- interviewing ----------------------------------------------------------------- #
    (role("search-interview-today").on(-30, 9, P.star).on(-29, 9, P.move, "researching", priority=4)
     .on(-26, 20, P.attach, "cv", _cv("Robin Castellan CV, Checkout", "Eleven years on systems that move money."))
     .on(-26, 20, P.attach, "letter", _letter("Tarnwick Pay", "Engineering Manager, Checkout",
                                              "The checkout is where a promise is kept or broken in a second."), minute=5)
     .on(-26, 20, P.move, "applied", minute=10)
     .on(-14, 9, P.move, "interviewing", priority=5)
     .on(-14, 9, P.round, "Recruiter screen", When(-12, 11), form="phone", minute=5)
     .on(-12, 12, P.how_it_went, "Recruiter screen", "passed", "They move fast. Range shared: 238 to 286 base.")
     .on(-11, 9, P.round, "Hiring manager", When(-6, 15), form="video", link=CALL + "hm")
     .on(-6, 17, P.how_it_went, "Hiring manager", "passed", "Good conversation about the ledger split.")
     .on(-5, 9, P.round, "Panel", _soon(clock), form="video", link=CALL + "panel", prepared=["pay", "company"],
         notes="Four people. Priya leads; Tom will ask about incident reviews.")
     .on(-5, 9, P.round, "Final round", minute=5)
     .on(-5, 9, P.note, LONG_NOTE, minute=10)
     .on(-1, 21, P.step, "Two stories about people leaving well", When(0), minute=5))
    (role("search-interview-loop").on(-40, 9, P.star).on(-39, 9, P.move, "researching")
     .on(-35, 20, P.attach, "cv", _cv("Robin Castellan CV, Quillfern", "A document people can trust.", long=True))
     .on(-35, 20, P.move, "applied", minute=5)
     .on(-28, 9, P.move, "interviewing", priority=4)
     .on(-28, 9, P.round, "Recruiter screen", When(-25, 10), form="phone", minute=5)
     .on(-25, 11, P.how_it_went, "Recruiter screen", "passed")
     .on(-24, 9, P.round, "Technical", When(-18, 13), form="video", link=CALL + "tech")
     .on(-19, 9, P.how_it_went, "Technical", "cancelled", "The interviewer was ill.")
     .on(-18, 9, P.round, "Technical, second try", When(-10, 13), form="video", link=CALL + "tech-2")
     .on(-10, 15, P.how_it_went, "Technical, second try", "passed", "Merging two edits of one paragraph. Went well.")
     .on(-4, 9, P.round, "Onsite", When(4), form="onsite", notes="A whole day in the San Francisco office. Lunch is with the team.")
     .on(-4, 9, P.step, "Book the train", When(2), minute=5)
     .on(-3, 9, P.comment, "Recruiter says two people are in the last round.",
         then="Recruiter says two people are in the last round, both external."))
    (role("search-interview-undated").on(-27, 9, P.star).on(-26, 9, P.move, "researching")
     .on(-23, 20, P.move, "applied").on(-13, 9, P.move, "interviewing")
     .on(-13, 9, P.round, "Hiring manager", minute=5))
    (role("search-interview-outcome").on(-33, 9, P.star).on(-32, 9, P.move, "researching")
     .on(-28, 20, P.attach, "cv", _cv("Robin Castellan CV, UK", "Payments in two currencies."))
     .on(-28, 20, P.move, "applied", minute=5).on(-9, 9, P.move, "interviewing", priority=3)
     .on(-9, 9, P.round, "Technical", When(-1, 15), form="video", minute=5))
    (role("search-interview-proposals").on(-26, 9, P.star).on(-25, 9, P.move, "researching")
     .on(-22, 20, P.move, "applied").on(-10, 9, P.move, "interviewing", priority=4)
     .on(-10, 9, P.round, "Recruiter screen", When(-7, 9), form="phone", minute=5)
     .on(-7, 10, P.how_it_went, "Recruiter screen", "passed")
     .on(-6, 9, P.round, "Hiring manager", When(2, 14), form="video", link=CALL + "warehouse")
     .on(-6, 9, P.round, "Site visit", When(9, 9), form="onsite", minute=5))

    # ---- offers -------------------------------------------------------------------------- #
    (role("search-offer-public").on(-56, 9, P.star).on(-55, 9, P.move, "researching", priority=4)
     .on(-52, 20, P.attach, "cv", _cv("Robin Castellan CV, Risk", "Fraud decisions in 210 ms."))
     .on(-52, 20, P.move, "applied", minute=5)
     .on(-44, 9, P.move, "interviewing")
     .on(-44, 9, P.round, "Recruiter screen", When(-42, 10), form="phone", minute=5)
     .on(-42, 11, P.how_it_went, "Recruiter screen", "passed")
     .on(-40, 9, P.round, "Technical", When(-34, 13), form="video", link=CALL + "risk")
     .on(-34, 15, P.how_it_went, "Technical", "passed")
     .on(-30, 9, P.round, "Panel", When(-20, 10), form="onsite")
     .on(-20, 17, P.how_it_went, "Panel", "passed", "Six people, one good argument.")
     .on(-5, 16, P.move, "offer", priority=5)
     .on(-5, 17, P.offer, base=262000, bonus_pct=15, grant=640000, vesting=[25, 25, 25, 25], sign_on=[40000, 20000],
         start=39, expires=2, notes="Verbal on Friday, written since Monday. Ask about refresh grants and the review cycle.")
     .on(-5, 17, P.step, "Ask for two more days", When(1), minute=5))
    (role("search-offer-private").on(-55, 9, P.star).on(-54, 9, P.move, "researching")
     .on(-51, 20, P.attach, "cv", _cv("Robin Castellan CV, Search", "Ranking people trust."))
     .on(-51, 20, P.move, "applied", minute=5).on(-41, 9, P.move, "interviewing")
     .on(-41, 9, P.round, "Technical", When(-31, 13), form="video", minute=5)
     .on(-31, 15, P.how_it_went, "Technical", "passed")
     .on(-3, 18, P.move, "offer", priority=5)
     .on(-3, 18, P.offer, listed=False, base=290000, bonus_pct=0, vehicle="options", grant_unit="shares", grant=48000,
         strike=6.4, price=18.5, vesting=[25, 25, 25, 25], start=53, expires=12, minute=5,
         notes="Options, ten year window. They sent the last preferred price without being asked."))
    (role("search-offer-pounds").on(-45, 9, P.star).on(-44, 9, P.move, "researching")
     .on(-41, 20, P.move, "applied").on(-30, 9, P.move, "interviewing")
     .on(-30, 9, P.round, "Panel", When(-16, 14), form="video", minute=5)
     .on(-16, 16, P.how_it_went, "Panel", "passed")
     .on(-9, 9, P.move, "offer")
     .on(-9, 9, P.offer, currency="GBP", base=142000, bonus_pct=10, listed=False, expires=-1, minute=5,
         notes="No word yet on whether there is any equity."))

    # ---- decided and closed ------------------------------------------------------------------ #
    (role("search-accepted").on(-56, 10, P.star).on(-55, 10, P.move, "researching").on(-50, 20, P.move, "applied")
     .on(-45, 9, P.move, "interviewing").on(-45, 9, P.round, "Panel", When(-38, 10), form="video", minute=5)
     .on(-38, 12, P.how_it_went, "Panel", "passed").on(-33, 9, P.move, "offer")
     .on(-33, 9, P.offer, base=236000, bonus_pct=12, grant=420000, vesting=[25, 25, 25, 25], sign_on=[25000, None],
         start=19, expires=-26, minute=5)
     .on(-27, 19, P.move, "accepted").on(-27, 19, P.step, "Send the signed contract", When(-26), done=True, minute=5)
     .on(-27, 19, P.step, "First day", When(19), minute=6))
    (role("search-declined").on(-55, 11, P.star).on(-54, 11, P.move, "researching").on(-50, 21, P.move, "applied")
     .on(-42, 9, P.move, "interviewing").on(-42, 9, P.round, "Final round", When(-32, 10), form="onsite", minute=5)
     .on(-32, 17, P.how_it_went, "Final round", "passed").on(-26, 9, P.move, "offer")
     .on(-22, 9, P.move, "declined", notes="Kind people, but the scope was smaller than the title."))
    (role("search-withdrawn").on(-47, 9, P.star).on(-46, 9, P.move, "researching").on(-42, 20, P.move, "applied")
     .on(-42, 20, P.step, "Send the clearance form", When(-30), minute=5)
     .on(-33, 9, P.move, "withdrawn", notes="Needs a clearance I would wait a year for."))
    (role("search-rejected").on(-48, 9, P.star).on(-47, 9, P.move, "researching")
     .on(-43, 20, P.attach, "cv", _cv("Robin Castellan CV, Suggestions", "Models with a baseline."))
     .on(-43, 20, P.move, "applied", minute=5).on(-34, 9, P.move, "interviewing")
     .on(-34, 9, P.round, "Technical", When(-28, 13), form="video", minute=5)
     .on(-27, 9, P.how_it_went, "Technical", "not_passed", "Ran out of time on the second problem.")
     .on(-25, 9, P.move, "rejected"))
    role("search-role-closed").on(-40, 11, P.star).on(-39, 11, P.move, "researching").on(-7, 9, P.move, "role_closed")
    return book


def _soon(clock: StoryClock) -> datetime:
    """Later today, or as late as today allows."""
    half_way = clock.now + (clock.on(1, 0) - clock.now) / 2
    return min(clock.now + timedelta(hours=3), max(clock.end_of(0), half_way))


# --------------------------------------------------------------------------- #
# The screens around the roles
# --------------------------------------------------------------------------- #

#: One hidden role per reason the app offers, by its place among the ordinary postings open today.
HIDDEN: tuple[tuple[str, str | None], ...] = (
    ("wrong_domain", None), ("wrong_level", None), ("wrong_role", None), ("company", None), ("pay_too_low", None),
    ("wrong_place", None), ("other", "They asked for a portfolio of side projects."),
)

#: Side bar entries that start switched off: all shown here, since the workspace is for seeing them.
SIDE_BAR = ("insights", "companies", "duplicates", "notifications")


def ordinary_open() -> list[str]:
    """Ordinary postings listed for a while and open today, the ones no scenario claims."""
    return [p.key for p in POSTINGS if p.key.startswith("board-") and p.gone is None and p.listed <= -8]


def beats_around(clock: StoryClock, assistant: Assistant) -> list[Beat]:
    book: list[Beat] = []
    life = Story(book)
    person = assistant.person
    life.on(-58, 12, person.keeps_usage_private)
    for name in SIDE_BAR:
        life.on(-58, 12, person.call, "PUT", f"/api/settings/view-choices/sidebar.{name}", {"value": True})
    life.on(-58, 12, person.call, "PUT", "/api/settings/view-choices/insights.view", {"value": "advanced"})
    life.on(-58, 12, person.call, "PUT", "/api/settings/intent", {
        "intent_statement": "Staff engineer or manager on a system other teams build on, in payments or writing tools."})
    life.on(-58, 12, person.call, "PUT", "/api/profile/pay-floor", {"amount": 200000, "currency": "USD"})

    ordinary = ordinary_open()
    for number, (reason, words) in enumerate(HIDDEN):
        life.on(-6, 20, person.hide, ordinary[number], reason, words, minute=number)
    for number, key in enumerate(ordinary[len(HIDDEN):len(HIDDEN) + 25]):
        life.on(-5, 21, person.read, key, minute=number)

    life.on(-4, 20, person.says_related, "related-sync")

    # ---- the assistant ----------------------------------------------------------- #
    life.on(-14, 18, assistant.connect)
    life.on(-14, 18, assistant.second_app_waits, minute=5)
    life.on(-13, 18, assistant.looks_around)
    life.on(-13, 19, assistant.sets_up_picks, BASE_CV)
    life.on(-10, 9, assistant.chooses, minute=30)
    life.on(-10, 11, assistant.moves, "search-applied-agent", "applied",
            "Applied through the careers site on Robin's word. The form asked for notice period: four weeks.")
    life.on(-10, 11, assistant.adds_step, "search-applied-agent", "Follow up with the recruiter", When(4), minute=5)
    life.on(-8, 9, assistant.chooses, minute=30)
    life.on(-5, 9, assistant.chooses, minute=30)
    life.on(-5, 18, assistant.reads_role, "search-interview-today")
    life.on(-4, 9, assistant.from_mail, "search-interview-proposals", "round_add", "mail-1041",
            "Mail from Osprelle: 'could you also meet our safety lead?'", label="Safety lead", when=When(6, 11),
            form="video", link=CALL + "safety")
    life.on(-3, 9, person.answers_proposal, "search-interview-proposals", accept=True)
    life.on(-3, 11, assistant.from_mail, "search-interview-proposals", "round_add", "mail-1077",
            "Mail from Osprelle: 'a short chat with finance, date to follow'.", label="Finance chat")
    life.on(-2, 8, person.answers_proposal, "search-interview-proposals", accept=False)
    life.on(-2, 9, assistant.from_mail, "search-interview-proposals", "round_date", "mail-1102",
            "Mail from Osprelle: 'can we move this to the afternoon after?'", of="Hiring manager", when=When(3, 16))
    life.on(-1, 9, person.invited, "search-interview-proposals", "round_cancel", "invite-88", of="Site visit")
    life.on(-1, 9, person.invited, "search-interview-proposals", "round_add", "invite-91", label="Meet the founders",
            when=When(8, 13), form="video", link=CALL + "founders", minute=5)
    life.on(-1, 9, assistant.chooses, stop_early=True, minute=30)
    life.on(-1, 18, assistant.is_refused)
    life.on(-1, 20, assistant.drafts_cv, "search-researching",
            _cv("Robin Castellan CV, Osprelle", "Teams that ship controls people trust with their hands.", long=True),
            notes=CV_NOTES)
    life.on(0, 9, assistant.chooses, minute=30)

    # ---- the person, around the search ------------------------------------------------- #
    life.on(-3, 12, person.call, "PATCH", "/api/companies/miralba-salud", {"enabled": False})
    life.on(-2, 20, person.compares, "pipeline", ["search-saved", "search-saved-plain", "pay-pounds"])
    life.on(-2, 20, person.compares, "radar", ["related-core", "place-many"], minute=5)
    life.on(-2, 21, person.call, "PUT", "/api/profile/offer/valuations/quillfern",
            {"unit": "per_share", "grant_at": 18.5, "test_at": 40, "share_count": None})
    return book
