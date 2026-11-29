"""Strict public contract for revisioned source-backed BrainCells."""

from __future__ import annotations

import math
import unicodedata
from typing import TYPE_CHECKING, Annotated, Literal, Self
from uuid import UUID

from contextunity.core.search_cells import ScopePath
from contextunity.core.types import JsonDict
from pydantic import ConfigDict, Field, StringConstraints, field_validator, model_validator

from .cell_source_base import CellSourcePayloadModel

PROTOBUF_STRUCT_MIN_SAFE_INTEGER = -9_007_199_254_740_991
PROTOBUF_STRUCT_MAX_SAFE_INTEGER = 9_007_199_254_740_991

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
type BoundedKey = Annotated[str, StringConstraints(min_length=1, max_length=2048)]
type BoundedPresentationText = Annotated[str, StringConstraints(min_length=1, max_length=4096)]
type BoundedSourceKind = Annotated[str, StringConstraints(min_length=1, max_length=128)]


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


def _canonicalize_payload_value(value: object, *, path: str) -> object:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"{path} must not contain non-finite numbers")
        if value.is_integer():
            int_val = int(value)
            if not (PROTOBUF_STRUCT_MIN_SAFE_INTEGER <= int_val <= PROTOBUF_STRUCT_MAX_SAFE_INTEGER):
                raise ValueError(
                    f"{path} integer {int_val} exceeds Struct lossless integer range "
                    f"[{PROTOBUF_STRUCT_MIN_SAFE_INTEGER}, {PROTOBUF_STRUCT_MAX_SAFE_INTEGER}]"
                )
            return int_val
        return value
    if isinstance(value, int):
        if not (PROTOBUF_STRUCT_MIN_SAFE_INTEGER <= value <= PROTOBUF_STRUCT_MAX_SAFE_INTEGER):
            raise ValueError(
                f"{path} integer {value} exceeds Struct lossless integer range "
                f"[{PROTOBUF_STRUCT_MIN_SAFE_INTEGER}, {PROTOBUF_STRUCT_MAX_SAFE_INTEGER}]"
            )
        return value
    if isinstance(value, (list, tuple)):
        from typing import cast

        sequence = cast(list[object] | tuple[object, ...], value)
        return [_canonicalize_payload_value(item, path=f"{path}[{idx}]") for idx, item in enumerate(sequence)]
    if isinstance(value, dict):
        from typing import cast

        mapping = cast(dict[object, object], value)
        result: dict[str, object] = {}
        for key, item in mapping.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} keys must be strings")
            result[key] = _canonicalize_payload_value(item, path=f"{path}.{key}")
        return result
    raise ValueError(f"{path} contains non-JSON serializable value: {type(value).__name__}")


def cell_source_ref_bytes(source: CellSourceRef) -> int:
    """Return the UTF-8 budget of one source reference and its payload."""
    from contextunity.core.parsing import json_dumps

    canonical = json_dumps(source.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return len(canonical.encode("utf-8"))


class CellSourceRef(CellSourcePayloadModel):
    """Open identity for one logical source managed by the Cell-source lifecycle."""

    kind: BoundedSourceKind | None = None
    source_uri: BoundedKey
    source_key: BoundedKey
    payload: JsonDict = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value: JsonDict) -> JsonDict:
        from typing import cast

        canonical = _canonicalize_payload_value(value, path="source.payload")
        return cast(JsonDict, canonical)

    @model_validator(mode="after")
    def validate_source_ref(self) -> Self:
        if self.kind is not None:
            _validate_nfc_text(self.kind, field="kind", max_bytes=128)
        _validate_nfc_text(self.source_uri, field="source_uri", max_bytes=2048)
        _validate_nfc_text(self.source_key, field="source_key", max_bytes=2048)
        if cell_source_ref_bytes(self) > CELL_SOURCE_MAX_RECORD_BYTES:
            raise ValueError("source metadata exceeds the UTF-8 byte budget")
        return self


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
    """One format-agnostic member of a complete source revision manifest."""

    record_key: str = Field(min_length=1, max_length=2048)
    search_text: str = Field(min_length=1, max_length=CELL_SOURCE_MAX_RECORD_BYTES)
    title: BoundedPresentationText | None = None
    url: BoundedKey | None = None
    locator: BoundedKey | None = None
    anchor: BoundedPresentationText | None = None
    page_start: int | None = Field(default=None, ge=1, le=PROTOBUF_STRUCT_MAX_SAFE_INTEGER)
    page_end: int | None = Field(default=None, ge=1, le=PROTOBUF_STRUCT_MAX_SAFE_INTEGER)
    raw_content_hash: str | None = None
    payload: JsonDict = Field(default_factory=dict)

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value: JsonDict) -> JsonDict:
        from typing import cast

        canonical = _canonicalize_payload_value(value, path="record.payload")
        return cast(JsonDict, canonical)

    @model_validator(mode="after")
    def validate_record(self) -> Self:
        _validate_nfc_text(self.record_key, field="record_key", max_bytes=2048)
        _validate_nfc_text(
            self.search_text,
            field="search_text",
            max_bytes=CELL_SOURCE_MAX_RECORD_BYTES,
            control_free=False,
        )
        for field, value, max_bytes in (
            ("title", self.title, 4096),
            ("url", self.url, 2048),
            ("locator", self.locator, 2048),
            ("anchor", self.anchor, 4096),
            ("raw_content_hash", self.raw_content_hash, CELL_SOURCE_MAX_RECORD_BYTES),
        ):
            if value is not None:
                _validate_nfc_text(value, field=field, max_bytes=max_bytes)
        if self.page_start is not None and self.page_end is not None and self.page_end < self.page_start:
            raise ValueError("page_end must not precede page_start")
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
        total_bytes = cell_source_ref_bytes(self.source) + sum(
            cell_source_record_bytes(record) for record in self.records
        )
        if total_bytes > CELL_SOURCE_MAX_REVISION_BYTES:
            raise ValueError("source revision exceeds the UTF-8 byte budget")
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
    "BoundedSourceKind",
    "CellSourceCommand",
    "CellSourceOutcome",
    "CellSourceRecord",
    "CellSourceRedactionStatus",
    "CellSourceRef",
    "CellSourceResult",
    "CellSourceState",
    "CellSourceSubject",
    "CellSourceVisibility",
    "DeleteCellSourceCommand",
    "NormalizationProfile",
    "PROTOBUF_STRUCT_MAX_SAFE_INTEGER",
    "PROTOBUF_STRUCT_MIN_SAFE_INTEGER",
    "cell_source_command_hash",
    "cell_source_record_bytes",
    "cell_source_ref_bytes",
    "decode_cell_source_command",
    "decode_cell_source_command_from_contextunit",
    "decode_cell_source_result",
    "decode_cell_source_result_from_contextunit",
    "decode_delete_cell_source_command",
    "encode_cell_source_command",
    "encode_cell_source_result",
    "encode_delete_cell_source_command",
)
