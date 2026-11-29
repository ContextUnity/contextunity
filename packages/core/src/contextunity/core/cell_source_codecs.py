"""Wire codecs for the strict revisioned Cell-source contract."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.parsing import json_dumps
from contextunity.core.types import ContextUnitPayload, is_json_dict, is_object_mapping, is_object_sequence
from pydantic import ValidationError

PROTOBUF_STRUCT_MIN_SAFE_INTEGER = -9_007_199_254_740_991
PROTOBUF_STRUCT_MAX_SAFE_INTEGER = 9_007_199_254_740_991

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
    return is_json_dict(payload) and payload.get("schema") == expected


def encode_cell_source_command(command: CellSourceCommand) -> ContextUnitPayload:
    return command.model_dump(mode="json")


def decode_cell_source_command(payload: object) -> CellSourceCommand:
    command, _, _, command_schema, _, _ = _models()
    if not _has_required_schema(payload, command_schema):
        raise ValueError("invalid Cell-source command payload")
    try:
        return command.model_validate_json(json_dumps(payload))
    except (ValidationError, TypeError) as error:
        raise ValueError("invalid Cell-source command payload") from error


def _decode_contextunit_integral_number(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, float) or not value.is_integer():
        raise ValueError(f"{field} must be an integral protobuf Struct number")
    int_value = int(value)
    if not (PROTOBUF_STRUCT_MIN_SAFE_INTEGER <= int_value <= PROTOBUF_STRUCT_MAX_SAFE_INTEGER):
        raise ValueError(f"{field} exceeds Struct lossless integer range")
    return int_value


def _decode_contextunit_payload_value(value: object) -> object:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if is_object_sequence(value):
        return [_decode_contextunit_payload_value(item) for item in value]
    if is_object_mapping(value):
        return {str(k): _decode_contextunit_payload_value(v) for k, v in value.items()}
    return value


def _decode_contextunit_source(source: object) -> ContextUnitPayload:
    if not is_object_mapping(source):
        raise ValueError("source must be an object")
    decoded: ContextUnitPayload = {}
    for key, value in source.items():
        if not isinstance(key, str):
            raise ValueError("source keys must be strings")
        if key == "payload" and is_object_mapping(value):
            decoded[key] = _decode_contextunit_payload_value(value)
        else:
            decoded[key] = value
    return decoded


def _decode_contextunit_record(record: object) -> ContextUnitPayload:
    if not is_object_mapping(record):
        raise ValueError("record must be an object")
    decoded: ContextUnitPayload = {}
    for key, value in record.items():
        if not isinstance(key, str):
            raise ValueError("record keys must be strings")
        if key in {"page_start", "page_end"} and value is not None:
            decoded[key] = _decode_contextunit_integral_number(value, field=key)
        elif key == "payload" and is_object_mapping(value):
            decoded[key] = _decode_contextunit_payload_value(value)
        else:
            decoded[key] = value
    return decoded


def decode_cell_source_command_from_contextunit(payload: ContextUnitPayload) -> CellSourceCommand:
    decoded: ContextUnitPayload = {}
    for key, value in payload.items():
        if key == "source":
            decoded[key] = _decode_contextunit_source(value)
            continue
        if key != "records":
            decoded[key] = value
            continue
        if not is_object_sequence(value):
            raise ValueError("records must be an array")
        records: list[ContextUnitPayload] = []
        for record in value:
            if not is_object_mapping(record):
                raise ValueError("record must be an object")
            records.append(_decode_contextunit_record(record))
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
    except (ValidationError, TypeError) as error:
        raise ValueError("invalid Cell-source delete payload") from error


def encode_cell_source_result(result: CellSourceResult) -> ContextUnitPayload:
    return result.model_dump(mode="json")


def decode_cell_source_result(payload: object) -> CellSourceResult:
    _, result, _, _, _, result_schema = _models()
    if not _has_required_schema(payload, result_schema):
        raise ValueError("invalid Cell-source result payload")
    try:
        return result.model_validate_json(json_dumps(payload))
    except (ValidationError, TypeError) as error:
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
