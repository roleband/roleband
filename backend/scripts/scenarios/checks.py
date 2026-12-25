"""Ask the app what each scenario expects, and say plainly where it differs."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from scripts.scenarios.catalogue import SCENARIOS, Look, Scenario
from scripts.scenarios.person import Person
from scripts.scenarios.postings import BY_KEY

#: `gap`: wrong in the one way it is listed as wrong. `closed`: listed as wrong, and right now.
Outcome = Literal["holds", "broken", "gap", "closed"]


@dataclass(frozen=True)
class Result:
    scenario: Scenario
    outcome: Outcome
    said: str = ""

    @property
    def fails(self) -> bool:
        return self.outcome in ("broken", "closed")


async def check(person: Person, scenarios: Iterable[Scenario] = SCENARIOS) -> list[Result]:
    look, results = Look(person), []
    for one in scenarios:
        try:
            wrong = await one.holds(look)
        except Exception as error:  # noqa: BLE001 - one broken read must not hide the others
            wrong = f"{type(error).__name__}: {error}"
        if one.gap is None:
            results.append(Result(one, "broken" if wrong else "holds", wrong or ""))
        elif wrong == one.wrong_today:
            results.append(Result(one, "gap", one.gap))
        elif wrong:
            results.append(Result(one, "broken", f"wrong in another way than its known gap: {wrong}"))
        else:
            results.append(Result(one, "closed", "This gap is closed: take its `gap` off the catalogue."))
    return results


def report(results: list[Result]) -> str:
    marks: dict[Outcome, str] = {"holds": "ok  ", "gap": "gap ", "broken": "FAIL", "closed": "FAIL"}
    lines = [f"{marks[one.outcome]} {one.scenario.id:32} {one.said or one.scenario.title}" for one in results
             if one.outcome != "holds"]
    held = sum(one.outcome == "holds" for one in results)
    gaps = sum(one.outcome == "gap" for one in results)
    failed = sum(one.fails for one in results)
    return "\n".join([*lines, f"{held} scenarios hold, {gaps} known gaps, {failed} failed."])


async def address(person: Person, scenario: Scenario) -> str:
    """The page to open, with each `{key}` replaced by its posting's own address."""
    path = scenario.opens
    for key in re.findall(r"\{([^}]+)\}", path):
        path = path.replace(f"{{{key}}}", f"/company/{BY_KEY[key].company_slug}/job/{await person.job(key)}")
    return path
