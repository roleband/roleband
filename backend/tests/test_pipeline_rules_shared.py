"""The rules the dashboard checks before it asks, held equal to the engine's.

The dashboard's half, `dashboard/src/features/applications/pipelineRules.test.ts`,
reads the same file, so a rule changed on one side fails the other's test
instead of turning a form the person filled in into a refusal on Save."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from tracker.agents.pursuits import _web_link
from tracker.db.models import OWES_NOTHING
from tracker.notifications.pursuit_due import QUIET_AFTER_DAYS
from tracker.user_profile.offer import OfferTerms

RULES: dict[str, Any] = json.loads((Path(__file__).parent / "fixtures" / "pipeline_rules.json").read_text())


def test_the_endings_that_owe_nothing_are_the_engines() -> None:
    assert sorted(OWES_NOTHING) == RULES["owes_nothing"]


def test_a_company_goes_quiet_for_the_reminder_on_the_day_it_does_on_the_board() -> None:
    assert RULES["quiet_after_days"] == QUIET_AFTER_DAYS


@pytest.mark.parametrize("case", RULES["links"], ids=lambda case: repr(case["text"]))
def test_a_link_is_kept_exactly_when_the_dashboard_accepts_it(case: dict[str, Any]) -> None:
    if case["ok"]:
        assert _web_link(case["text"]) == case["text"].strip()
    else:
        with pytest.raises(ValueError):
            _web_link(case["text"])


def _terms(**figures: Any) -> dict[str, Any]:
    blank: dict[str, Any] = {
        "company": "", "listed": True, "base": None, "bonus_pct": None, "vehicle": "rsu",
        "grant_unit": "dollars", "grant": None, "strike": None, "price": None, "vesting": None,
        "sign_on": [None, None],
    }
    return {**blank, **figures}


def test_offer_figures_are_held_to_the_bounds_the_dashboard_checks() -> None:
    most = RULES["offer_most"]
    money, bonus, vesting = most["money_below"], most["bonus_at_most"], most["vesting_at_most"]
    for kept in (_terms(base=money - 1), _terms(bonus_pct=bonus), _terms(vesting=[vesting])):
        OfferTerms.model_validate(kept)
    for refused in (_terms(base=money), _terms(grant=money), _terms(sign_on=[money, None]),
                    _terms(bonus_pct=bonus + 0.01), _terms(vesting=[vesting + 0.01]), _terms(base=-1)):
        with pytest.raises(ValidationError):
            OfferTerms.model_validate(refused)
