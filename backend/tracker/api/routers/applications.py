"""The application pipeline: the board, one application, its activity, and the
comment, interview and next-step writes on it.

Writes go through `agents/pursuits.py`, the same store the agent operations use; the
reads are `agents/applications.py`. Stage moves stay on `PUT /api/jobs/{job_id}/pursuit`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from tracker.agents import applications as reads
from tracker.agents.pursuits import (
    CommentNotEditable,
    CommentWrite,
    InterviewUpdate,
    InterviewWrite,
    RoundNeedsDay,
    StepUpdate,
    StepWrite,
    add_comment,
    add_interview,
    add_step,
    delete_comment,
    delete_interview,
    delete_step,
    edit_comment,
    public_comment,
    public_interview,
    public_step,
    update_interview,
    update_step,
)
from tracker.agents.role_cv import (
    CvHeld,
    CvRefused,
    CvSentWrite,
    CvWrite,
    attach_cv,
    discard_cv,
    mark_cv_sent,
    public_cv,
    read_cv,
)
from tracker.api.deps import Offset, SessionDep
from tracker.api.errors import ErrorCode, api_error
from tracker.api.schemas.applications import (
    ApplicationActivityResponse,
    ApplicationBoardResponse,
    ApplicationCalendarResponse,
    ApplicationCommentResponse,
    ApplicationCvResponse,
    ApplicationDeleted,
    ApplicationDetailResponse,
    ApplicationInterviewResponse,
    ApplicationStepResponse,
    NotesVersionsResponse,
)

router = APIRouter()


@router.get("/api/applications", response_model=ApplicationBoardResponse)
async def board_ep(session: SessionDep) -> dict:
    return {"applications": await reads.board(session, now=datetime.now(UTC))}


# Declared before `/api/applications/{job_id}`: a word in that place would
# otherwise be read as a job id and refused.
@router.get("/api/applications/calendar", response_model=ApplicationCalendarResponse)
async def calendar_ep(
    session: SessionDep,
    start: Annotated[datetime, Query(description="The span's first instant, with its zone.")],
    end: Annotated[datetime, Query(description="The instant the span stops before, with its zone.")],
) -> dict:
    if start.tzinfo is None or end.tzinfo is None:
        raise api_error(422, ErrorCode.INVALID_INPUT, "start and end need a time zone")
    if end <= start:
        raise api_error(422, ErrorCode.INVALID_INPUT, "end must come after start")
    if end - start > reads.CALENDAR_SPAN_MAX:
        raise api_error(422, ErrorCode.INVALID_INPUT, f"a span covers at most {reads.CALENDAR_SPAN_MAX.days} days")
    return {"items": await reads.calendar(session, start=start, end=end)}


@router.get("/api/applications/{job_id}", response_model=ApplicationDetailResponse)
async def application_ep(job_id: int, session: SessionDep) -> dict:
    found = await reads.application(session, job_id, now=datetime.now(UTC))
    if found is None:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, "role is not on the board")
    return found


@router.get("/api/applications/{job_id}/activity", response_model=ApplicationActivityResponse)
async def activity_ep(
    job_id: int,
    session: SessionDep,
    limit: Annotated[
        int | None, Query(ge=1, description="At most this many entries; the whole history when absent.")
    ] = None,
    offset: Offset = 0,
) -> dict:
    items = await reads.activity(session, job_id, offset=offset, limit=limit)
    if items is None:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, "role is not on the board")
    return {"items": items}


@router.get("/api/applications/{job_id}/notes/versions", response_model=NotesVersionsResponse)
async def notes_versions_ep(job_id: int, session: SessionDep) -> dict:
    versions = await reads.notes_versions(session, job_id)
    if versions is None:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, "role is not on the board")
    return {"versions": versions}


# --- comments ------------------------------------------------------------------


@router.post("/api/jobs/{job_id}/pursuit/comments", response_model=ApplicationCommentResponse)
async def add_comment_ep(job_id: int, payload: CommentWrite, session: SessionDep) -> dict:
    try:
        comment = await add_comment(session, job_id, payload, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.JOB_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"comment": public_comment(comment)}


@router.put(
    "/api/jobs/{job_id}/pursuit/comments/{comment_id}", response_model=ApplicationCommentResponse
)
async def edit_comment_ep(
    job_id: int, comment_id: int, payload: CommentWrite, session: SessionDep
) -> dict:
    try:
        comment = await edit_comment(session, job_id, comment_id, payload)
    except LookupError as err:
        raise api_error(404, ErrorCode.COMMENT_NOT_FOUND, str(err)) from err
    except CommentNotEditable as err:
        raise api_error(403, ErrorCode.COMMENT_NOT_YOURS, str(err)) from err
    await session.commit()
    return {"comment": public_comment(comment)}


@router.delete(
    "/api/jobs/{job_id}/pursuit/comments/{comment_id}", response_model=ApplicationDeleted
)
async def delete_comment_ep(job_id: int, comment_id: int, session: SessionDep) -> dict:
    try:
        await delete_comment(session, job_id, comment_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.COMMENT_NOT_FOUND, str(err)) from err
    except CommentNotEditable as err:
        raise api_error(403, ErrorCode.COMMENT_NOT_YOURS, str(err)) from err
    await session.commit()
    return {"id": comment_id, "deleted": True}


# --- interviews ----------------------------------------------------------------


@router.post("/api/jobs/{job_id}/pursuit/interviews", response_model=ApplicationInterviewResponse)
async def add_interview_ep(job_id: int, payload: InterviewWrite, session: SessionDep) -> dict:
    try:
        interview = await add_interview(session, job_id, payload, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.JOB_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"interview": public_interview(interview)}


@router.patch(
    "/api/jobs/{job_id}/pursuit/interviews/{interview_id}",
    response_model=ApplicationInterviewResponse,
)
async def update_interview_ep(
    job_id: int, interview_id: int, payload: InterviewUpdate, session: SessionDep
) -> dict:
    try:
        interview = await update_interview(session, job_id, interview_id, payload)
    except LookupError as err:
        raise api_error(404, ErrorCode.INTERVIEW_NOT_FOUND, str(err)) from err
    except RoundNeedsDay as err:
        raise api_error(422, ErrorCode.INVALID_INPUT, str(err), field="all_day") from err
    await session.commit()
    return {"interview": public_interview(interview)}


@router.delete(
    "/api/jobs/{job_id}/pursuit/interviews/{interview_id}", response_model=ApplicationDeleted
)
async def delete_interview_ep(job_id: int, interview_id: int, session: SessionDep) -> dict:
    try:
        await delete_interview(session, job_id, interview_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.INTERVIEW_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"id": interview_id, "deleted": True}


# --- next steps ----------------------------------------------------------------
# Each write reconciles the reminders in its transaction (the store does it).


@router.post("/api/jobs/{job_id}/pursuit/steps", response_model=ApplicationStepResponse)
async def add_step_ep(job_id: int, payload: StepWrite, session: SessionDep) -> dict:
    try:
        _, step = await add_step(session, job_id, payload, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.JOB_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"step": public_step(step)}


@router.patch("/api/jobs/{job_id}/pursuit/steps/{step_id}", response_model=ApplicationStepResponse)
async def update_step_ep(job_id: int, step_id: int, payload: StepUpdate, session: SessionDep) -> dict:
    try:
        _, step = await update_step(session, job_id, step_id, payload, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.STEP_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"step": public_step(step)}


@router.delete("/api/jobs/{job_id}/pursuit/steps/{step_id}", response_model=ApplicationDeleted)
async def delete_step_ep(job_id: int, step_id: int, session: SessionDep) -> dict:
    try:
        await delete_step(session, job_id, step_id, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.STEP_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"id": step_id, "deleted": True}


# --- the CV kept with a role -----------------------------------------------------
# The person's own: no agent operation reads or writes the file (docs/decisions/0033).


@router.post("/api/jobs/{job_id}/pursuit/cv", response_model=ApplicationCvResponse)
async def attach_cv_ep(job_id: int, payload: CvWrite, session: SessionDep) -> dict:
    """Keep a CV the person made with the role; its Tailor your CV step is
    ticked. A role with a CV already refuses another (409)."""
    try:
        row = await attach_cv(session, job_id, payload, now=datetime.now(UTC))
    except LookupError as err:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, str(err)) from err
    except CvRefused as err:
        raise api_error(422, ErrorCode.CV_REFUSED, str(err), reason=err.code) from err
    except CvHeld as err:
        raise api_error(409, ErrorCode.CV_HELD, str(err)) from err
    await session.commit()
    return {"cv": public_cv(row)}


@router.get(
    "/api/jobs/{job_id}/pursuit/cv/{cv_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file, as the person gave it."}},
)
async def read_cv_ep(job_id: int, cv_id: int, session: SessionDep) -> Response:
    try:
        row, content = await read_cv(session, job_id, cv_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.CV_NOT_FOUND, str(err)) from err
    return Response(
        content=content,
        media_type=row.media_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.patch("/api/jobs/{job_id}/pursuit/cv/{cv_id}", response_model=ApplicationCvResponse)
async def mark_cv_sent_ep(job_id: int, cv_id: int, payload: CvSentWrite, session: SessionDep) -> dict:
    """Mark the role's CV sent with the application, or take that back: only
    the person says so, besides their move that applies to the role."""
    try:
        row = await mark_cv_sent(session, job_id, cv_id, sent=payload.sent, now=datetime.now(UTC))
    except LookupError as err:
        raise api_error(404, ErrorCode.CV_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"cv": public_cv(row)}


@router.delete("/api/jobs/{job_id}/pursuit/cv/{cv_id}", response_model=ApplicationDeleted)
async def discard_cv_ep(job_id: int, cv_id: int, session: SessionDep) -> dict:
    try:
        await discard_cv(session, job_id, cv_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.CV_NOT_FOUND, str(err)) from err
    await session.commit()
    return {"id": cv_id, "deleted": True}
