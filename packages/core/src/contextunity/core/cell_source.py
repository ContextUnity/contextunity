"""Strict public contract for revisioned source-backed BrainCells."""

from __future__ import annotations

import unicodedata
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import UUID

from contextunity.core.search_cells import ScopePath
from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from .cell_source_base import CellSourcePayloadModel

if TYPE_CHECKING:
    from .cell_source_codecs import (
        decode_cell_source_command,
        decode_cell_source_command_from_contextunit,
        decode_cell_source_result,
        decode_cell_source_result_from_contextunit,
        decode_delete_cell_source_command,
        encode_cell_source_command,
        encode_cell_source_result,
        encode_delete_cell_source_command,
    )
    from .cell_source_results import CellSourceResult, DeleteCellSourceCommand

CELL_SOURCE_COMMAND_SCHEMA = "contextunity.cell-source-command/v1"
CELL_SOURCE_DELETE_SCHEMA = "contextunity.cell-source-delete/v1"
CELL_SOURCE_RESULT_SCHEMA = "contextunity.cell-source-result/v1"
CELL_SOURCE_MAX_RECORDS = 10_000
CELL_SOURCE_MAX_RECORD_BYTES = 1_000_000
CELL_SOURCE_MAX_REVISION_BYTES = 10_000_000

type CellSourceState = Literal["active", "deleted", "purged"]
type CellSourceOutcome = Literal["created", "replaced", "reactivated", "deleted", "purged"]
type CellSourceVisibility = Literal["tenant", "user"]
type CellSourceRedactionStatus = Literal["not_redacted", "redacted"]
type IngestionKind = Literal["knowledge", "book", "qa", "video", "web"]
type BoundedKey = Annotated[str, StringConstraints(min_length=1, max_length=2048)]
type BoundedPresentationText = Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class CellSourceSubject(CellSourcePayloadModel):
    """Token-bound tenant and optional user named by one source command."""

    tenant_id: str = Field(min_length=1, max_length=128)
    user_id: str | None = Field(default=None, min_length=1, max_length=256)


class NormalizationProfile(CellSourcePayloadModel):
    """Stable public normalization semantics, distinct from adapter implementation."""

    profile_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    profile_version: str = Field(
        min_length=5,
        max_length=64,
        pattern=r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?$",
    )


class KnowledgeSourceRef(CellSourcePayloadModel):
    source_family: Literal["ingestion"] = "ingestion"
    ingestion_kind: Literal["knowledge"] = "knowledge"
    source_key: BoundedKey


class BookSourceRef(CellSourcePayloadModel):
    source_family: Literal["ingestion"] = "ingestion"
    ingestion_kind: Literal["book"] = "book"
    book_key: BoundedKey


class QaSourceRef(CellSourcePayloadModel):
    source_family: Literal["ingestion"] = "ingestion"
    ingestion_kind: Literal["qa"] = "qa"
    session_key: BoundedKey


class VideoSourceRef(CellSourcePayloadModel):
    source_family: Literal["ingestion"] = "ingestion"
    ingestion_kind: Literal["video"] = "video"
    video_id: BoundedKey


class WebSourceRef(CellSourcePayloadModel):
    source_family: Literal["ingestion"] = "ingestion"
    ingestion_kind: Literal["web"] = "web"
    crawl_seed_url: BoundedKey


class DocumentSourceRef(CellSourcePayloadModel):
    """Canonical repository-relative documentation identity."""

    source_family: Literal["documentation"] = "documentation"
    source_path: str = Field(min_length=1, max_length=1024)

    @field_validator("source_path")
    @classmethod
    def validate_source_path(cls, value: str) -> str:
        _validate_nfc_text(value, field="source_path", max_bytes=1024)
        path = PurePosixPath(value)
        if (
            "\\" in value
            or path.is_absolute()
            or value != path.as_posix()
            or any(part in {"", ".", ".."} for part in path.parts)
        ):
            raise ValueError("source_path must be a normalized repository-relative POSIX path")
        return value


type CellSourceRef = (
    KnowledgeSourceRef | BookSourceRef | QaSourceRef | VideoSourceRef | WebSourceRef | DocumentSourceRef
)


class KnowledgePresentation(CellSourcePayloadModel):
    kind: Literal["knowledge"] = "knowledge"
    filename: BoundedPresentationText | None = None
    description: BoundedPresentationText | None = None


class BookPresentation(CellSourcePayloadModel):
    kind: Literal["book"] = "book"
    book_title: BoundedPresentationText
    chapter: BoundedPresentationText | None = None
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    quote: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    keywords: tuple[BoundedPresentationText, ...] = Field(default=(), max_length=256, strict=False)

    @model_validator(mode="after")
    def validate_pages(self) -> Self:
        if self.page_start is not None and self.page_end is not None and self.page_end < self.page_start:
            raise ValueError("page_end must not precede page_start")
        return self


class QaPresentation(CellSourcePayloadModel):
    kind: Literal["qa"] = "qa"
    session_title: BoundedPresentationText | None = None
    source_title: BoundedPresentationText | None = None
    speaker: BoundedPresentationText | None = None
    question: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    answer: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    keywords: tuple[BoundedPresentationText, ...] = Field(default=(), max_length=256, strict=False)


class VideoPresentation(CellSourcePayloadModel):
    kind: Literal["video"] = "video"
    video_id: BoundedKey
    video_name: BoundedPresentationText | None = None
    video_url: BoundedKey | None = None
    timestamp: BoundedPresentationText | None = None
    timestamp_seconds: float | None = Field(default=None, ge=0.0)
    quote: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    keywords: tuple[BoundedPresentationText, ...] = Field(default=(), max_length=256, strict=False)


class WebPresentation(CellSourcePayloadModel):
    kind: Literal["web"] = "web"
    title: BoundedPresentationText | None = None
    url: BoundedKey
    summary: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    quote: str | None = Field(default=None, max_length=CELL_SOURCE_MAX_RECORD_BYTES)


class DocumentationPresentation(CellSourcePayloadModel):
    kind: Literal["documentation"] = "documentation"
    source_path: str = Field(min_length=1, max_length=1024)
    symbol: BoundedPresentationText
    doc_type: BoundedPresentationText

    @field_validator("source_path")
    @classmethod
    def validate_source_path(cls, value: str) -> str:
        return DocumentSourceRef.validate_source_path(value)


type CellSourcePresentation = Annotated[
    KnowledgePresentation
    | BookPresentation
    | QaPresentation
    | VideoPresentation
    | WebPresentation
    | DocumentationPresentation,
    Field(discriminator="kind"),
]


def _validate_nfc_text(
    value: str,
    *,
    field: str,
    max_bytes: int,
    control_free: bool = True,
) -> None:
    if unicodedata.normalize("NFC", value) != value:
        raise ValueError(f"{field} must be NFC")
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError(f"{field} exceeds its UTF-8 byte limit")
    if control_free and any(unicodedata.category(char).startswith("C") for char in value):
        raise ValueError(f"{field} must not contain controls")


class CellSourceRecord(CellSourcePayloadModel):
    """One exact member of a complete source revision manifest."""

    record_key: str = Field(min_length=1, max_length=2048)
    search_text: str = Field(min_length=1, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    presentation: CellSourcePresentation

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        _validate_nfc_text(
            self.search_text,
            field="search_text",
            max_bytes=CELL_SOURCE_MAX_RECORD_BYTES,
            control_free=False,
        )
        if cell_source_record_bytes(self) > CELL_SOURCE_MAX_RECORD_BYTES:
            raise ValueError("source record exceeds the UTF-8 byte budget")
        return self


class CellSourceWireModel(CellSourcePayloadModel):
    """Strict v1 wire model that serializes its non-conflicting schema alias."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        hide_input_in_errors=True,
        validate_by_alias=True,
        validate_by_name=False,
        serialize_by_alias=True,
    )


class CellSourceCommand(CellSourceWireModel):
    """Complete normalized replacement command for one source aggregate."""

    schema_version: Literal["contextunity.cell-source-command/v1"] = Field(
        default=CELL_SOURCE_COMMAND_SCHEMA,
        validation_alias="schema",
        serialization_alias="schema",
    )
    operation_id: UUID
    subject: CellSourceSubject
    expected_revision_id: UUID | None
    reactivate_deleted: bool = False
    source: CellSourceRef
    scope_path: ScopePath | None = None
    visibility: CellSourceVisibility
    redaction_status: CellSourceRedactionStatus = "not_redacted"
    normalization_profile: NormalizationProfile
    records: tuple[CellSourceRecord, ...] = Field(
        min_length=1,
        max_length=CELL_SOURCE_MAX_RECORDS,
        strict=False,
    )

    @model_validator(mode="after")
    def validate_command(self) -> Self:
        if self.visibility == "user" and self.subject.user_id is None:
            raise ValueError("user visibility requires subject.user_id")
        record_keys = tuple(record.record_key for record in self.records)
        if len(set(record_keys)) != len(record_keys):
            raise ValueError("record_key values must be unique within a source revision")
        total_bytes = sum(cell_source_record_bytes(record) for record in self.records)
        if total_bytes > CELL_SOURCE_MAX_REVISION_BYTES:
            raise ValueError("source revision exceeds the UTF-8 byte budget")
        if isinstance(self.source, DocumentSourceRef):
            if any(
                not isinstance(record.presentation, DocumentationPresentation)
                or record.presentation.source_path != self.source.source_path
                for record in self.records
            ):
                raise ValueError("documentation records require matching typed documentation presentations")
        else:
            expected_kind = self.source.ingestion_kind
            if any(record.presentation.kind != expected_kind for record in self.records):
                raise ValueError("record presentation kind must match the ingestion source variant")
        return self


def cell_source_record_bytes(record: CellSourceRecord) -> int:
    """Return the UTF-8 budget of one fully persisted normalized record."""
    from contextunity.core.parsing import json_dumps

    canonical = json_dumps(record.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return len(canonical.encode("utf-8"))


def cell_source_command_hash(command: CellSourceCommand | DeleteCellSourceCommand) -> str:
    """Return the canonical semantic hash used for exact operation replay."""
    from hashlib import sha256

    from contextunity.core.parsing import json_dumps

    body = json_dumps(command.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return "sha256:" + sha256(body.encode("utf-8")).hexdigest()


_CODEC_EXPORTS = frozenset(
    {
        "decode_cell_source_command",
        "decode_cell_source_command_from_contextunit",
        "decode_cell_source_result",
        "decode_cell_source_result_from_contextunit",
        "decode_delete_cell_source_command",
        "encode_cell_source_command",
        "encode_cell_source_result",
        "encode_delete_cell_source_command",
    }
)
_RESULT_MODEL_EXPORTS = frozenset({"CellSourceResult", "DeleteCellSourceCommand"})


def __getattr__(name: str) -> object:
    """Lazily preserve the stable public codecs and lifecycle-model imports."""
    if name in _CODEC_EXPORTS:
        from . import cell_source_codecs

        return getattr(cell_source_codecs, name)
    if name in _RESULT_MODEL_EXPORTS:
        from . import cell_source_results

        return getattr(cell_source_results, name)
    raise AttributeError(name)


__all__ = (
    "CELL_SOURCE_COMMAND_SCHEMA",
    "CELL_SOURCE_DELETE_SCHEMA",
    "CELL_SOURCE_MAX_RECORDS",
    "CELL_SOURCE_MAX_RECORD_BYTES",
    "CELL_SOURCE_MAX_REVISION_BYTES",
    "CELL_SOURCE_RESULT_SCHEMA",
    "BookPresentation",
    "BookSourceRef",
    "CellSourceCommand",
    "CellSourceOutcome",
    "CellSourcePresentation",
    "CellSourceRecord",
    "CellSourceRedactionStatus",
    "CellSourceRef",
    "CellSourceResult",
    "CellSourceState",
    "CellSourceSubject",
    "CellSourceVisibility",
    "DeleteCellSourceCommand",
    "DocumentationPresentation",
    "DocumentSourceRef",
    "IngestionKind",
    "KnowledgePresentation",
    "KnowledgeSourceRef",
    "NormalizationProfile",
    "QaPresentation",
    "QaSourceRef",
    "VideoPresentation",
    "VideoSourceRef",
    "WebPresentation",
    "WebSourceRef",
    "cell_source_command_hash",
    "cell_source_record_bytes",
    "decode_cell_source_command",
    "decode_cell_source_command_from_contextunit",
    "decode_cell_source_result",
    "decode_cell_source_result_from_contextunit",
    "decode_delete_cell_source_command",
    "encode_cell_source_command",
    "encode_cell_source_result",
    "encode_delete_cell_source_command",
)
