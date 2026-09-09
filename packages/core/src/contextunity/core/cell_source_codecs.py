"""Wire codecs for the strict revisioned Cell-source contract."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.parsing import json_dumps
from contextunity.core.types import ContextUnitPayload, is_object_mapping, is_object_sequence
from pydantic import ValidationError

if TYPE_CHECKING:
    from .cell_source import CellSourceCommand, CellSourceResult, DeleteCellSourceCommand


def _models() -> tuple[type[CellSourceCommand], type[CellSourceResult], type[DeleteCellSourceCommand], str, str, str]:
    from .cell_source import (
        CELL_SOURCE_COMMAND_SCHEMA,
        CELL_SOURCE_DELETE_SCHEMA,
        CELL_SOURCE_RESULT_SCHEMA,
        CellSourceCommand,
        CellSourceResult,
        DeleteCellSourceCommand,
    )

    return (
        CellSourceCommand,
        CellSourceResult,
        DeleteCellSourceCommand,
        CELL_SOURCE_COMMAND_SCHEMA,
        CELL_SOURCE_DELETE_SCHEMA,
        CELL_SOURCE_RESULT_SCHEMA,
    )


def _has_required_schema(payload: object, expected: str) -> bool:
    return is_object_mapping(payload) and payload.get("schema") == expected


def encode_cell_source_command(command: CellSourceCommand) -> ContextUnitPayload:
    return command.model_dump(mode="json")


def decode_cell_source_command(payload: object) -> CellSourceCommand:
    command, _, _, command_schema, _, _ = _models()
    if not _has_required_schema(payload, command_schema):
        raise ValueError("invalid Cell-source command payload")
    try:
        return command.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source command payload") from error


def _decode_contextunit_integral_number(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, float) or not value.is_integer():
        raise ValueError(f"{field} must be an integral protobuf Struct number")
    return int(value)


def _decode_contextunit_presentation(presentation: object) -> ContextUnitPayload:
    if not is_object_mapping(presentation):
        raise ValueError("presentation must be an object")
    decoded: ContextUnitPayload = {}
    for key, value in presentation.items():
        if not isinstance(key, str):
            raise ValueError("presentation keys must be strings")
        decoded[key] = (
            _decode_contextunit_integral_number(value, field=key)
            if key in {"page_start", "page_end", "phase"} and value is not None
            else value
        )
    return decoded


def decode_cell_source_command_from_contextunit(payload: ContextUnitPayload) -> CellSourceCommand:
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
            records.append(
                {
                    record_key: _decode_contextunit_presentation(record_value)
                    if record_key == "presentation" and record_value is not None
                    else record_value
                    for record_key, record_value in record.items()
                    if isinstance(record_key, str)
                }
            )
            if len(records[-1]) != len(record):
                raise ValueError("record keys must be strings")
        decoded[key] = records
    return decode_cell_source_command(decoded)


def encode_delete_cell_source_command(command: DeleteCellSourceCommand) -> ContextUnitPayload:
    return command.model_dump(mode="json")


def decode_delete_cell_source_command(payload: object) -> DeleteCellSourceCommand:
    _, _, delete, _, delete_schema, _ = _models()
    if not _has_required_schema(payload, delete_schema):
        raise ValueError("invalid Cell-source delete payload")
    try:
        return delete.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source delete payload") from error


def encode_cell_source_result(result: CellSourceResult) -> ContextUnitPayload:
    return result.model_dump(mode="json")


def decode_cell_source_result(payload: object) -> CellSourceResult:
    _, result, _, _, _, result_schema = _models()
    if not _has_required_schema(payload, result_schema):
        raise ValueError("invalid Cell-source result payload")
    try:
        return result.model_validate_json(json_dumps(payload))
    except ValidationError as error:
        raise ValueError("invalid Cell-source result payload") from error


def decode_cell_source_result_from_contextunit(payload: ContextUnitPayload) -> CellSourceResult:
    decoded = dict(payload)
    for field in ("record_count", "embedding_jobs_queued"):
        if field in decoded:
            decoded[field] = _decode_contextunit_integral_number(decoded[field], field=field)
    return decode_cell_source_result(decoded)


__all__ = (
    "decode_cell_source_command",
    "decode_cell_source_command_from_contextunit",
    "decode_cell_source_result",
    "decode_cell_source_result_from_contextunit",
    "decode_delete_cell_source_command",
    "encode_cell_source_command",
    "encode_cell_source_result",
    "encode_delete_cell_source_command",
)
