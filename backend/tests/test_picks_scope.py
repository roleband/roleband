"""Top picks reads its own scope, apart from the Board's filters.

Driven over the real agent and settings routes on a scratch database, from the
filters of a real setup run: the Board holds director+ and principal, product
and program management, Silicon Valley. Held here:

* before top picks writes anything, its scope is the Board's and follows it;
  setup's first saved answer stores a copy, and from then on the two are apart;
* widening the scope reaches roles the Board hides, and the Board (its saved
  filters, each role's `in_scope`, its count) is exactly as before;
* narrowing the Board never narrows the feed once the copy is stored;
* a dry run answers what the change answers and saves nothing;
* refusals: an unknown value (exit 2), a stale revision (exit 6), changes off
  (exit 4), a routine run (exit 7), a filter left empty; each changes nothing;
* a replay answers the first change and changes nothing twice, and the undo
  it answers puts the scope back;
* the inventory postings only a wider scope admits are counted, never read.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from tests.factories import make_company, make_job
from tracker.agents.config import AgentAccessConfig, set_agent_access
from tracker.agents.operations.outcomes import (
    EXIT_CONFLICT,
    EXIT_INPUT_REQUIRED,
    EXIT_INVALID,
    EXIT_REFUSED,
    outcome,
)
from tracker.agents.operations.workspace import ensure_workspace_id
from tracker.api.agent_operations import IDEMPOTENCY_KEY_HEADER, PREFIX
from tracker.db.inventory_store import write_inventory
from tracker.db.models import AgentActivity, Job, ScrapeRun
from tracker.db.queries.jobs import board_count_stmt
from tracker.enrich.enricher import annotate
from tracker.enrich.inventory import inventory_row
from tracker.picks import scope as picks_scope
from tracker.schema import RawJob

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape")]

HOST = {"X-RoleBand-Host": "claude-code"}
_keys = iter(range(10_000))

#: The Board of the setup run: what the person browses.
BOARD = {
    "enabled_role_groups": ["product_management", "program_management"],
    "enabled_role_tracks": ["product_program"],
    "enabled_seniority_bands": ["principal", "director_plus"],
    "enabled_location_groups": ["silicon_valley"],
}

BRIEF = {
    "urgency": "open",
    "baseline": {"title": "Senior Product Manager", "level": "senior", "employer": "Acme", "pay": 210_000},
    "rules": [{"text": "No on-call"}],
    "pulls": [{"text": "Owns a whole product", "weight": 3}],
    "targets": {"companies": [], "kinds": [], "avoid": []},
    "budget": 3,
}


def _key() -> str:
    return f"idk_scope_{next(_keys):06d}"


async def _read(api_client, path: str, **params: Any):
    response = await api_client.get(f"{PREFIX}{path}", params=params, headers=HOST)
    return response, response.json()


async def _write(api_client, method: str, path: str, body: dict[str, Any], *, key: str | None = None):
    response = await api_client.request(
        method, f"{PREFIX}{path}", json=body, headers={IDEMPOTENCY_KEY_HEADER: key or _key(), **HOST},
    )
    return response, response.json()


def _data(response, body: dict) -> dict:
    assert response.status_code == 200 and body["ok"] is True, body
    return body["data"]


def _refused(response, body: dict, code: str, exit_status: int) -> dict:
    assert body["ok"] is False and body["data"] is None, body
    assert body["error"]["code"] == code, body["error"]
    assert response.status_code == outcome(code).http_status
    assert outcome(code).exit_status == exit_status
    return body["error"]


async def _scope(api_client) -> dict:
    return _data(*await _read(api_client, "/picks/scope"))


async def _patch(api_client, *, key: str | None = None, **body: Any):
    return await _write(api_client, "PATCH", "/picks/scope", body, key=key)


async def _trial(api_client) -> set[int]:
    """The roles a trial run is handed: every open role the feed holds."""
    started = _data(*await _write(api_client, "POST", "/picks/runs", {"trial": True, "limit": 50}))
    _data(*await _write(api_client, "POST", "/picks/runs/finish", {"run": started["run"], "outcome": "finished"}))
    return {posting["job"] for posting in started["batch"]}


async def _board(api_client, db_session) -> tuple[dict, dict[int, bool], int]:
    """Everything the Board is: its saved filters, each role's flag and its count."""
    db_session.expire_all()
    settings = (await api_client.get("/api/settings")).json()
    flags = dict((await db_session.execute(select(Job.id, Job.in_scope))).all())
    count = int(await db_session.scalar(board_count_stmt({"status": "open", "hidden": []})) or 0)
    return settings, flags, count


async def _changes(db_session) -> int:
    db_session.expire_all()
    return int(await db_session.scalar(
        select(func.count()).select_from(AgentActivity).where(
            AgentActivity.operation == "picks.scope.patch", AgentActivity.kind == "change",
        )
    ) or 0)


@pytest_asyncio.fixture
async def roles(api_client, db_session, scratch_scope) -> dict[str, int]:
    return await seed_roles(api_client, db_session)


async def seed_roles(api_client, db_session) -> dict[str, int]:
    """Open roles at two followed companies, and the Board of the setup run
    saved through the Settings screen's route, which projects each role's
    `in_scope` as the Board does."""
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=True))
    await ensure_workspace_id(db_session)
    now = datetime.now(UTC)
    seen = now - timedelta(hours=5)
    db_session.add_all([make_company("google", "Google"), make_company("stripe", "Stripe")])
    rows = {
        "director": make_job("director", title="Director of Product, Ads", level_band="director_plus"),
        "principal": make_job("principal", company="stripe", title="Principal Product Manager", level_band="principal"),
        "unstated": make_job(
            "unstated", company="stripe", title="Product Manager, Risk", level_band="mid", level_basis="none",
        ),
        "remote": make_job(
            "remote", title="Director of Product, Cloud", level_band="director_plus", workplace_type="remote",
        ),
        # The roles the person said they would take, which the Board hides.
        "senior": make_job("senior", title="Senior Product Manager, Pricing", level_band="senior"),
        "manager": make_job(
            "manager", company="stripe", title="Director of Engineering, Payments", level_band="director_plus",
            family="engineering_management", track="management",
        ),
        "new_york": make_job(
            "new_york", title="Director of Product, Maps", level_band="director_plus",
            locations=["New York, NY, USA"], location_groups=["new_york"],
        ),
    }
    for job in rows.values():
        job.first_seen, job.last_seen = seen, now
    db_session.add_all(rows.values())
    await db_session.commit()
    saved = await api_client.put("/api/settings", json=BOARD)
    assert saved.status_code == 200, saved.text
    jobs = {name: job.id for name, job in rows.items()}
    db_session.expire_all()
    on_board = set((await db_session.scalars(select(Job.id).where(Job.in_scope.is_(True)))).all())
    assert on_board == {jobs[name] for name in ("director", "principal", "unstated", "remote")}
    return jobs


async def _set_up(api_client) -> None:
    """Setup's answers, saved through `brief.patch`, the brief made active."""
    _data(*await _write(api_client, "PATCH", "/brief", {
        "if_revision": 0, "reason": "Setup.", "summary": "Open to a move.", "activate": True, **BRIEF,
    }))


# --------------------------------------------------------------------------- #
# Where the scope starts
# --------------------------------------------------------------------------- #


async def test_before_top_picks_writes_anything_its_scope_is_the_boards_and_follows_it(api_client, roles):
    scope = await _scope(api_client)

    assert (scope["source"], scope["revision"], scope["copied_at"]) == ("board", 0, None)
    assert scope["filters"] == {
        "roles": [{"track": "product_program", "families": ["product_management", "program_management"]}],
        "levels": ["principal", "director_plus", "unstated"],
        "places": ["silicon_valley"],
        "work_modes": None,
    }
    assert scope["board_differs"] == []
    assert scope["counts"]["open_roles"] == 4 and scope["counts"]["not_collected"] == 0

    # Nothing stored yet: a Board save moves the scope with it.
    assert (await api_client.put("/api/settings", json={**BOARD, "enabled_seniority_bands": ["director_plus"]})).status_code == 200
    followed = await _scope(api_client)
    assert followed["source"] == "board"
    assert followed["filters"]["levels"] == ["director_plus", "unstated"]


async def test_setups_first_answer_stores_a_copy_equal_to_the_board(api_client, db_session, roles):
    board = await _scope(api_client)

    await _set_up(api_client)

    copied = await _scope(api_client)
    assert (copied["source"], copied["revision"]) == ("copied_from_board", 1)
    assert copied["copied_at"] is not None and copied["changed_at"] is None
    assert copied["filters"] == board["filters"] and copied["copied_along"] == board["copied_along"]
    assert copied["board_differs"] == []
    # The copy admits the rows the Board's own projection admits, row for row.
    assert await _trial(api_client) == {roles[name] for name in ("director", "principal", "unstated", "remote")}


# --------------------------------------------------------------------------- #
# Apart from the Board
# --------------------------------------------------------------------------- #


async def test_widening_the_scope_reaches_roles_the_board_hides_and_leaves_the_board_as_it_was(
    api_client, db_session, roles,
):
    await _set_up(api_client)
    board_before = await _board(api_client, db_session)

    change = _data(*await _patch(
        api_client, if_revision=1, add_levels=["senior"], add_places=["New York"],
        add_roles=[{"track": "management", "families": ["engineering_management"]}],
    ))

    assert change["saved"] is True and change["changed"] == ["roles", "levels", "places"]
    assert change["scope"]["revision"] == 2
    assert change["scope"]["filters"]["levels"] == ["senior", "principal", "director_plus", "unstated"]
    assert change["scope"]["filters"]["places"] == ["new_york", "silicon_valley"]
    assert {"track": "management", "families": ["engineering_management"]} in change["scope"]["filters"]["roles"]
    assert (change["before"]["open_roles"], change["scope"]["counts"]["open_roles"]) == (4, 7)
    assert change["more_open_roles"] == 3
    assert set(change["scope"]["board_differs"]) == {"roles", "levels", "places"}

    status = _data(*await _read(api_client, "/picks/status"))
    assert status["known"]["scope"]["levels"] == ["senior", "principal", "director_plus", "unstated"]
    assert status["known"]["scope"]["places"] == ["new_york", "silicon_valley"]
    assert "engineering_management" in status["known"]["scope"]["roles"]
    assert status["known"]["scope"]["source"] == "copied_from_board"

    assert await _trial(api_client) == set(roles.values()), "the next run reads the widened scope"
    assert await _board(api_client, db_session) == board_before, "the Board's filters, flags and count stay"


async def test_once_copied_narrowing_the_board_does_not_narrow_the_feed(api_client, db_session, roles):
    await _set_up(api_client)
    before = await _scope(api_client)

    narrowed = await api_client.put("/api/settings", json={**BOARD, "enabled_seniority_bands": ["director_plus"]})

    assert narrowed.status_code == 200
    db_session.expire_all()
    assert await db_session.scalar(select(Job.in_scope).where(Job.id == roles["principal"])) is False
    after = await _scope(api_client)
    assert after["filters"] == before["filters"] and after["revision"] == before["revision"]
    assert after["counts"]["open_roles"] == before["counts"]["open_roles"] == 4
    assert after["board_differs"] == ["levels"]
    assert roles["principal"] in await _trial(api_client)


async def test_unstated_levels_pass_until_the_person_leaves_them_out(api_client, roles):
    await _set_up(api_client)
    assert roles["unstated"] in await _trial(api_client)

    change = _data(*await _patch(api_client, if_revision=1, remove_levels=["unstated"]))

    assert change["changed"] == ["levels"] and change["more_open_roles"] == -1
    assert roles["unstated"] not in await _trial(api_client)


async def test_all_opens_a_filter_and_a_work_mode_narrows_it(api_client, roles):
    await _set_up(api_client)

    narrowed = _data(*await _patch(api_client, if_revision=1, remove_work_modes=["remote"]))
    assert narrowed["scope"]["filters"]["work_modes"] == ["onsite", "hybrid", "unknown"]
    assert roles["remote"] not in await _trial(api_client)

    opened = _data(*await _patch(api_client, if_revision=2, add_work_modes=["all"], add_places=["all"]))
    assert opened["scope"]["filters"]["work_modes"] is None
    assert set(opened["scope"]["filters"]["places"]) == picks_scope.every_place()
    assert {roles["remote"], roles["new_york"]} <= await _trial(api_client)


# --------------------------------------------------------------------------- #
# Dry run, replay, undo
# --------------------------------------------------------------------------- #


async def test_a_dry_run_answers_what_the_change_answers_and_saves_nothing(api_client, db_session, roles):
    await _set_up(api_client)
    change = {"if_revision": 1, "add_levels": ["senior"], "add_places": ["new_york"]}

    dry = _data(*await _patch(api_client, **change, dry_run=True))

    assert dry["saved"] is False and dry["undo"] is None
    unchanged = await _scope(api_client)
    assert unchanged["revision"] == 1 and unchanged["filters"]["levels"] == ["principal", "director_plus", "unstated"]
    assert await _changes(db_session) == 0, "a dry run is not listed as a change"

    real = _data(*await _patch(api_client, **change))

    assert real["saved"] is True
    for part in ("changed", "before", "more_open_roles"):
        assert real[part] == dry[part], part
    assert real["scope"]["counts"] == dry["scope"]["counts"]
    assert real["scope"]["filters"] == dry["scope"]["filters"]
    assert dry["more_open_roles"] == 2


async def test_a_replay_answers_the_first_change_and_changes_nothing_twice(api_client, db_session, roles):
    await _set_up(api_client)
    key = _key()

    first_response = await _patch(api_client, key=key, if_revision=1, add_levels=["senior"])
    again_response = await _patch(api_client, key=key, if_revision=1, add_levels=["senior"])

    first, again = _data(*first_response), _data(*again_response)
    assert (first_response[1]["meta"]["replayed"], again_response[1]["meta"]["replayed"]) == (False, True)
    assert again == first
    assert (await _scope(api_client))["revision"] == 2
    assert await _changes(db_session) == 1


async def test_the_undo_a_change_answers_puts_the_scope_back(api_client, roles):
    await _set_up(api_client)
    before = await _scope(api_client)
    change = _data(*await _patch(
        api_client, if_revision=1, add_levels=["staff"], remove_levels=["unstated"], add_places=["New York"],
        remove_roles=[{"track": "product_program", "families": ["program_management"]}],
        add_roles=[{"track": "management"}], remove_work_modes=["remote"],
    ))
    undo = change["undo"]
    assert undo["operation"] == "picks.scope.patch" and undo["arguments"]["if_revision"] == 2

    back = _data(*await _patch(api_client, **undo["arguments"]))

    assert back["scope"]["filters"] == before["filters"]
    assert back["scope"]["counts"]["open_roles"] == before["counts"]["open_roles"]


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #


async def test_a_level_no_vocabulary_names_is_refused_with_the_lookup(api_client, roles):
    await _set_up(api_client)

    error = _refused(*await _patch(api_client, if_revision=1, add_levels=["vice president"], add_places=["Mars"]),
                     "invalid_input", EXIT_INVALID)

    assert {item["filter"] for item in error["details"]["unknown"]} == {"level_band", "location"}
    assert {"operation": "vocabulary.list", "arguments": {"kind": "level_band"}} in error["next_actions"]
    assert (await _scope(api_client))["revision"] == 1


async def test_a_change_on_a_stale_revision_is_refused(api_client, roles):
    await _set_up(api_client)
    _data(*await _patch(api_client, if_revision=1, add_levels=["senior"]))

    error = _refused(*await _patch(api_client, if_revision=1, add_levels=["staff"]), "revision_conflict", EXIT_CONFLICT)
    dry = _refused(*await _patch(api_client, if_revision=1, add_levels=["staff"], dry_run=True),
                   "revision_conflict", EXIT_CONFLICT)

    assert error["details"] == dry["details"] == {"expected_revision": 1, "current_revision": 2}
    assert "staff" not in (await _scope(api_client))["filters"]["levels"]


async def test_with_changes_off_a_change_is_refused_and_nothing_moves(api_client, db_session, roles):
    await _set_up(api_client)
    await set_agent_access(db_session, AgentAccessConfig(enabled=True, allow_writes=False))
    await db_session.commit()

    _refused(*await _patch(api_client, if_revision=1, add_levels=["senior"]), "writes_disabled", EXIT_REFUSED)

    scope = await _scope(api_client)
    assert scope["revision"] == 1 and "senior" not in scope["filters"]["levels"]


async def test_a_routine_run_never_changes_the_scope(api_client, db_session, roles):
    await _set_up(api_client)

    for dry_run in (False, True):
        error = _refused(*await _patch(
            api_client, if_revision=1, add_levels=["senior"], run="run_8f3k2a91c0de", dry_run=dry_run,
        ), "needs_the_person", EXIT_INPUT_REQUIRED)
        assert error["details"] == {"field": "run"}

    assert (await _scope(api_client))["revision"] == 1
    assert await _changes(db_session) == 0


async def test_a_change_that_leaves_a_filter_empty_is_refused(api_client, roles):
    await _set_up(api_client)

    error = _refused(*await _patch(
        api_client, if_revision=1, remove_levels=["principal", "director_plus", "unstated"],
        remove_places=["silicon_valley"],
    ), "invalid_input", EXIT_INVALID)

    assert error["details"] == {"reason": "empty_filter", "filters": ["levels", "places"]}
    assert (await _scope(api_client))["revision"] == 1


# --------------------------------------------------------------------------- #
# What a scan did not keep
# --------------------------------------------------------------------------- #


async def test_postings_only_a_wider_scope_admits_are_counted_as_not_collected(api_client, db_session, roles):
    """A scan keeps as roles only what the Board admits; the rest stays in the
    posting inventory. A wider scope counts it, and the feed never reads it."""
    await _set_up(api_client)
    run = ScrapeRun(status="running")
    db_session.add(run)
    await db_session.flush()
    raws = [
        RawJob(company="google", req_id=f"inv{index}", title=title, url=f"https://jobs.example.test/inv{index}",
               locations=["Seattle, WA"])
        for index, title in enumerate(("Senior Product Manager, Search", "Director of Product, Photos"))
    ]
    rows = {raw.dedupe_key(): inventory_row(raw, annotate(raw)) for raw in raws}
    await write_inventory(
        db_session, run_id=run.id, company="google", binding_id=None, rows=rows, seen_keys=set(rows),
        authoritative=False, now=datetime.now(UTC) - timedelta(hours=1), touch_hours=12,
    )
    await db_session.commit()
    assert (await _scope(api_client))["counts"]["not_collected"] == 0

    narrow = _data(*await _patch(api_client, if_revision=1, add_places=["pacific_northwest"]))
    wide = _data(*await _patch(api_client, if_revision=2, add_levels=["senior"]))

    assert narrow["scope"]["counts"]["not_collected"] == 1, "the director role in Seattle"
    assert wide["scope"]["counts"]["not_collected"] == 2
    assert wide["more_open_roles"] == 1, "the senior role the scope reaches in jobs, not the inventory's"
