"""A role's CV and cover letter for an assistant: what went, and what it was made from.

`pursuits.documents` lists the role's drafts and each application it sent,
with the copies that went, and for each file the reading of the person's
background that stood when they kept it (`pursuit_documents.background_version`).
`pursuits.document_file` reads one file's bytes in parts; the CLI's
`--output` joins them into a file and checks them against the file's hash.

`pursuits.draft_cv` puts a CV the assistant made on the role, where it waits
for the person: they choose it on the dashboard, or discard it.

All three carry the person's pursuit and their background, so all need the two
categories shared. Choosing, replacing, sending and discarding stay the
person's own acts on the dashboard. The stored name and the folder of a file
are never in an answer, and `pursuits.draft_cv` answers no file name either: a
write's receipt keeps its answer, and would keep the name past the file.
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
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES
from tracker.agents.operations.pursuits import VIA
from tracker.db.models import CandidateBackground, CandidateDocument, Job, Pursuit, PursuitDocument
from tracker.picks.background import MAX_DOCUMENT_BYTES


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

OPERATIONS: tuple[OperationDescriptor, ...] = (PURSUITS_DOCUMENTS, PURSUITS_DOCUMENT_FILE, PURSUITS_DRAFT_CV)


def _no_pursuit(opportunity_id: int) -> OperationError:
    return OperationError(
        "not_found", "There is no pursuit for this opportunity.", details={"opportunity_id": opportunity_id},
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
        raise _no_pursuit(opportunity_id)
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
            RoleSubmission(id=sent["id"], sent_at=sent["sent_at"], documents=[document(d) for d in sent["documents"]])
            for sent in listed["submissions"]
        ],
    )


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
        row, replaced = await role_documents.draft_cv(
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
    chosen = await session.scalar(
        select(PursuitDocument.id).where(
            PursuitDocument.pursuit_id == row.pursuit_id, PursuitDocument.kind == row.kind,
            PursuitDocument.submission_id.is_(None), PursuitDocument.awaiting_review.is_(False),
        )
    )
    return CvDrafted(
        opportunity_id=params.opportunity_id, document_id=row.id, replaced_draft=replaced, chosen_cv_kept=chosen is not None,
    )


@dataclass(frozen=True)
class CvDraftActivity:
    """What a drafted CV lists on the Activity screen: the role it is for,
    never the file's name, which can carry the person's own. The row names the
    role's posting only while the person shares postings."""

    opportunity_id: int
    postings: bool

    async def before(self, session: AsyncSession) -> dict[str, str] | None:
        job = await session.get(Job, self.opportunity_id)
        return {"title": job.title, "company": job.company} if job is not None and self.postings else None

    def entry(self, before: Any, result: BaseModel) -> Changed:
        if not isinstance(result, CvDrafted):
            raise TypeError(f"a drafted CV answers CvDrafted, not {type(result).__name__}")
        facts: dict[str, Any] = {**(before or {}), "opportunity_id": self.opportunity_id}
        at = f" for {facts['title']} at {facts['company']}" if before else ""
        return Changed(Said("pursuit.cv_drafted", f"Drafted your CV{at}", facts))
