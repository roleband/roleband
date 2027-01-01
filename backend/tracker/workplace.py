"""Where a job is done, read from the posting's own words.

A careers site's field for this is often empty and sometimes contradicts the
posting. `effective_workplace` reads six clues a posting gives in plain form:
its place, its title, a #LI tag, a labelled line, "this role is ...", and the
days it asks for in the office. Clues that agree decide, whatever the site's
field says; clues that contradict each other are `unclear`; with no clue the
site's field stands. On-site for some days of the week is hybrid, not a
contradiction.

Only a posting whose text reads as English is read. Any other, and one with no
text yet, keeps the site's field. A city alone never decides.

Every other phrase about remote or office work is left unread on purpose:
"remote teams", "hybrid cloud" and "on-site gym" describe something else, and
reading more phrases finds more postings at the price of more wrong answers.

Pure: no session, no I/O.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from tracker.schema import WorkplaceType


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns), re.IGNORECASE)


_MODE = r"(remote|hybrid|on[- ]?site|in[- ]office)"
#: The second of two offered together: "remote or hybrid", "on-site/remote".
_OR_MODE = rf"(?:(?: ?/ ?| or ){_MODE}\b)?"

# --- the language ------------------------------------------------------------ #

#: Words English text cannot do without and the other languages postings are
#: written in do not share.
_ENGLISH = frozenset({"the", "and", "of", "to", "with", "for", "you", "your", "our", "is", "are", "will", "that", "this"})
_WORD = re.compile(r"[^\W\d_]+")
#: The share of the words that must be among `_ENGLISH`. English prose runs above
#: it; a posting in another language stays below it even with a paragraph of
#: English about the company at its head or foot.
_ENGLISH_SHARE = 0.10


def reads_as_english(text: str) -> bool:
    words = [word.lower() for word in _WORD.findall(text)]
    return bool(words) and sum(word in _ENGLISH for word in words) / len(words) >= _ENGLISH_SHARE


# --- one clue each ------------------------------------------------------------ #

_PLACE = _any(rf"\b{_MODE}\b")
#: "(Remote US)", "- Hybrid", ", Remote in Spain". "(Remote or Hybrid)" names two. Outside brackets a noun after the
#: mode makes it the subject ("Scientist, Remote Sensing"). "Non-Remote" denies it.
_TITLE = _any(
    rf"\(\s*(remote|hybrid|on[- ]?site)\b{_OR_MODE}",
    rf"(?<!non)[|,–-]\s*(remote|hybrid|on[- ]?site)\b{_OR_MODE}"
    r"(?!\s+(?!(?:in|from|within|or|and|only|eligible|based|us|usa|uk|eu|emea|canada)\b)[a-z])",
)
#: What a mode describes when it is no answer: a perk, other people, or a system.
#: "Onsite client offices" is an answer: it names the place of work, not the clients.
_NOT_THE_JOB = (
    r"(?:(?<=site)(?= (?:customer|client)s?['’]?s? (?:sites?|offices?|premises|locations?|facilit(?:y|ies))\b)"
    r"|(?![ -](?:gym|fitness|wellness|parking|caf[eé]|cafeteria|canteen|restaurant|kitchen|lunch(?:es)?|meals?|food"
    r"|child ?care|day ?care|clinic|health ?care|amenit(?:y|ies)|perks?|facilities"
    r"|teams?|colleagues?|co-?workers?|employees|users?|customers?|clients?"
    r"|cloud|infrastructure|systems?|servers?|networks?|search|sensing|access|monitoring|desktops?|support)\b))"
)
_TAG = _any(r"#\s?LI[- ](remote|hybrid|on-?site)")
#: "Work Location: Remote", "Workplace type | Hybrid": the label starts its line, and
#: the first mode after it is its value ("Hybrid, 3 days on-site" is hybrid). Not
#: "Work environment: on-site gym", where the mode is the gym's.
_LABEL = _any(
    r"(?:^|\n)\W{0,4}(?:(?:job |work(?:ing)? |position |office )?"
    r"(?:location|arrangement|model|type|environment|mode|workplace|pattern|setting)s?(?: type)?)"
    rf"\s*[:\-–|]\s*[^\n]{{0,45}}?\b{_MODE}\b{_NOT_THE_JOB}{_OR_MODE}"
)
#: "This is a fully remote role", "The position is hybrid". Not "this role is a
#: hybrid between sales and support" or "this is a remote sensing role", which are
#: about the duties, and not "if this role is remote", which states nothing.
_ROLE = _any(
    r"(?<!if )(?<!whether )\b(?:this|the) (?:is an? |(?:role|position|job|opportunity) (?:is|will be)(?: an?| currently)? )"
    r"(?:(?:fully|full[- ]time|100%|primarily|permanent)[, ]*)*"
    r"(remote|hybrid|on[- ]?site|in[- ]office|in[- ]person)\b"
    r"(?! (?:between|that combines|combining|sensing|access|monitoring|desktop|cloud|vehicles?)\b)"
    rf"{_OR_MODE}"
)
#: "This is not a remote role": taken out before `_LABEL` and `_ROLE` read.
_DENIED = _any(
    r"\b(?:remote|hybrid)\b[^.\n]{0,45}\b(?:is|are) not (?:offered|available|possible|an option|permitted|supported)",
    r"\bnot (?:a |an )?(?:fully )?(?:remote|work[- ]from[- ]home)\b",
    r"\bno (?:remote|hybrid|work[- ]from[- ]home)(?: work| option|\b)",
    r"remote (?:work )?(?:is|are) not (?:available|possible|offered|an option|permitted|supported)",
    r"(?:not|n.t) (?:offer|eligible for|open to|available for|able to (?:offer|support|consider)"
    r"|currently (?:offer|support|consider))[^.\n]{0,30}(?:remote|hybrid|telework|telecommut)",
    r"cannot be (?:performed |done )?remote",
    r"not (?:a |an )?hybrid",
)

_OFFICE = r"(?:on[- ]?site|in[- ]?person|in[- ](?:the[- ])?office|office[- ]based)"
_SOME_DAYS = r"(?<![\w.$€£])(?:[1-4]|one|two|three|four)(?![\d,.%]|[a-wyz])"
#: "3x a week", but not "we grew 3x".
_DAYS = r"(?:days?\b|(?:x|times)(?= ?(?:/|a |per |each |every )? ?(?:week|wk)))"
_ALL_DAYS = r"(?<![\w.$€£])(?:5|five)(?![\d,.%]|[a-wyz])"
#: Some of the week in the office, or some of it at home.
_HYBRID_DAYS = _any(
    rf"(?:{_OFFICE}|\boffices?\b|from home|remotely)[^.]{{0,60}}\b[1-9]\d ?% of (?:the |your )?working time",
    rf"\b[1-9]\d ?% of (?:the |your )?working time[^.]{{0,40}}(?:{_OFFICE}|\boffices?\b|from home|remotely)",
    r"(?:remote(?:ly)?|from home|wfh)[^.]{0,25}\b(?:on )?"
    r"(?:mondays?|tuesdays?|wednesdays?|thursdays?|fridays?)\b",
    rf"{_SOME_DAYS}[^.]{{0,14}}?{_DAYS}[^.]{{0,60}}(?:{_OFFICE}|\boffices?\b|\bhub\b)",
    rf"(?:{_OFFICE}|\boffices?\b)[^.]{{0,70}}{_SOME_DAYS}[^.]{{0,10}}{_DAYS}",
    rf"{_SOME_DAYS} days?[^.]{{0,25}}(?:remote|from home|wfh|home ?office)",
    r"(?:remote|from home|wfh|home ?office)[^.]{0,25}\b(?:[1-4]|one|two|three|four) days?",
    # Monday to Friday is the whole week, which `_ONSITE_DAYS` reads.
    r"\b(?!monday(?: through | to | ?[-–] ?)fri)(?:monday|tuesday|wednesday|thursday)s?(?: through | to |, ?| and |[-–])[^.]{0,30}"
    r"(?:in (?:the )?office|on[- ]?site)",
    r"in one of our offices at least \d+%",
    r"\b[1-9]\d ?% (?:of (?:the|your|working) (?:working )?time )?"
    r"(?:in (?:the|our|an?) (?:\w+ )?office|on[- ]?site|in[- ]office)",
)
#: The whole week in the office.
_ONSITE_DAYS = _any(
    rf"{_ALL_DAYS}[^.]{{0,8}}{_DAYS}[^.]{{0,60}}(?:{_OFFICE}|\boffices?\b)",
    rf"(?:{_OFFICE}|\boffices?\b)[^.]{{0,50}}{_ALL_DAYS}[^.]{{0,8}}{_DAYS}",
    r"(?:monday|mon)(?: through | to | ?[-–] ?)(?:friday|fri)[^.]{0,30}(?:on[- ]?site|in (?:the )?office)",
    r"(?:on[- ]?site|in[- ]office)[^.]{0,20}(?:monday|mon)(?: through | to | ?[-–] ?)(?:friday|fri)",
    r"100 ?% (?:on[- ]?site|in[- ]office)",
)
#: A sentence whose days are about something else: a perk ("parking 4 days a
#: week", "3 weeks a year abroad"), a trip, an interview, the candidate's experience,
#: or days nobody is asked for ("not required to ...", "if you work in the office").
_OTHER_DAYS = _any(
    r"parking|allowance|stipend|perk|lunch|commut(?:er|ing) (?:benefit|support)|weeks? (?:per|a|of)\b",
    r"up to \w+ (?:weeks|days|months)|days (?:of|per year|a year)|(?:per|a|each|every) (?:year|month|quarter)|full pay",
    r"onboarding|travel[^.]{0,20}\d ?%",
    r"ergonomic|set-?up (?:budget|bonus)|equipment|gym",
    r"\b(?:interview|introductory call|intro call|recruiter (?:call|screen)|video call|hiring process)\b",
    r"experience (?:in |with )?(?:supporting|managing|leading|working (?:with|in|across))[^.]*"
    r"\b(?:remote|hybrid|on[- ]?site)",
    r"\(not required\)",
    r"(?:\b(?:not|never)|n['’]t)(?: be)? (?:required|expected|asked|obliged|need(?:ed)?|have)\b",
    r"\bif you (?:choose|prefer|want|work|come|are in the office|are on[- ]?site)\b",
)
_SPACE = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[^a-z])")


def _mode(word: str) -> WorkplaceType:
    word = word.lower()
    if word.startswith("remote"):
        return WorkplaceType.REMOTE
    return WorkplaceType.HYBRID if word.startswith("hybrid") else WorkplaceType.ONSITE


def _only(modes: set[WorkplaceType]) -> WorkplaceType | None:
    """The one mode in `modes`. A choice of two ("Remote; Hybrid, Munich") says
    nothing by itself."""
    return next(iter(modes)) if len(modes) == 1 else None


def _named(pattern: re.Pattern[str], text: str) -> set[WorkplaceType]:
    return {_mode(word) for match in pattern.finditer(text) for word in match.groups() if word}


def _stated(pattern: re.Pattern[str], text: str) -> WorkplaceType | None:
    """What the statements `pattern` finds say together. One that offers a choice
    says nothing; two that each say something else contradict each other."""
    said = {
        mode for match in pattern.finditer(text)
        if (mode := _only({_mode(word) for word in match.groups() if word})) is not None
    }
    return WorkplaceType.UNCLEAR if len(said) > 1 else _only(said)


def _sentences(text: str) -> Iterator[str]:
    for line in text.split("\n"):
        line = _SPACE.sub(" ", line).strip()
        yield from (part for part in _SENTENCE_END.split(line) if part)


def _days(text: str) -> WorkplaceType | None:
    """The days asked for in the office. One sentence that fits both ("onsite 3 to
    5 days per week") says nothing; two that differ contradict each other."""
    said = set()
    for part in _sentences(text):
        if _OTHER_DAYS.search(part):
            continue
        some, every = _HYBRID_DAYS.search(part), _ONSITE_DAYS.search(part)
        if bool(some) != bool(every):
            said.add(WorkplaceType.HYBRID if some else WorkplaceType.ONSITE)
    return WorkplaceType.UNCLEAR if len(said) > 1 else _only(said)


def workplace_clues(title: str, locations: Iterable[str], text: str) -> dict[str, WorkplaceType]:
    """What each clue that speaks says, by clue: `unclear` for one whose own
    statements contradict each other."""
    stated = _DENIED.sub(" ", text)
    read = {
        "place": _only(_named(_PLACE, "; ".join(locations))),
        "title": _only(_named(_TITLE, title)),
        # Two tags side by side are the options on offer, as in a place list.
        "tag": _only(_named(_TAG, text)),
        "label": _stated(_LABEL, stated),
        "role": _stated(_ROLE, stated),
        "days": _days(text),
    }
    return {clue: mode for clue, mode in read.items() if mode is not None}


def effective_workplace(
    title: str, locations: Iterable[str] | None, text: str | None, listed: WorkplaceType | str | None,
) -> WorkplaceType:
    """Where the job is done: the posting's clues, else `listed`, the careers
    site's own field."""
    site = WorkplaceType(listed) if listed else WorkplaceType.UNKNOWN
    if not text or not reads_as_english(text):
        return site
    clues = workplace_clues(title, locations or (), text)
    modes = set(clues.values())
    if not modes:
        return site
    if clues.get("days") is WorkplaceType.HYBRID and modes == {WorkplaceType.HYBRID, WorkplaceType.ONSITE}:
        # "This role is in-office on a hybrid schedule, 3 days a week": the days
        # say how much of the week the office is, so nothing is contradicted.
        return WorkplaceType.HYBRID
    return modes.pop() if len(modes) == 1 else WorkplaceType.UNCLEAR
