"""The agent activity log: every read, change and refusal, for the person.

Each agent operation leaves one `agent_activity` row, listed newest first on
the Activity screen:

- a **change** is recorded by the write itself (`OperationContext.write`), in
  the transaction that commits the write, its audit event and its receipt, so
  a rolled-back write leaves no row and a row never claims a change that did
  not land. A replay of an earlier change changes nothing and is not listed
  again;
- a **read** is recorded once its answer is built, before it is sent, on a
  session of its own. A read whose row cannot be written is not answered;
- a **refusal** by the person's switches or of a credential (`REFUSALS`) is
  recorded with the category it asked for. Other failures (bad input, a missing record, a
  revision conflict) answer nothing and are not listed.

A row says what happened as facts (`Said`): a topic the dashboard words in the
reader's language, the facts it is said from (a role's title, a count, a stage
slug), and the same sentence in English, which search matches and a reader
without the catalog sees.

Nothing here commits: a change's row joins the write's transaction, and the
caller of `record` owns the session it is given.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, cast

from pydantic import BaseModel
from sqlalchemy import ColumnElement, CursorResult, and_, delete, func, not_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.operations.descriptor import DataClass, OperationDescriptor
from tracker.agents.operations.policy import CATEGORY_NAMES, GROUP_NAMES
from tracker.db.models import AgentActivity, CommandReceipt

ActivityKind = Literal["read", "change", "refused"]

#: The refusals the person's switches make. Each is listed; any other failure is not.
REFUSALS: frozenset[str] = frozenset({
    "access_disabled", "writes_disabled", "category_disabled",
    "credential_pending", "credential_revoked", "credential_unknown",
})

#: One page of the Activity screen.
PAGE_SIZE = 50
MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class Said:
    """What an entry says. `topic` is the key the dashboard words it by,
    `params` the facts it is said from, `english` the same sentence."""

    topic: str
    english: str
    params: Mapping[str, Any] = field(default_factory=dict)

    def subject(self) -> dict[str, Any]:
        return {"topic": self.topic, **self.params}


@dataclass(frozen=True)
class FieldChange:
    """One field a change touched, as JSON values. `before` is None for a
    field the record did not have yet."""

    field: str
    before: Any
    after: Any

    def as_dict(self) -> dict[str, Any]:
        return {"field": self.field, "before": self.before, "after": self.after}


@dataclass(frozen=True)
class Changed:
    """What a write says about itself: the sentence and the fields it touched."""

    said: Said
    changes: tuple[FieldChange, ...] = ()


class WriteActivity(Protocol):
    """How one write describes itself. `before` runs inside the write's
    transaction, after its key's lock and before its domain write; it takes
    the domain lock itself when what it reads could move. `entry` sees what
    `before` read and the write's result."""

    async def before(self, session: AsyncSession) -> Any: ...

    def entry(self, before: Any, result: BaseModel) -> Changed: ...


@dataclass(frozen=True)
class Entry:
    kind: ActivityKind
    operation: str
    said: Said
    categories: tuple[str, ...] = ()
    changes: tuple[FieldChange, ...] = ()
    action_group: str | None = None
    refusal: str | None = None


def row_of(
    entry: Entry,
    *,
    principal_id: str,
    workspace_id: str | None,
    request_id: str | None,
    host: str | None,
    idempotency_key: str | None = None,
) -> AgentActivity:
    return AgentActivity(
        workspace_id=workspace_id,
        principal_id=principal_id,
        operation=entry.operation,
        request_id=request_id,
        kind=entry.kind,
        categories=list(entry.categories),
        action_group=entry.action_group,
        refusal=entry.refusal,
        summary=entry.said.english,
        subject=entry.said.subject(),
        changes=[change.as_dict() for change in entry.changes] if entry.kind == "change" else None,
        idempotency_key=idempotency_key,
        host=host,
    )


async def record(session: AsyncSession, row: AgentActivity) -> None:
    """Add `row` to the session's transaction and flush it. The caller commits."""
    session.add(row)
    await session.flush()


# --------------------------------------------------------------------------- #
# What an entry says
# --------------------------------------------------------------------------- #

#: Reads by the category they lead with. The handshake reads name none.
_READ_ENGLISH: dict[str, str] = {
    "public_posting": "Read postings",
    "market_statistic": "Read market statistics",
    "private_pursuit": "Read your saved roles and notes",
    "offer": "Read your offer",
    "candidate": "Read your candidate profile",
    "engine": "Checked the connection",
}


def count_of(data: BaseModel) -> int | None:
    """How many records an answer holds, when it is a list of them."""
    items = getattr(data, "items", None)
    if isinstance(items, list):
        return len(items)
    count = getattr(data, "count", None)
    return count if isinstance(count, int) and not isinstance(count, bool) else None


def read_said(descriptor: OperationDescriptor, *, count: int | None) -> Said:
    topic = descriptor.data_classes[0] if descriptor.data_classes else "engine"
    english = _READ_ENGLISH[topic]
    if topic == "public_posting" and count is not None:
        english = f"Read {count} posting{'' if count == 1 else 's'}"
    params: dict[str, Any] = {} if count is None else {"count": count}
    return Said(f"read.{topic}", english, params)


def refused_said(code: str, category: str | None) -> Said:
    if code == "category_disabled" and category in CATEGORY_NAMES:
        return Said("refused.category", f"Asked for {_your(category)}", {"category": category})
    if code == "writes_disabled":
        return Said("refused.writes", "Tried a change while changes were off")
    if code == "credential_pending":
        return Said("refused.credential", "Called before you allowed it", {"state": "pending"})
    if code == "credential_revoked":
        return Said("refused.credential", "Called after you revoked its access", {"state": "revoked"})
    if code == "credential_unknown":
        return Said("refused.credential", "Called with access this computer did not give it", {"state": "unknown"})
    return Said("refused.access", "Asked while access was off")


def _your(category: str) -> str:
    name = CATEGORY_NAMES[category]  # type: ignore[index]
    return name if category in ("public_posting", "market_statistic") else f"your {name}"


def changed_said(descriptor: OperationDescriptor) -> Said:
    """The sentence of a write that does not describe itself."""
    return Said("change", f"Made a change ({descriptor.id})")


def read_entry(descriptor: OperationDescriptor, categories: Sequence[DataClass], *, count: int | None) -> Entry:
    return Entry("read", descriptor.id, read_said(descriptor, count=count), tuple(categories))


def refused_entry(operation: str, code: str, category: str | None, *, group: str | None = None) -> Entry:
    """A refusal, with the category it asked for or the group of changes the
    person holds back, when the refusal names one."""
    return Entry(
        "refused", operation, refused_said(code, category),
        (category,) if category in CATEGORY_NAMES else (), refusal=code,
        action_group=group if group in GROUP_NAMES else None,
    )


async def forget(
    session: AsyncSession, operations: Collection[str], *, opportunity_id: int | None = None,
    where: ColumnElement[bool] | None = None,
) -> int:
    """Delete the Activity rows of `operations` and say how many went; with
    `opportunity_id`, only the rows about that opportunity: those whose
    subject names it, and those whose write's receipt answered for it. A row
    whose subject does not name it is found only while that receipt is kept,
    so this runs before `receipts.forget`. With `where`, only the rows it
    holds for: the ones that name what was removed.

    A change's row lists the values it wrote, before and after, so the rows of
    the writes that saved something about the person hold it too. When the
    person removes what those writes saved, these rows go with it: the screen
    is their record of what an assistant did with their own facts, and keeping
    the facts after they asked for them to go would make it the one place that
    still holds them.
    """
    if not operations:
        return 0
    stmt = delete(AgentActivity).where(AgentActivity.operation.in_(list(operations)))
    if opportunity_id is not None:
        stmt = stmt.where(concerning(opportunity_id))
    if where is not None:
        stmt = stmt.where(where)
    removed = await session.execute(stmt)
    return cast(CursorResult[Any], removed).rowcount or 0


def _answered(opportunity_id: int) -> ColumnElement[bool]:
    """A row whose write's receipt answered for `opportunity_id`."""
    return select(CommandReceipt.id).where(
        CommandReceipt.operation == AgentActivity.operation,
        CommandReceipt.principal_id == AgentActivity.principal_id,
        CommandReceipt.idempotency_key == AgentActivity.idempotency_key,
        CommandReceipt.result["opportunity_id"].as_integer() == opportunity_id,
    ).exists()


def concerning(opportunity_id: int) -> ColumnElement[bool]:
    """A row about `opportunity_id`: its subject names it, or its write's
    receipt answered for it."""
    return or_(AgentActivity.subject["opportunity_id"].as_integer() == opportunity_id, _answered(opportunity_id))


async def rows(
    session: AsyncSession, operations: Collection[str], *, opportunity_id: int, where: ColumnElement[bool],
) -> Sequence[AgentActivity]:
    """The Activity rows of `operations` about `opportunity_id` that `where` holds for."""
    return (await session.scalars(
        select(AgentActivity).where(
            AgentActivity.operation.in_(list(operations)), concerning(opportunity_id), where,
        )
    )).all()


async def attribute(session: AsyncSession, operations: Collection[str], *, opportunity_id: int) -> int:
    """Write `opportunity_id` into the subject of each row of `operations`
    that is found as about it only through its write's receipt, and say how
    many. Runs before `receipts.forget` drops those receipts, so a later
    removal on the role still finds the rows it keeps now. Only the subject's
    `opportunity_id` is written; what the row says is left as it is."""
    if not operations:
        return 0
    stamped = await session.execute(
        update(AgentActivity)
        .where(
            AgentActivity.operation.in_(list(operations)),
            not_(AgentActivity.subject.has_key("opportunity_id")),
            _answered(opportunity_id),
        )
        .values(subject=AgentActivity.subject.op("||")(func.jsonb_build_object("opportunity_id", opportunity_id)))
        .execution_options(synchronize_session=False)
    )
    return cast(CursorResult[Any], stamped).rowcount or 0


async def last_calls(session: AsyncSession) -> dict[str, datetime]:
    """Each host's most recent call, by host. Rows that name no host are left out."""
    rows = await session.execute(
        select(AgentActivity.host, func.max(AgentActivity.occurred_at))
        .where(AgentActivity.host.is_not(None))
        .group_by(AgentActivity.host)
    )
    return {host: at for host, at in rows.all() if host is not None}


async def last_call_in(session: AsyncSession, family: str) -> datetime | None:
    """The most recent call of an operation in `family` (`picks` for every
    `picks.*`), by any host, refusals included."""
    return await session.scalar(
        select(func.max(AgentActivity.occurred_at)).where(
            AgentActivity.host.is_not(None), AgentActivity.operation.startswith(f"{family}.", autoescape=True),
        )
    )


async def last_caller(session: AsyncSession, operations: Collection[str]) -> tuple[str, datetime] | None:
    """The assistant that most recently called one of `operations`, and when;
    refusals count. None when none ever has."""
    row = (await session.execute(
        select(AgentActivity.host, AgentActivity.occurred_at)
        .where(AgentActivity.host.is_not(None), AgentActivity.operation.in_(list(operations)))
        .order_by(AgentActivity.occurred_at.desc(), AgentActivity.id.desc())
        .limit(1)
    )).first()
    return (row.host, row.occurred_at) if row is not None else None


# --------------------------------------------------------------------------- #
# The Activity screen's pages
# --------------------------------------------------------------------------- #

KindFilter = Literal["all", "change", "read", "refused"]
_CURSOR_FORMAT = 1


class BadCursor(ValueError):
    """The cursor is not one this store made."""


@dataclass(frozen=True)
class ActivityQuery:
    q: str | None = None
    kind: KindFilter = "all"
    category: str | None = None
    #: A host from `agent_hosts.HOSTS` or `agent_hosts.OTHER`.
    host: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    cursor: str | None = None
    limit: int = PAGE_SIZE


@dataclass(frozen=True)
class ActivityPage:
    rows: list[AgentActivity]
    next_cursor: str | None


def encode_cursor(row: AgentActivity) -> str:
    body = {"v": _CURSOR_FORMAT, "t": row.occurred_at.isoformat(), "id": row.id}
    return base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        body = json.loads(raw)
        if not isinstance(body, dict) or body.get("v") != _CURSOR_FORMAT:
            raise BadCursor("unknown cursor format")
        at = datetime.fromisoformat(body["t"])
        row_id = body["id"]
    except (binascii.Error, UnicodeDecodeError, ValueError, KeyError, TypeError) as error:
        raise BadCursor(str(error)) from None
    if at.tzinfo is None or not isinstance(row_id, int) or isinstance(row_id, bool):
        raise BadCursor("malformed cursor")
    return at, row_id


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def activity_page(session: AsyncSession, query: ActivityQuery) -> ActivityPage:
    """One page, newest first by `(occurred_at, id)`, after `query.cursor`.

    Keyset paging: a page resumes strictly after the previous page's last
    row, so rows recorded while the person pages never shift or repeat one.
    `q` matches the summary, the subject's facts and the operation, ignoring
    case; `category` keeps the rows that read (or asked for) it; `host` keeps
    one host's rows; `since` is inclusive and `until` exclusive.
    """
    conditions = []
    if query.kind != "all":
        conditions.append(AgentActivity.kind == query.kind)
    if query.category is not None:
        conditions.append(AgentActivity.categories.contains([query.category]))
    if query.host is not None:
        conditions.append(AgentActivity.host == query.host)
    if query.since is not None:
        conditions.append(AgentActivity.occurred_at >= query.since)
    if query.until is not None:
        conditions.append(AgentActivity.occurred_at < query.until)
    needle = (query.q or "").strip()
    if needle:
        pattern = _like(needle)
        conditions.append(
            or_(
                AgentActivity.summary.ilike(pattern, escape="\\"),
                AgentActivity.operation.ilike(pattern, escape="\\"),
                AgentActivity.subject["title"].astext.ilike(pattern, escape="\\"),
                AgentActivity.subject["company"].astext.ilike(pattern, escape="\\"),
                AgentActivity.subject["recipe"].astext.ilike(pattern, escape="\\"),
            )
        )
    if query.cursor is not None:
        at, row_id = decode_cursor(query.cursor)
        conditions.append(
            or_(
                AgentActivity.occurred_at < at,
                and_(AgentActivity.occurred_at == at, AgentActivity.id < row_id),
            )
        )
    limit = max(1, min(query.limit, MAX_PAGE_SIZE))
    rows = list(
        (
            await session.scalars(
                select(AgentActivity)
                .where(*conditions)
                .order_by(AgentActivity.occurred_at.desc(), AgentActivity.id.desc())
                .limit(limit + 1)
            )
        ).all()
    )
    more = len(rows) > limit
    rows = rows[:limit]
    return ActivityPage(rows, encode_cursor(rows[-1]) if more and rows else None)
