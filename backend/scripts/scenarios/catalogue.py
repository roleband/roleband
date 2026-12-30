"""Every scenario: where to open it, what a person should see, and what the app must answer.

One list, read three ways. `check` asks the app's API each `holds` question,
`walk` opens each page in a browser and looks for its `sees`, and `list` prints
the walkthrough a person follows before a release.

A scenario says what is right, not what the app does today. Where the two
differ it carries a `gap` in plain words: the check then expects the difference,
and fails once it is gone, so a fixed gap cannot stay on the list.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlencode

from scripts.scenarios.employers import EMPLOYERS
from scripts.scenarios.pay import PAY_CASES, PayCase, Stated
from scripts.scenarios.person import Person


class Look:
    """Reads of the app for the checks, each made once."""

    def __init__(self, person: Person) -> None:
        self.person = person
        self._read: dict[str, Any] = {}

    async def get(self, path: str) -> Any:
        if path not in self._read:
            self._read[path] = await self.person.call("GET", path)
        return self._read[path]

    async def posting(self, key: str) -> dict[str, Any]:
        return await self.get(f"/api/jobs/{await self.person.job(key)}")

    async def card(self, key: str) -> dict[str, Any]:
        job = await self.person.job(key)
        board = (await self.get("/api/applications"))["applications"]
        return next((one for one in board if one["job_id"] == job), {"on_board": False})

    async def workspace(self, key: str) -> dict[str, Any]:
        return await self.get(f"/api/applications/{await self.person.job(key)}")

    async def ids(self, path: str) -> set[int]:
        return {one["id"] for one in (await self.get(path))["items"]}


Holds = Callable[[Look], Awaitable[str | None]]


@dataclass(frozen=True)
class Scenario:
    id: str
    area: str
    title: str
    #: The page, with `{key}` standing for a posting's own address.
    opens: str
    #: What the person should see there, for the human walkthrough.
    shows: str
    #: Answers what is wrong, or None.
    holds: Holds
    #: Words the page must carry, for the browser walk.
    sees: tuple[str, ...] = ()
    gap: str | None = None
    #: With a gap: what `holds` answers while it is open. Any other wrong answer is a failure.
    wrong_today: str = ""


# --------------------------------------------------------------------------- #
# How a check is written
# --------------------------------------------------------------------------- #

def _differs(found: Mapping[str, Any], wanted: Mapping[str, Any]) -> str | None:
    """The first field that is not as wanted. A wanted value may be a test of its own."""
    for name, want in wanted.items():
        got: Any = found
        for part in name.split("__"):
            got = got.get(part) if isinstance(got, Mapping) else None
        if not (want(got) if callable(want) else got == want):
            told = getattr(want, "__doc__", None) or "something else" if callable(want) else repr(want)
            return f"{name} is {got!r}, expected {told}"
    return None


def posting(key: str, **wanted: Any) -> Holds:
    async def holds(look: Look) -> str | None:
        return _differs(await look.posting(key), wanted)
    return holds


def card(key: str, **wanted: Any) -> Holds:
    async def holds(look: Look) -> str | None:
        return _differs(await look.card(key), wanted)
    return holds


def workspace(key: str, says: str, test: Callable[[dict[str, Any]], bool]) -> Holds:
    async def holds(look: Look) -> str | None:
        return None if test(await look.workspace(key)) else f"the workspace does not hold {says}"
    return holds


def answers(path: str, says: str, test: Callable[[Any], bool]) -> Holds:
    async def holds(look: Look) -> str | None:
        return None if test(await look.get(path)) else f"{path} does not hold {says}"
    return holds


def listed(path: str, *, has: tuple[str, ...] = (), lacks: tuple[str, ...] = ()) -> Holds:
    """The radar under some filters lists some postings and leaves others out."""
    async def holds(look: Look) -> str | None:
        shown = await look.ids(f"/api/jobs?limit=500&{path}")
        for key in has:
            if await look.person.job(key) not in shown:
                return f"{key} is missing"
        for key in lacks:
            if await look.person.job(key) in shown:
                return f"{key} is listed"
        return None
    return holds


def both(*checks: Holds) -> Holds:
    async def holds(look: Look) -> str | None:
        for check in checks:
            if wrong := await check(look):
                return wrong
        return None
    return holds


def _when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def past(value: str | None) -> bool:
    """a moment that has passed"""
    at = _when(value)
    return at is not None and at < datetime.now(at.tzinfo)


def ahead(value: str | None) -> bool:
    """a moment still to come"""
    at = _when(value)
    return at is not None and at > datetime.now(at.tzinfo)


def some(value: Any) -> bool:
    """a value"""
    return bool(value)


def _days(part: str, first: int, last: int, says: str, test: Callable[[Any], bool]) -> Holds:
    """A pipeline read over a span of days, counted from today."""
    async def holds(look: Look) -> str | None:
        clock = look.person.clock
        span = urlencode({"start": clock.on(first, 0).isoformat(), "end": clock.on(last, 0).isoformat()})
        found = await look.get(f"/api/applications/{part}?{span}")
        return None if test(found) else f"the {part} does not hold {says}"
    return holds


def _acted(key: str, actor: str) -> Holds:
    async def holds(look: Look) -> str | None:
        feed = (await look.get(f"/api/applications/{await look.person.job(key)}/activity"))["items"]
        return None if any(one["actor"] == actor for one in feed) else f"nothing in the history is by {actor!r}"
    return holds


async def _round_today(look: Look) -> str | None:
    """Judged against the moment of the build, since the hours after it pass."""
    clock = look.person.clock
    found = next(one for one in (await look.workspace("search-interview-today"))["interviews"] if one["label"] == "Panel")
    at = datetime.fromisoformat(found["scheduled_at"])
    return None if clock.now < at < clock.on(1, 0) and found["outcome"] is None else f"the panel is at {at}"


def _told(key: str, message: str) -> Holds:
    """The notification that opens a posting says one message and no other."""
    async def holds(look: Look) -> str | None:
        job = await look.person.job(key)
        said = [one["meta"]["say"]["title"]["k"] for one in (await look.get("/api/notifications?limit=100"))["items"]
                if one["job_id"] == job]
        return None if said == [message] else f"the notifications of {key} say {said}, expected {message}"
    return holds


def _offer(key: str, says: str, test: Callable[[dict[str, Any]], bool]) -> Holds:
    async def holds(look: Look) -> str | None:
        job = await look.person.job(key)
        offers = (await look.get("/api/offers"))["offers"]
        found = next((one for one in offers if one["role"] and one["role"]["job_id"] == job), None)
        return None if found and test(found) else f"the offer does not hold {says}"
    return holds


# --------------------------------------------------------------------------- #
# Pay: one scenario for each sentence
# --------------------------------------------------------------------------- #

def _band(stated: Stated | None) -> tuple[Any, ...] | None:
    return None if stated is None else (float(stated.low), float(stated.high), stated.currency, stated.period, stated.basis, stated.bonus)


def _pay(case: PayCase) -> Scenario:
    async def holds(look: Look) -> str | None:
        read = (await look.posting(f"pay-{case.id}"))["disclosed_comp"]
        got = None
        if read and read["disclosed"]:
            got = (float(read["base_min"]), float(read["base_max"]), read["currency"], read["pay_period"],
                   read["pay_basis"], read["bonus_pct"])
        elif not read:
            return "the text was not read for pay"
        return None if got == _band(case.reads) else f"read {got}, expected {_band(case.reads)}"

    says = case.says if isinstance(case.says, str) else "a list or a table"
    return Scenario(f"pay-{case.id}", "Pay", f"“{says}”", f"{{pay-{case.id}}}", case.shows, holds, case.sees, case.gap,
                    f"read {_band(case.today)}, expected {_band(case.reads)}" if case.gap else "")


SCENARIOS: tuple[Scenario, ...] = (
    # ---- the radar --------------------------------------------------------------- #
    Scenario("radar", "Radar", "The list as a whole", "/", "About 150 roles, ranked, with stated and estimated base pay, "
             "and stars on the ones in the pipeline.",
             answers("/api/jobs?limit=1", "at least 120 roles", lambda d: d["total"] >= 120), ("Radar",)),
    Scenario("radar-new", "Radar", "Listed today", "/?posted=7", "The role listed this morning carries the new mark.",
             posting("new-today", new_listing=True, listed_days=0)),
    Scenario("radar-closed", "Radar", "Closed roles", "/?show=closed", "Roles whose postings came down, none of them open.",
             listed("status=closed", has=("closed", "repost-first"), lacks=("reopened", "missed-once"))),
    Scenario("radar-hidden", "Radar", "Hidden roles", "/?show=hidden", "Seven roles, one for each reason to hide one.",
             answers("/api/jobs?dismissed_only=true", "seven hidden roles", lambda d: d["total"] == 7)),
    Scenario("radar-read", "Radar", "Read and unread", "/", "Roles already opened are dimmed; Unread only leaves them out.",
             answers("/api/jobs?viewed=read&limit=1", "roles read before", lambda d: d["total"] >= 20)),
    Scenario("radar-pay-floor", "Radar", "Base from 150K, unknown left out", "/", "Set Base from to 150K under More filters: "
             "pounds and hourly rates are compared as dollars a year, and the count of unknown base shows.",
             listed("base_min=150000", has=("level-principal", "search-offer-pounds", "pay-hourly-range"),
                    lacks=("level-junior", "pay-pounds", "pay-not-pay-perks"))),
    Scenario("radar-remote", "Radar", "Remote only", "/", "Choose Remote under Workplace.",
             listed("workplace_type=remote", has=("place-remote", "pay-zones"), lacks=("place-many",))),

    # ---- the posting page ----------------------------------------------------------- #
    Scenario("text-long", "Posting", "A posting of more than 2,000 words", "{text-long}",
             "Every section keeps its heading and lists; the pay panel stays in reach while scrolling.",
             posting("text-long", description_sections=lambda s: len(s) > 15), ("Minimum qualifications",)),
    Scenario("text-short", "Posting", "A posting of fifty words", "{text-short}", "Short text, no empty blocks around it.",
             posting("text-short", description_text=lambda t: 0 < len(t) < 700)),
    Scenario("text-none", "Posting", "A posting with no text", "{text-none}", "It says there is no description.",
             posting("text-none", description_text=None), ("No description for this role",)),
    Scenario("text-unbroken", "Posting", "A very long title and an address with no break", "{text-unbroken}",
             "Nothing runs past the edge of the page, here or on the radar.",
             posting("text-unbroken", title=lambda t: len(t) > 140), ("Read before you apply",)),
    Scenario("text-bold-headings", "Posting", "Headings that are only bold text", "{level-junior}",
             "Sections still read as sections, not as one wall of text.",
             posting("level-junior", description_text=lambda t: "Minimum qualifications" in t), ("Minimum qualifications",)),
    Scenario("text-escaped", "Posting", "A page delivered as escaped HTML", "{open-for-months}",
             "Plain words, with no tags or entities showing.",
             posting("open-for-months", description_text=lambda t: "<" not in t and "&lt;" not in t)),
    Scenario("text-plain", "Posting", "A page with no markup", "{level-not-stated}", "Lists and headings are read from the lines.",
             posting("level-not-stated", description_text=lambda t: "\n" in t)),
    Scenario("text-emoji", "Posting", "Typed bullets and emoji", "{search-moved-to}", "No doubled bullets.",
             posting("search-moved-to", description_text=lambda t: "•" in t)),
    Scenario("text-german", "Posting", "A German posting", "{pay-euros-german-numbers}",
             "German text as written, an engineering management role in Berlin.",
             posting("pay-euros-german-numbers", family="engineering_management"), ("Deine Aufgaben",)),
    Scenario("text-spanish", "Posting", "A Spanish posting", "{pay-euros-spanish}", "Accents intact, a product role in Madrid.",
             posting("pay-euros-spanish", family="product_management"), ("Qué harás",)),
    Scenario("text-chinese", "Posting", "A Chinese posting", "{pay-yuan-monthly}", "Chinese text as written, an engineering role.",
             posting("pay-yuan-monthly", family="software_engineering"), ("岗位职责",)),
    Scenario("level-not-stated", "Posting", "No level in the title", "{level-not-stated}",
             "The level says it is not stated, and the pay panel shows the stated base alone.",
             posting("level-not-stated", level_basis="none", comp_package__no_split_reason="level_unplaced")),
    Scenario("level-own-words", "Posting", "A level only the company uses", "{search-saved-plain}",
             "The level reads as the company's own.", posting("search-saved-plain", level_basis="unmapped")),
    Scenario("level-ends", "Posting", "The ends of the ladder", "/", "An internship and a director role, both on the radar.",
             both(posting("level-intern", level_band="intern"), posting("level-director", level_band="director_plus"))),
    Scenario("pay-above-level", "Posting", "Pay far above the level", "{pay-above-level}",
             "The pay panel warns that the stated top is far above what this level pays here.",
             posting("pay-above-level", comp_package__reconciliation__verdict="stated_above_measured")),
    Scenario("pay-field-only", "Posting", "Pay only in the employer's own field", "{pay-field-only}",
             "The stated base shows although the text never mentions it.",
             posting("pay-field-only", disclosed_comp__base_min=218000), ("$218K",)),
    Scenario("place-many", "Posting", "Nine places", "{place-many}", "A few places and a count of the rest.",
             posting("place-many", locations=lambda p: len(p) == 9)),
    Scenario("form-asks", "Posting", "What the application form asks", "{search-saved}",
             "To apply: five questions, two of them written, and expected pay.",
             posting("search-saved", application_form__written=2), ("To apply",)),
    Scenario("open-for-months", "Posting", "Listed for five months and re-dated", "{open-for-months}",
             "The page says it may be a standing posting, and why.",
             posting("open-for-months", posting_reality__level="possible"), ("Listed for a long time",)),
    Scenario("closed", "Posting", "A posting that came down", "{closed}", "Closed, with the day it closed.",
             posting("closed", status="closed", closed_at=past)),
    Scenario("missed-once", "Posting", "Missing from one scan", "{missed-once}", "Still open: one miss closes nothing.",
             posting("missed-once", status="open")),
    Scenario("reopened", "Posting", "Closed, then listed again", "{reopened}", "Open, and marked as reposted.",
             posting("reopened", status="open", repost_count=1), ("Reposted",)),
    Scenario("repost-chain", "Posting", "The same role listed three times", "{repost-third}",
             "Three postings of one role, with their dates.", posting("repost-third", lineage_size=3), ("3 postings",)),
    Scenario("repost-same-words", "Posting", "Listed again word for word", "{repost-same-words-again}",
             "Two postings of one role, as with any repost.", posting("repost-same-words-again", lineage_size=2)),
    Scenario("same-role-places", "Posting", "One role in three cities", "{same-role-san-francisco}",
             "Other places: New York and Seattle, one entry on the radar.",
             posting("same-role-san-francisco", place_count=3), ("Also listed in",)),
    Scenario("related", "Posting", "Two openings that are nearly alike", "{related-core}",
             "Related roles, with what differs between them.", posting("related-core", twin_count=1), ("Related roles",)),
    Scenario("edited-pay", "Posting", "The employer raised the pay", "{edited-pay}",
             "The history shows the old range and the new.",
             posting("edited-pay", disclosed_comp__base_min=262000,
                     lifecycle=lambda rows: any("disclosed_base" in (row.get("detail") or {}) for row in rows))),
    Scenario("edited-title", "Posting", "The employer raised the level", "{edited-title}",
             "Staff now, and the history says it was Senior.", posting("edited-title", level_band="staff"), ("Staff",)),

    *map(_pay, PAY_CASES),

    # ---- the pipeline ------------------------------------------------------------------ #
    Scenario("board", "Pipeline", "The board", "/pipeline/board", "A role in every column, with overdue work and today's round "
             "on top. Columns shows Decided and Closed.",
             answers("/api/applications", "every stage", lambda d: {one["stage"] for one in d["applications"]} == {
                 "saved", "researching", "networking", "applied", "interviewing", "offer", "accepted", "declined",
                 "withdrawn", "rejected", "role_closed"}), ("Considering", "Researching", "Applied", "Interviewing", "Offer")),
    Scenario("considering", "Pipeline", "Roles being considered", "/pipeline/list", "Three saved roles, in a table with their pay.",
             both(*(card(key, stage="saved", starred=True) for key in ("search-saved", "search-saved-plain", "pay-pounds"))),
             ("Review Tools",)),
    Scenario("overdue", "Pipeline", "A step from yesterday", "{search-researching}?tab=workspace",
             "The step reads as overdue; two more wait below it, one with no day.",
             card("search-researching", next_action_due=past, steps=lambda s: len(s) == 4), ("overdue",)),
    Scenario("priorities", "Pipeline", "Priorities", "/pipeline/board", "Urgent, High, Medium and Low marks, and roles with none.",
             both(card("search-drafting", priority=5, priority_set=True), card("search-saved", priority_set=False))),
    Scenario("up-next", "Pipeline", "Up next", "/pipeline/up-next", "Overdue first, then today, then the days ahead.",
             _days("calendar", -10, 20, "rounds past and to come", lambda d: len(d["items"]) >= 6), ("Overdue",)),
    Scenario("this-week", "Pipeline", "This week", "/pipeline/week", "What moved, what stood still and what is due.",
             _days("week", -6, 1, "moves, still roles and due work", lambda d: all(d[part] for part in ("moved", "still", "due")))),
    Scenario("quiet", "Pipeline", "An application gone quiet", "/pipeline/board", "Applied five weeks ago and silent since.",
             card("search-applied-quiet", stage="applied", last_contact_at=past, next_action=None), ("Gone quiet",)),
    Scenario("quiet-with-a-step", "Pipeline", "Gone quiet, with a next step", "/pipeline/board?only=quiet",
             "A step added since does not hide the company's silence.",
             card("search-moved", stage="applied", next_action_due=ahead), ("Gone quiet",)),
    Scenario("stalled", "Pipeline", "A role that stalled", "/pipeline/board?only=stalled",
             "Researching for weeks with nothing done, and offers nobody has answered.",
             card("search-unfollowed", stage="researching", last_activity_at=past, next_action_due=None), ("Stalled",)),
    Scenario("posting-closed", "Pipeline", "The posting closed after applying", "{search-applied-closed}?tab=workspace",
             "The card and the page say the posting closed, and the application stays.",
             card("search-applied-closed", stage="applied", posting_status="closed"), ("closed",)),
    Scenario("pay-raised", "Pipeline", "The pay moved after applying", "{search-applied-pay-raised}?tab=workspace",
             "A line says the posted range changed after the application.",
             both(card("search-applied-pay-raised", stage="applied"), posting("search-applied-pay-raised",
                                                                              disclosed_comp__base_min=246000)),
             ("The posted range changed",)),
    Scenario("moved", "Pipeline", "The company changed careers pages", "{search-moved}?tab=workspace",
             "Moved, with the way to the new posting, not closed.",
             card("search-moved", moved_to__certain=True), ("moved to the company's new careers page",)),
    Scenario("moved-same-words", "Pipeline", "The same move, word for word", "{search-moved-same-words}?tab=workspace",
             "Moved, as with the one before.", card("search-moved-same-words", moved_to__certain=True)),
    Scenario("may-have-moved", "Pipeline", "Only the title moved", "{search-may-have-moved}?tab=workspace",
             "May have moved, for the person to judge.", card("search-may-have-moved", moved_to__certain=False),
             ("may have moved",)),
    Scenario("unfollowed", "Pipeline", "A company no longer followed", "/pipeline/board",
             "The card says nobody checks the posting any more.", card("search-unfollowed", company_unfollowed=True),
             ("No longer scanned",)),
    Scenario("endings", "Pipeline", "How applications end", "/pipeline/board", "Accepted, declined, withdrawn, rejected and closed, "
             "each with the stage it ended from. Turn the columns on to see them.",
             both(card("search-declined", stage="declined", ended_at_stage="offer"),
                  card("search-withdrawn", stage="withdrawn", ended_at_stage="applied"),
                  card("search-rejected", stage="rejected", ended_at_stage="interviewing"),
                  card("search-role-closed", stage="role_closed", ended_at_stage="researching"))),
    Scenario("removed", "Pipeline", "A role taken off the pipeline", "{search-removed}", "Not on the board, and nothing lost.",
             card("search-removed", on_board=False)),
    Scenario("assistant-moved", "Pipeline", "Moved by the assistant", "{search-applied-agent}?tab=workspace",
             "The history names the assistant, not the person.",
             _acted("search-applied-agent", "agent")),
    Scenario("long-notes", "Pipeline", "Long notes and a line with no break", "{search-interview-today}?tab=workspace",
             "Headings, lists and a pasted address that stays inside its card.",
             posting("search-interview-today", pursuit__notes=some), ("What I know so far",)),

    # ---- documents ------------------------------------------------------------------------ #
    Scenario("drafts", "Documents", "A CV and a letter ready to send", "{search-drafting}?tab=workspace",
             "Two drafts. The PDF opens in the page; the Word file offers a download.",
             workspace("search-drafting", "two drafts", lambda d: {one["filename"].rsplit(".", 1)[1]
                                                                   for one in d["documents"]["drafts"]} == {"pdf", "docx"}),
             ("CV and cover letter",)),
    Scenario("cv-to-review", "Documents", "A CV your assistant drafted", "{search-researching}?tab=workspace",
             "The step says Review your CV and opens the draft. Use this CV makes it ready to send.",
             workspace("search-researching", "one draft waiting, its step to review it", lambda d: (
                 [one["kind"] for one in d["documents"]["for_review"]] == ["cv"] and d["documents"]["drafts"] == []
                 and [s["kind"] for s in d["application"]["steps"] if s["kind"]] == ["review_cv"])),
             ("CV draft", "Review your CV")),
    Scenario("cv-notes", "Documents", "A CV against its posting", "{search-researching}?tab=cv",
             "Two questions to answer, then what the posting asks: strong, thin and missing. A point pressed lights its "
             "lines on the CV's pages. The ring says 60, and the usual CV scored 45.",
             workspace("search-researching", "notes on its draft, every quote found and scored", lambda d: (
                 d["cv_notes"] is not None and d["cv_notes"]["document_id"] == d["documents"]["for_review"][0]["id"]
                 and d["cv_notes"]["quotes"] == "checked" and d["cv_notes"]["score"] == 60
                 and [p["standing"] for p in d["cv_notes"]["points"]].count("strong") == 3)),
             ("Your turn", "Fit for this role", "Your usual CV scored 45", "Missing")),
    Scenario("sent-twice", "Documents", "Two applications and a newer draft", "{search-applied-twice}?tab=workspace",
             "What went each time, newest first, and a third CV not sent yet.",
             workspace("search-applied-twice", "two sends and a draft",
                       lambda d: len(d["documents"]["submissions"]) == 2 and len(d["documents"]["drafts"]) == 1)),
    Scenario("long-file-name", "Documents", "A file name with no end", "{search-applied-quiet}?tab=workspace",
             "The name is cut or wrapped inside its row.",
             workspace("search-applied-quiet", "the long name",
                       lambda d: len(d["documents"]["submissions"][0]["documents"][0]["filename"]) > 100)),
    Scenario("blank-file", "Documents", "A blank PDF", "{search-networking}?tab=workspace", "One empty page, no error.",
             workspace("search-networking", "one draft", lambda d: len(d["documents"]["drafts"]) == 1)),

    # ---- interviews ------------------------------------------------------------------------- #
    Scenario("round-today", "Interviews", "An interview today", "{search-interview-today}?tab=workspace",
             "The panel leads, with its time, the call link and one preparation ticked.",
             _round_today, ("Panel",)),
    Scenario("round-loop", "Interviews", "A loop with a cancelled round", "{search-interview-loop}?tab=workspace",
             "Passed, cancelled, passed again, and an all-day onsite still to come.",
             workspace("search-interview-loop", "four rounds in order",
                       lambda d: [one["outcome"] for one in d["interviews"]] == ["passed", "cancelled", "passed", None]
                       and d["interviews"][3]["all_day"]), ("Onsite",)),
    Scenario("round-no-day", "Interviews", "A round with no day", "{search-interview-undated}?tab=workspace", "No day yet.",
             card("search-interview-undated", unscheduled_round=some, next_interview=None), ("No day yet",)),
    Scenario("round-outcome", "Interviews", "A round that has passed", "{search-interview-outcome}?tab=workspace",
             "It asks how it went.", card("search-interview-outcome", awaiting_outcome=some), ("How did it go?",)),
    Scenario("round-proposals", "Interviews", "Changes asked for by mail and calendar",
             "{search-interview-proposals}?tab=workspace",
             "Three proposals: a new time from a recruiter's mail, a cancelled visit and a new round from the calendar.",
             workspace("search-interview-proposals", "one proposal of each kind",
                       lambda d: sorted(one["kind"] for one in d["proposals"]) == ["round_add", "round_cancel", "round_date"]),
             ("Meet the founders",)),

    # ---- offers -------------------------------------------------------------------------------- #
    Scenario("offer-public", "Offers", "An offer from a listed company", "{search-offer-public}?tab=workspace",
             "Base, bonus, shares and sign-on by year, compared with the posting, and two days left to answer.",
             _offer("search-offer-public", "a complete total",
                    lambda o: o["terms"]["base"] == 262000 and ahead(o["expires_at"])), ("Offer",)),
    Scenario("offer-private", "Offers", "Options in a private company", "{search-offer-private}?tab=workspace",
             "Options valued above their strike, on a price the person entered.",
             _offer("search-offer-private", "options with a strike",
                    lambda o: o["terms"]["vehicle"] == "options" and o["terms"]["strike"] == 6.4)),
    Scenario("offer-lapsed", "Offers", "An offer in pounds whose day has passed", "{search-offer-pounds}?tab=workspace",
             "The deadline reads as passed, equity is unknown rather than zero, and pounds are not added to dollars.",
             _offer("search-offer-pounds", "a passed deadline and no grant",
                    lambda o: o["currency"] == "GBP" and past(o["expires_at"]) and o["terms"]["grant"] is None)),
    Scenario("offer-accepted", "Offers", "An accepted offer", "{search-accepted}?tab=workspace",
             "The first day is ahead, on the plan.", card("search-accepted", stage="accepted", next_action_due=ahead), ("First day",)),

    # ---- everything around the roles --------------------------------------------------------------- #
    Scenario("compare", "Other screens", "Two roles side by side", "/compare", "Pay, level, place and text, line by line.",
             answers("/api/compare-selection?scope=radar", "two roles", lambda d: len(d["job_ids"]) == 2)),
    Scenario("top-picks", "Other screens", "Top picks", "/top-picks", "A few roles with the reasons they were picked.",
             answers("/api/jobs?top_picks=true", "picked roles", lambda d: d["total"] >= 2), ("Top picks",)),
    Scenario("top-picks-passed", "Other screens", "What Top picks passed over", "/top-picks/passed",
             "Near misses and passes, each with its reason.",
             answers("/api/picks/passed", "a near miss, passes and roles ruled out",
                     lambda d: d["near_misses"] and d["passes"] and d["ruled_out"] > 0)),
    Scenario("duplicates", "Other screens", "Duplicates to decide", "/review", "One role that may be listed twice, and one pair "
             "that may be related.", both(
                 answers("/api/lineage/review", "a possible duplicate", lambda d: d["total"] >= 1),
                 answers("/api/twins/review", "a possible related pair", lambda d: d["total"] >= 1))),
    Scenario("notifications", "Other screens", "Notifications", "/notifications",
             "Closings, a pay change, picks and overdue steps; some read, some new.",
             answers("/api/notifications?limit=100", "five kinds, some unread",
                     lambda d: len(d["category_counts"]) >= 5 and 0 < d["unread_count"] < d["total"])),
    Scenario("notification-same-place", "Other screens", "What a closing says when the role is listed again", "/notifications",
             "Fennimore Tools moved its page, and the role is still up in Chicago. The notification says so.",
             _told("search-moved-to", "notif-reposted")),
    Scenario("companies", "Other screens", "Companies", "/company", "The invented employers with their profiles, two with a share price.",
             answers("/api/company-profiles", "the employers still followed, two of them listed",
                     lambda d: len(d["items"]) == len(EMPLOYERS) - 1 and sum(one["is_public"] for one in d["items"]) == 2),
             ("Tarnwick Pay",)),
    Scenario("company", "Other screens", "One company", "/company/tarnwick-pay", "Its levels and pay, its price and where it hires.",
             answers("/api/company-profiles/tarnwick-pay", "its headcount and ticker",
                     lambda d: d["fields"]["headcount"]["value"] == 3400 and d["fields"]["ticker"]["value"] == "TRNW"),
             ("Tarnwick Pay",)),
    Scenario("insights", "Other screens", "Insights", "/statistics/overview", "Every tab has figures over two months.",
             both(answers("/api/demand", "openings and closings", lambda d: d["new"] > 0 and d["closed"] > 0),
                  answers("/api/statistics/overview", "a month of history", lambda d: d["kpis"]["new_count"] > 50))),
    Scenario("activity", "Other screens", "What the assistant did", "/settings/intelligence/activity",
             "Reads, changes and one refusal, newest first.",
             answers("/api/agent-activity", "a refusal among reads and changes",
                     lambda d: {"read", "change", "refused"} <= {one["kind"] for one in d["items"]})),
    Scenario("assistants", "Other screens", "Connected apps", "/settings/intelligence",
             "Claude Code connected; Codex with a second credential waiting for a yes.",
             answers("/api/intelligence/agents", "Claude Code active and Codex waiting", lambda d: d["enabled"] and [
                 (one["credential"]["state"], one["credential"]["waiting"]) for app in ("claude-code", "codex")
                 for one in d["apps"] if one["app"] == app] == [("active", False), ("active", True)])),
    Scenario("direction", "Other screens", "What the person wants", "/profile/direction", "Scope, places and a pay floor of $200K.",
             answers("/api/profile/pay-floor", "the pay floor", lambda d: d["pay_floor"]["amount"] == 200000)),
)
