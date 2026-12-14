"""A role's CV and cover letter for an assistant: what went, and what it was made from.

`pursuits.documents` lists the role's drafts and each application it sent,
with the copies that went, and for each file the reading of the person's
background that stood when they kept it (`pursuit_documents.background_version`).
`pursuits.document_file` reads one file's bytes in parts; the CLI's
`--output` joins them into a file and checks them against the file's hash.

Both read the person's pursuit and their background, so both need the two
categories shared. Neither changes a document: keeping, replacing, sending
and discarding stay the person's own acts on the dashboard. The stored name
and the folder of a file are never in an answer.
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic.config import JsonDict
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import role_documents
from tracker.agents.operations.background import StoredDocument
from tracker.agents.operations.descriptor import EngineEffects, OperationDescriptor, Shape, ToolTier
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES
from tracker.db.models import CandidateBackground, CandidateDocument, Pursuit, PursuitDocument

_CODE: JsonDict = {"x-text": "code"}
_CONTENT: JsonDict = {"x-text": "content"}
_IDENTIFIER: JsonDict = {"x-text": "identifier"}
_EVERY_TIER: tuple[ToolTier, ...] = ("small", "standard", "full")


class DocumentEvidence(Shape):
    """The reading of the person's background a document was made from."""

    version: int
    source: Literal["document", "spoken", "minimal"] = Field(json_schema_extra=_CODE)
    #: True once the person agreed to the reading.
    confirmed: bool
    saved_at: datetime
    #: When a newer reading took its place; null while it stands.
    superseded_at: datetime | None
    #: The file the reading was made from, when the person gave one and it is still kept.
    document: StoredDocument | None


class RoleDocument(Shape):
    id: int
    kind: Literal["cv", "letter"] = Field(json_schema_extra=_CODE)
    filename: str = Field(json_schema_extra=_CONTENT)
    media_type: str = Field(json_schema_extra=_CODE)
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
    #: The files not sent yet, at most one of each kind.
    drafts: list[RoleDocument]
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
        default=None, pattern=r"^[0-9a-f]{64}$", json_schema_extra=_IDENTIFIER,
        description="The manifest's sha256, as continue_with gives it, so parts of two files are never joined.",
    )

    @model_validator(mode="after")
    def _later_part_names_its_file(self) -> DocumentFileInput:
        if self.file_from and self.file_sha256 is None:
            raise ValueError("file_from past the start needs the file_sha256 continue_with gives")
        return self


class FileManifest(Shape):
    document_id: int
    kind: Literal["cv", "letter"] = Field(json_schema_extra=_CODE)
    filename: str = Field(json_schema_extra=_CONTENT)
    media_type: str = Field(json_schema_extra=_CODE)
    size_bytes: int = Field(ge=0)
    #: SHA-256 of the whole file's bytes.
    sha256: str = Field(json_schema_extra=_IDENTIFIER)


class DocumentFile(Shape):
    manifest: FileManifest
    #: The byte of the file this part starts at.
    offset: int = Field(ge=0)
    #: The file's bytes from `offset`, in base64: the whole file when
    #: `continue_with` is empty and the offset is 0.
    content_base64: str = Field(json_schema_extra=_CONTENT)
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
    tool_tiers=_EVERY_TIER,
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
    tool_tiers=_EVERY_TIER,
    data_classes=("private_pursuit", "candidate"),
    every_class_required=True,
    # The CLI's `--output` writes the whole file.
    client_effects=("file_write",),
    examples=({"opportunity_id": 4821, "document_id": 7},),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (PURSUITS_DOCUMENTS, PURSUITS_DOCUMENT_FILE)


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
    kept: list[PursuitDocument] = [*listed["drafts"], *(row for sent in listed["submissions"] for row in sent["documents"])]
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
    room = DETAIL_BUDGET_BYTES[params.tier] - _size(shell.model_dump(mode="json"))
    # Four base64 characters carry three bytes; no part reads past the size kept.
    length = min(max(3, room // 4 * 3), row.size_bytes - start)
    path = (directory or role_documents.role_documents_dir()) / row.stored_name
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


def _size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"))
