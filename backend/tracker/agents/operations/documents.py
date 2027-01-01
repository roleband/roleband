"""A role's CV and cover letter for an assistant: what went, and what it was made from.

`pursuits.documents` lists the role's drafts and each application it sent,
with the copies that went, and for each file the reading of the person's
background that stood when they kept it (`pursuit_documents.background_version`).
`pursuits.sent_posting` reads the posting as it read when one of those
applications was recorded as sent, which the job's own row no longer holds once
the employer edits it.
`pursuits.document_file` reads one file's bytes in parts; the CLI's
`--output` joins them into a file and checks them against the file's hash.

`pursuits.draft_cv` puts a CV the assistant made on the role, where it waits
for the person: they choose it on the dashboard, or discard it.

Those that carry a file, or what it was made from, are of the person's pursuit
and their background, so they need the two categories shared; the posting a
send kept is of the pursuit and of postings, and needs those two. Choosing,
replacing, sending and discarding stay the person's own acts on the dashboard.
The stored name and the folder of a file are never in an answer, and
`pursuits.draft_cv` answers no file name either: a write's receipt keeps its
answer, and would keep the name past the file.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import role_documents
from tracker.agents.activity import Changed, Said
from tracker.agents.operations.background import MAX_DOCUMENT_BODY_BYTES, StoredDocument
from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    EVERY_TIER,
    IDENTIFIER,
    EngineEffects,
    OperationDescriptor,
    Shape,
    ToolTier,
    json_size,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES, PostingSection, cut_at_word
from tracker.agents.operations.pursuits import VIA, pursuit_not_found
from tracker.agents.role_documents import PostingKept
from tracker.db.models import CandidateBackground, CandidateDocument, Job, Pursuit, PursuitDocument
from tracker.picks.background import MAX_DOCUMENT_BYTES
from tracker.schema import section_words


class DocumentEvidence(Shape):
    """The reading of the person's background a document was made from."""

    version: int
    source: Literal["document", "spoken", "minimal"] = Field(json_schema_extra=CODE)
    #: True once the person agreed to the reading.
    confirmed: bool
    saved_at: datetime
    #: When a newer reading took its place; null while it stands.
    superseded_at: datetime | None
    #: The file the reading was made from, when the person gave one and it is still kept.
    document: StoredDocument | None


class RoleDocument(Shape):
    id: int
    kind: Literal["cv", "letter"] = Field(json_schema_extra=CODE)
    filename: str = Field(json_schema_extra=CONTENT)
    media_type: str = Field(json_schema_extra=CODE)
    size_bytes: int = Field(ge=0)
    kept_at: datetime
    #: Null when no reading stood when the file was kept, when it was kept
    #: before readings were linked, or when the person removed their background.
    evidence: DocumentEvidence | None


class RoleSubmission(Shape):
    id: int
    sent_at: datetime
    #: What was kept of the posting as it read when the send was recorded, for
    #: pursuits.sent_posting: `kept`, `no_text` where only its title was known,
    #: or `not_kept`.
    posting: PostingKept = Field(json_schema_extra=CODE)
    #: The copies that went with this application, as they went.
    documents: list[RoleDocument]


class RoleDocuments(Shape):
    opportunity_id: int
    #: The files the person chose and has not sent yet, at most one of each kind.
    drafts: list[RoleDocument]
    #: The drafts an assistant made that the person has not chosen, at most
    #: one of each kind. None of them is ever sent.
    for_review: list[RoleDocument]
    #: Every application sent, the latest first.
    submissions: list[RoleSubmission]


class SentPostingInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the pursuit is about.")
    submission_id: int | None = Field(
        default=None, ge=1,
        description=(
            "The application sent, by its id in other_submissions, or under submissions in pursuits.documents. "
            "The role's first when left out."
        ),
    )
    tier: ToolTier = Field(default="small", description="The caller's tool tier, which bounds one part of the text.")
    description_from: int | None = Field(
        default=None, ge=0, description="Read the text from this character on, as continue_with gives it.",
    )


class OtherSubmission(Shape):
    """Another application sent for the same role, such as a letter marked as
    sent later. Its posting is read by naming its id as submission_id."""

    id: int
    sent_at: datetime
    posting: PostingKept = Field(json_schema_extra=CODE)


class SentPosting(Shape):
    """The posting as it read at sent_at, the moment the application was
    recorded as sent, which can be later than the day the person applied."""

    opportunity_id: int
    submission_id: int
    sent_at: datetime
    #: `not_kept`: the send was recorded with no copy of its posting, so how it
    #: read at `sent_at` is not known; the posting now may differ. `no_text`:
    #: only its title was known at `sent_at`.
    kept: PostingKept = Field(json_schema_extra=CODE)
    title: str | None = Field(json_schema_extra=CONTENT)
    #: The posting's text from `description_from`: whole when `continue_with`
    #: is empty and that is 0.
    description: str | None = Field(json_schema_extra=CONTENT)
    description_from: int = Field(ge=0)
    description_chars: int = Field(ge=0)
    #: The same text in its sections. They do not join from parts, so an
    #: answer with no room for all of them has none, and `omitted_sections`
    #: counts them.
    description_sections: list[PostingSection]
    omitted_sections: int = Field(ge=0)
    #: The role's other sends, the first one first.
    other_submissions: list[OtherSubmission]
    continue_with: list[NextAction] = Field(default_factory=list)


class DocumentsInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the pursuit is about.")


class DocumentFileInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the pursuit is about.")
    document_id: int = Field(ge=1, description="The document's id, as pursuits.documents gives it.")
    tier: ToolTier = Field(default="small", description="The caller's tool tier, which bounds one part of the file.")
    file_from: int | None = Field(
        default=None, ge=0, description="Read the file from this byte on, as continue_with gives it.",
    )
    file_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", json_schema_extra=IDENTIFIER,
        description="The manifest's sha256, as continue_with gives it, so parts of two files are never joined.",
    )

    @model_validator(mode="after")
    def _later_part_names_its_file(self) -> DocumentFileInput:
        if self.file_from and self.file_sha256 is None:
            raise ValueError("file_from past the start needs the file_sha256 continue_with gives")
        return self


class FileManifest(Shape):
    document_id: int
    kind: Literal["cv", "letter"] = Field(json_schema_extra=CODE)
    filename: str = Field(json_schema_extra=CONTENT)
    media_type: str = Field(json_schema_extra=CODE)
    size_bytes: int = Field(ge=0)
    #: SHA-256 of the whole file's bytes.
    sha256: str = Field(json_schema_extra=IDENTIFIER)


class DocumentFile(Shape):
    manifest: FileManifest
    #: The byte of the file this part starts at.
    offset: int = Field(ge=0)
    #: The file's bytes from `offset`, in base64: the whole file when
    #: `continue_with` is empty and the offset is 0.
    content_base64: str = Field(json_schema_extra=CONTENT)
    continue_with: list[NextAction] = Field(default_factory=list)


PURSUITS_DOCUMENTS = OperationDescriptor(
    id="pursuits.documents",
    summary=(
        "List a pursuit's CV and cover letter: the drafts, every application sent with the copies that went, "
        "and the reading of the person's background each file was made from."
    ),
    input=DocumentsInput,
    result=RoleDocuments,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    examples=({"opportunity_id": 4821},),
)

PURSUITS_SENT_POSTING = OperationDescriptor(
    id="pursuits.sent_posting",
    summary=(
        "Read the posting as it read on the day an application for it was recorded as sent, whatever the employer "
        "changed since: what to prepare an interview from. The role's first application, unless one is named."
    ),
    input=SentPostingInput,
    result=SentPosting,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "public_posting"),
    every_class_required=True,
    examples=({"opportunity_id": 4821},),
)

PURSUITS_DOCUMENT_FILE = OperationDescriptor(
    id="pursuits.document_file",
    summary="Read the bytes of one of a pursuit's CVs or cover letters, in parts, with the file's hash.",
    input=DocumentFileInput,
    result=DocumentFile,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    # The CLI's `--output` writes the whole file.
    client_effects=("file_write",),
    examples=({"opportunity_id": 4821, "document_id": 7},),
)



class DraftCvInput(Shape):
    opportunity_id: int = Field(ge=1, description="The opportunity the CV is for. It must be in the person's pipeline.")
    filename: str = Field(
        min_length=1, max_length=255, json_schema_extra=CONTENT,
        description="The file's name, with its extension, as the person would send it.",
    )
    content_base64: str = Field(
        min_length=1, max_length=MAX_DOCUMENT_BYTES * 4 // 3 + 8, description="The file's bytes, in base64.",
    )


class CvDrafted(Shape):
    opportunity_id: int
    #: The draft's id, as pursuits.documents lists it under `for_review`.
    document_id: int
    #: True when it took the place of an earlier draft the person had not chosen.
    replaced_draft: bool
    #: True when the role also holds a CV the person chose, which stays the one to send.
    chosen_cv_kept: bool


PURSUITS_DRAFT_CV = OperationDescriptor(
    id="pursuits.draft_cv",
    summary=(
        "Put a CV you made for a pursuit on the role, where it waits for the person to review it. It takes the "
        "place of your last draft and never of a CV the person chose. The command reads it with --file."
    ),
    input=DraftCvInput,
    result=CvDrafted,
    access="write",
    action_group="tracking_progress",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    client_effects=("file_read",),
    max_body_bytes=MAX_DOCUMENT_BODY_BYTES,
)

OPERATIONS: tuple[OperationDescriptor, ...] = (
    PURSUITS_DOCUMENTS, PURSUITS_SENT_POSTING, PURSUITS_DOCUMENT_FILE, PURSUITS_DRAFT_CV,
)


def _no_document(opportunity_id: int, document_id: int) -> OperationError:
    return OperationError(
        "not_found", "This pursuit has no document with this id. pursuits.documents lists them.",
        details={"opportunity_id": opportunity_id, "document_id": document_id},
        next_actions=[NextAction(operation=PURSUITS_DOCUMENTS.id, arguments={"opportunity_id": opportunity_id})],
    )


async def _evidence(session: AsyncSession, document_ids: list[int]) -> dict[int, DocumentEvidence]:
    """Each document's reading, keyed by document. The link is read in the
    same statement as the reading: removing the background clears the link,
    and numbering starts again at 1, so a version read apart from its link
    could name a later, unrelated reading."""
    if not document_ids:
        return {}
    rows = (await session.execute(
        select(PursuitDocument.id, CandidateBackground, CandidateDocument)
        .join(CandidateBackground, CandidateBackground.version == PursuitDocument.background_version)
        .outerjoin(CandidateDocument, and_(
            CandidateDocument.id == CandidateBackground.document_id, CandidateDocument.removed_at.is_(None),
        ))
        .where(PursuitDocument.id.in_(document_ids))
    )).all()
    evidence: dict[int, DocumentEvidence] = {}
    for document_id, reading, stored in rows:
        evidence[document_id] = DocumentEvidence(
            version=reading.version,
            source=reading.source,  # type: ignore[arg-type]
            confirmed=reading.confirmed_at is not None,
            saved_at=reading.created_at,
            superseded_at=reading.superseded_at,
            document=StoredDocument(
                id=stored.id, filename=stored.filename, media_type=stored.media_type,
                size_bytes=stored.size_bytes, added_at=stored.added_at,
            ) if stored is not None else None,
        )
    return evidence


async def documents_of(session: AsyncSession, opportunity_id: int) -> RoleDocuments:
    pursuit_id = await session.scalar(select(Pursuit.id).where(Pursuit.job_id == opportunity_id))
    if pursuit_id is None:
        raise pursuit_not_found(opportunity_id)
    listed = await role_documents.documents_of(session, pursuit_id, shape=lambda row: row)
    kept: list[PursuitDocument] = [
        *listed["drafts"], *listed["for_review"], *(row for sent in listed["submissions"] for row in sent["documents"]),
    ]
    evidence = await _evidence(session, [row.id for row in kept])

    def document(row: PursuitDocument) -> RoleDocument:
        return RoleDocument(
            id=row.id, kind=row.kind,  # type: ignore[arg-type]
            filename=row.filename, media_type=row.media_type, size_bytes=row.size_bytes, kept_at=row.attached_at,
            evidence=evidence.get(row.id),
        )

    return RoleDocuments(
        opportunity_id=opportunity_id,
        drafts=[document(draft) for draft in listed["drafts"]],
        for_review=[document(draft) for draft in listed["for_review"]],
        submissions=[
            RoleSubmission(
                id=sent["id"], sent_at=sent["sent_at"], posting=sent["posting"],
                documents=[document(d) for d in sent["documents"]],
            )
            for sent in listed["submissions"]
        ],
    )


async def sent_posting(session: AsyncSession, params: SentPostingInput) -> SentPosting:
    """The posting an application kept, whole with its sections when that fits
    the tier's budget, else its text alone, in parts that join into the whole
    when it does not fit either. Every part names its application, so another
    send never answers for the rest of this one's."""
    if await session.scalar(select(Pursuit.id).where(Pursuit.job_id == params.opportunity_id)) is None:
        raise pursuit_not_found(params.opportunity_id)
    try:
        sent = await role_documents.sent_posting(session, params.opportunity_id, params.submission_id)
    except LookupError:
        raise OperationError(
            "not_found",
            "This pursuit has no such application: one is kept only when a CV or cover letter on the role was sent "
            "with it. opportunities.get reads the posting as it is now.",
            details={"opportunity_id": params.opportunity_id, "submission_id": params.submission_id},
        ) from None
    text = sent.text or ""
    start = params.description_from or 0
    if start > len(text):
        raise OperationError(
            "invalid_input", "description_from is past the end of the text.",
            details={"field": "description_from", "reason": "past_end", "description_chars": len(text)},
        )
    budget = DETAIL_BUDGET_BYTES[params.tier]
    whole = SentPosting(
        opportunity_id=params.opportunity_id, submission_id=sent.send.submission_id, sent_at=sent.send.sent_at,
        kept=sent.send.kept, title=sent.title, description=sent.text, description_from=0, description_chars=len(text),
        description_sections=[PostingSection.model_validate(one) for one in section_words(sent.sections)],
        omitted_sections=0,
        other_submissions=[
            OtherSubmission(id=one.submission_id, sent_at=one.sent_at, posting=one.kept) for one in sent.others
        ],
    )
    if not start and json_size(whole.model_dump(mode="json")) <= budget:
        return whole
    shell = whole.model_copy(update={
        "description": "", "description_from": start, "description_sections": [],
        "omitted_sections": len(whole.description_sections),
        "continue_with": [_rest_of_posting(params, sent.send.submission_id, start=len(text))],
    })
    kept = cut_at_word(text[start:], budget - json_size(shell.model_dump(mode="json")))
    end = start + len(kept)
    answer = shell.model_copy(update={
        "description": kept,
        "continue_with": [_rest_of_posting(params, sent.send.submission_id, start=end)] if end < len(text) else [],
    })
    # Only the text is cut: what stands beside it may pass the budget alone.
    if end == start < len(text) or json_size(answer.model_dump(mode="json")) > budget:
        raise OperationError(
            "invalid_input", "This posting does not fit the tier's budget, even without its text.",
            details={"field": "tier", "reason": "over_budget", "budget_bytes": budget},
        )
    return answer


def _rest_of_posting(params: SentPostingInput, submission_id: int, *, start: int) -> NextAction:
    return NextAction(operation=PURSUITS_SENT_POSTING.id, arguments={
        "opportunity_id": params.opportunity_id, "submission_id": submission_id, "tier": params.tier,
        "description_from": start,
    })


async def document_file(
    session: AsyncSession, params: DocumentFileInput, *, directory: Path | None = None,
) -> DocumentFile:
    """The part of the document's bytes from `file_from` that fits the tier's
    budget, with the call that reads the next one. A part holds at least one
    byte of a file that has any."""
    try:
        row = await role_documents.document_on(session, params.opportunity_id, params.document_id)
    except LookupError:
        raise _no_document(params.opportunity_id, params.document_id) from None
    if params.file_sha256 is not None and params.file_sha256 != row.sha256:
        raise OperationError(
            "revision_conflict",
            "The document is not the file its earlier parts came from. Read it again from the start.",
            details={"expected_sha256": params.file_sha256, "current_sha256": row.sha256},
            next_actions=[NextAction(operation=PURSUITS_DOCUMENT_FILE.id, arguments={
                "opportunity_id": params.opportunity_id, "document_id": params.document_id, "tier": params.tier,
            })],
        )
    manifest = FileManifest(
        document_id=row.id, kind=row.kind,  # type: ignore[arg-type]
        filename=row.filename, media_type=row.media_type, size_bytes=row.size_bytes, sha256=row.sha256,
    )
    start = min(params.file_from or 0, row.size_bytes)
    shell = DocumentFile(manifest=manifest, offset=start, content_base64="", continue_with=[
        _next_part(params, manifest, start=row.size_bytes)
    ])
    room = DETAIL_BUDGET_BYTES[params.tier] - json_size(shell.model_dump(mode="json"))
    # Four base64 characters carry three bytes; no part reads past the size kept.
    length = min(max(3, room // 4 * 3), row.size_bytes - start)
    path = role_documents.stored_file(directory or role_documents.role_documents_dir(), row.stored_name)
    try:
        with path.open("rb") as handle:
            handle.seek(start)
            content = handle.read(length)
    except FileNotFoundError:
        raise _no_document(params.opportunity_id, params.document_id) from None
    end = start + len(content)
    if len(content) < length:
        # The file on disk is shorter than the one kept: a next part would
        # name the same offset for ever.
        raise OperationError(
            "internal_error", "The document's file is not the size it was kept at, so it cannot be read whole.",
            details={"opportunity_id": params.opportunity_id, "document_id": params.document_id},
        )
    rest = [] if end >= row.size_bytes else [_next_part(params, manifest, start=end)]
    return DocumentFile(
        manifest=manifest, offset=start, content_base64=base64.b64encode(content).decode("ascii"), continue_with=rest,
    )


def _next_part(params: DocumentFileInput, manifest: FileManifest, *, start: int) -> NextAction:
    return NextAction(operation=PURSUITS_DOCUMENT_FILE.id, arguments={
        "opportunity_id": params.opportunity_id, "document_id": params.document_id, "tier": params.tier,
        "file_from": start, "file_sha256": manifest.sha256,
    })


async def draft_cv(session: AsyncSession, params: DraftCvInput, *, directory: Path | None = None) -> CvDrafted:
    try:
        content = base64.b64decode(params.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise OperationError(
            "invalid_input", "content_base64 is not base64.", details={"field": "content_base64"},
        ) from None
    try:
        drafted = await role_documents.draft_cv(
            session, params.opportunity_id, filename=params.filename, content=content, now=datetime.now(UTC),
            via=VIA, directory=directory,
        )
    except role_documents.DocumentRefused as refused:
        raise OperationError(
            "invalid_input", str(refused),
            details={
                "field": "filename" if refused.code == "unsupported_type" else "content_base64", "reason": refused.code,
            },
        ) from None
    except LookupError:
        raise OperationError(
            "not_found",
            "This opportunity has no pursuit, or the person took it out of their pipeline. Give them the file, and "
            "save the opportunity with pursuits.save only when they want it there.",
            details={"opportunity_id": params.opportunity_id},
        ) from None
    return CvDrafted(
        opportunity_id=params.opportunity_id, document_id=drafted.document.id,
        replaced_draft=drafted.replaced_draft, chosen_cv_kept=drafted.chosen_cv_kept,
    )


@dataclass(frozen=True)
class CvActivity:
    """What an assistant's work on a CV lists on the Activity screen: `did`, and
    the role it is for, never the file's name, which can carry the person's own,
    nor a word of its notes. The row names the role's posting only while the
    person shares postings."""

    opportunity_id: int
    postings: bool
    topic: Literal["pursuit.cv_drafted", "pursuit.cv_noted"]
    did: str

    async def before(self, session: AsyncSession) -> dict[str, str] | None:
        job = await session.get(Job, self.opportunity_id)
        return {"title": job.title, "company": job.company} if job is not None and self.postings else None

    def entry(self, before: Any, result: BaseModel) -> Changed:
        facts: dict[str, Any] = {**(before or {}), "opportunity_id": self.opportunity_id}
        at = f" for {facts['title']} at {facts['company']}" if before else ""
        return Changed(Said(self.topic, f"{self.did}{at}", facts))
