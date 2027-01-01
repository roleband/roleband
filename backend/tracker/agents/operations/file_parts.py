"""One stored file, read by an assistant in parts.

A part is bounded by the caller's tool tier and names the whole file's size and
SHA-256, and the call that reads the next one. The CLI's `--output` joins the
parts and checks them against that hash. The operations that answer with a file
(`pursuits.document_file`, `background.document_file`) share these shapes and
this read; each finds its own row and says what its file is. Neither the name a
file is stored under nor its folder is ever in an answer.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import Field, model_validator

from tracker.agents.operations.descriptor import (
    CODE,
    CONTENT,
    IDENTIFIER,
    Shape,
    ToolTier,
    json_size,
)
from tracker.agents.operations.envelope import NextAction, OperationError
from tracker.agents.operations.opportunities import DETAIL_BUDGET_BYTES


class FilePartInput(Shape):
    tier: ToolTier = Field(default="small", description="The caller's tool tier, which bounds one part of the file.")
    file_from: int | None = Field(
        default=None, ge=0, description="Read the file from this byte on, as continue_with gives it.",
    )
    file_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$", json_schema_extra=IDENTIFIER,
        description="The manifest's sha256, as continue_with gives it, so parts of two files are never joined.",
    )

    @model_validator(mode="after")
    def _later_part_names_its_file(self) -> FilePartInput:
        if self.file_from and self.file_sha256 is None:
            raise ValueError("file_from past the start needs the file_sha256 continue_with gives")
        return self


class StoredFileManifest(Shape):
    document_id: int
    filename: str = Field(json_schema_extra=CONTENT)
    media_type: str = Field(json_schema_extra=CODE)
    size_bytes: int = Field(ge=0)
    #: SHA-256 of the whole file's bytes.
    sha256: str = Field(json_schema_extra=IDENTIFIER)


class FilePart(Shape):
    #: The byte of the file this part starts at.
    offset: int = Field(ge=0)
    #: The file's bytes from `offset`, in base64: the whole file when
    #: `continue_with` is empty and the offset is 0.
    content_base64: str = Field(json_schema_extra=CONTENT)
    continue_with: list[NextAction] = Field(default_factory=list)


def read_part[P: FilePart](
    params: FilePartInput, *, path: Path, manifest: StoredFileManifest, operation: str, document: dict[str, Any],
    result: Callable[..., P], gone: OperationError,
) -> P:
    """The part of the file at `path` from `file_from` that fits the tier's
    budget, with the call that reads the next one. A part holds at least one
    byte of a file that has any. `document` is the input that names the file to
    `operation`, and `gone` the refusal when no file is at `path`."""
    again = {**document, "tier": params.tier}
    if params.file_sha256 is not None and params.file_sha256 != manifest.sha256:
        raise OperationError(
            "revision_conflict",
            "The document is not the file its earlier parts came from. Read it again from the start.",
            details={"expected_sha256": params.file_sha256, "current_sha256": manifest.sha256},
            next_actions=[NextAction(operation=operation, arguments=again)],
        )

    def next_part(start: int) -> NextAction:
        return NextAction(operation=operation, arguments={**again, "file_from": start, "file_sha256": manifest.sha256})

    size = manifest.size_bytes
    start = min(params.file_from or 0, size)
    shell = result(manifest=manifest, offset=start, content_base64="", continue_with=[next_part(size)])
    room = DETAIL_BUDGET_BYTES[params.tier] - json_size(shell.model_dump(mode="json"))
    # Four base64 characters carry three bytes; no part reads past the size kept.
    length = min(max(3, room // 4 * 3), size - start)
    try:
        with path.open("rb") as handle:
            handle.seek(start)
            content = handle.read(length)
    except FileNotFoundError:
        raise gone from None
    if len(content) < length:
        # The file on disk is shorter than the one kept: a next part would
        # name the same offset for ever.
        raise OperationError(
            "internal_error", "The document's file is not the size it was kept at, so it cannot be read whole.",
            details=document,
        )
    end = start + len(content)
    return result(
        manifest=manifest, offset=start, content_base64=base64.b64encode(content).decode("ascii"),
        continue_with=[] if end >= size else [next_part(end)],
    )
