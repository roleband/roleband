"""`picks.preflight` answers the final check with the engine's own numbers.

Driven over the real agent routes on a scratch database, on the roles and the
Board of `picks_scope_contract_seed.py` (the filters of a real setup run: director+ and
principal, product and program management, Silicon Valley). Held here:

* the run's brief (senior is fine, engineering management too, open to moving)
  against those filters yields exactly three `filter_excludes_wanted` issues,
  levels, roles and places, each counting the roles it hides and naming them;
  the Board's stale pay floor yields none;
* a brief and filters built to agree answer no issue, and a scope apart from
  the Board is a note, never an issue;
* counts equal `opportunities.search` with the same filters where the scope
  is within the Board, and a fix's dry run counts what its issue counted;
* a rule that contradicts the scope, unstated levels left out, too few roles
  for the budget, and company names that do or do not name a company;
* a rule's words suggest a check only when they read one way.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio

from tests.factories import make_company, make_job
from tests.picks_scope_contract_seed import (
    HOST,
    agent_read,
    agent_write,
    ok_data,
    patch_scope,
    seed_roles,
)
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.picks_preflight import ROLES_PER_PICK, suggested_check
from tracker.api.agent_operations import PREFIX
from tracker.picks.brief import DEFAULT_BUDGET
from tracker.settings_store import set_pay_floor

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]



@pytest_asyncio.fixture
async def roles(api_client, db_session, scratch_scope) -> dict[str, int]:
    return await seed_roles(api_client, db_session)


async def _preflight(api_client) -> dict:
    return ok_data(*await agent_read(api_client, "/picks/preflight"))


async def _brief(api_client, **parts: Any) -> None:
    """Setup's answers so far, saved through `brief.patch` as the draft."""
    ok_data(*await agent_write(api_client, "PATCH", "/brief", {"if_revision": 0, "reason": "Setup.", **parts}))


async def _search(api_client, **params: Any) -> int:
    response = await api_client.get(f"{PREFIX}/opportunities", params={"limit": 100, **params}, headers=HOST)
    return int(ok_data(response, response.json())["total"])


def _kinds(result: dict) -> list[str]:
    return [issue["kind"] for issue in result["issues"]]


def _besides_volume(result: dict) -> list[dict]:
    """The issues other than `low_volume`. The seed holds a handful of roles,
    fewer than a brief with no budget asks for, so a test of another issue
    sets the volume aside."""
    return [issue for issue in result["issues"] if issue["kind"] != "low_volume"]


def _filter_issues(result: dict) -> dict[str, dict]:
    return {issue["filter"]: issue for issue in result["issues"] if issue["kind"] == "filter_excludes_wanted"}


def _run_brief(roles: dict[str, int]) -> dict[str, Any]:
    """What the person said in the setup run, as the brief holds it."""
    return {
        "urgency": "open",
        "baseline": {"title": "Senior Product Manager", "level": "senior", "employer": "Acme", "pay": 210_000},
        "rules": [{"text": "No on-call"}],
        "pulls": [{"text": "Owns a whole product", "weight": 3}],
        "targets": {"companies": [], "kinds": ["Engineering Management"], "avoid": []},
        "examples": [{"job": roles["new_york"], "reaction": "wanted", "reason": "Open to moving for this."}],
        "budget": 3,
    }


def _agreeing_brief(roles: dict[str, int]) -> dict[str, Any]:
    """A brief that wants what the Board holds, and nothing it hides."""
    return {
        "urgency": "open",
        "baseline": {"title": "Principal Product Manager", "level": "principal", "employer": "Acme"},
        "rules": [
            {"text": "Bay Area only", "check": {"form": "places", "places": ["silicon_valley"]}},
            {"text": "No on-call"},
        ],
        "pulls": [{"text": "Product Management", "weight": 2}],
        "targets": {"companies": ["Google"], "kinds": ["Product Management"], "avoid": []},
        "examples": [{"job": roles["director"], "reaction": "wanted", "reason": "Owns a whole product."}],
        "budget": 1,
    }


async def _more_roles(db_session, count: int) -> None:
    """Open roles the Board shows, enough for a budget of one pick."""
    now = datetime.now(UTC)
    for index in range(count):
        job = make_job(f"more-{index}", title=f"Principal Product Manager, Area {index}", level_band="principal")
        job.first_seen, job.last_seen = now - timedelta(hours=5), now
        db_session.add(job)
    await db_session.commit()


# --------------------------------------------------------------------------- #
# The run's filters, and a brief that agrees
# --------------------------------------------------------------------------- #


async def test_the_runs_filters_hide_three_kinds_of_role_the_person_would_take(api_client, db_session, roles):
    await _brief(api_client, **_run_brief(roles))

    result = await _preflight(api_client)

    issues = _filter_issues(result)
    assert sorted(issues) == ["levels", "places", "roles"]
    assert _kinds(result).count("filter_excludes_wanted") == 3
    assert (issues["levels"]["values"], issues["levels"]["rests_on"]) == (["senior", "staff"], ["baseline"])
    assert (issues["roles"]["values"], issues["roles"]["rests_on"]) == (
        ["management:engineering_management"], ["targets"],
    )
    assert (issues["places"]["values"], issues["places"]["rests_on"]) == (["new_york"], ["examples"])
    # Each counts and names exactly the roles it hides.
    for name, role in (("levels", "senior"), ("roles", "manager"), ("places", "new_york")):
        assert (issues[name]["affects"], issues[name]["examples"]) == (1, [roles[role]]), name
    assert issues["levels"]["fix"] == {
        "operation": "picks.scope.patch",
        "arguments": {"if_revision": 1, "add_levels": ["senior", "staff"], "dry_run": True},
    }
    assert result["counts"]["open_roles"] == 4 == await _search(api_client)
    assert result["notes"] == []


async def test_the_boards_stale_pay_floor_yields_no_issue(api_client, db_session, roles):
    await _brief(api_client, **_run_brief(roles))
    before = await _preflight(api_client)

    await set_pay_floor(db_session, 110_000, "USD")
    await db_session.commit()

    after = await _preflight(api_client)
    assert after == before
    assert not [issue for issue in after["issues"] if "pay" in str(issue).casefold()]


async def test_a_brief_and_filters_built_to_agree_answer_no_issue(api_client, db_session, roles):
    await _more_roles(db_session, 6)
    await _brief(api_client, **_agreeing_brief(roles))

    result = await _preflight(api_client)

    assert result["issues"] == [] and result["notes"] == []
    assert (result["brief"], result["scope_revision"]) == ("draft", 1)


async def test_before_setup_writes_a_brief_the_check_reads_the_board_and_finds_nothing(api_client, roles):
    result = await _preflight(api_client)

    assert (result["brief"], result["scope_revision"], result["issues"]) == ("none", 0, [])
    assert result["counts"]["open_roles"] == 4


async def test_a_scope_apart_from_the_board_is_a_note_and_never_an_issue(api_client, db_session, roles):
    await _more_roles(db_session, 6)
    await _brief(api_client, **_agreeing_brief(roles))
    ok_data(*await patch_scope(api_client, if_revision=1, add_levels=["senior"]))

    result = await _preflight(api_client)

    assert result["notes"] == [{"kind": "board_differs", "filters": ["levels"]}]
    assert result["issues"] == []


# --------------------------------------------------------------------------- #
# Counts
# --------------------------------------------------------------------------- #


async def test_within_the_board_every_count_equals_opportunities_search(api_client, roles):
    await _brief(api_client, rules=[
        {"text": "Principal or above", "check": {"form": "min_level", "level": "principal"}},
    ])
    ok_data(*await patch_scope(api_client, if_revision=1, remove_levels=["principal"]))

    result = await _preflight(api_client)

    assert result["counts"]["open_roles"] == await _search(api_client, level_band=["director_plus", "unstated"]) == 3
    levels = _filter_issues(result)["levels"]
    assert levels["values"] == ["principal"] and levels["rests_on"] == ["r1"]
    assert levels["affects"] == await _search(api_client, level_band=["principal"]) == 1
    assert levels["examples"] == [roles["principal"]]


async def test_a_fix_counts_what_its_issue_counted_and_once_made_the_issue_is_gone(api_client, roles):
    await _brief(api_client, **_run_brief(roles))
    issue = _filter_issues(await _preflight(api_client))["roles"]

    dry = ok_data(*await patch_scope(api_client, **issue["fix"]["arguments"]))
    assert (dry["saved"], dry["more_open_roles"]) == (False, issue["affects"])

    made = {key: value for key, value in issue["fix"]["arguments"].items() if key != "dry_run"}
    assert ok_data(*await patch_scope(api_client, **made))["saved"] is True
    after = await _preflight(api_client)
    assert sorted(_filter_issues(after)) == ["levels", "places"]
    assert after["notes"] == [{"kind": "board_differs", "filters": ["roles"]}]


# --------------------------------------------------------------------------- #
# Rules, levels and volume
# --------------------------------------------------------------------------- #


async def test_a_lowest_level_above_every_level_in_scope_is_a_conflict(api_client, roles):
    await _brief(api_client, rules=[
        {"text": "Director or above", "check": {"form": "min_level", "level": "director_plus"}},
    ])
    ok_data(*await patch_scope(api_client, if_revision=1, remove_levels=["director_plus"]))

    result = await _preflight(api_client)

    conflict = next(issue for issue in result["issues"] if issue["kind"] == "rule_conflicts_scope")
    assert conflict == {
        "kind": "rule_conflicts_scope", "affects": 1, "rule": "r1", "filter": "levels",
        "rule_values": ["director_plus"], "scope_values": ["principal", "unstated"],
    }
    # Ranked by the roles each concerns: the two director roles first, then the principal one.
    issues = _besides_volume(result)
    assert [issue["kind"] for issue in issues] == ["filter_excludes_wanted", "rule_conflicts_scope"]
    assert issues[0]["affects"] == 2


async def test_a_scope_of_values_a_rule_lets_through_is_no_conflict(api_client, roles):
    """A work mode rule lets roles of unknown work mode through, so a scope
    of only those is no conflict. (A scope of unstated levels alone cannot be
    saved: `picks.scope.patch` refuses it.)"""
    await _brief(api_client, rules=[{"text": "Remote only", "check": {"form": "work_modes", "modes": ["remote"]}}])
    ok_data(*await patch_scope(api_client, if_revision=1, remove_work_modes=["onsite", "hybrid", "remote"]))

    assert "rule_conflicts_scope" not in _kinds(await _preflight(api_client))


async def test_a_work_mode_rule_no_stated_mode_in_scope_meets_is_a_conflict(api_client, roles):
    await _brief(api_client, rules=[{"text": "Remote only", "check": {"form": "work_modes", "modes": ["remote"]}}])
    ok_data(*await patch_scope(api_client, if_revision=1, remove_work_modes=["hybrid", "remote"]))

    conflict = next(
        issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "rule_conflicts_scope"
    )

    # The three onsite roles in scope; the remote one is out of it.
    assert conflict == {
        "kind": "rule_conflicts_scope", "affects": 3, "rule": "r1", "filter": "work_modes",
        "rule_values": ["remote"], "scope_values": ["onsite", "unknown"],
    }


async def test_a_scope_that_leaves_out_unstated_levels_says_how_many(api_client, roles):
    await _brief(api_client, urgency="open")
    ok_data(*await patch_scope(api_client, if_revision=1, remove_levels=["unstated"]))

    result = await _preflight(api_client)

    assert _besides_volume(result) == [{
        "kind": "level_unstated_dropped", "affects": 1,
        "fix": {"operation": "picks.scope.patch",
                "arguments": {"if_revision": 2, "add_levels": ["unstated"], "dry_run": True}},
    }]


async def test_too_few_roles_for_the_budget_names_what_removes_the_most(api_client, db_session, roles):
    now = datetime.now(UTC)
    for index in range(2):
        job = make_job(f"senior-{index}", title=f"Senior Product Manager, Area {index}", level_band="senior")
        job.first_seen, job.last_seen, job.in_scope = now - timedelta(hours=5), now, False
        db_session.add(job)
    await db_session.commit()
    await _brief(api_client, budget={"count": 31, "per": "month"})

    low = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "low_volume")

    # Four open roles, each first seen within the last four weeks: one a week.
    assert (low["open_roles"], low["new_per_week"], low["needed"]) == (4, 1, 310)
    assert low["affects"] == 310 - (4 + 4)
    # Opening the levels lets in the three senior roles; any other filter, one role.
    assert low["removes_most"] == {"filter": "levels", "rule": None, "roles": 3}


@pytest.mark.parametrize(("budget", "needed"), [
    ({"count": 10, "per": "day"}, 300 * ROLES_PER_PICK),
    ({"count": 10, "per": "week"}, 43 * ROLES_PER_PICK),
    ({"count": 10, "per": "month"}, 10 * ROLES_PER_PICK),
])
async def test_the_supply_a_ceiling_needs_is_its_rate_over_a_month_not_its_bare_count(
    api_client, roles, budget, needed,
):
    """Ten a day and ten a month ask for the same count and a different supply.
    The supply counted is four weeks of arrivals, so the rate has to be read
    over a month before the two are compared."""
    await _brief(api_client, budget=budget)

    low = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "low_volume")

    assert low["needed"] == needed


async def test_a_brief_with_no_budget_is_held_to_the_default_and_no_brief_to_none(api_client, roles):
    assert "low_volume" not in _kinds(await _preflight(api_client)), "no brief, no budget to fall short of"

    await _brief(api_client, urgency="open")
    low = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "low_volume")

    assert low["needed"] == DEFAULT_BUDGET.per_month * ROLES_PER_PICK
    assert low["affects"] == low["needed"] - (4 + 4)


async def test_the_supply_counts_each_role_that_arrived_and_rounds_only_the_rate(api_client, db_session, roles):
    """Six roles in four weeks is one and a half a week: the supply counts six,
    and only the rate shown is rounded."""
    await _more_roles(db_session, 2)
    await _brief(api_client, budget={"count": 31, "per": "month"})

    low = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "low_volume")

    assert (low["open_roles"], low["new_per_week"]) == (6, 2)
    assert low["affects"] == 310 - (6 + 6)


_DIRECTOR = {"form": "min_level", "level": "director_plus"}


@pytest.mark.parametrize(("rules", "removes_most"), [
    # Alone, dropping the rule lets the principal role in.
    ([{"text": "Director or above", "check": _DIRECTOR}], {"filter": None, "rule": "r1", "roles": 1}),
    # Two rules that rule out the same role each count it, yet dropping
    # either adds no role: a filter removes the most.
    ([{"text": "Director or above", "check": _DIRECTOR}, {"text": "Director-level roles only", "check": _DIRECTOR}],
     {"filter": "roles", "rule": None, "roles": 1}),
])
async def test_a_rule_names_only_the_roles_dropping_it_would_add(api_client, roles, rules, removes_most):
    await _brief(api_client, budget={"count": 31, "per": "month"}, rules=rules)

    low = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "low_volume")

    assert low["removes_most"] == removes_most


# --------------------------------------------------------------------------- #
# Companies
# --------------------------------------------------------------------------- #


async def test_companies_the_brief_names_resolve_or_are_raised(api_client, db_session, roles):
    await _brief(api_client, targets={
        "companies": ["Google", "Fin", "and tropic"], "kinds": [], "avoid": ["Meta", "Metta Platfroms"],
    })

    issues = {(issue["kind"], issue["name"]): issue for issue in _besides_volume(await _preflight(api_client))}

    assert set(issues) == {
        ("target_not_followed", "Fin"), ("target_unresolved", "and tropic"), ("avoid_unresolved", "Metta Platfroms"),
    }
    assert issues[("target_not_followed", "Fin")]["followable"] is True
    assert issues[("target_not_followed", "Fin")]["fix"] == {
        "operation": "companies.follow", "arguments": {"company": "fin"},
    }
    unresolved = issues[("target_unresolved", "and tropic")]["candidates"]
    assert all(candidate["match"] not in {"name", "alias"} for candidate in unresolved)

    # Once followed, a target is no issue.
    db_session.add(make_company("fin", "Fin"))
    await db_session.commit()
    kinds = {(issue["kind"], issue["name"]) for issue in _besides_volume(await _preflight(api_client))}
    assert ("target_not_followed", "Fin") not in kinds


@pytest.mark.parametrize("name", [
    # A brief line takes up to 300 characters; a search takes up to 100.
    " ".join(["Northwind Precision Instruments and Robotics Holdings"] * 5),
    # One character the search folds to two.
    "ß",
], ids=["longer-than-a-search", "folds-longer"])
async def test_any_company_name_the_brief_takes_is_checked_and_never_breaks_preflight(api_client, roles, name):
    await _brief(api_client, targets={"companies": [name], "kinds": [], "avoid": [name]})

    issues = {(issue["kind"], issue["name"]) for issue in _besides_volume(await _preflight(api_client))}

    assert issues == {("target_unresolved", name), ("avoid_unresolved", name)}


async def test_a_target_whose_site_cannot_be_read_is_raised_with_no_follow_offered(api_client, roles):
    """Following a company whose careers site RoleBand cannot read is refused,
    so the issue offers no follow."""
    await _brief(api_client, targets={"companies": ["Tesla"], "kinds": [], "avoid": []})

    issue = next(issue for issue in (await _preflight(api_client))["issues"] if issue["kind"] == "target_not_followed")

    assert (issue["company"], issue["followable"], issue["fix"]) == ("tesla", False, None)


async def test_while_postings_are_not_shared_an_issue_names_no_role_and_no_company(api_client, db_session, roles):
    brief = _run_brief(roles) | {"targets": {"companies": ["and tropic"], "kinds": ["Engineering Management"], "avoid": []}}
    await _brief(api_client, **brief)
    shared = await _preflight(api_client)

    await set_agent_access(db_session, AgentAccessConfig(
        enabled=True, allow_writes=True, categories={"public_posting": "not_shared"},
    ))
    await db_session.commit()
    withheld = await _preflight(api_client)

    def parts(result: dict, key: str) -> list:
        return [issue.get(key) for issue in result["issues"] if key in issue]

    assert parts(shared, "examples") == [[roles["manager"]], [roles["senior"]], [roles["new_york"]]]
    assert parts(shared, "candidates") and all(isinstance(each, list) for each in parts(shared, "candidates"))
    assert parts(withheld, "examples") == [None, None, None]
    assert parts(withheld, "candidates") == [None]
    # The counts and the fixes stay.
    assert [(issue["kind"], issue["affects"], issue.get("fix")) for issue in withheld["issues"]] == [
        (issue["kind"], issue["affects"], issue.get("fix")) for issue in shared["issues"]
    ]


# --------------------------------------------------------------------------- #
# Rules the engine could check
# --------------------------------------------------------------------------- #


async def test_a_rule_with_a_figure_no_check_holds_leaves_the_check_whole(api_client, roles):
    await _brief(api_client, rules=[{"text": "Base salary at least $150,000,000"}])

    result = await _preflight(api_client)

    assert "rule_could_be_checked" not in _kinds(result)


async def test_a_rule_whose_words_read_one_way_is_offered_a_check(api_client, roles):
    await _brief(api_client, rules=[{"text": "Staff or above"}, {"text": "No on-call"}])

    issues = (await _preflight(api_client))["issues"]

    assert [issue for issue in issues if issue["kind"] == "rule_could_be_checked"] == [{
        "kind": "rule_could_be_checked", "affects": 0, "rule": "r1", "text": "Staff or above",
        "check": {"form": "min_level", "level": "staff"},
    }]


@pytest.mark.parametrize(("text", "check"), [
    ("Base salary at least $180,000", {"form": "min_base", "amount": 180_000, "currency": "USD"}),
    ("Total comp of 300k or more", {"form": "min_total", "amount": 300_000, "currency": "USD"}),
    ("Senior or above", {"form": "min_level", "level": "senior"}),
    ("Staff+", {"form": "min_level", "level": "staff"}),
    ("Minimum principal level", {"form": "min_level", "level": "principal"}),
    ("Remote only", {"form": "work_modes", "modes": ["remote"]}),
    ("Fully remote roles only", {"form": "work_modes", "modes": ["remote"]}),
    ("At least $200k total pay per year", {"form": "min_total", "amount": 200_000, "currency": "USD"}),
    ("No less than $200k base", {"form": "min_base", "amount": 200_000, "currency": "USD"}),
    # The article "a" is not a currency prefix.
    ("A base salary of at least $180k", {"form": "min_base", "amount": 180_000, "currency": "USD"}),
])
async def test_words_that_read_one_way_suggest_their_check(text: str, check: dict) -> None:
    suggested = suggested_check(text)
    assert suggested is not None and suggested.model_dump() == check


@pytest.mark.parametrize("text", [
    "No on-call",
    # A figure with no word for which pay it is.
    "At least $200k",
    # A level beside a figure is a rule about part of the roles.
    "Senior is fine above a pay threshold of $300k total",
    "Base above 200k for a VP role",
    "Not below senior unless the pay is $400k total",
    "Remote is fine if the team is in one time zone",
    "Mid-size companies or above",
    # A check would decide only part of what the rule says.
    "Remote only for senior roles",
    "Director or higher, no startups",
    "Senior or above, remote",
    "Senior or above, no director roles",
    # A check keeps US dollars; a rule in another currency is read by the judge.
    "Base salary at least £180k",
    "Base salary at least A$180k",
    "Total comp of at least NZ$250k",
    # Beyond what a checked rule holds.
    "Base salary at least $150,000,000",
])
async def test_words_that_read_more_than_one_way_suggest_nothing(text: str) -> None:
    assert suggested_check(text) is None
