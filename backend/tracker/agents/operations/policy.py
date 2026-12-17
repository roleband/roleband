"""Whether the person's agent switches admit an operation.

The two switches are the ones the Settings screen already shows
(`tracker/agents/config.py`): `enabled` admits reads, and `allow_writes`
admits writes on top of it. With `enabled` off every operation is refused,
the handshake included, so a switched-off connection learns nothing but that.

Under them, the person chooses per data category who may read it
(`docs/decisions/0017-agent-access-open-by-default.md`). A category switched
off is absent, not masked:

- an operation whose primary category (the first it declares, or the first
  `required_classes` of them) is not shared is refused with
  `category_disabled`;
- an operation leaves out the part of its answer that belongs to any other
  category it declares that is not shared, and refuses an input that would
  select by that part.

Every caller of these operations is an assistant outside the engine, which
RoleBand cannot hold to models on this computer, so `local_only` reads as not
shared here.

The person also chooses per action group whether assistants may make that kind
of change. A write whose group is off is refused as `writes_disabled`, with
`details.setting` naming the group's choice rather than `allow_writes`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from tracker.agents.operations.descriptor import (
    AVAILABLE,
    ActionGroup,
    Availability,
    DataClass,
    OperationDescriptor,
)
from tracker.agents.operations.envelope import NextAction, OperationError


class AgentSwitches(Protocol):
    @property
    def enabled(self) -> bool: ...

    @property
    def allow_writes(self) -> bool: ...

    @property
    def categories(self) -> Mapping[DataClass, str]: ...

    @property
    def groups(self) -> Mapping[ActionGroup, str]: ...


#: How each category is named to the caller.
CATEGORY_NAMES: dict[DataClass, str] = {
    "public_posting": "postings",
    "market_statistic": "market statistics",
    "private_pursuit": "pursuits and notes",
    "offer": "offer",
    "candidate": "candidate profile",
}


#: How each action group is named to the caller.
GROUP_NAMES: dict[ActionGroup, str] = {
    "tracking_progress": "tracking progress",
    "keeping_findings": "keeping findings",
    "tuning_radar": "tuning the radar",
    "controlling_collection": "controlling collection",
}


def shared(switches: AgentSwitches, category: DataClass) -> bool:
    """Whether an assistant outside the engine may read `category`. A
    category with no stored choice is shared; `enabled` off shares nothing."""
    return switches.enabled and switches.categories.get(category, "any_model") == "any_model"


def acts(switches: AgentSwitches, group: ActionGroup) -> bool:
    """Whether an assistant may make the changes of `group`. A group with no
    stored choice is on; either master switch off turns every group off."""
    return switches.enabled and switches.allow_writes and switches.groups.get(group, "on") == "on"


def withheld(descriptor: OperationDescriptor, switches: AgentSwitches) -> frozenset[DataClass]:
    """The categories `descriptor` declares that these switches do not share."""
    return frozenset(category for category in descriptor.data_classes if not shared(switches, category))


def availability(descriptor: OperationDescriptor, switches: AgentSwitches) -> Availability:
    if not switches.enabled:
        return Availability("unavailable", "access_disabled")
    required = descriptor.data_classes if descriptor.every_class_required else descriptor.data_classes[
        :descriptor.required_classes]
    if any(not shared(switches, category) for category in required):
        return Availability("unavailable", "category_disabled")
    if descriptor.access == "write" and not switches.allow_writes:
        return Availability("unavailable", "writes_disabled")
    if descriptor.action_group is not None and not acts(switches, descriptor.action_group):
        return Availability("unavailable", "writes_disabled")
    return AVAILABLE


def category_disabled(category: DataClass, *, field: str | None = None) -> OperationError:
    """The refusal of a call that would read `category` while it is not
    shared. It says no more than that: nothing of the category is in it.
    `field` names the input that would have selected by it."""
    details: dict[str, str] = {"category": category, "setting": f"agent_access.categories.{category}"}
    if field is not None:
        details["field"] = field
    return OperationError(
        "category_disabled",
        f"The person does not share their {CATEGORY_NAMES[category]} with assistants. "
        "They can share it in Settings.",
        details=details,
    )


def admit(descriptor: OperationDescriptor, switches: AgentSwitches) -> None:
    """Raise the refusal for `descriptor` under these switches, or return."""
    state = availability(descriptor, switches)
    if state.state == "available":
        return
    if state.reason == "access_disabled":
        raise OperationError(
            "access_disabled",
            "Agent access is off. The person can turn it on in Settings.",
            details={"setting": "agent_access.enabled"},
        )
    if state.reason == "category_disabled":
        raise category_disabled(next(c for c in descriptor.data_classes if not shared(switches, c)))
    group = descriptor.action_group
    if not switches.allow_writes or group is None:
        raise OperationError(
            "writes_disabled",
            "Agent changes are off. The person can allow them in Settings.",
            details={"setting": "agent_access.allow_writes"},
            next_actions=[NextAction(operation="describe", arguments={"operation": descriptor.id})],
        )
    raise OperationError(
        "writes_disabled",
        f"The person does not let assistants make changes for {GROUP_NAMES[group]}. "
        "They can allow them in Settings.",
        details={"group": group, "setting": f"agent_access.groups.{group}"},
        next_actions=[NextAction(operation="describe", arguments={"operation": descriptor.id})],
    )
