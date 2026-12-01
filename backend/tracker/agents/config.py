"""Validated agent access configuration persisted in `app_settings`.

The `agent_access` row holds the two master switches and, beside them, the
person's choice for each data category and each action group
(`docs/decisions/0017-agent-access-open-by-default.md`), and under `apps` each
app's own choices, which can only narrow those
(`docs/decisions/0033-each-assistant-app-gets-its-own-access.md`). A category
or group with no choice stored reads as open. A row this model cannot read
reads as every switch off, so a bad write never opens access.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.operations.descriptor import ActionGroup, DataClass
from tracker.db.models import AppSetting
from tracker.platform.agent_hosts import Host

AGENT_ACCESS_KEY = "agent_access"

#: Who may read a category: any model, models on this computer only, or none.
CategoryChoice = Literal["any_model", "local_only", "not_shared"]
#: Whether assistants may make one kind of change.
GroupChoice = Literal["on", "off"]
#: Whether one app may read a category that all apps may read.
AppCategoryChoice = Literal["shared", "not_shared"]
#: The apps that hold choices of their own: each host `roleband connect` sets
#: up, and `other` for every caller that names none.
App = Literal[Host, Literal["other"]]


class AppAccessChoices(BaseModel):
    """One app's own choices. A category or group left out is open to the app
    as far as the choices for all apps open it."""

    model_config = ConfigDict(extra="forbid")

    categories: dict[DataClass, AppCategoryChoice] = Field(default_factory=dict)
    groups: dict[ActionGroup, GroupChoice] = Field(default_factory=dict)


class AgentAccessConfig(BaseModel):
    enabled: StrictBool = False
    allow_writes: StrictBool = False
    #: The person's choice per data category; a category left out is open.
    categories: dict[DataClass, CategoryChoice] = {}
    #: The person's choice per action group; a group left out is on.
    groups: dict[ActionGroup, GroupChoice] = {}
    #: Each app's own choices, under the choices above.
    apps: dict[App, AppAccessChoices] = {}

    def for_app(self, app: str) -> AgentAccessConfig:
        """The switches as `app` gets them: a category held back from the app
        reads as not shared, and a group off for the app reads as off. Nothing
        the choices for all apps hold back opens. An app with no choices of its
        own, or a name that is not an app, gets what all apps get."""
        own = next((choices for name, choices in self.apps.items() if name == app), None)
        if own is None:
            return self
        categories = dict(self.categories)
        categories.update({name: "not_shared" for name, choice in own.categories.items() if choice == "not_shared"})
        groups = dict(self.groups)
        groups.update({name: "off" for name, choice in own.groups.items() if choice == "off"})
        return self.model_copy(update={"categories": categories, "groups": groups})

    def app_setting(self, app: str, kind: Literal["categories", "groups"], name: str) -> str | None:
        """The app's own setting when it alone closes a category or a group
        for `app`, and None when the choices for all apps close it too: a
        refusal names the setting whose change would open it."""
        own = next((choices for owner, choices in self.apps.items() if owner == app), None)
        if own is None:
            return None
        if kind == "categories":
            held = any(key == name and choice == "not_shared" for key, choice in own.categories.items())
            closed_for_all = any(key == name and choice != "any_model" for key, choice in self.categories.items())
        else:
            held = any(key == name and choice == "off" for key, choice in own.groups.items())
            closed_for_all = not self.allow_writes or any(
                key == name and choice == "off" for key, choice in self.groups.items()
            )
        return f"agent_access.apps.{app}.{kind}.{name}" if held and not closed_for_all else None


class AgentAccessChoices(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: dict[DataClass, CategoryChoice] = Field(default_factory=dict)
    groups: dict[ActionGroup, GroupChoice] = Field(default_factory=dict)


async def get_agent_access(session: AsyncSession) -> AgentAccessConfig:
    row = await session.get(AppSetting, AGENT_ACCESS_KEY)
    return _read(row.value if row is not None else None)


def _read(value: object) -> AgentAccessConfig:
    if not isinstance(value, dict):
        return AgentAccessConfig()
    try:
        return AgentAccessConfig.model_validate(value)
    except ValueError:
        return AgentAccessConfig()


async def set_agent_access(
    session: AsyncSession, config: AgentAccessConfig
) -> AgentAccessConfig:
    """Store `config`. A payload that does not name `categories`, `groups` or
    `apps` keeps those stored choices, so a save of the switches alone never
    resets them.

    The row is locked from the read of the stored choices to the write, so a
    save of the switches alone cannot put back choices another save changed
    in between. The row is created first when there is none, so the first two
    saves serialize on it too. Answers the row as the engine reads it.
    """
    value = config.model_dump(mode="json")
    kept = [name for name in _CHOICES if name not in config.model_fields_set]
    if kept:
        stored = await _locked_choices(session)
        for name in kept:
            value[name] = stored.get(name, {})
    return await _save_access(session, value)


async def patch_agent_access(session: AsyncSession, choices: AgentAccessChoices) -> AgentAccessConfig:
    """Apply only the choices named, under the same lock as the master switch."""
    changes_by_field = choices.model_dump(mode="json", exclude_defaults=True)
    if not changes_by_field:
        return await get_agent_access(session)
    value = await _locked_choices(session)
    before = _read(value)
    if not before.enabled and value.get("enabled") is True:
        # Repairing an unreadable choice must not activate a row that reads as off.
        value = {**value, "enabled": False, "allow_writes": False}
    if before.enabled and not before.allow_writes and "on" in choices.groups.values():
        # A read-only connection shows every group off. Grant only the groups explicitly chosen.
        value["allow_writes"] = True
        value["groups"] = dict.fromkeys(get_args(ActionGroup), "off")
    for name, changes in changes_by_field.items():
        stored = value.get(name)
        value[name] = {**(stored if isinstance(stored, dict) else {}), **changes}
    return await _save_access(session, value)


async def patch_app_access(session: AsyncSession, app: App, choices: AppAccessChoices) -> AgentAccessConfig:
    """Apply only the named choices of one app, under the same lock as the
    master switch."""
    changes_by_field = choices.model_dump(mode="json", exclude_defaults=True)
    if not changes_by_field:
        return await get_agent_access(session)
    value = await _locked_choices(session)
    if not _read(value).enabled and value.get("enabled") is True:
        # Repairing an unreadable choice must not activate a row that reads as off.
        value = {**value, "enabled": False, "allow_writes": False}
    apps = value.get("apps")
    apps = dict(apps) if isinstance(apps, dict) else {}
    stored = apps.get(app)
    own = dict(stored) if isinstance(stored, dict) else {}
    for name, changes in changes_by_field.items():
        kept = own.get(name)
        own[name] = {**(kept if isinstance(kept, dict) else {}), **changes}
    apps[app] = own
    value["apps"] = apps
    return await _save_access(session, value)


async def _save_access(session: AsyncSession, value: dict[str, object]) -> AgentAccessConfig:
    stmt = insert(AppSetting).values(key=AGENT_ACCESS_KEY, value=value)
    stmt = stmt.on_conflict_do_update(
        index_elements=[AppSetting.key], set_={"value": value}
    )
    await session.execute(stmt)
    return _read(value)


#: The fields that hold the person's choices, beside the two switches.
_CHOICES = ("categories", "groups", "apps")


async def _locked_choices(session: AsyncSession) -> dict[str, object]:
    """The stored row as stored, with the row locked until the transaction
    ends. Choices the engine cannot read are kept as they are, so the row still
    reads as everything off: read as no choices, they would share every
    category and allow every change the person had kept back."""
    await session.execute(
        insert(AppSetting)
        .values(key=AGENT_ACCESS_KEY, value=AgentAccessConfig().model_dump(mode="json"))
        .on_conflict_do_nothing(index_elements=[AppSetting.key])
    )
    stored = await session.scalar(
        select(AppSetting.value).where(AppSetting.key == AGENT_ACCESS_KEY).with_for_update()
    )
    return stored if isinstance(stored, dict) else {}
