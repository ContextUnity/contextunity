"""Strict public contract for revisioned source-backed BrainCells."""

from __future__ import annotations

import unicodedata
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Annotated, Literal, Self
from uuid import UUID

from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.search_cells import ScopePath
from contextunity.core.types import (
    ContextUnitPayload,
    is_object_mapping,
    is_object_sequence,
)
from pydantic import ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

CELL_SOURCE_COMMAND_SCHEMA = "contextunity.cell-source-command/v1"
CELL_SOURCE_DELETE_SCHEMA = "contextunity.cell-source-delete/v1"
CELL_SOURCE_RESULT_SCHEMA = "contextunity.cell-source-result/v1"
CELL_SOURCE_MAX_RECORDS = 10_000
CELL_SOURCE_MAX_RECORD_BYTES = 1_000_000
CELL_SOURCE_MAX_REVISION_BYTES = 10_000_000

type CellSourceState = Literal["active", "deleted", "purged"]
type CellSourceOutcome = Literal["created", "replaced", "reactivated", "deleted", "purged"]
type CellSourceVisibility = Literal["tenant", "user"]
type IngestionKind = Literal["knowledge", "book", "qa", "video", "web"]
type BoundedKey = Annotated[str, StringConstraints(min_length=1, max_length=2048)]
type BoundedPresentationText = Annotated[str, StringConstraints(min_length=1, max_length=4096)]


def _reject_nul(value: object) -> None:
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("Cell-source fields must not contain NUL")
        return
    if is_object_mapping(value):
        for key, item in value.items():
            _reject_nul(key)
            _reject_nul(item)
        return
    if is_object_sequence(value):
        for item in value:
            _reject_nul(item)


class CellSourcePayloadModel(StrictPayloadModel):
    """Strict source-contract base with backend-neutral persisted text validation."""

    model_config = ConfigDict(strict=True, extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def reject_nul(cls, value: object) -> object:
        _reject_nul(value)
        return value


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
                raise ValueError(
                    "documentation records require matching typed documentation presentations"
                )
        else:
            expected_kind = self.source.ingestion_kind
            if any(
                record.presentation.kind != expected_kind
                for record in self.records
            ):
                raise ValueError("record presentation kind must match the ingestion source variant")
        return self


def cell_source_record_bytes(record: CellSourceRecord) -> int:
    """Return the UTF-8 budget of one fully persisted normalized record."""
    canonical = json_dumps(record.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return len(canonical.encode("utf-8"))


class DeleteCellSourceCommand(CellSourceWireModel):
    """CAS-bound logical-delete or policy-gated purge request for one source."""

    schema_version: Literal["contextunity.cell-source-delete/v1"] = Field(
        default=CELL_SOURCE_DELETE_SCHEMA,
        validation_alias="schema",
        serialization_alias="schema",
    )
    operation_id: UUID
    subject: CellSourceSubject
    source: CellSourceRef
    scope_path: ScopePath | None
    expected_revision_id: UUID
    purge: bool = False


class CellSourceResult(CellSourceWireModel):
    """Applied aggregate transition receipt returned by Brain."""

    schema_version: Literal["contextunity.cell-source-result/v1"] = Field(
        default=CELL_SOURCE_RESULT_SCHEMA,
        validation_alias="schema",
        serialization_alias="schema",
    )
    outcome: CellSourceOutcome
    replayed: bool = False
    source_id: UUID
    revision_id: UUID
    previous_revision_id: UUID | None
    state: CellSourceState
    record_count: int = Field(ge=0, le=CELL_SOURCE_MAX_RECORDS)
    embedding_jobs_queued: int = Field(default=0, ge=0)


def encode_cell_source_command(command: CellSourceCommand) -> ContextUnitPayload:
    return command.model_dump(mode="json")


def _has_required_schema(payload: object, expected: str) -> bool:
    if not is_object_mapping(payload):
        return False
    schema = payload.get("schema")
    return isinstance(schema, str) and schema == expected


def decode_cell_source_command(payload: object) -> CellSourceCommand:
    if not _has_required_schema(payload, CELL_SOURCE_COMMAND_SCHEMA):
        raise ValueError("invalid Cell-source command payload")
    try:
        return CellSourceCommand.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source command payload") from error


def _decode_contextunit_integral_number(value: object, *, field: str) -> int:
    """Recover one lossless integer from protobuf Struct's numeric representation."""
    if isinstance(value, bool) or not isinstance(value, float) or not value.is_integer():
        raise ValueError(f"{field} must be an integral protobuf Struct number")
    return int(value)


def _decode_contextunit_presentation(presentation: object) -> ContextUnitPayload:
    """Copy a strict presentation after recovering its known integer fields."""
    if not is_object_mapping(presentation):
        raise ValueError("presentation must be an object")
    decoded: ContextUnitPayload = {}
    for key, value in presentation.items():
        if not isinstance(key, str):
            raise ValueError("presentation keys must be strings")
        if key in {"page_start", "page_end", "phase"} and value is not None:
            decoded[key] = _decode_contextunit_integral_number(value, field=key)
        else:
            decoded[key] = value
    return decoded


def decode_cell_source_command_from_contextunit(payload: ContextUnitPayload) -> CellSourceCommand:
    """Decode a command after protobuf Struct has losslessly erased integer tags."""
    decoded: ContextUnitPayload = {}
    for key, value in payload.items():
        if key != "records":
            decoded[key] = value
            continue
        if not is_object_sequence(value):
            raise ValueError("records must be an array")
        records: list[ContextUnitPayload] = []
        for record in value:
            if not is_object_mapping(record):
                raise ValueError("record must be an object")
            decoded_record: ContextUnitPayload = {}
            for record_key, record_value in record.items():
                if not isinstance(record_key, str):
                    raise ValueError("record keys must be strings")
                decoded_record[record_key] = (
                    _decode_contextunit_presentation(record_value)
                    if record_key == "presentation" and record_value is not None
                    else record_value
                )
            records.append(decoded_record)
        decoded[key] = records
    return decode_cell_source_command(decoded)


def encode_delete_cell_source_command(command: DeleteCellSourceCommand) -> ContextUnitPayload:
    return command.model_dump(mode="json")


def decode_delete_cell_source_command(payload: object) -> DeleteCellSourceCommand:
    if not _has_required_schema(payload, CELL_SOURCE_DELETE_SCHEMA):
        raise ValueError("invalid Cell-source delete payload")
    try:
        return DeleteCellSourceCommand.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source delete payload") from error


def encode_cell_source_result(result: CellSourceResult) -> ContextUnitPayload:
    return result.model_dump(mode="json")


def decode_cell_source_result(payload: object) -> CellSourceResult:
    if not _has_required_schema(payload, CELL_SOURCE_RESULT_SCHEMA):
        raise ValueError("invalid Cell-source result payload")
    try:
        return CellSourceResult.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source result payload") from error


def decode_cell_source_result_from_contextunit(payload: ContextUnitPayload) -> CellSourceResult:
    """Decode a result after protobuf Struct has losslessly erased integer tags."""
    decoded = dict(payload)
    for field in ("record_count", "embedding_jobs_queued"):
        if field in decoded:
            decoded[field] = _decode_contextunit_integral_number(decoded[field], field=field)
    return decode_cell_source_result(decoded)


def cell_source_command_hash(command: CellSourceCommand | DeleteCellSourceCommand) -> str:
    """Return the canonical semantic hash used for exact operation replay."""
    body = json_dumps(command.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return "sha256:" + sha256(body.encode("utf-8")).hexdigest()


__all__ = [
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
]
