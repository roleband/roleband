"""The person's background for an assistant: the reading, and the file behind it.

Setup begins by learning who the person is. The assistant reads their CV, or
listens, builds a reading (`tracker/picks/background.py`) and saves it with
`background.set`; `confirmed` is true only once the person agreed to it in the
chat. `background.add_document` keeps the original file the person gave: the
client reads it from disk (`--file`) and the engine stores its bytes without
parsing them. `background.document_file` reads those bytes back in parts, so a
CV is made from the file itself and the person is not asked for it twice; the
CLI's `--output` joins them into a file.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents.activity import Changed, Said
from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    EVERY_TIER,
    EngineEffects,
    NoInput,
    OperationDescriptor,
    Shape,
    ToolTier,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.operations.file_parts import (
    FilePart,
    FilePartInput,
    StoredFileManifest,
    read_part,
)
from tracker.db.models import CandidateBackground, CandidateDocument
from tracker.picks import background as store
from tracker.picks.background import MAX_DOCUMENT_BYTES, DocumentError, Reading

_TIERS: tuple[ToolTier, ...] = ("standard", "full")
#: The most a document's request may weigh: its bytes in base64, and its name.
MAX_DOCUMENT_BODY_BYTES = MAX_DOCUMENT_BYTES * 4 // 3 + 64 * 1024


class StoredDocument(Shape):
    id: int
    filename: str = Field(json_schema_extra=CONTENT)
    media_type: str = Field(json_schema_extra=CODE)
    size_bytes: int = Field(ge=0)
    added_at: datetime


class BackgroundView(Shape):
    #: False when no reading was ever saved; every other field is then null.
    saved: bool
    version: int | None = None
    #: True once the person agreed to the reading.
    confirmed: bool = False
    source: Literal["document", "spoken", "minimal"] | None = Field(default=None, json_schema_extra=CODE)
    document: StoredDocument | None = None
    #: The reading, as `background.set` takes it.
    reading: dict[str, Any] | None = None
    saved_at: datetime | None = None


class BackgroundSetInput(Shape):
    reading: Reading = Field(description="What you read of the person's background.")
    source: Literal["document", "spoken", "minimal"] = Field(
        description="document (read from a file), spoken (the person described it), minimal (three facts only).",
    )
    document_id: int | None = Field(default=None, ge=1, description="The stored file the reading came from.")
    confirmed: bool = Field(
        default=False, description="True only after the person agreed to this reading in the chat.",
    )


class AddDocumentInput(Shape):
    filename: str = Field(min_length=1, max_length=255, description="The file's name, with its extension.")
    content_base64: str = Field(
        min_length=1, max_length=MAX_DOCUMENT_BYTES * 4 // 3 + 8, description="The file's bytes, in base64.",
    )


class DocumentAdded(Shape):
    document: StoredDocument
    #: False when these bytes were already stored: the answer is that document.
    stored: bool


class BackgroundFileInput(FilePartInput):
    document_id: int | None = Field(
        default=None, ge=1,
        description="The stored file's id, as background.get gives it. Left out, the file named by the newest "
        "reading that names one still held, or the last file stored when none does.",
    )


class BackgroundFileManifest(StoredFileManifest):
    #: When the person first gave the file; the same file given again keeps this date.
    added_at: datetime


class BackgroundFile(FilePart):
    manifest: BackgroundFileManifest


BACKGROUND_GET = OperationDescriptor(
    id="background.get",
    summary="Read the newest reading of the person's background, and whether they confirmed it.",
    input=NoInput,
    result=BackgroundView,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
)

BACKGROUND_SET = OperationDescriptor(
    id="background.set",
    summary=(
        "Save a reading of the person's background as a new version. Set confirmed only after the person "
        "agreed to it."
    ),
    input=BackgroundSetInput,
    result=BackgroundView,
    access="write",
    action_group="tuning_radar",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
    examples=(
        {"reading": {"current": {"title": "Senior Product Manager", "employer": "Acme"}, "years": 9,
                     "strengths": ["Platform products", "Pricing"]},
         "source": "spoken", "confirmed": True},
    ),
)

BACKGROUND_ADD_DOCUMENT = OperationDescriptor(
    id="background.add_document",
    summary=(
        "Store the file the person gave about themselves (a CV), as it is. The command reads it with "
        "--file; the engine never parses it."
    ),
    input=AddDocumentInput,
    result=DocumentAdded,
    access="write",
    action_group="tuning_radar",
    idempotency="required_key",
    engine_effects=EngineEffects(state_write=True),
    tool_tiers=_TIERS,
    data_classes=("candidate",),
    client_effects=("file_read",),
    max_body_bytes=MAX_DOCUMENT_BODY_BYTES,
)

BACKGROUND_DOCUMENT_FILE = OperationDescriptor(
    id="background.document_file",
    summary="Read back the bytes of the file the person gave about themselves (a CV), in parts, with the file's hash.",
    input=BackgroundFileInput,
    result=BackgroundFile,
    access="read",
    idempotency="read",
    engine_effects=EngineEffects(),
    tool_tiers=EVERY_TIER,
    data_classes=("candidate",),
    # The CLI's `--output` writes the whole file.
    client_effects=("file_write",),
    examples=({}, {"document_id": 12}),
)

OPERATIONS: tuple[OperationDescriptor, ...] = (
    BACKGROUND_GET, BACKGROUND_SET, BACKGROUND_ADD_DOCUMENT, BACKGROUND_DOCUMENT_FILE,
)


def _document(row: CandidateDocument) -> StoredDocument:
    return StoredDocument(
        id=row.id, filename=row.filename, media_type=row.media_type, size_bytes=row.size_bytes,
        added_at=row.added_at,
    )


async def _view(session: AsyncSession, row: CandidateBackground | None) -> BackgroundView:
    if row is None:
        return BackgroundView(saved=False)
    held = await store.document(session, row.document_id) if row.document_id is not None else None
    return BackgroundView(
        saved=True, version=row.version, confirmed=row.confirmed_at is not None,
        source=row.source,  # type: ignore[arg-type]
        document=_document(held) if held is not None else None, reading=dict(row.reading), saved_at=row.created_at,
    )


async def get(session: AsyncSession) -> BackgroundView:
    return await _view(session, await store.newest(session))


def _refused(error: DocumentError, field: str) -> OperationError:
    return OperationError(
        "not_found" if error.code == "unknown_document" else "invalid_input", error.message,
        details={"field": field, "reason": error.code},
        next_actions=[NextAction(operation=BACKGROUND_ADD_DOCUMENT.id, arguments={})]
        if error.code == "unknown_document" else None,
    )


async def set_reading(session: AsyncSession, params: BackgroundSetInput, *, host: str | None) -> BackgroundView:
    try:
        row = await store.save_reading(
            session, params.reading, source=params.source, document_id=params.document_id,
            confirmed=params.confirmed, host=host, now=datetime.now(UTC),
        )
    except DocumentError as error:
        raise _refused(error, "document_id") from None
    return await _view(session, row)


async def add_document(session: AsyncSession, params: AddDocumentInput) -> DocumentAdded:
    try:
        content = base64.b64decode(params.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise OperationError(
            "invalid_input", "content_base64 is not base64.", details={"field": "content_base64"},
        ) from None
    try:
        row, stored = await store.store_document(
            session, filename=params.filename, content=content, now=datetime.now(UTC),
        )
    except DocumentError as error:
        raise _refused(error, "filename" if error.code == "unsupported_type" else "content_base64") from None
    return DocumentAdded(document=_document(row), stored=stored)


async def document_file(
    session: AsyncSession, params: BackgroundFileInput, *, directory: Path | None = None,
) -> BackgroundFile:
    """One part of the stored file's bytes (`file_parts.read_part`). A later
    part names the file by its id, so a file stored meanwhile is not joined to it."""
    if params.document_id is not None:
        row = await store.document(session, params.document_id)
    else:
        row = await store.standing_document(session)
    if row is None:
        raise OperationError(
            "not_found", "There is no stored file by that id." if params.document_id is not None
            else "The person has stored no file about themselves.",
            details={"document_id": params.document_id, "reason": "not_stored"},
        )
    return read_part(
        params, path=(directory or store.documents_dir()) / row.stored_name,
        manifest=BackgroundFileManifest(
            document_id=row.id, filename=row.filename, media_type=row.media_type, size_bytes=row.size_bytes,
            sha256=row.sha256, added_at=row.added_at,
        ),
        operation=BACKGROUND_DOCUMENT_FILE.id, document={"document_id": row.id}, result=BackgroundFile,
        gone=OperationError(
            "not_found",
            "The stored file is no longer in RoleBand's data folder. Ask the person for it; "
            "background.add_document stores it again.",
            details={"document_id": row.id, "reason": "file_missing"},
        ),
    )


@dataclass(frozen=True)
class BackgroundActivity:
    """What saving a reading, or storing a file, lists on the Activity screen."""

    async def before(self, session: AsyncSession) -> None:
        return None

    def entry(self, before: object, result: BaseModel) -> Changed:
        if isinstance(result, DocumentAdded):
            # A file's name can carry the person's own, and Activity is append-only,
            # so Remove could not take it back: the entry names the document by id.
            if not result.stored:
                return Changed(Said(
                    "background.document_known", "Found that document about you already stored",
                    {"document": result.document.id},
                ))
            return Changed(Said("background.document_added", "Stored a document about you", {"document": result.document.id}))
        if not isinstance(result, BackgroundView):
            raise TypeError(f"a background write answers BackgroundView, not {type(result).__name__}")
        english = "Saved your background, confirmed by you" if result.confirmed else "Saved a reading of your background"
        return Changed(Said("background.saved", english, {"version": result.version, "confirmed": result.confirmed}))
