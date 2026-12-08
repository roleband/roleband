"""The update that shows the board's Considering column takes it out of every
saved list of hidden columns once, and leaves the rest of the person's choices
as they were."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from tracker.settings_store import (
    VIEW_CHOICE_PREFIX,
    get_setting_dict,
    get_view_choices,
    set_setting_dict,
)

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "a3f7c2e9b1d4_board_shows_considering.py"
HIDDEN = VIEW_CHOICE_PREFIX + "pipeline.board-hidden"


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("board_shows_considering", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(db_session, step: str) -> None:
    module = _migration()

    def apply(connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(module, step)()

    await (await db_session.connection()).run_sync(apply)
    await db_session.commit()


async def _stored(db_session, key: str) -> object:
    db_session.expire_all()
    return await get_setting_dict(db_session, key)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("saved", "after"),
    [
        # The old default, kept when the person changed another column.
        (["saved", "decided", "closed"], ["decided", "closed"]),
        # Order is the person's and stays.
        (["closed", "saved", "offer"], ["closed", "offer"]),
        (["saved"], []),
    ],
)
async def test_considering_leaves_a_saved_list_and_the_other_columns_stay(db_session, saved, after):
    await set_setting_dict(db_session, HIDDEN, {"value": saved})
    await set_setting_dict(db_session, VIEW_CHOICE_PREFIX + "pipeline.list-layout", {"value": {"hidden": ["saved"], "order": ["saved", "role"]}})
    await db_session.commit()

    await _run(db_session, "upgrade")

    assert await _stored(db_session, HIDDEN) == {"value": after}
    # A List column of the same name is another choice, and is left alone.
    assert (await get_view_choices(db_session))["pipeline.list-layout"] == {"hidden": ["saved"], "order": ["saved", "role"]}


@pytest.mark.asyncio
async def test_a_list_without_considering_and_one_that_is_not_a_list_are_left_as_they_were(db_session):
    await set_setting_dict(db_session, HIDDEN, {"value": ["decided"]})
    await set_setting_dict(db_session, VIEW_CHOICE_PREFIX + "pipeline.crossings-dismissed", {"value": ["saved"]})
    await db_session.commit()
    await _run(db_session, "upgrade")
    assert await _stored(db_session, HIDDEN) == {"value": ["decided"]}
    assert await _stored(db_session, VIEW_CHOICE_PREFIX + "pipeline.crossings-dismissed") == {"value": ["saved"]}

    await set_setting_dict(db_session, HIDDEN, {"value": {"saved": True}})
    await db_session.commit()
    await _run(db_session, "upgrade")
    assert await _stored(db_session, HIDDEN) == {"value": {"saved": True}}


@pytest.mark.asyncio
async def test_no_saved_list_gets_one_and_a_second_run_changes_nothing(db_session):
    await _run(db_session, "upgrade")
    assert await _stored(db_session, HIDDEN) is None

    await set_setting_dict(db_session, HIDDEN, {"value": ["saved", "closed"]})
    await db_session.commit()
    await _run(db_session, "upgrade")
    await _run(db_session, "upgrade")
    assert await _stored(db_session, HIDDEN) == {"value": ["closed"]}


@pytest.mark.asyncio
async def test_going_back_leaves_considering_shown(db_session):
    await set_setting_dict(db_session, HIDDEN, {"value": ["saved", "closed"]})
    await db_session.commit()
    await _run(db_session, "upgrade")
    await _run(db_session, "downgrade")
    assert await _stored(db_session, HIDDEN) == {"value": ["closed"]}
