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
from tracker.agents import forgetting, pipeline_record
from tracker.agents.calendar_sync import InviteFollowed, follow_accepted
from tracker.agents.proposals import ProposalAnswered, ProposalChanged, public_proposal, withdraw
from tracker.agents.proposals import accept as accept_proposal
from tracker.agents.proposals import dismiss as dismiss_proposal
from tracker.agents.pursuits import (
    CommentNotEditable,
    CommentWrite,
    DraftReplaced,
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
from tracker.agents.role_documents import (
    DocumentHeld,
    DocumentRefused,
    DocumentSent,
    DocumentWrite,
    DraftChoice,
    DraftHeld,
    NothingToSend,
    attach_document,
    choose_draft,
    discard_draft,
    documents_of_role,
    read_document,
    send_drafts,
    sent_posting,
    take_back,
    unchoose_draft,
)
from tracker.api.deps import Offset, SessionDep
from tracker.api.errors import ErrorCode, api_error
from tracker.api.schemas.applications import (
    ApplicationActivityResponse,
    ApplicationBoardResponse,
    ApplicationCalendarResponse,
    ApplicationCommentResponse,
    ApplicationDeleted,
    ApplicationDetailResponse,
    ApplicationDocumentsResponse,
    ApplicationDraftChosen,
    ApplicationInterviewResponse,
    ApplicationProposalResponse,
    ApplicationStepResponse,
    ApplicationStepUpdated,
    NotesVersionsResponse,
    ProposalAcceptWrite,
    SentPostingResponse,
)
from tracker.api.schemas.pipeline_record import ApplicationFunnelResponse, ApplicationWeekResponse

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


@router.get("/api/applications/funnel", response_model=ApplicationFunnelResponse)
async def funnel_ep(session: SessionDep) -> dict:
    return await pipeline_record.read_funnel(session)


@router.get("/api/applications/week", response_model=ApplicationWeekResponse)
async def week_ep(
    session: SessionDep,
    start: Annotated[datetime, Query(description="The week's first instant, with its zone.")],
    end: Annotated[datetime, Query(description="The instant the week stops before, with its zone.")],
) -> dict:
    if start.tzinfo is None or end.tzinfo is None:
        raise api_error(422, ErrorCode.INVALID_INPUT, "start and end need a time zone")
    if end <= start:
        raise api_error(422, ErrorCode.INVALID_INPUT, "end must come after start")
    if end - start > pipeline_record.WEEK_SPAN_MAX:
        raise api_error(422, ErrorCode.INVALID_INPUT, "a week covers at most 7 days")
    return await pipeline_record.week(session, start=start, end=end, now=datetime.now(UTC))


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
    await forgetting.forget_round(session, job_id)
    await session.commit()
    return {"id": interview_id, "deleted": True}


# --- proposals -----------------------------------------------------------------


@router.post(
    "/api/jobs/{job_id}/pursuit/proposals/{proposal_id}/accept", response_model=ApplicationProposalResponse
)
async def accept_proposal_ep(
    job_id: int, proposal_id: int, session: SessionDep, payload: ProposalAcceptWrite | None = None,
) -> dict:
    """Applies the proposal to the role's rounds as the person's own change.
    Given the fields the person was shown, one that changed since is refused.
    A round added from a calendar invite follows that event from then on; an
    invite another round follows already is withdrawn, and adds no round."""
    seen = None if payload is None else payload.fields.model_dump()
    try:
        proposal, interview = await accept_proposal(session, job_id, proposal_id, seen=seen)
        await follow_accepted(session, proposal, interview)
    except LookupError as err:
        raise api_error(404, ErrorCode.PROPOSAL_NOT_FOUND, str(err)) from err
    except ProposalAnswered as err:
        raise api_error(409, ErrorCode.PROPOSAL_ANSWERED, str(err)) from err
    except ProposalChanged as err:
        raise api_error(409, ErrorCode.PROPOSAL_CHANGED, str(err)) from err
    except InviteFollowed as err:
        await session.rollback()
        await withdraw(session, "calendar", err.source_ref)
        await session.commit()
        raise api_error(409, ErrorCode.PROPOSAL_ANSWERED, str(err)) from err
    await session.commit()
    return {"proposal": public_proposal(proposal), "interview": public_interview(interview)}


@router.post(
    "/api/jobs/{job_id}/pursuit/proposals/{proposal_id}/dismiss", response_model=ApplicationProposalResponse
)
async def dismiss_proposal_ep(job_id: int, proposal_id: int, session: SessionDep) -> dict:
    """Answers the proposal no; the role's rounds stay as they are."""
    try:
        proposal = await dismiss_proposal(session, job_id, proposal_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.PROPOSAL_NOT_FOUND, str(err)) from err
    except ProposalAnswered as err:
        raise api_error(409, ErrorCode.PROPOSAL_ANSWERED, str(err)) from err
    await session.commit()
    return {"proposal": public_proposal(proposal)}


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


@router.patch("/api/jobs/{job_id}/pursuit/steps/{step_id}", response_model=ApplicationStepUpdated)
async def update_step_ep(job_id: int, step_id: int, payload: StepUpdate, session: SessionDep) -> dict:
    """Change a step, tick it done or open it again. A tick of Review your CV
    chooses the CV it names (`choose_draft`); where that one no longer waits,
    nothing changes (404 `document-not-found`)."""
    try:
        _, step = await update_step(session, job_id, step_id, payload, actor="user")
    except DraftReplaced as err:
        raise api_error(404, ErrorCode.DOCUMENT_NOT_FOUND, str(err)) from err
    except LookupError as err:
        raise api_error(404, ErrorCode.STEP_NOT_FOUND, str(err)) from err
    # Read under the role's lock, which the commit lets go: a draft that landed
    # in between would stand beside a step that does not know of it.
    answer = {"step": public_step(step), **await _documents(session, job_id)}
    await session.commit()
    return answer


@router.delete("/api/jobs/{job_id}/pursuit/steps/{step_id}", response_model=ApplicationDeleted)
async def delete_step_ep(job_id: int, step_id: int, session: SessionDep) -> dict:
    words = await forgetting.step_words(session, job_id, step_id)
    try:
        await delete_step(session, job_id, step_id, actor="user")
    except LookupError as err:
        raise api_error(404, ErrorCode.STEP_NOT_FOUND, str(err)) from err
    if words is not None:
        await forgetting.forget_step(session, job_id, step_id, words)
    await session.commit()
    return {"id": step_id, "deleted": True}


# --- the CV and cover letter kept with a role ----------------------------------------
# The person's own acts. Their assistant's one write is a CV that waits for them
# (docs/decisions/0074), through the agent routes.


async def _documents(session: SessionDep, job_id: int) -> dict:
    """The role's documents as they stand after a write, for its answer."""
    return {"documents": await documents_of_role(session, job_id)}


@router.post("/api/jobs/{job_id}/pursuit/documents", response_model=ApplicationDocumentsResponse)
async def attach_document_ep(job_id: int, payload: DocumentWrite, session: SessionDep) -> dict:
    """Keep a CV or cover letter the person made as the role's draft of its
    kind, in place of the draft `replaces` names; a CV ticks the Tailor your
    CV step. A role holding a draft of the kind refuses a file that does not
    name it (409 `document-held`), and a copy that was sent is never replaced
    (409 `document-sent`)."""
    try:
        await attach_document(session, job_id, payload, now=datetime.now(UTC))
    except LookupError as err:
        code = ErrorCode.APPLICATION_NOT_FOUND if payload.replaces is None else ErrorCode.DOCUMENT_NOT_FOUND
        raise api_error(404, code, str(err)) from err
    except DocumentRefused as err:
        raise api_error(422, ErrorCode.DOCUMENT_REFUSED, str(err), reason=err.code) from err
    except DocumentHeld as err:
        raise api_error(409, ErrorCode.DOCUMENT_HELD, str(err)) from err
    except DocumentSent as err:
        raise api_error(409, ErrorCode.DOCUMENT_SENT, str(err)) from err
    await session.commit()
    return await _documents(session, job_id)


@router.get(
    "/api/jobs/{job_id}/pursuit/documents/{document_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file, as the person gave it."}},
)
async def read_document_ep(job_id: int, document_id: int, session: SessionDep) -> Response:
    """A draft or a copy that was sent, the bytes as the person gave them."""
    try:
        row, content = await read_document(session, job_id, document_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.DOCUMENT_NOT_FOUND, str(err)) from err
    return Response(
        content=content,
        media_type=row.media_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/api/jobs/{job_id}/pursuit/documents/{document_id}", response_model=ApplicationDocumentsResponse)
async def discard_draft_ep(job_id: int, document_id: int, session: SessionDep) -> dict:
    """Delete a draft and its file. A backup may keep a copy of the file. A document that was sent stays
    (409 `document-sent`)."""
    try:
        await discard_draft(session, job_id, document_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.DOCUMENT_NOT_FOUND, str(err)) from err
    except DocumentSent as err:
        raise api_error(409, ErrorCode.DOCUMENT_SENT, str(err)) from err
    await session.commit()
    return await _documents(session, job_id)


@router.put("/api/jobs/{job_id}/pursuit/documents/{document_id}/choice", response_model=ApplicationDraftChosen)
async def choose_draft_ep(job_id: int, document_id: int, payload: DraftChoice, session: SessionDep) -> dict:
    """The person chooses the draft their assistant made: it is the one to
    send, in place of the one `replaces` names, and the role's CV step is
    done. A role holding a chosen file it does not name refuses (409
    `document-held`), since the choice deletes that file. A draft chosen
    already stays so."""
    try:
        step = await choose_draft(session, job_id, document_id, replaces=payload.replaces)
    except LookupError as err:
        raise api_error(404, ErrorCode.DOCUMENT_NOT_FOUND, str(err)) from err
    except DocumentSent as err:
        raise api_error(409, ErrorCode.DOCUMENT_SENT, str(err)) from err
    except DocumentHeld as err:
        raise api_error(409, ErrorCode.DOCUMENT_HELD, str(err)) from err
    answer = {"step": None if step is None else public_step(step), **await _documents(session, job_id)}
    await session.commit()
    return answer


@router.delete("/api/jobs/{job_id}/pursuit/documents/{document_id}/choice", response_model=ApplicationDocumentsResponse)
async def unchoose_draft_ep(job_id: int, document_id: int, session: SessionDep) -> dict:
    """The person takes the choice back: the draft waits for them again. A
    newer draft that waits refuses it (409 `draft-held`)."""
    try:
        await unchoose_draft(session, job_id, document_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.DOCUMENT_NOT_FOUND, str(err)) from err
    except DocumentSent as err:
        raise api_error(409, ErrorCode.DOCUMENT_SENT, str(err)) from err
    except DraftHeld as err:
        raise api_error(409, ErrorCode.DRAFT_HELD, str(err)) from err
    await session.commit()
    return await _documents(session, job_id)


@router.post("/api/jobs/{job_id}/pursuit/submissions", response_model=ApplicationDocumentsResponse)
async def send_drafts_ep(job_id: int, session: SessionDep) -> dict:
    """The person marks the role's drafts sent with an application: they
    become the copies of a new submission, frozen as they are. A role with no
    draft is 409 `nothing-to-send`."""
    try:
        await send_drafts(session, job_id, now=datetime.now(UTC))
    except LookupError as err:
        raise api_error(404, ErrorCode.APPLICATION_NOT_FOUND, str(err)) from err
    except NothingToSend as err:
        raise api_error(409, ErrorCode.NOTHING_TO_SEND, str(err)) from err
    await session.commit()
    return await _documents(session, job_id)


@router.get("/api/jobs/{job_id}/pursuit/submissions/{submission_id}/posting", response_model=SentPostingResponse)
async def sent_posting_ep(job_id: int, submission_id: int, session: SessionDep) -> dict:
    """The posting as it read when this application was recorded as sent,
    whatever the employer changed since. A send that kept none says so."""
    try:
        posting = await sent_posting(session, job_id, submission_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.SUBMISSION_NOT_FOUND, str(err)) from err
    return {
        "kept": posting.send.kept, "title": posting.title,
        "description_text": posting.text, "description_sections": posting.sections,
    }


@router.delete("/api/jobs/{job_id}/pursuit/submissions/{submission_id}", response_model=ApplicationDocumentsResponse)
async def take_back_ep(job_id: int, submission_id: int, session: SessionDep) -> dict:
    """The person takes a send back: its copies are the role's drafts again.
    A role holding a newer draft of a kind it sent refuses (409 `draft-held`)."""
    try:
        await take_back(session, job_id, submission_id)
    except LookupError as err:
        raise api_error(404, ErrorCode.SUBMISSION_NOT_FOUND, str(err)) from err
    except DraftHeld as err:
        raise api_error(409, ErrorCode.DRAFT_HELD, str(err)) from err
    await session.commit()
    return await _documents(session, job_id)
