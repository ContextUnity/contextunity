"""Forge-private canonical detail records for generic document publication."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

FORGE_DOCUMENT_RECORD_SCHEMA = "forge-document-record/v1"
DOCUMENTATION_NORMALIZATION_PROFILE_ID = "documentation-symbols"
DOCUMENTATION_NORMALIZATION_PROFILE_VERSION = "1.0.0"
_HEX_SHA256 = re.compile(r"[0-9a-f]{64}")
_DOTTED_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


def _require_text(value: str, *, field: str, maximum_bytes: int) -> None:
    if not value or unicodedata.normalize("NFC", value) != value:
        raise ValueError(f"{field} must be non-empty NFC text")
    if len(value.encode("utf-8")) > maximum_bytes:
        raise ValueError(f"{field} exceeds its byte limit")
    if any(unicodedata.category(char).startswith("C") for char in value):
        raise ValueError(f"{field} contains a control character")


def _require_optional_text(value: str | None, *, field: str, maximum_bytes: int) -> None:
    if value is not None:
        _require_text(value, field=field, maximum_bytes=maximum_bytes)


class _StrictRecordModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        validate_by_alias=True,
        validate_by_name=True,
    )


class ApiDocumentDetail(_StrictRecordModel):
    api_kind: Literal["comment", "module", "class", "function", "method"]
    symbol: str
    signature: str | None

    @model_validator(mode="after")
    def _validate_detail(self) -> Self:
        _require_text(self.symbol, field="symbol", maximum_bytes=256)
        _require_optional_text(self.signature, field="signature", maximum_bytes=2048)
        return self


class MarkdownDocumentDetail(_StrictRecordModel):
    section_path: list[str] = Field(min_length=1, max_length=16)
    heading_level: int = Field(ge=0, le=6)

    @model_validator(mode="after")
    def _validate_detail(self) -> Self:
        for index, section in enumerate(self.section_path):
            _require_text(section, field=f"section_path[{index}]", maximum_bytes=256)
        return self


class ProtoDocumentDetail(_StrictRecordModel):
    member_kind: Literal["service", "rpc"]
    service: str
    rpc: str | None
    request_type: str | None
    response_type: str | None

    @model_validator(mode="after")
    def _validate_detail(self) -> Self:
        _require_text(self.service, field="service", maximum_bytes=256)
        _require_optional_text(self.rpc, field="rpc", maximum_bytes=256)
        _require_optional_text(self.request_type, field="request_type", maximum_bytes=256)
        _require_optional_text(self.response_type, field="response_type", maximum_bytes=256)
        rpc_fields_present = (
            self.rpc is not None,
            self.request_type is not None,
            self.response_type is not None,
        )
        if self.member_kind == "rpc" and not all(rpc_fields_present):
            raise ValueError("proto rpc detail requires rpc, request_type, and response_type")
        if self.member_kind == "service" and any(rpc_fields_present):
            raise ValueError("proto service detail requires null RPC fields")
        return self


class ConfigDocumentDetail(_StrictRecordModel):
    config_kind: Literal["yaml_key", "pydantic_field"]
    key: str
    owner: str | None
    annotation: str | None

    @model_validator(mode="after")
    def _validate_detail(self) -> Self:
        _require_text(self.key, field="key", maximum_bytes=512)
        if _DOTTED_IDENTIFIER.fullmatch(self.key) is None:
            raise ValueError("config key must be a dotted identifier")
        _require_optional_text(self.owner, field="owner", maximum_bytes=256)
        _require_optional_text(self.annotation, field="annotation", maximum_bytes=2048)
        return self


class RunbookDocumentDetail(_StrictRecordModel):
    runbook_kind: Literal["runbook", "test_runbook"]
    step_key: str

    @model_validator(mode="after")
    def _validate_detail(self) -> Self:
        _require_text(self.step_key, field="step_key", maximum_bytes=512)
        return self


class _ForgeDocumentRecordBase(_StrictRecordModel):
    schema_version: Literal["forge-document-record/v1"] = Field(
        validation_alias="schema",
        serialization_alias="schema",
    )
    workspace_path: str
    input_revision: str
    record_key: str
    line_start: int = Field(ge=1, le=1_000_000)
    line_end: int = Field(ge=1, le=1_000_000)

    @model_validator(mode="after")
    def _validate_record(self) -> Self:
        _require_text(self.workspace_path, field="workspace_path", maximum_bytes=1024)
        parts = self.workspace_path.split("/")
        if self.workspace_path.startswith("/") or any(part in {"", ".", ".."} for part in parts):
            raise ValueError("workspace_path must be a normalized relative POSIX path")
        if _HEX_SHA256.fullmatch(self.input_revision) is None:
            raise ValueError("input_revision must be a lowercase SHA-256 hex digest")
        _require_text(self.record_key, field="record_key", maximum_bytes=1024)
        if self.line_start > self.line_end:
            raise ValueError("line_start must not exceed line_end")
        return self


class ApiDocumentRecord(_ForgeDocumentRecordBase):
    kind: Literal["api"]
    detail: ApiDocumentDetail


class MarkdownDocumentRecord(_ForgeDocumentRecordBase):
    kind: Literal["markdown"]
    detail: MarkdownDocumentDetail


class ProtoDocumentRecord(_ForgeDocumentRecordBase):
    kind: Literal["proto"]
    detail: ProtoDocumentDetail


class ConfigDocumentRecord(_ForgeDocumentRecordBase):
    kind: Literal["config"]
    detail: ConfigDocumentDetail


class RunbookDocumentRecord(_ForgeDocumentRecordBase):
    kind: Literal["runbook"]
    detail: RunbookDocumentDetail


type ForgeDocumentRecord = (
    ApiDocumentRecord
    | MarkdownDocumentRecord
    | ProtoDocumentRecord
    | ConfigDocumentRecord
    | RunbookDocumentRecord
)

_FORGE_DOCUMENT_RECORD_ADAPTER = TypeAdapter[ForgeDocumentRecord](ForgeDocumentRecord)


def encode_forge_document_record(record: ForgeDocumentRecord) -> bytes:
    """Return the one accepted private detail encoding for a document record."""
    return json.dumps(
        record.model_dump(mode="json", by_alias=True),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def decode_forge_document_record(raw: bytes) -> ForgeDocumentRecord:
    """Accept only canonical Forge-private document record bytes."""
    try:
        record = _FORGE_DOCUMENT_RECORD_ADAPTER.validate_json(raw)
    except ValidationError as error:
        raise ValueError("invalid Forge document record") from error
    if encode_forge_document_record(record) != raw:
        raise ValueError("Forge document record bytes are not canonical")
    return record


__all__ = [
    "ApiDocumentDetail",
    "ApiDocumentRecord",
    "ConfigDocumentDetail",
    "ConfigDocumentRecord",
    "DOCUMENTATION_NORMALIZATION_PROFILE_ID",
    "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION",
    "FORGE_DOCUMENT_RECORD_SCHEMA",
    "ForgeDocumentRecord",
    "MarkdownDocumentDetail",
    "MarkdownDocumentRecord",
    "ProtoDocumentDetail",
    "ProtoDocumentRecord",
    "RunbookDocumentDetail",
    "RunbookDocumentRecord",
    "decode_forge_document_record",
    "encode_forge_document_record",
]
