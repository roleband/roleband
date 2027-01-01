"""Pursuit state writes. Current row + append-only event in one transaction."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, NamedTuple, TypedDict, cast
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, StrictInt, field_validator, model_validator
from sqlalchemy import Column, and_, case, exists, func, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified, set_committed_value

from tracker.agents.receipts import RevisionConflict
from tracker.db.models import (
    PIPELINE_LEAVES,
    PURSUIT_REMOVED,
    PURSUIT_RESTORED,
    PURSUIT_RETURNED,
    PURSUIT_UNDONE,
    Favorite,
    Job,
    Pursuit,
    PursuitComment,
    PursuitDocument,
    PursuitEvent,
    PursuitInterview,
    PursuitProposal,
    PursuitStep,
    PursuitSubmission,
    draft_to_send,
    undone,
)
from tracker.notifications.pursuit_due import (
    Reminder,
    generate_pursuit_due_notifications,
    give_back,
    reminders_of,
)
from tracker.platform.locks import lock_role_writes
from tracker.settings_store import (
    delete_setting,
    get_setting_dict,
    set_setting_dict,
    tailor_cv_step_on,
)

PursuitStage = Literal[
    "saved",
    "researching",
    "networking",
    "applied",
    "interviewing",
    "offer",
    "accepted",
    "declined",
    "withdrawn",
    "rejected",
    "role_closed",
]

def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


#: A moment of the person's, always carrying an offset: a bare datetime is
#: read as UTC where it enters, so every stored and compared instant agrees.
Instant = Annotated[datetime, AfterValidator(_as_utc)]


def refuse_null(value: object) -> object:
    """The `mode="before"` guard of a field whose column cannot hold null:
    absent leaves it, an explicit null is refused."""
    if value is None:
        raise ValueError("cannot be null; omit the field to leave it unchanged")
    return value


# A partial write: an ABSENT field is left alone, and `None` is how the model
# spells absent, which is why every field below is optional.
#
# `stage` and `priority` are NOT NULL in the table, so an explicit `null` for
# either asks for a value the row cannot hold, and would reach the flush as a
# 500. The guard is on the MODEL rather than in a route because every writer
# constructs one, so no writer can pass a `null` through. The other
# three columns ARE nullable, and a `null` there is a legitimate "clear this"
# (the only way the route offers to take a follow-up back off), so the guard
# names two fields and not all five.
#
# Deliberately NOT a docstring: a Pydantic docstring is published as the
# schema's `description`, so this prose would land in `openapi.json` and
# `api.gen.ts` and make a behaviour guard into a wire change.
class PursuitUpdate(BaseModel):
    stage: PursuitStage | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(json_schema_extra={"x-text": "content"}, default=None, max_length=20_000)
    next_action: str | None = Field(default=None, max_length=2_000)
    next_action_due: Instant | None = None

    # `mode="before"` on a field with a default runs ONLY when the key is
    # present, which is exactly the distinction needed: absent is "leave it",
    # null is a request the table must refuse.
    _no_null = field_validator("stage", "priority", mode="before")(refuse_null)


async def ensure_favorite(
    session: AsyncSession, job_id: int, *, restore: bool = False, actor: Literal["user", "agent"] = "user"
) -> bool:
    """Save the job unless it already is. Returns whether a row was added.

    `favorites.job_id` is UNIQUE, so "insert unless one exists" is not tidiness:
    a second insert is an IntegrityError and a 500. Two independent writers
    reach this table, the star on a job row and a pursuit write (which saves
    the job on the way past), and both go through here. ON CONFLICT is avoided
    so fake/test sessions and real sessions use the same straightforward ORM
    path.

    A role taken out of the pipeline (`remove_from_pipeline`) comes back with
    its star, at Considering with a `returned` event, which starts a new stay;
    with `restore`, the removal's Undo, at the stage the removal took it from,
    Considering included, with a `restored` event, which leaves the record as
    if the role had never left. `actor` is who brought it back: the person's
    star, or the writer whose pursuit write saves the role on the way past.

    The caller owns the transaction: this flushes nothing and commits nothing,
    which is why it reports whether it added anything. The star route commits
    only when it did.
    """
    added, _ = await _save_role(session, job_id, restore=restore, actor=actor)
    return added


async def _save_role(
    session: AsyncSession, job_id: int, *, restore: bool, actor: Literal["user", "agent"]
) -> tuple[bool, PursuitEvent | None]:
    """`ensure_favorite`, with the event that brought a removed role back."""
    await lock_role_writes(session, job_id)
    existing = await session.scalar(select(Favorite.id).where(Favorite.job_id == job_id))
    if existing is not None:
        return False, None
    removed = await _removal(session, job_id)
    star = Favorite(job_id=job_id)
    session.add(star)
    back: PursuitEvent | None = None
    if removed is not None:
        pursuit, removal = removed
        back_to = (removal.from_stage or "saved") if restore else "saved"
        starred_at = (removal.detail or {}).get("starred_at")
        if restore and isinstance(starred_at, str):
            star.created_at = datetime.fromisoformat(starred_at)
        # A return leaves the stage alone: the removal left it at Considering,
        # and a pursuit write that brings the role back has set its own.
        if back_to != "saved":
            pursuit.stage = back_to
        back = PursuitEvent(
            pursuit_id=pursuit.id,
            actor=actor,
            event_type=PURSUIT_RESTORED if restore else PURSUIT_RETURNED,
            from_stage="saved",
            to_stage=back_to,
            detail={"changed": ["stage"], "before": {"stage": "saved"}, "after": {"stage": back_to}}
            if back_to != "saved" else {},
        )
        session.add(back)
        if restore:
            standing = {one.id for one in await reminders_of(session, pursuit.id)}
            await session.flush()
            await generate_pursuit_due_notifications(session)
            kept = [Reminder.model_validate(one) for one in (removal.detail or {}).get("reminders", [])]
            await give_back(session, kept, standing=standing)
    return True, back


async def _removal(session: AsyncSession, job_id: int) -> tuple[Pursuit, PursuitEvent] | None:
    """The role's pursuit and the removal that took it out of the pipeline,
    when no return or restore came after it: the role is out of it now. Other
    events may land while it is out (a round its calendar moved), so only
    the leaving and coming back are read. A return that was undone left the
    role out."""
    pursuit = await session.scalar(select(Pursuit).where(Pursuit.job_id == job_id))
    if pursuit is None or pursuit.id is None:
        return None
    latest = await session.scalar(
        select(PursuitEvent)
        .where(
            PursuitEvent.pursuit_id == pursuit.id, PursuitEvent.event_type.in_(sorted(PIPELINE_LEAVES)), ~undone()
        )
        .order_by(PursuitEvent.id.desc())
        .limit(1)
    )
    if latest is None or latest.event_type != PURSUIT_REMOVED:
        return None
    return pursuit, latest


async def remove_from_pipeline(session: AsyncSession, job_id: int) -> None:
    """Take a role out of the pipeline at any stage, keeping all it holds.

    The star goes, and a pursuit moves to Considering with a `removed` event
    naming the stage it left. A pursuit at Considering with no star is off the
    board (`shown_on_board`), so the board, the week, the funnel, the
    reminders and the synced calendar leave it out, while its comments,
    interviews, steps, documents, offer and history stay for its return
    (`ensure_favorite`). A role already off the board is left as it is. The
    overdue reminders are reconciled in this transaction, as after every
    pursuit write."""
    await lock_role_writes(session, job_id)
    star = await session.scalar(select(Favorite).where(Favorite.job_id == job_id))
    pursuit = await session.scalar(
        select(Pursuit).where(Pursuit.job_id == job_id).execution_options(populate_existing=True)
    )
    if star is None and (pursuit is None or pursuit.stage == "saved"):
        return
    if star is not None:
        await session.delete(star)
    if pursuit is not None:
        left = pursuit.stage
        pursuit.stage = "saved"
        detail: dict[str, object] = (
            {"changed": ["stage"], "before": {"stage": left}, "after": {"stage": "saved"}} if left != "saved" else {}
        )
        detail["reminders"] = [one.model_dump(mode="json") for one in await reminders_of(session, pursuit.id)]
        # The star's own date, for the Undo to give back: the record's first
        # stay starts there.
        if star is not None and star.created_at is not None:
            detail["starred_at"] = star.created_at.isoformat()
        session.add(
            PursuitEvent(
                pursuit_id=pursuit.id,
                actor="user",
                event_type=PURSUIT_REMOVED,
                from_stage=left,
                to_stage="saved",
                detail=detail,
            )
        )
    await session.flush()
    await generate_pursuit_due_notifications(session)


def public_pursuit(pursuit: Pursuit, job: Job | None = None) -> dict:
    data = {
        "id": pursuit.id,
        "job_id": pursuit.job_id,
        "stage": pursuit.stage,
        "priority": pursuit.priority,
        "notes": pursuit.notes,
        "next_action": pursuit.next_action,
        "next_action_due": pursuit.next_action_due,
        "created_at": pursuit.created_at,
        "updated_at": pursuit.updated_at,
    }
    if job is not None:
        data["opportunity"] = {
            "title": job.title,
            "company": job.company,
            "status": job.status,
            "url": job.url,
        }
    return data


#: How long the person may pause writing the notes before the next save
#: starts a new writing session, and with it a new entry in the role's history.
NOTES_SESSION_GAP = timedelta(minutes=10)


def continues_notes(event: type[PursuitEvent] = PursuitEvent) -> Any:
    """An event that only carried on a notes writing session: History shows
    the session once, as its first event, and keeps no copy of the notes in
    the events after it."""
    return and_(event.detail.has_key("session"), event.detail["changed"].astext == '["notes"]')


async def _notes_session(session: AsyncSession, pursuit_id: int) -> int | None:
    """The writing session a notes save by the person carries on: its first
    event's id, when the role's latest event is the person's own notes save
    from the page, made within the gap. Their assistant's writes are each an
    entry of their own, and so is anything written between two saves."""
    last = (
        await session.execute(
            select(PursuitEvent.id, PursuitEvent.actor, PursuitEvent.detail, PursuitEvent.created_at >= func.now() - NOTES_SESSION_GAP)
            .where(PursuitEvent.pursuit_id == pursuit_id)
            .order_by(PursuitEvent.id.desc())
            .limit(1)
        )
    ).first()
    if last is None:
        return None
    event_id, actor, detail, recent = last
    detail = detail or {}
    if actor != "user" or "via" in detail or detail.get("changed") != ["notes"] or not recent:
        return None
    return int(detail.get("session", event_id))


def _stored(values: dict[str, object]) -> dict[str, object]:
    """Field values as the event's JSON column keeps them."""
    return {field: value.isoformat() if isinstance(value, datetime) else value for field, value in values.items()}


async def upsert_pursuit(
    session: AsyncSession,
    job_id: int,
    payload: PursuitUpdate,
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None = None,
    via: str | None = None,
    notes_was: str | None = None,
    new_notes_session: bool = False,
) -> Pursuit:
    """Create or change the pursuit of one role. Every write that changes the
    row advances its `revision` (the mapper does it on flush); a write that
    changes nothing leaves it.

    `via` names the way an agent's write came in (the agent operations say
    `agent_api`); the event keeps it beside the actor.

    `expected_revision` is the revision the caller read, 0 for a role with no
    pursuit yet. Given, the write is refused with `RevisionConflict` when the
    row has moved since; the check runs under the role's lock, so no write can
    land between it and this one. Omitted, the write is last-writer-wins, as
    the dashboard's is.

    `notes_was` is the notes text the writer started from, "" for none. Given
    with new notes, the write is refused with `NotesMoved` when the stored
    notes differ from it, under the same lock: notes written meanwhile (by an
    agent, or in another window) are never written over unseen.

    `new_notes_session` starts a notes writing session with this write even
    within the gap: an earlier version put back is not more of the typing
    before it, and the notes it replaces must stay a version.
    """
    written = await write_pursuit(
        session, job_id, payload, actor=actor, expected_revision=expected_revision, via=via,
        notes_was=notes_was, new_notes_session=new_notes_session,
    )
    return written.pursuit


class WrittenPursuit(NamedTuple):
    """What a write to a pursuit left: the pursuit, the step the write
    touched, and the move it made, by its event's id: `undo_move` takes that.
    None for a write that moved nothing."""

    pursuit: Pursuit
    step: PursuitStep | None
    move_id: int | None


class StampedRow(BaseModel):
    """A row a move wrote, as the move left it: a different `at` since is a
    change someone else made."""

    id: int
    at: datetime


class CvStepMark(BaseModel):
    """`Pursuit.cv_step_added_at` as a move set it, and the CV step the move
    added, None where it put the role past the step."""

    at: datetime
    step_id: int | None


class MoveDid(BaseModel):
    """All a move did besides changing the stage, kept on its event as
    `detail.did` and read back by `undo_move` alone."""

    #: The move put the role in the pipeline.
    saved: bool
    #: The event of its coming back, for a role that had been taken out.
    returned_id: int | None
    #: All the role held before the move (`_holdings`), for a role it brought
    #: back.
    held: str | None
    #: The submission the role's drafts were sent with.
    submission_id: int | None
    #: The CV step it ticked, with when, and the CVs of the person's own the
    #: role had then: one more since finishes the step whatever ticked it.
    ticked: StampedRow | None
    own_cvs: list[int]
    cv_step: CvStepMark | None
    #: The interview added with it.
    interview: StampedRow | None
    #: The role's reminders before it, for the ones it retracted.
    reminders: list[Reminder]
    #: When the pursuit last changed, before the move and by it; None before a
    #: move that created it.
    updated_before: datetime | None
    updated_at: datetime


async def write_pursuit(
    session: AsyncSession,
    job_id: int,
    payload: PursuitUpdate,
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None = None,
    via: str | None = None,
    notes_was: str | None = None,
    new_notes_session: bool = False,
    interview: InterviewWrite | None = None,
) -> WrittenPursuit:
    """`upsert_pursuit`, for the caller that offers to undo the move. An
    `interview` is a round the move adds with it, in the same write."""
    return await _write_pursuit(
        session, job_id, payload.model_dump(exclude_unset=True),
        actor=actor, expected_revision=expected_revision, via=via, notes_was=notes_was,
        new_notes_session=new_notes_session, interview=interview,
    )


class NotesMoved(Exception):
    """The role's notes changed after the text a notes write started from.
    Carries the notes as they are now, for the writer to merge."""

    def __init__(self, current: str | None) -> None:
        super().__init__("the notes changed since they were read")
        self.current = current


#: The pursuit's columns that hold its soonest open step, written from the steps.
STEP_MIRROR = ("next_action", "next_action_due")

#: What a next step the engine adds is for: the role's CV to make, or the draft
#: the person's assistant made to review. It is one step, which turns from the
#: first to the second as a draft lands and back when the draft is discarded.
StepKind = Literal["tailor_cv", "review_cv"]
TAILOR_CV: StepKind = "tailor_cv"
REVIEW_CV: StepKind = "review_cv"
#: The words every reader but the dashboard shows for the step; the dashboard
#: words it by kind.
TAILOR_CV_WORDS = "Tailor your CV"
REVIEW_CV_WORDS = "Review your CV"
STEP_WORDS: dict[StepKind, str] = {TAILOR_CV: TAILOR_CV_WORDS, REVIEW_CV: REVIEW_CV_WORDS}

#: The kinds of document a role keeps: its CV and its cover letter.
DocumentKind = Literal["cv", "letter"]
#: What a write did to one of the role's documents, as its event and the
#: Activity schema name it: a draft kept with the role, a draft put in its
#: place, sent with an application, the send taken back, or a draft discarded;
#: a draft the assistant made for the person to review, that draft chosen as
#: the one to send, or put back to review.
DocumentAction = Literal["added", "replaced", "sent", "unsent", "discarded", "drafted", "chosen", "unchosen"]


class DocumentChange(TypedDict):
    """A change to one of the role's documents that an event tells, with the
    file's name as it was."""

    kind: DocumentKind
    action: DocumentAction
    filename: str

#: The stages a role is prepared for an application in. The first move into
#: one gives the role its Tailor your CV step.
PREPARING_STAGES = frozenset({"researching", "networking"})
#: The stages of a role applied to and still moving. A move into one ticks the
#: step done.
APPLIED_STAGES = frozenset({"applied", "interviewing", "offer", "accepted"})
#: The stages of a role not applied to yet. The person's own move from one into
#: an applied stage is the application, and sends the role's drafts.
BEFORE_APPLYING_STAGES = frozenset({"saved"}) | PREPARING_STAGES


async def _write_pursuit(
    session: AsyncSession,
    job_id: int,
    values: dict[str, object],
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None,
    via: str | None,
    step_write: StepChange | None = None,
    notes_was: str | None = None,
    new_notes_session: bool = False,
    documents: list[DocumentChange] | None = None,
    interview: InterviewWrite | None = None,
) -> WrittenPursuit:
    """`upsert_pursuit`, and the one way a step is written: the step change
    runs under the role's lock and revision check, the pursuit's soonest-step
    columns follow it, and the write's one event records both. The overdue
    reminders are reconciled in the write's transaction, so every writer's
    reminders follow its write. The event of a write that moves the role, or
    adds a round with the move, keeps all it did (`MoveDid`), for
    `undo_move`."""
    job = await session.get(Job, job_id)
    if job is None:
        raise LookupError("opportunity not found")

    # Before the read the event's `from_stage` and the revision check are taken from.
    await lock_role_writes(session, job_id)
    pursuit = await session.scalar(
        select(Pursuit).where(Pursuit.job_id == job_id).execution_options(populate_existing=True)
    )
    if expected_revision is not None:
        current = 0 if pursuit is None else pursuit.revision
        if current != expected_revision:
            raise RevisionConflict(expected=expected_revision, current=current)
    if notes_was is not None and "notes" in values:
        stored = None if pursuit is None else pursuit.notes
        if (stored or "") != notes_was:
            raise NotesMoved(stored)
    created = pursuit is None
    if pursuit is None:
        # The table's defaults, stated, so the fields below compare against
        # them and the row is inserted once with its values, at revision 1.
        pursuit = Pursuit(job_id=job_id, stage="saved", priority=3)
        session.add(pursuit)

    touched: PursuitStep | None = None
    submission_id: int | None = None
    ticked: PursuitStep | None = None
    before, marked, updated_before = pursuit.stage, pursuit.cv_step_added_at, pursuit.updated_at
    # Read before anything changes, for a move that may bring the role back.
    held: str | None = None
    if not created and ("stage" in values or interview is not None):
        if await session.scalar(select(Favorite.id).where(Favorite.job_id == job_id)) is None:
            held = await _holdings(session, pursuit.id)
    changed: dict[str, object] = {}
    replaced: dict[str, object] = {}
    values = dict(values)
    legacy_step = {field: values.pop(field) for field in STEP_MIRROR if field in values}
    # Everything this write changes is decided before anything is flushed, so
    # the pursuit's row is written once and its revision advances once.
    with session.no_autoflush:
        plan = _StepPlan([] if created else await open_steps(session, pursuit.id))
        for field, value in values.items():
            if getattr(pursuit, field) != value:
                replaced[field] = getattr(pursuit, field)
                setattr(pursuit, field, value)
                changed[field] = value
        # A priority is chosen once the log records one. The first choice is
        # recorded even when it equals the default the row was written with, so a
        # chosen Medium reads apart from one never set.
        if "priority" in values and "priority" not in changed and (
            created or not await session.scalar(select(priority_chosen(pursuit.id)))
        ):
            replaced["priority"] = pursuit.priority
            changed["priority"] = pursuit.priority

        if legacy_step:
            _write_first_step(plan, legacy_step)
        if step_write is not None:
            touched = await step_write(session, plan)
        if "stage" in changed:
            submitted, ticked = await _follow_stage(
                session, pursuit, plan, created=created, before=before, actor=actor,
            )
            if submitted is not None:
                submission_id, documents = submitted[0].id, submitted[1]
        if plan.told is not None or plan.turned:
            for field, value in plan.soonest().items():
                if getattr(pursuit, field) != value:
                    # A step that only turned is told by the change it follows
                    # from, never as a next step the write changed.
                    if plan.told is not None:
                        replaced[field] = getattr(pursuit, field)
                        changed[field] = value
                    setattr(pursuit, field, value)
            # A step write is a write to the pursuit, whichever step it touched:
            # its revision advances, so an agent's stale read of the steps is refused.
            pursuit.updated_at = func.now()

        # Pursuing a job implies it is saved.
        saved, returned = await _save_role(session, job_id, restore=False, actor=actor)
    # The insert, or the one update that advances the revision; new steps need its id.
    await session.flush()
    if created:
        await _go_on_from_last_revision(session, pursuit)
    plan.store(session, pursuit)
    for gone in plan.removed:
        await session.delete(gone)
    if plan.added or plan.removed:
        await session.flush()
    said = plan.said()
    round_ = await _new_round(session, pursuit.id, interview) if interview is not None else None
    # A round added where the role stood already is told by itself.
    round_alone = _round_told(round_, "added") if round_ is not None and "stage" not in changed else None
    did: MoveDid | None = None
    if "stage" in changed or round_ is not None:
        added_step = next((step for step in plan.added if step.kind in STEP_WORDS), None)
        did = MoveDid(
            saved=saved,
            returned_id=returned.id if returned is not None else None,
            held=held,
            submission_id=submission_id,
            ticked=StampedRow(id=ticked.id, at=ticked.done_at) if ticked is not None and ticked.done_at is not None else None,
            own_cvs=await _own_cvs(session, pursuit.id) if ticked is not None else [],
            cv_step=(
                CvStepMark(at=pursuit.cv_step_added_at, step_id=added_step.id if added_step is not None else None)
                if marked is None and pursuit.cv_step_added_at is not None else None
            ),
            interview=StampedRow(id=round_.id, at=round_.updated_at) if round_ is not None else None,
            reminders=[] if created else await reminders_of(session, pursuit.id),
            updated_before=updated_before,
            updated_at=pursuit.updated_at,
        )

    # A save of the notes alone, by the person from the page, that carries on
    # a writing session keeps no copy of the notes: the session's first event
    # keeps what it replaced, and what the session ended with is what the next
    # one replaced, or the notes as they are.
    carries_on = None
    if not created and actor == "user" and via is None and set(changed) == {"notes"} and said is None and not new_notes_session:
        carries_on = await _notes_session(session, pursuit.id)
    before_values, after_values = _stored(replaced), _stored(changed)
    if carries_on is not None:
        before_values.pop("notes")
        after_values.pop("notes")

    event: PursuitEvent | None = None
    if created or changed or said is not None or documents or did is not None:
        event = PursuitEvent(
            pursuit_id=pursuit.id,
            actor=actor,
            event_type="created" if created else "updated",
            from_stage=None if created else before,
            to_stage=pursuit.stage,
            # Both versions of every field, so a write never loses what
            # it replaced (an agent's note over the user's own); a save
            # carrying on a notes session keeps neither (above).
            detail={
                "changed": sorted({
                    *changed, *(["steps"] if said is not None else []), *(["documents"] if documents else []),
                    *(["interviews"] if round_alone is not None else []),
                }),
                "before": before_values,
                "after": after_values,
                **({"step": said} if said is not None else {}),
                **({"documents": documents} if documents else {}),
                **({"interview": round_alone} if round_alone is not None else {}),
                **({"via": via} if via is not None else {}),
                **({"session": carries_on} if carries_on is not None else {}),
                **({"did": did.model_dump(mode="json")} if did is not None else {}),
            },
        )
        session.add(event)
    await session.flush()
    await generate_pursuit_due_notifications(session)
    return WrittenPursuit(pursuit, touched, event.id if event is not None and did is not None else None)


class MovedSince(Exception):
    """The role moved, or left the pipeline, after the move an Undo names."""


class Undone(NamedTuple):
    """The role as an Undo left it: its pursuit, None where the move had
    created it and nothing else is on it, whether the role is saved, and
    whether the Undo removed a round."""

    pursuit: Pursuit | None
    saved: bool
    round_removed: bool


async def undo_move(session: AsyncSession, job_id: int, move_id: int) -> Undone:
    """Take back one move, whole: the role stands where it stood, and what the
    move did with it is undone in the same transaction, or nothing is.

    What goes: the stage, the send of the role's drafts, the tick of its CV
    step, the CV step it added and its mark, the round added with it, the
    reminders it retracted, and, for a role the move put in the pipeline, the
    star. A pursuit the move created goes too when nothing else is on it, so no
    reader takes the role for one the person pursued. What someone did since is
    theirs and stays: a step opened again, dated, reworded or deleted, a CV
    kept, a send taken back already, a round edited or proposed on; and a role
    that holds anything new stays saved. The record reads as if the move never
    happened (`undone`), and History tells both.

    A move undone already answers the role as it is, so an Undo sent twice is
    one Undo. A role that moved or left since is `MovedSince`: an Undo never
    takes back more than the move it names. A role that holds a newer draft of a
    kind the move sent is `DraftHeld`. An event that is no move of this role's
    is a `LookupError`."""
    if await session.get(Job, job_id) is None:
        raise LookupError("opportunity not found")
    await lock_role_writes(session, job_id)
    star = await session.scalar(select(Favorite).where(Favorite.job_id == job_id))
    pursuit = await session.scalar(
        select(Pursuit).where(Pursuit.job_id == job_id).execution_options(populate_existing=True)
    )
    if pursuit is None:
        # The move that created the pursuit is the only one that takes it away.
        return Undone(None, star is not None, False)
    move = await session.scalar(
        select(PursuitEvent).where(PursuitEvent.id == move_id, PursuitEvent.pursuit_id == pursuit.id)
    )
    kept = None if move is None else (move.detail or {}).get("did")
    if move is None or kept is None:
        raise LookupError("move not found")
    did = MoveDid.model_validate(kept)
    later = (await session.scalars(
        select(PursuitEvent)
        .where(PursuitEvent.pursuit_id == pursuit.id, PursuitEvent.id > move.id)
        .order_by(PursuitEvent.id)
    )).all()
    taken_back = {event_id for one in later if one.event_type == PURSUIT_UNDONE for event_id in one.detail["undoes"]}
    if move.id in taken_back:
        return Undone(pursuit, star is not None, False)
    if pursuit.stage != move.to_stage or _moved_since(later, taken_back):
        raise MovedSince("the role moved after the move this undoes")

    standing = {one.id for one in await reminders_of(session, pursuit.id)}
    plan = _StepPlan(await open_steps(session, pursuit.id))
    if did.ticked is not None and set(await _own_cvs(session, pursuit.id)) <= set(did.own_cvs):
        step = await session.get(PursuitStep, did.ticked.id)
        if step is not None and step.done_at == did.ticked.at:
            plan.change(step, {"done": False})
            if step.kind in STEP_WORDS:
                plan.turn(step, REVIEW_CV if "waiting" in await _cvs_held(session, pursuit.id) else TAILOR_CV)
    documents = await return_drafts(session, pursuit.id, did.submission_id) if did.submission_id is not None else None
    unmarked = did.cv_step is not None and _untouched(plan, pursuit, did.cv_step)
    if unmarked and did.cv_step is not None and did.cv_step.step_id is not None:
        added = plan.open_cv_step()
        if added is not None:
            await session.delete(plan.remove(added))
    round_ = await session.get(PursuitInterview, did.interview.id) if did.interview is not None else None
    round_removed = round_ is not None and did.interview is not None and await _round_untouched(session, round_, did.interview)
    if round_ is not None and round_removed:
        await _remove_round(session, round_)
    await session.flush()

    # The role is the person's own by now when anything on it changed since, or
    # by a write that moved it: an Undo takes back the move alone, and leaves
    # what a later move, undone by now, said besides. What the move did is gone
    # by here, so an untouched role holds what it held.
    worked_on = (
        any(_said_more(one) for one in (move, *later) if one.event_type not in _NO_WORK)
        or any(one.id not in taken_back and one.event_type not in _NO_WORK for one in later)
        or (round_ is not None and not round_removed)
        or (did.held is not None and await _holdings(session, pursuit.id) != did.held)
    )
    created = move.event_type == "created"
    if created and not worked_on:
        # A row being written for the pursuit holds its key: this waits for it,
        # so the read below sees every row that could be deleted with it.
        await session.execute(select(Pursuit.id).where(Pursuit.id == pursuit.id).with_for_update())
        worked_on = await _holds_anything(session, pursuit.id)
    leaves = did.saved and not worked_on
    if leaves and star is not None:
        await session.delete(star)
    saved = star is not None and not leaves
    if created and not worked_on:
        await set_setting_dict(session, _last_revision_key(job_id), {"revision": pursuit.revision})
        await session.delete(pursuit)
        await session.flush()
        await generate_pursuit_due_notifications(session)
        return Undone(None, saved, round_removed)

    # The pursuit's row is written once, so its revision advances once.
    left, back_to = pursuit.stage, move.from_stage or "saved"
    if unmarked:
        pursuit.cv_step_added_at = None
    if plan.told is not None:
        for field, value in plan.soonest().items():
            setattr(pursuit, field, value)
    if did.updated_before is not None and pursuit.updated_at == did.updated_at and not _said_more(move):
        pursuit.updated_at = did.updated_before
    else:
        # Written as it stands, or the update would stamp the Undo's own time
        # over the last edit the role keeps.
        flag_modified(pursuit, "updated_at")
    pursuit.stage = back_to
    said = plan.said()
    session.add(
        PursuitEvent(
            pursuit_id=pursuit.id,
            actor="user",
            event_type=PURSUIT_UNDONE,
            from_stage=left,
            to_stage=back_to,
            detail={
                # A role that stays came back to the pipeline for good.
                "undoes": [one for one in (did.returned_id if leaves else None, move.id) if one is not None],
                "changed": sorted({
                    *(["stage"] if left != back_to else []), *(["steps"] if said is not None else []),
                    *(["documents"] if documents else []), *(["interviews"] if round_removed else []),
                }),
                "before": {"stage": left},
                "after": {"stage": back_to},
                **({"step": said} if said is not None else {}),
                **({"documents": documents} if documents else {}),
            },
        )
    )
    await session.flush()
    await generate_pursuit_due_notifications(session)
    await give_back(session, did.reminders, standing=standing)
    return Undone(pursuit, saved, round_removed)


def _said_more(move: PursuitEvent) -> bool:
    """Whether the write that made this move said something else too, which its
    Undo leaves: notes, a priority, or a step that is not the move's own doing."""
    detail = move.detail or {}
    if not {"notes", "priority"}.isdisjoint(detail.get("changed", [])):
        return True
    did = detail.get("did") or {}
    own = {(did.get("ticked") or {}).get("id"), (did.get("cv_step") or {}).get("step_id")}
    return "step" in detail and detail["step"]["id"] not in own


def _last_revision_key(job_id: int) -> str:
    return f"undone_pursuit.{job_id}"


async def _go_on_from_last_revision(session: AsyncSession, pursuit: Pursuit) -> None:
    """A role whose pursuit an Undo deleted goes on from its last revision: a
    writer that read the one before must find a number it never saw, or its
    write would land over what it did not read."""
    key = _last_revision_key(pursuit.job_id)
    last = await get_setting_dict(session, key)
    if last is None:
        return
    revision = int(last["revision"]) + 1
    await session.execute(
        update(Pursuit).where(Pursuit.id == pursuit.id).values(revision=revision)
        .execution_options(synchronize_session=False)
    )
    set_committed_value(pursuit, "revision", revision)
    await delete_setting(session, key)


#: Later events that put nothing on a role: they come and go in pairs, or are Undos.
_NO_WORK = frozenset({PURSUIT_REMOVED, PURSUIT_RESTORED, PURSUIT_UNDONE})


def hanging_from_a_pursuit() -> list[Column[Any]]:
    """The key to its pursuit of every table that holds something for one, the
    events aside. Read from the schema, so a table added later counts from its
    first day."""
    return [
        key.parent
        for table in Pursuit.metadata.tables.values() if table is not PursuitEvent.__table__
        for key in table.foreign_keys if key.column is Pursuit.__table__.c.id
    ]


async def _holdings(session: AsyncSession, pursuit_id: int) -> str:
    """A digest of all the pursuit holds, the same exactly while nothing on it
    was added, changed or taken away. Contents are compared, never times: a row
    is stamped when its request began, which can be before a move it waited
    for."""
    held = hashlib.sha256()
    for key in sorted(hanging_from_a_pursuit(), key=lambda key: key.table.fullname):
        rows = await session.execute(
            select(key.table).where(key == pursuit_id).order_by(*key.table.primary_key.columns)
        )
        held.update(json.dumps(
            [key.table.fullname, [dict(row) for row in rows.mappings()]], default=str, sort_keys=True
        ).encode())
    return held.hexdigest()


async def _holds_anything(session: AsyncSession, pursuit_id: int) -> bool:
    """Whether the pursuit has a row in any table that hangs from one."""
    return bool(await session.scalar(select(or_(*(
        exists().where(key == pursuit_id) for key in hanging_from_a_pursuit()
    )))))


async def _own_cvs(session: AsyncSession, pursuit_id: int) -> list[int]:
    """The CVs the person kept or chose for the role, sent ones included."""
    return list((await session.scalars(
        select(PursuitDocument.id)
        .where(
            PursuitDocument.pursuit_id == pursuit_id, PursuitDocument.kind == "cv",
            PursuitDocument.awaiting_review.is_(False),
        )
        .order_by(PursuitDocument.id)
    )).all())


async def _round_untouched(session: AsyncSession, interview: PursuitInterview, as_added: StampedRow) -> bool:
    """Whether a round stands as the move added it: not edited, and with no
    proposal on it, answered or not."""
    return interview.updated_at == as_added.at and not await session.scalar(
        select(exists().where(PursuitProposal.interview_id == interview.id))
    )


def _moved_since(later: Sequence[PursuitEvent], taken_back: set[int]) -> bool:
    """Whether a move, or a leaving of the pipeline, among these later events
    still stands: one that was undone does not, nor a removal once restored."""
    out = False
    for event in later:
        if event.id in taken_back or event.event_type == PURSUIT_UNDONE:
            continue
        if event.event_type in (PURSUIT_REMOVED, PURSUIT_RESTORED):
            out = event.event_type == PURSUIT_REMOVED
        elif event.event_type == PURSUIT_RETURNED or event.from_stage != event.to_stage:
            return True
    return out


def _untouched(plan: _StepPlan, pursuit: Pursuit, mark: CvStepMark) -> bool:
    """Whether the role's CV step stands as the move that made `mark` left it:
    the mark is that move's, and the step it added, where it added one, is
    still open, the engine's own and without a day."""
    if pursuit.cv_step_added_at != mark.at:
        return False
    if mark.step_id is None:
        return True
    step = plan.open_cv_step()
    return step is not None and step.id == mark.step_id and step.due is None


async def _follow_stage(
    session: AsyncSession, pursuit: Pursuit, plan: _StepPlan, *, created: bool, before: str,
    actor: Literal["user", "agent"],
) -> tuple[tuple[PursuitSubmission, list[DocumentChange]] | None, PursuitStep | None]:
    """What a role's new stage does to its CV step and its drafts. The first
    move into a preparing stage adds the step, unless the person switched it
    off or the role has a CV already, a draft they chose or one it sent; a
    draft that waits for them makes it the step to review it. A move into an
    applied stage ticks the step. Only the person's own move that applies,
    from a stage before applying, sends the drafts it holds: what was sent
    shows what the person did, so an assistant's move, a later move, a return
    from an ending, or a draft kept after applying leaves the drafts as they
    were. A step change the write itself asked for stays the one its event
    tells: the step this adds or ticks follows from the stage. Answers the
    submission the move made with its document changes, which the move's own
    event tells, and the step it ticked."""
    asked = plan.told
    sent: tuple[PursuitSubmission, list[DocumentChange]] | None = None
    ticked: PursuitStep | None = None
    if pursuit.stage in PREPARING_STAGES:
        held = set() if created else await _cvs_held(session, pursuit.id)
        if pursuit.cv_step_added_at is None and "own" not in held and await tailor_cv_step_on(session):
            kind = REVIEW_CV if "waiting" in held else TAILOR_CV
            plan.add(STEP_WORDS[kind], None, kind=kind)
            pursuit.cv_step_added_at = datetime.now(UTC)
    elif pursuit.stage in APPLIED_STAGES:
        # A role applied to before it was prepared is past the step.
        if pursuit.cv_step_added_at is None:
            pursuit.cv_step_added_at = datetime.now(UTC)
        ticked = plan.open_cv_step()
        if ticked is not None:
            plan.change(ticked, {"done": True})
        if not created and before in BEFORE_APPLYING_STAGES and actor == "user":
            sent = await submit_drafts(session, pursuit.id, now=datetime.now(UTC))
    if asked is not None:
        plan.told = asked
    return sent, ticked


async def _cvs_held(session: AsyncSession, pursuit_id: int) -> set[Literal["own", "waiting"]]:
    """Which CVs the role holds: `own`, one the person chose or sent, and
    `waiting`, a draft their assistant made that they have not chosen."""
    waiting = await session.scalars(
        select(PursuitDocument.awaiting_review)
        .where(PursuitDocument.pursuit_id == pursuit_id, PursuitDocument.kind == "cv")
        .distinct()
    )
    return {"waiting" if one else "own" for one in waiting}


async def _cv_waiting(session: AsyncSession, pursuit_id: int) -> int | None:
    """The id of the CV that waits for the person's review."""
    return await session.scalar(
        select(PursuitDocument.id).where(
            PursuitDocument.pursuit_id == pursuit_id, PursuitDocument.kind == "cv", PursuitDocument.awaiting_review,
        )
    )


async def submit_drafts(
    session: AsyncSession, pursuit_id: int, *, now: datetime,
) -> tuple[PursuitSubmission, list[DocumentChange]] | None:
    """Send the role's drafts with an application: one submission dated
    `now`, and every draft the role holds becomes its copy of that kind, the
    file as it is, never to change. The submission keeps the posting as it
    reads now, which a later read of the posting overwrites on the job. A
    draft that waits for the person's review is not theirs to have sent, and
    stays. Answers the submission and what was sent, the CV first, or None when
    the role holds no draft to send and nothing is written. The caller holds
    the role's lock and tells History."""
    drafts = (await session.scalars(
        select(PursuitDocument)
        .where(
            PursuitDocument.pursuit_id == pursuit_id, draft_to_send(),
        )
        .order_by(PursuitDocument.kind)
    )).all()
    if not drafts:
        return None
    # Read as columns: a move loads the job before it waits for the role's lock,
    # and a scan may write the posting while it waits.
    title, description, sections = (await session.execute(
        select(Job.title, Job.description_text, Job.description_sections)
        .join(Pursuit, Pursuit.job_id == Job.id)
        .where(Pursuit.id == pursuit_id)
    )).one()
    submission = PursuitSubmission(
        pursuit_id=pursuit_id, sent_at=now,
        posting_title=title, posting_text=description or None, posting_sections=sections or [],
    )
    session.add(submission)
    await session.flush()
    for draft in drafts:
        draft.submission_id = submission.id
    await session.flush()
    return submission, [
        DocumentChange(kind=cast(DocumentKind, draft.kind), action="sent", filename=draft.filename) for draft in drafts
    ]


class DraftHeld(Exception):
    """A document goes back to where another of its kind stands: a copy of a
    send taken back while the role holds a draft to send, or a chosen draft
    put back to review while a newer one waits."""


async def return_drafts(session: AsyncSession, pursuit_id: int, submission_id: int) -> list[DocumentChange] | None:
    """`submit_drafts` taken back: the submission's copies are the role's
    drafts again, and the submission is gone with the posting it kept. Answers
    the changes, or None when the role has no such submission and nothing is
    written. A role that holds a draft of a kind it sent is `DraftHeld`. The
    caller holds the role's lock and tells History."""
    submission = await session.scalar(
        select(PursuitSubmission).where(
            PursuitSubmission.id == submission_id, PursuitSubmission.pursuit_id == pursuit_id
        )
    )
    if submission is None:
        return None
    copies = (await session.scalars(
        select(PursuitDocument).where(PursuitDocument.submission_id == submission.id).order_by(PursuitDocument.kind)
    )).all()
    held = await session.scalar(
        select(PursuitDocument.kind)
        .where(
            PursuitDocument.pursuit_id == pursuit_id, draft_to_send(),
            PursuitDocument.kind.in_({copy.kind for copy in copies}),
        )
        .limit(1)
    )
    if held is not None:
        raise DraftHeld(f"the role has a {held} draft already")
    for copy in copies:
        copy.submission_id = None
    await session.flush()
    await session.delete(submission)
    await session.flush()
    return [
        DocumentChange(kind=cast(DocumentKind, copy.kind), action="unsent", filename=copy.filename) for copy in copies
    ]


async def tick_cv_step(
    session: AsyncSession, job_id: int, *,
    documents: list[DocumentChange] | None = None, chosen: PursuitDocument | None = None,
) -> None:
    """Tick the role's open CV step done, when it has one: the person's CV is
    on the role. One pursuit write, so the revision, the soonest-step columns and
    History follow it as they follow any tick; `documents`, the change that
    ticks it, is told by the same event. `chosen`, the draft whose choice
    ticks it, takes the moment the step was done."""
    async def tick(session: AsyncSession, plan: _StepPlan) -> PursuitStep | None:
        step = plan.open_cv_step()
        if step is not None:
            plan.change(step, {"done": True})
        if chosen is not None:
            chosen.chosen_at = step.done_at if step is not None else datetime.now(UTC)
        return step

    await _write_pursuit(
        session, job_id, {}, actor="user", expected_revision=None, via=None, step_write=tick, documents=documents
    )


async def turn_cv_step(
    session: AsyncSession, job_id: int, kind: StepKind, *, actor: Literal["user", "agent"],
    documents: list[DocumentChange], via: str | None = None,
) -> None:
    """Make the role's open CV step the one `kind` says, as `documents`
    changes what there is to do: review a draft that landed, or make the CV
    once the draft is gone. History tells the documents alone: the step
    follows from them. A role with no open CV step gets none."""
    async def turn(session: AsyncSession, plan: _StepPlan) -> PursuitStep | None:
        step = plan.open_cv_step()
        return None if step is None else plan.turn(step, kind)

    await _write_pursuit(
        session, job_id, {}, actor=actor, expected_revision=None, via=via, step_write=turn, documents=documents
    )


async def cv_step_done_at(session: AsyncSession, job_id: int, moment: datetime) -> PursuitStep | None:
    """The role's CV step that was done at `moment`, which is how a choice
    names the step it ticked (`PursuitDocument.chosen_at`). None where it
    ticked none, or the step was opened again since."""
    return await session.scalar(
        select(PursuitStep)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(Pursuit.job_id == job_id, PursuitStep.kind.in_(STEP_WORDS), PursuitStep.done_at == moment)
        .order_by(PursuitStep.id.desc())
        .limit(1)
    )


async def reopen_review_step(
    session: AsyncSession, job_id: int, *, chosen_at: datetime, documents: list[DocumentChange],
) -> None:
    """Open the CV step again that the choice made at `chosen_at` ticked,
    where it ticked one: the person put the draft back to review. A CV step
    that is open already is the one to review it."""
    async def reopen(session: AsyncSession, plan: _StepPlan) -> PursuitStep | None:
        if (already := plan.open_cv_step()) is not None:
            return plan.turn(already, REVIEW_CV)
        step = await cv_step_done_at(session, job_id, chosen_at)
        if step is None:
            return None
        return plan.turn(plan.change(step, {"done": False}), REVIEW_CV)

    await _write_pursuit(
        session, job_id, {}, actor="user", expected_revision=None, via=None, step_write=reopen, documents=documents
    )


class DraftReplaced(LookupError):
    """The CV a tick names is not the one that waits: another took its place,
    or it is gone, since the page was read."""


async def _choose_by_tick(
    session: AsyncSession, job_id: int, step: PursuitStep, *, was_done: datetime | None,
) -> list[DocumentChange]:
    """What the person's tick of the review step does to the draft it names:
    ticked, the draft is the one to send, and opened again the choice that
    tick made is taken back. Where another CV already stands in the draft's
    place, the tick is a tick alone: only the reader puts one CV in place of
    another. A file that took the draft's place since is no choice of that
    tick, and stays the one to send."""
    unsent = (await session.scalars(
        select(PursuitDocument)
        .join(Pursuit, Pursuit.id == PursuitDocument.pursuit_id)
        .where(Pursuit.job_id == job_id, PursuitDocument.kind == "cv", PursuitDocument.submission_id.is_(None))
    )).all()
    if len(unsent) != 1:
        return []
    draft = unsent[0]
    if step.done_at is not None:
        if not draft.awaiting_review:
            return []
        draft.awaiting_review, draft.chosen_at = False, step.done_at
        return [DocumentChange(kind="cv", action="chosen", filename=draft.filename)]
    if draft.chosen_at is None or draft.chosen_at != was_done:
        return []
    draft.awaiting_review, draft.chosen_at = True, None
    return [DocumentChange(kind="cv", action="unchosen", filename=draft.filename)]


async def record_document_change(
    session: AsyncSession, job_id: int, documents: list[DocumentChange], *, actor: Literal["user", "agent"],
) -> None:
    """Tell History a change to the role's documents that no other write
    carries: one event, under the role's lock, like any pursuit write."""
    await _write_pursuit(session, job_id, {}, actor=actor, expected_revision=None, via=None, documents=documents)


def priority_chosen(pursuit_id: Any) -> Any:
    """True when the person, or an agent for them, has ever chosen the
    pursuit's priority. A new pursuit is written at the column's default, so
    the stored value alone cannot tell a chosen Medium from one never set: the
    change log can, since it records every priority a write chose."""
    return exists().where(
        PursuitEvent.pursuit_id == pursuit_id,
        PursuitEvent.detail["changed"].contains(["priority"]),
    )


#: The priority a pursuit reads as until one is chosen: No priority.
UNCHOSEN_PRIORITY = 1


def priority_rank() -> Any:
    """A pursuit's priority as its place in a list reads it: the stored number
    once one is chosen, No priority until then."""
    return case((priority_chosen(Pursuit.id), Pursuit.priority), else_=literal(UNCHOSEN_PRIORITY))


async def ensure_pursuit(
    session: AsyncSession, job_id: int, *, actor: Literal["user", "agent"]
) -> Pursuit:
    """The pursuit for one role, created at Considering if it has none yet.

    A star alone is a Considering card with no row behind it; the first
    comment or interview on it needs one to hang from. Raises `LookupError`
    for an unknown job."""
    return await upsert_pursuit(session, job_id, PursuitUpdate(), actor=actor)


# --- comments ------------------------------------------------------------------


class CommentWrite(BaseModel):
    body: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=20_000)

    @field_validator("body")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a comment needs some text")
        return value


class CommentNotEditable(Exception):
    """An agent's comment: the user may read it, not rewrite it."""


async def _comment_on(session: AsyncSession, job_id: int, comment_id: int) -> PursuitComment:
    """The comment, if it belongs to this role's pursuit. `LookupError` otherwise,
    so an id from another role is never reached through this one's route."""
    comment = await session.scalar(
        select(PursuitComment)
        .join(Pursuit, Pursuit.id == PursuitComment.pursuit_id)
        .where(PursuitComment.id == comment_id, Pursuit.job_id == job_id)
    )
    if comment is None:
        raise LookupError("comment not found")
    return comment


async def add_comment(
    session: AsyncSession, job_id: int, payload: CommentWrite, *, actor: Literal["user", "agent"]
) -> PursuitComment:
    pursuit = await ensure_pursuit(session, job_id, actor=actor)
    comment = PursuitComment(pursuit_id=pursuit.id, actor=actor, body=payload.body)
    session.add(comment)
    await session.flush()
    await generate_pursuit_due_notifications(session)
    return comment


async def edit_comment(
    session: AsyncSession, job_id: int, comment_id: int, payload: CommentWrite
) -> PursuitComment:
    await lock_role_writes(session, job_id)
    comment = await _comment_on(session, job_id, comment_id)
    if comment.actor != "user":
        raise CommentNotEditable("only the user's own comments can be edited")
    if comment.body != payload.body:
        comment.body = payload.body
        comment.edited_at = datetime.now(UTC)
        await session.flush()
    return comment


async def delete_comment(session: AsyncSession, job_id: int, comment_id: int) -> None:
    await lock_role_writes(session, job_id)
    comment = await _comment_on(session, job_id, comment_id)
    if comment.actor != "user":
        raise CommentNotEditable("only the user's own comments can be deleted")
    await session.delete(comment)
    await session.flush()
    await generate_pursuit_due_notifications(session)


def public_comment(comment: PursuitComment) -> dict:
    return {
        "id": comment.id,
        "actor": comment.actor,
        "body": comment.body,
        "source": comment.source,
        "created_at": comment.created_at,
        "edited_at": comment.edited_at,
    }


# --- interviews ----------------------------------------------------------------

InterviewFormat = Literal["video", "phone", "onsite"]
InterviewOutcome = Literal["passed", "not_passed", "cancelled"]


def _web_link(value: str | None) -> str | None:
    """An interview's link is opened from the page as a join button, so only a
    web address is stored: any other scheme would hand the click to whatever
    the system registers for it, and a bare host would open as a path inside
    the dashboard. It is one line, as the calendar file writes it unescaped,
    and `urlsplit` reads past a line break, so control characters are refused
    before it reads. `None` clears it. `tests/fixtures/pipeline_rules.json`
    holds the cases the dashboard's check agrees on."""
    if value is None:
        return None
    link = value.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in link):
        raise ValueError("a link is a web address on one line")
    parts = urlsplit(link)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        raise ValueError("a link is a web address that starts with http:// or https://")
    return link


#: One item of a round's preparation checklist: `skill:<slug>` for a skill the
#: posting asks for (a slug of the skill catalog), `pay` for the pay band for
#: the posting's level and place, `company` for the company's profile. The
#: checklist itself is built from the posting where it is shown; a round
#: stores only the keys ticked, so what was prepared outlives the posting.
PrepKey = Annotated[str, Field(pattern=r"^(pay|company|skill:[a-z0-9][a-z0-9_-]{0,79})$")]

#: A checklist is a handful of skills, the pay band and the company.
PREPARED_MAX = 40


def _distinct_keys(value: list[str] | None) -> list[str] | None:
    """The keys in the order first given, each once."""
    return None if value is None else list(dict.fromkeys(value))


class InterviewWrite(BaseModel):
    label: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=120)
    #: None for a round whose date is not known yet.
    scheduled_at: datetime | None = None
    all_day: bool = False
    format: InterviewFormat | None = None
    link: str | None = Field(default=None, max_length=2_000)
    outcome: InterviewOutcome | None = None
    notes: str | None = Field(json_schema_extra={"x-text": "content"}, default=None, max_length=20_000)
    #: Absent, a new round starts from what the rounds before it prepared.
    prepared: list[PrepKey] | None = Field(default=None, max_length=PREPARED_MAX)

    _link_is_web = field_validator("link")(_web_link)
    _keys_once = field_validator("prepared")(_distinct_keys)

    @model_validator(mode="after")
    def _all_day_has_a_day(self) -> InterviewWrite:
        if self.all_day and self.scheduled_at is None:
            raise ValueError("an all-day round needs its day")
        return self


# A partial write, as `PursuitUpdate`: absent is "leave it". `label`,
# `all_day` and `prepared` are NOT NULL, so an explicit null for them is
# refused; a null on the others clears them. A null `scheduled_at` makes the
# round one with no date yet, which is never all-day.
class InterviewUpdate(BaseModel):
    label: str | None = Field(json_schema_extra={"x-text": "content"}, default=None, min_length=1, max_length=120)
    scheduled_at: datetime | None = None
    all_day: bool | None = None
    format: InterviewFormat | None = None
    link: str | None = Field(default=None, max_length=2_000)
    outcome: InterviewOutcome | None = None
    notes: str | None = Field(json_schema_extra={"x-text": "content"}, default=None, max_length=20_000)
    prepared: list[PrepKey] | None = Field(default=None, max_length=PREPARED_MAX)

    _no_null = field_validator("label", "all_day", "prepared", mode="before")(refuse_null)

    _link_is_web = field_validator("link")(_web_link)
    _keys_once = field_validator("prepared")(_distinct_keys)

    @model_validator(mode="after")
    def _all_day_has_a_day(self) -> InterviewUpdate:
        if self.all_day and "scheduled_at" in self.model_fields_set and self.scheduled_at is None:
            raise ValueError("an all-day round needs its day")
        return self


class RoundNeedsDay(ValueError):
    """An all-day round was asked for on a round with no date."""


async def _interview_on(session: AsyncSession, job_id: int, interview_id: int) -> PursuitInterview:
    interview = await session.scalar(
        select(PursuitInterview)
        .join(Pursuit, Pursuit.id == PursuitInterview.pursuit_id)
        .where(PursuitInterview.id == interview_id, Pursuit.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    if interview is None:
        raise LookupError("interview not found")
    return interview


async def add_interview(
    session: AsyncSession, job_id: int, payload: InterviewWrite, *, actor: Literal["user", "agent"]
) -> PursuitInterview:
    """A new round, placed after the pursuit's last one whatever its date. With
    no `prepared` given it starts from every key the rounds before it ticked,
    in their order."""
    pursuit = await ensure_pursuit(session, job_id, actor=actor)
    await lock_role_writes(session, job_id)
    interview = await _new_round(session, pursuit.id, payload)
    await generate_pursuit_due_notifications(session)
    return interview


async def _new_round(session: AsyncSession, pursuit_id: int, payload: InterviewWrite) -> PursuitInterview:
    """`add_interview` on a pursuit whose role is locked; the caller reconciles
    the reminders."""
    earlier = (
        await session.execute(
            select(PursuitInterview.position, PursuitInterview.prepared)
            .where(PursuitInterview.pursuit_id == pursuit_id)
            .order_by(PursuitInterview.position)
        )
    ).all()
    fields = payload.model_dump()
    if fields["prepared"] is None:
        fields["prepared"] = list(dict.fromkeys(key for row in earlier for key in row.prepared))
    position = (earlier[-1].position if earlier else 0) + 1
    interview = PursuitInterview(pursuit_id=pursuit_id, position=position, **fields)
    session.add(interview)
    await session.flush()
    return interview


async def update_interview(
    session: AsyncSession, job_id: int, interview_id: int, payload: InterviewUpdate, *, remind: bool = True
) -> PursuitInterview:
    """A partial write that keeps the round's place and identity: a new date,
    or none, never moves it among the rounds. `RoundNeedsDay` when the write
    would leave an all-day round with no date.

    The reminders are reconciled with the write. A caller that writes rounds of
    several roles in one transaction passes `remind=False` and reconciles once
    after the last: the reminders' lock is held to the transaction's end, and
    taking another role's lock under it deadlocks with a write to that role."""
    await lock_role_writes(session, job_id)
    interview = await _interview_on(session, job_id, interview_id)
    changes = payload.model_dump(exclude_unset=True)
    if "scheduled_at" in changes and changes["scheduled_at"] is None and "all_day" not in changes:
        changes["all_day"] = False
    scheduled_at = changes.get("scheduled_at", interview.scheduled_at)
    if changes.get("all_day", interview.all_day) and scheduled_at is None:
        raise RoundNeedsDay("an all-day round needs its day")
    for field, value in changes.items():
        setattr(interview, field, value)
    await session.flush()
    if remind:
        await generate_pursuit_due_notifications(session)
    return interview


async def delete_interview(session: AsyncSession, job_id: int, interview_id: int) -> None:
    """Removes the round; the rounds after it close up behind it."""
    await lock_role_writes(session, job_id)
    await _remove_round(session, await _interview_on(session, job_id, interview_id))
    await generate_pursuit_due_notifications(session)


async def _remove_round(session: AsyncSession, interview: PursuitInterview) -> None:
    """`delete_interview` on a role that is locked; the caller reconciles the
    reminders."""
    pursuit_id, position = interview.pursuit_id, interview.position
    await session.delete(interview)
    await session.flush()
    await session.execute(
        update(PursuitInterview)
        .where(PursuitInterview.pursuit_id == pursuit_id, PursuitInterview.position > position)
        # Closing up is no edit of the rounds after it.
        .values(position=PursuitInterview.position - 1, updated_at=PursuitInterview.updated_at)
        .execution_options(synchronize_session="fetch")
    )


#: What happened to a round that came from outside the page, as History tells it.
RoundChange = Literal["added", "dated", "cancelled"]

#: Where such a change came from: a recruiter's mail, read by the person's
#: assistant, or the person's calendar.
RoundSource = Literal["mail", "calendar"]


def _round_told(interview: PursuitInterview, action: RoundChange) -> dict[str, object]:
    """A round, and what happened to it, as an event keeps it."""
    return {"id": interview.id, "action": action, **_round_said(interview)}


def _round_said(interview: PursuitInterview) -> dict[str, object]:
    return {
        "label": interview.label,
        "scheduled_at": interview.scheduled_at.astimezone(UTC).isoformat() if interview.scheduled_at else None,
        "all_day": interview.all_day,
    }


async def record_round_change(
    session: AsyncSession, interview: PursuitInterview, *, action: RoundChange, source: RoundSource,
) -> None:
    """One History event for a change to a round that the person accepted from
    a proposal or that their calendar made. The role's stage is unchanged, and
    the event says so: its `from_stage` is its `to_stage`."""
    stage = await session.scalar(select(Pursuit.stage).where(Pursuit.id == interview.pursuit_id))
    if stage is None:
        raise LookupError("pursuit not found")
    session.add(
        PursuitEvent(
            pursuit_id=interview.pursuit_id,
            actor="user",
            event_type="updated",
            from_stage=stage,
            to_stage=stage,
            source=source,
            detail={
                "changed": ["interviews"],
                "interview": _round_told(interview, action),
            },
        )
    )
    await session.flush()


def public_interview(interview: PursuitInterview) -> dict:
    return {
        "id": interview.id,
        "position": interview.position,
        "label": interview.label,
        "scheduled_at": interview.scheduled_at,
        "all_day": interview.all_day,
        "format": interview.format,
        "link": interview.link,
        "outcome": interview.outcome,
        "notes": interview.notes,
        "prepared": list(interview.prepared),
        "calendar_uid": interview.calendar_uid,
        "created_at": interview.created_at,
        "updated_at": interview.updated_at,
    }


# --- next steps ----------------------------------------------------------------

#: What a step write did, as the write's event and the Activity schema name it.
StepAction = Literal["added", "edited", "done", "reopened", "removed"]

#: A step write run inside `_write_pursuit`: it makes its change on the plan and
#: returns the step it touched, or None when there was none to touch.
StepChange = Callable[[AsyncSession, "_StepPlan"], Awaitable[PursuitStep | None]]


class StepNeedsWords(ValueError):
    """A day was given for a next step that has no words."""


def step_words(value: str | None) -> str | None:
    """A next step's words, trimmed; blank is refused. Null passes, for a
    partial write whose own guard decides what an absent or null field means."""
    if value is None:
        return None
    words = value.strip()
    if not words:
        raise ValueError("a next step needs some words")
    return words


class StepWrite(BaseModel):
    text: str = Field(json_schema_extra={"x-text": "content"}, min_length=1, max_length=2_000)
    due: Instant | None = None

    _has_words = field_validator("text")(step_words)


# A partial write, as `PursuitUpdate`: absent is "leave it". `text` and `done`
# always have a value, so an explicit null for them is refused; a null `due`
# takes the step's day off. A write that names none of the three changes nothing.
class StepUpdate(BaseModel):
    text: str | None = Field(json_schema_extra={"x-text": "content"}, default=None, min_length=1, max_length=2_000)
    due: Instant | None = None
    done: bool | None = None
    #: With `done`: the draft the person chooses by ticking Review your CV, the
    #: one that waited on the page they ticked it on. A page that showed the step
    #: before a draft landed names none.
    choose_draft: StrictInt | None = None

    _no_null = field_validator("text", "done", mode="before")(refuse_null)
    _has_words = field_validator("text")(step_words)

    @model_validator(mode="after")
    def _changes_something(self) -> StepUpdate:
        if not self.model_fields_set & {"text", "due", "done"}:
            raise ValueError("name at least one field to change: text, due, done")
        if self.choose_draft is not None and not self.done:
            raise ValueError("choose_draft goes with done")
        return self


def soonest_first() -> tuple[Any, ...]:
    """The steps' one order: by day, a step with no day after every dated one,
    then in the order they were added."""
    return (PursuitStep.due.asc().nulls_last(), PursuitStep.id.asc())


async def open_steps(session: AsyncSession, pursuit_id: int) -> list[PursuitStep]:
    return list(
        (
            await session.scalars(
                select(PursuitStep)
                .where(PursuitStep.pursuit_id == pursuit_id, PursuitStep.done_at.is_(None))
                .order_by(*soonest_first())
                .execution_options(populate_existing=True)
            )
        ).all()
    )


def _said(step: PursuitStep, action: StepAction, was: dict[str, object] | None = None) -> dict[str, object]:
    """A step as the write's event keeps it."""
    return {
        "id": step.id,
        "action": action,
        **_stored({"text": step.text, "due": step.due}),
        **({"kind": step.kind} if step.kind is not None else {}),
        **({"was": _stored(was)} if was else {}),
    }


@dataclass
class _StepPlan:
    """One write's change to a pursuit's steps, made on the steps in memory:
    the pursuit's soonest step is read from it before anything is stored, and
    a new step is stored once the pursuit has its id."""

    #: The open steps as read, then every step the write touched.
    steps: list[PursuitStep]
    added: list[PursuitStep] = dataclass_field(default_factory=list)
    removed: list[PursuitStep] = dataclass_field(default_factory=list)
    #: The step the write changed, what it did, and what it replaced.
    told: tuple[PursuitStep, StepAction, dict[str, object]] | None = None
    #: The CV step became the other of its two kinds, which no event tells.
    turned: bool = False

    def _touch(self, step: PursuitStep) -> None:
        if not any(one is step for one in self.steps):
            self.steps.append(step)

    def add(self, text: str, due: datetime | None, *, kind: str | None = None) -> PursuitStep:
        step = PursuitStep(text=text, due=due, kind=kind)
        self.steps.append(step)
        self.added.append(step)
        self.told = (step, "added", {})
        return step

    def remove(self, step: PursuitStep) -> PursuitStep:
        self._touch(step)
        self.removed.append(step)
        self.told = (step, "removed", {})
        return step

    def change(self, step: PursuitStep, values: dict[str, object]) -> PursuitStep:
        """A step's new words, day or done state; nothing is told when nothing changed."""
        self._touch(step)
        was: dict[str, object] = {}
        for name in ("text", "due"):
            if name in values and getattr(step, name) != values[name]:
                was[name] = getattr(step, name)
                setattr(step, name, values[name])
        # Reworded, a step the engine added is the person's own: its words
        # are theirs, and no stage ticks it.
        if "text" in was:
            step.kind = None
        if "done" in values and values["done"] != (step.done_at is not None):
            step.done_at = datetime.now(UTC) if values["done"] else None
            self.told = (step, "done" if values["done"] else "reopened", was)
        elif was:
            self.told = (step, "edited", was)
        return step

    def turn(self, step: PursuitStep, kind: StepKind) -> PursuitStep:
        """The CV step as `kind` names it, its words with it; its day stays."""
        self._touch(step)
        if step.kind != kind:
            step.kind, step.text = kind, STEP_WORDS[kind]
            self.turned = True
        return step

    def open_cv_step(self) -> PursuitStep | None:
        """The open step for the role's CV, to make or to review, if it has one."""
        return next(
            (
                step for step in self.steps
                if step.kind in STEP_WORDS and step.done_at is None and not any(step is gone for gone in self.removed)
            ),
            None,
        )

    def first(self) -> PursuitStep | None:
        """The soonest open step, in `soonest_first`'s order; a step not stored
        yet sorts after the stored ones of its day, as its id will."""
        open_ = [
            (index, step) for index, step in enumerate(self.steps)
            if step.done_at is None and not any(step is gone for gone in self.removed)
        ]
        if not open_:
            return None
        return min(
            open_,
            key=lambda pair: (
                pair[1].due is None,
                pair[1].due if pair[1].due is not None else datetime.min.replace(tzinfo=UTC),
                pair[1].id is None,
                pair[1].id or 0,
                pair[0],
            ),
        )[1]

    def soonest(self) -> dict[str, object]:
        """The pursuit's columns for its soonest open step (`STEP_MIRROR`)."""
        first = self.first()
        return {
            "next_action": first.text if first is not None else None,
            "next_action_due": first.due if first is not None else None,
        }

    def store(self, session: AsyncSession, pursuit: Pursuit) -> None:
        """Adds the new steps under the pursuit's id."""
        for step in self.added:
            step.pursuit_id = pursuit.id
            session.add(step)

    def said(self) -> dict[str, object] | None:
        """What the event says of the step the write changed, once it is flushed."""
        if self.told is None:
            return None
        step, action, was = self.told
        return _said(step, action, was)


def _write_first_step(plan: _StepPlan, values: dict[str, object]) -> None:
    """A write of `next_action` or `next_action_due`, the pursuit's one step as
    a client that knows one step names it: it changes the soonest open step,
    adds one when there is none, and clearing the words ticks it done."""
    first = plan.first()
    text = values.get("next_action", first.text if first is not None else None)
    due = values.get("next_action_due", first.due if first is not None else None)
    words = text.strip() if isinstance(text, str) else ""
    if first is None:
        if not words:
            if due is not None:
                raise StepNeedsWords("a next step needs some words before it can have a day")
            return
        plan.add(words, due)  # type: ignore[arg-type]
        return
    plan.change(first, {"done": True} if not words else {"text": words, "due": due})


async def _step_on(session: AsyncSession, job_id: int, step_id: int) -> PursuitStep:
    """The step, if it belongs to this role's pursuit. `LookupError` otherwise,
    so an id from another role is never reached through this one's route."""
    step = await session.scalar(
        select(PursuitStep)
        .join(Pursuit, Pursuit.id == PursuitStep.pursuit_id)
        .where(PursuitStep.id == step_id, Pursuit.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    if step is None:
        raise LookupError("next step not found")
    return step


async def add_step(
    session: AsyncSession,
    job_id: int,
    payload: StepWrite,
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None = None,
    via: str | None = None,
) -> tuple[Pursuit, PursuitStep]:
    async def add(session: AsyncSession, plan: _StepPlan) -> PursuitStep:
        return plan.add(payload.text, payload.due)

    pursuit, step, *_ = await _write_pursuit(
        session, job_id, {}, actor=actor, expected_revision=expected_revision, via=via, step_write=add
    )
    assert step is not None
    return pursuit, step


async def update_step(
    session: AsyncSession,
    job_id: int,
    step_id: int,
    payload: StepUpdate,
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None = None,
    via: str | None = None,
) -> tuple[Pursuit, PursuitStep]:
    """Change a step's words or day, tick it done or open it again. The
    person's tick of Review your CV chooses the draft it names
    (`choose_draft`), and naming another than the one that waits is
    `DraftReplaced`; their assistant's tick never chooses. A CV step opened again
    says what there is to do now, whatever the role's CVs did while it was done.
    A step of another role, or none, is a `LookupError`."""
    # Before the write starts: a wrong id must not leave a pursuit row pending in the session.
    await _step_on(session, job_id, step_id)
    chosen: list[DocumentChange] = []

    async def change(session: AsyncSession, plan: _StepPlan) -> PursuitStep:
        step = await _step_on(session, job_id, step_id)
        reviews, was_done = step.kind == REVIEW_CV, step.done_at
        plan.change(step, payload.model_dump(exclude_unset=True, exclude={"choose_draft"}))
        ticked = was_done != step.done_at and step.done_at is not None
        if ticked and payload.choose_draft is not None and payload.choose_draft != await _cv_waiting(session, step.pursuit_id):
            raise DraftReplaced("the CV the tick names no longer waits")
        if actor == "user" and reviews and was_done != step.done_at and (payload.choose_draft is not None or not ticked):
            chosen.extend(await _choose_by_tick(session, job_id, step, was_done=was_done))
        if was_done is not None and step.done_at is None and step.kind in STEP_WORDS:
            # A choice taken back here is not in the database yet: nothing is flushed so far.
            waits = bool(chosen) or "waiting" in await _cvs_held(session, step.pursuit_id)
            plan.turn(step, REVIEW_CV if waits else TAILOR_CV)
        return step

    pursuit, step, *_ = await _write_pursuit(
        session, job_id, {}, actor=actor, expected_revision=expected_revision, via=via, step_write=change,
        documents=chosen,
    )
    assert step is not None
    return pursuit, step


async def delete_step(
    session: AsyncSession,
    job_id: int,
    step_id: int,
    *,
    actor: Literal["user", "agent"],
    expected_revision: int | None = None,
    via: str | None = None,
) -> Pursuit:
    """Remove a step added by mistake. Ticking one done keeps it; this does not."""
    # Before the write starts: a wrong id must not leave a pursuit row pending in the session.
    await _step_on(session, job_id, step_id)

    async def remove(session: AsyncSession, plan: _StepPlan) -> PursuitStep:
        return plan.remove(await _step_on(session, job_id, step_id))

    written = await _write_pursuit(
        session, job_id, {}, actor=actor, expected_revision=expected_revision, via=via, step_write=remove
    )
    return written.pursuit


def public_step(step: PursuitStep) -> dict:
    return {
        "id": step.id,
        "text": step.text,
        "kind": step.kind,
        "due": step.due,
        "created_at": step.created_at,
        "done_at": step.done_at,
    }


async def steps_of(session: AsyncSession, pursuit_ids: list[int]) -> dict[int, list[dict]]:
    """Each pursuit's open steps, soonest first."""
    found: dict[int, list[dict]] = {pid: [] for pid in pursuit_ids}
    if not pursuit_ids:
        return found
    rows = await session.scalars(
        select(PursuitStep)
        .where(PursuitStep.pursuit_id.in_(pursuit_ids), PursuitStep.done_at.is_(None))
        .order_by(*soonest_first())
    )
    for step in rows.all():
        found[step.pursuit_id].append(public_step(step))
    return found


async def done_steps(session: AsyncSession, pursuit_id: int) -> list[dict]:
    """The pursuit's ticked steps, the latest done first."""
    rows = await session.scalars(
        select(PursuitStep)
        .where(PursuitStep.pursuit_id == pursuit_id, PursuitStep.done_at.is_not(None))
        .order_by(PursuitStep.done_at.desc(), PursuitStep.id.desc())
    )
    return [public_step(step) for step in rows.all()]


@dataclass(frozen=True)
class PursuitListKey:
    """A pursuit's place in `list_pursuits`' order, for reading on after it."""

    priority: int
    updated_at: datetime
    id: int


async def list_pursuits(
    session: AsyncSession,
    *,
    stage: PursuitStage | None = None,
    limit: int = 50,
    after: PursuitListKey | None = None,
    with_revision: bool = False,
) -> list[dict]:
    """Pursuits by priority, the most urgent first and the most recently
    changed first within one, then by id, so two rows changed in one
    transaction still have one order and a
    page that ends between them resumes at the second (`after`). A pursuit
    with no priority chosen ranks as No priority, whatever its stored number,
    and `after.priority` is that rank.

    `with_revision` adds each pursuit's `revision`, read with its fields, for a
    caller that passes it back to a write."""
    stmt = select(Pursuit, Job).join(Job, Job.id == Pursuit.job_id)
    if stage is not None:
        stmt = stmt.where(Pursuit.stage == stage)
    rank = priority_rank()
    if after is not None:
        stmt = stmt.where(
            or_(
                rank < after.priority,
                and_(rank == after.priority, Pursuit.updated_at < after.updated_at),
                and_(
                    rank == after.priority,
                    Pursuit.updated_at == after.updated_at,
                    Pursuit.id > after.id,
                ),
            )
        )
    rows = (
        await session.execute(
            stmt.order_by(rank.desc(), Pursuit.updated_at.desc(), Pursuit.id.asc()).limit(limit)
        )
    ).all()
    return [
        {**public_pursuit(pursuit, job), **({"revision": pursuit.revision} if with_revision else {})}
        for pursuit, job in rows
    ]
