"""Response contracts for the application pipeline's routes.

`GET /api/applications`, `GET /api/applications/{job_id}`, its activity, and the
comment, interview and next-step writes under `/api/jobs/{job_id}/pursuit/`. An
application is keyed by its job id: a star with no pursuit row is a card at
Considering whose `pursuit_id` is null.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from tracker.agents.cv_notes import Quotes, Standing
from tracker.agents.pursuits import DocumentAction, DocumentKind, StepAction, StepKind
from tracker.agents.role_documents import PostingKept
from tracker.api.schemas.base import Built
from tracker.api.schemas.jobs import DescriptionSection, PursuitStage
from tracker.api.schemas.text_class import text

InterviewFormat = Literal["video", "phone", "onsite"]
InterviewOutcome = Literal["passed", "not_passed", "cancelled"]
Actor = Literal["user", "agent"]


class ApplicationCardInterview(Built):
    """A round as the card names it."""

    id: int
    #: Its place among the application's rounds, 1 for the first.
    position: int
    #: The name a calendar knows the round by, kept for as long as it exists.
    calendar_uid: str = Field(json_schema_extra=text("identifier"))
    label: str = Field(json_schema_extra=text("content"))
    #: None for a round whose date is not known yet.
    scheduled_at: datetime | None
    all_day: bool
    format: InterviewFormat | None
    #: Where the round is held: a call's address, as the person entered it.
    link: str | None = Field(json_schema_extra=text("identifier"))


class ApplicationStep(Built):
    """One next step the person owes."""

    id: int
    text: str = Field(json_schema_extra=text("content"))
    #: `tailor_cv` for the step a role is given when it first reaches
    #: Researching, and `review_cv` for the same step while a CV their
    #: assistant made waits for them, which the dashboard words in the
    #: person's language; null for the person's own steps.
    kind: StepKind | None
    #: The day it is due by; none for a step with no day.
    due: datetime | None
    created_at: datetime
    #: When it was ticked done; none while it is open.
    done_at: datetime | None


class ApplicationMovedTo(Built):
    """The open posting a role continues as on its company's new careers page."""

    job_id: int
    #: False when only the title says it is the same role.
    certain: bool


class ApplicationCard(Built):
    """One application as the board shows it."""

    job_id: int
    pursuit_id: int | None
    stage: PursuitStage
    #: 5 Urgent, 4 High, 3 Medium, 2 Low, 1 No priority.
    priority: int
    #: False until a priority is chosen: the role reads as having none, whatever
    #: the stored number.
    priority_set: bool
    #: False for a role moved past Considering whose star was later taken away.
    starred: bool
    company: str = Field(json_schema_extra=text("code"))
    title: str = Field(json_schema_extra=text("content"))
    level_band: str | None = Field(json_schema_extra=text("code"))
    posting_status: str = Field(json_schema_extra=text("code"))
    #: The currency of the pay band the posting states; null when it states none.
    pay_currency: str | None = Field(json_schema_extra=text("code"))
    #: The posting's company is tracked and not followed: nothing checks it
    #: any more, so `posting_status` is only as current as its last sighting.
    company_unfollowed: bool
    #: Where the role is listed now, after its company moved its careers page.
    #: Null when it did not move, or nothing like it is on the new page.
    moved_to: ApplicationMovedTo | None
    #: The first of `steps`, for a reader that shows one step.
    next_action: str | None = Field(json_schema_extra=text("content"))
    next_action_due: datetime | None
    #: Every open next step, soonest first; steps with no day last, in the order added.
    steps: list[ApplicationStep]
    #: The id of the CV that waits for the person's review, which their tick of
    #: Review your CV names; null when none waits.
    cv_to_review: int | None
    #: The soonest dated round with no outcome, until twelve hours after it
    #: began.
    next_interview: ApplicationCardInterview | None
    #: The latest round that has taken place with no outcome given: a timed
    #: round once it began, an all-day round once its day is over. In the
    #: hours after it began it is also `next_interview`.
    awaiting_outcome: ApplicationCardInterview | None
    #: The first round in the sequence with no date yet and no outcome.
    unscheduled_round: ApplicationCardInterview | None
    comment_count: int
    #: When the application entered its current stage.
    stage_since: datetime | None
    #: Anything done to the application, the person's own edits included.
    last_activity_at: datetime | None
    #: The latest contact with the company: a move to a stage, an application
    #: sent, a comment, a step done, or a round added, held or given its outcome.
    #: Null for a saved role with no record behind it.
    last_contact_at: datetime | None
    #: For an ended application, the stage it ended from.
    ended_at_stage: PursuitStage | None


class ApplicationBoardResponse(Built):
    """`GET /api/applications`: every application, in no particular order."""

    applications: list[ApplicationCard]


class ApplicationInterview(Built):
    id: int
    #: Its place among the application's rounds, 1 for the first. A new date
    #: never changes it; the rounds after a removed one close up.
    position: int
    label: str = Field(json_schema_extra=text("content"))
    #: None for a round whose date is not known yet; such a round is never
    #: all-day.
    scheduled_at: datetime | None
    all_day: bool
    format: InterviewFormat | None
    link: str | None = Field(json_schema_extra=text("identifier"))
    outcome: InterviewOutcome | None
    #: What the person prepared, and how the round went.
    notes: str | None = Field(json_schema_extra=text("content"))
    #: The preparation checklist's keys ticked for this round: `skill:<slug>`,
    #: `pay`, `company`.
    prepared: list[str] = Field(json_schema_extra=text("code"))
    #: The name a calendar knows the round by, kept for as long as it exists.
    calendar_uid: str = Field(json_schema_extra=text("identifier"))
    created_at: datetime
    updated_at: datetime


class StageReached(Built):
    stage: PursuitStage
    #: The latest time the application entered this stage.
    at: datetime


class ApplicationDocument(Built):
    """A CV or cover letter the person keeps with a role. The file itself is
    read from `GET /api/jobs/{job_id}/pursuit/documents/{id}`."""

    id: int
    kind: DocumentKind
    #: The file's name as the person gave it.
    filename: str = Field(json_schema_extra=text("content"))
    media_type: str = Field(json_schema_extra=text("code"))
    size_bytes: int
    attached_at: datetime


class ApplicationSubmission(Built):
    """One application the person sent for the role, and the copies that
    went with it, the CV first. They never change. `posting` says what was
    kept of the posting as it read at `sent_at`, which
    `GET /api/jobs/{job_id}/pursuit/submissions/{id}/posting` answers."""

    id: int
    sent_at: datetime
    posting: PostingKept = Field(json_schema_extra=text("code"))
    documents: list[ApplicationDocument]


class SentPostingResponse(Built):
    """`GET /api/jobs/{job_id}/pursuit/submissions/{submission_id}/posting`: the
    posting as it read when the application was recorded as sent. `no_text` has
    its title alone, since its text had not been read; `not_kept` has nothing."""

    kept: PostingKept = Field(json_schema_extra=text("code"))
    title: str | None = Field(json_schema_extra=text("content"))
    description_text: str | None = Field(json_schema_extra=text("content"))
    description_sections: list[DescriptionSection]


class ApplicationDocuments(Built):
    """The role's drafts, the next to send, the CV first; those the person's
    assistant made that wait for them, never sent until chosen; and every
    application it sent, the latest first."""

    drafts: list[ApplicationDocument]
    for_review: list[ApplicationDocument]
    submissions: list[ApplicationSubmission]


class CvNoteQuestion(Built):
    """What only the person can settle, as their assistant asked it."""

    question: str = Field(json_schema_extra=text("content"))
    why: str = Field(json_schema_extra=text("content"))


class CvNoteLine(Built):
    """A line of the CV, as the file has it."""

    #: The employer or section it stands under.
    place: str = Field(json_schema_extra=text("content"))
    #: 1 for the first; null when the file has no pages or was not read.
    page: int | None
    text: str = Field(json_schema_extra=text("content"))


class CvNotePoint(Built):
    """One thing the posting asks, in its words, and how it stands in the CV."""

    asks: str = Field(json_schema_extra=text("content"))
    standing: Standing = Field(json_schema_extra=text("code"))
    lines: list[CvNoteLine]
    note: str = Field(json_schema_extra=text("content"))


class ApplicationCvNotes(Built):
    """What the person's assistant noted while it made the role's CV."""

    revision: int
    saved_at: datetime
    #: The CV the points and the score are about; null before a draft, or when it is gone.
    document_id: int | None
    #: The draft they are about gave its place to one nobody has read yet.
    of_earlier_draft: bool
    #: `not_checked` when the CV's words could not be read to find its lines.
    quotes: Quotes = Field(json_schema_extra=text("code"))
    open: list[CvNoteQuestion]
    points: list[CvNotePoint]
    #: How well that CV shows what the posting asks, 0 to 100 in fives, and the
    #: same reader's score of the CV the person had before; null when not given.
    score: int | None
    usual_score: int | None


class ProposalFields(Built):
    """What a proposal asks for: a new round's fields (`round_add`), or a
    round's new date (`round_date`); none for a cancellation."""

    label: str | None = Field(default=None, json_schema_extra=text("content"))
    scheduled_at: datetime | None = None
    all_day: bool = False
    format: InterviewFormat | None = None
    link: str | None = Field(default=None, json_schema_extra=text("identifier"))


class ProposalAcceptWrite(Built):
    """The proposal's fields as the person was shown them: a proposal that
    changed since is not accepted."""

    fields: ProposalFields


class ApplicationProposal(Built):
    """A change to the role's rounds that the person's assistant read in a
    recruiter's mail, or that an invite in their calendar names, waiting for
    the person's answer."""

    id: int
    kind: Literal["round_add", "round_date", "round_cancel"]
    #: The round a `round_date` or a `round_cancel` is about.
    interview_id: int | None
    fields: ProposalFields
    #: What the message or the invite says, in its proposer's words.
    reason: str | None = Field(json_schema_extra=text("content"))
    actor: Literal["agent", "calendar"]
    source: Literal["mail", "calendar"]
    status: Literal["pending", "accepted", "dismissed", "withdrawn"]
    created_at: datetime
    resolved_at: datetime | None


class ApplicationDetailResponse(Built):
    """`GET /api/applications/{job_id}`: interviews in their sequence, stages in the
    order reached, the steps ticked done, the latest done first, the CV
    and cover letter kept with the role, and the proposals waiting for an
    answer, the oldest first."""

    application: ApplicationCard
    interviews: list[ApplicationInterview]
    proposals: list[ApplicationProposal]
    stages_reached: list[StageReached]
    done_steps: list[ApplicationStep]
    documents: ApplicationDocuments
    #: Null until an assistant saves some.
    cv_notes: ApplicationCvNotes | None


class ApplicationProposalResponse(Built):
    """An answered proposal, and the round accepting it added or changed."""

    proposal: ApplicationProposal
    interview: ApplicationInterview | None = None


class ApplicationStepUpdated(Built):
    """A changed step, and the role's documents as they now stand: ticking Review
    your CV chooses the draft that waits, and opening it again takes that back."""

    step: ApplicationStep
    documents: ApplicationDocuments


class ApplicationDocumentsResponse(Built):
    """A write to the role's documents answers them all as they now stand."""

    documents: ApplicationDocuments


class ApplicationDraftChosen(ApplicationDocumentsResponse):
    """The role's documents once a draft is chosen, and the CV step the choice
    finished: null where it finished none."""

    step: ApplicationStep | None


class ApplicationComment(Built):
    kind: Literal["comment"] = "comment"
    id: int
    created_at: datetime
    actor: Actor
    source: str = Field(json_schema_extra=text("code"))
    body: str = Field(json_schema_extra=text("content"))
    edited_at: datetime | None


class EventStep(Built):
    id: int
    action: StepAction
    #: The step's words and day after the write; before it, for a removed step.
    text: str = Field(json_schema_extra=text("content"))
    #: As `ApplicationStep.kind`.
    kind: StepKind | None
    due: datetime | None


class EventDocument(Built):
    kind: DocumentKind
    action: DocumentAction
    #: The file's name when the change was made.
    filename: str = Field(json_schema_extra=text("content"))


class EventRound(Built):
    """A round a write added, re-dated or cancelled, from a proposal the person
    accepted or from their calendar, as it stood after the write."""

    id: int
    action: Literal["added", "dated", "cancelled"]
    label: str = Field(json_schema_extra=text("content"))
    scheduled_at: datetime | None
    all_day: bool


class ApplicationEvent(Built):
    kind: Literal["event"] = "event"
    id: int
    created_at: datetime
    actor: Actor
    source: str = Field(json_schema_extra=text("code"))
    event_type: str = Field(json_schema_extra=text("code"))
    from_stage: PursuitStage | None
    to_stage: PursuitStage
    #: The fields this write changed, by name; `steps` when it wrote a next step,
    #: `documents` when it changed the role's CV or cover letter.
    changed: list[str]
    #: The next step this write added, changed, ticked, opened again or removed.
    step: EventStep | None = None
    #: The changes this write made to the role's CV and cover letter: a draft
    #: kept or put in another's place, sent (by the person, or by their move
    #: that applied), the send taken back, or a draft discarded.
    documents: list[EventDocument] = Field(default_factory=list)
    #: The round this write added, re-dated or cancelled; `source` says
    #: whether a recruiter's mail or the person's calendar told it.
    interview: EventRound | None = None


ActivityItem = Annotated[ApplicationComment | ApplicationEvent, Field(discriminator="kind")]


class ApplicationActivityResponse(Built):
    """`GET /api/applications/{job_id}/activity`: newest first. Pass the
    number of items already read as `offset` for the page after it."""

    items: list[ActivityItem]


class NotesVersion(Built):
    """The notes as one writing session left them."""

    #: The session's last save.
    at: datetime
    actor: Actor
    text: str = Field(json_schema_extra=text("content"))


class NotesVersionsResponse(Built):
    """`GET /api/applications/{job_id}/notes/versions`: the notes' earlier
    versions, newest first; the notes as they are now are not among them."""

    versions: list[NotesVersion]


class ApplicationCommentResponse(Built):
    comment: ApplicationComment


class ApplicationInterviewResponse(Built):
    interview: ApplicationInterview


class ApplicationStepResponse(Built):
    step: ApplicationStep


class ApplicationDeleted(Built):
    id: int
    deleted: bool


class CalendarInterview(Built):
    kind: Literal["interview"] = "interview"
    job_id: int
    at: datetime
    interview_id: int
    label: str = Field(json_schema_extra=text("content"))
    all_day: bool
    format: InterviewFormat | None
    link: str | None = Field(json_schema_extra=text("identifier"))
    outcome: InterviewOutcome | None


class CalendarStep(Built):
    kind: Literal["step"] = "step"
    job_id: int
    step_id: int
    #: The day the step is due by.
    at: datetime
    step: str = Field(json_schema_extra=text("content"))
    #: As `ApplicationStep.kind`.
    step_kind: StepKind | None


CalendarItem = Annotated[CalendarInterview | CalendarStep, Field(discriminator="kind")]


class ApplicationCalendarResponse(Built):
    """`GET /api/applications/calendar`: every interview and dated next step in
    the span, soonest first. A cancelled interview and an ended application's
    step are left out; an item names its application by job id."""

    items: list[CalendarItem]
