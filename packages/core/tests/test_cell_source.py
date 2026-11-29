"""Unit coverage for the generic Cell-source models and wire codecs."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import cell_source as cell_source_module
from contextunity.core import contextunit_pb2
from contextunity.core.cell_source import (
    CELL_SOURCE_MAX_RECORD_BYTES,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    CellSourceVisibility,
    NormalizationProfile,
    decode_cell_source_command,
    decode_cell_source_command_from_contextunit,
    encode_cell_source_command,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import JsonDict, is_object_mapping, is_object_sequence

pytestmark = pytest.mark.unit


def _source(*, kind: str | None = "audio", source_key: str = "source-a") -> CellSourceRef:
    return CellSourceRef(
        kind=kind,
        source_uri=f"urn:example:{source_key}",
        source_key=source_key,
        payload={"producer": "unit-test"},
    )


def _record(
    *,
    record_key: str = "record-a",
    search_text: str = "A generic source record.",
    page_start: int | None = None,
    page_end: int | None = None,
    payload: JsonDict | None = None,
) -> CellSourceRecord:
    return CellSourceRecord(
        record_key=record_key,
        search_text=search_text,
        title="Source section",
        url="https://example.test/source",
        locator="chapter-1",
        anchor="section-1",
        page_start=page_start,
        page_end=page_end,
        raw_content_hash="sha256:raw",
        payload=payload if payload is not None else {"language": "en", "tags": ["sample"]},
    )


def _command(
    records: tuple[CellSourceRecord, ...],
    *,
    visibility: CellSourceVisibility = "tenant",
    subject: CellSourceSubject | None = None,
) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=subject or CellSourceSubject(tenant_id="tenant-a"),
        expected_revision_id=None,
        source=_source(),
        scope_path="source.contract",
        visibility=visibility,
        normalization_profile=NormalizationProfile(
            profile_id="cell-source-test",
            profile_version="1.0.0",
        ),
        records=records,
    )


def test_cell_source_ref_validates_open_fields_and_serializes_json() -> None:
    source = CellSourceRef(
        kind="audio/custom",
        source_uri="urn:media:episode-7",
        source_key="episode-7",
        payload={"duration_seconds": 90, "producer": "recorder"},
    )

    assert source.model_dump(mode="json") == {
        "kind": "audio/custom",
        "source_uri": "urn:media:episode-7",
        "source_key": "episode-7",
        "payload": {"duration_seconds": 90, "producer": "recorder"},
    }
    assert CellSourceRef(source_uri="urn:generic:item", source_key="item").kind is None


def test_cell_source_ref_requires_valid_json_payload_and_nonempty_kind() -> None:
    with pytest.raises(ValueError):
        CellSourceRef(
            kind="",
            source_uri="urn:media:item",
            source_key="item",
        )

    with pytest.raises(ValueError):
        CellSourceRef.model_validate(
            {
                "kind": "audio",
                "source_uri": "urn:media:item",
                "source_key": "item",
                "payload": {"binary": object()},
            }
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("kind", "Cafe\u0301"),
        ("source_uri", "urn:source:Cafe\u0301"),
        ("source_key", "Cafe\u0301"),
    ],
)
def test_cell_source_ref_rejects_non_nfc_string_fields(field: str, value: str) -> None:
    values: dict[str, str] = {
        "kind": "audio",
        "source_uri": "urn:source:item",
        "source_key": "item",
    }
    values[field] = value

    with pytest.raises(ValueError, match=f"{field} must be NFC"):
        CellSourceRef.model_validate(values)


def test_cell_source_record_rejects_reversed_page_range() -> None:
    with pytest.raises(ValueError, match="page_end must not precede page_start"):
        _record(page_start=9, page_end=8)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("record_key", "Cafe\u0301"),
        ("search_text", "Cafe\u0301"),
        ("title", "Cafe\u0301"),
        ("url", "https://example.test/Cafe\u0301"),
        ("locator", "Cafe\u0301"),
        ("anchor", "Cafe\u0301"),
        ("raw_content_hash", "sha256:Cafe\u0301"),
    ],
)
def test_cell_source_record_rejects_non_nfc_text_fields(field: str, value: str) -> None:
    values: dict[str, str] = {"record_key": "record", "search_text": "text"}
    values[field] = value

    with pytest.raises(ValueError, match=f"{field} must be NFC"):
        CellSourceRecord.model_validate(values)


def test_cell_source_record_rejects_nul_in_text_and_payload() -> None:
    with pytest.raises(ValueError, match="must not contain NUL"):
        CellSourceRecord(record_key="record", search_text="not\x00portable")

    with pytest.raises(ValueError, match="must not contain NUL"):
        CellSourceRecord(
            record_key="record",
            search_text="portable",
            payload={"metadata": "not\x00portable"},
        )


def test_cell_source_record_enforces_utf8_field_and_serialized_byte_limits() -> None:
    with pytest.raises(ValueError, match="search_text exceeds its UTF-8 byte limit"):
        CellSourceRecord(
            record_key="record",
            search_text="é" * (CELL_SOURCE_MAX_RECORD_BYTES // 2 + 1),
        )

    with pytest.raises(ValueError, match="source record exceeds the UTF-8 byte budget"):
        CellSourceRecord(
            record_key="record",
            search_text="valid text",
            payload={"body": "x" * CELL_SOURCE_MAX_RECORD_BYTES},
        )


def test_cell_source_command_rejects_duplicate_record_keys() -> None:
    records = (_record(record_key="same"), _record(record_key="same"))

    with pytest.raises(ValueError, match="record_key values must be unique"):
        _command(records)


def test_cell_source_command_user_visibility_requires_subject_user() -> None:
    with pytest.raises(ValueError, match="user visibility requires subject.user_id"):
        _command((_record(),), visibility="user")

    command = _command(
        (_record(),),
        visibility="user",
        subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
    )
    assert command.visibility == "user"


def test_cell_source_command_enforces_total_revision_byte_limit() -> None:
    large_text = "x" * 900_000
    records = tuple(_record(record_key=f"record-{index}", search_text=large_text) for index in range(12))

    with pytest.raises(ValueError, match="source revision exceeds the UTF-8 byte budget"):
        _command(records)


def test_cell_source_command_json_codec_round_trip_preserves_open_fields() -> None:
    command = _command((_record(page_start=3, page_end=5),))

    assert decode_cell_source_command(encode_cell_source_command(command)) == command


def test_cell_source_command_contextunit_codec_restores_integral_page_numbers() -> None:
    command = _command((_record(page_start=3, page_end=5),))
    wire_payload = ContextUnit.from_protobuf(
        ContextUnit(payload=encode_cell_source_command(command)).to_protobuf(contextunit_pb2)
    ).payload

    assert decode_cell_source_command_from_contextunit(wire_payload) == command


def test_cell_source_command_wire_codec_rejects_missing_schema_and_extra_fields() -> None:
    command_payload = encode_cell_source_command(_command((_record(),)))
    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command({key: value for key, value in command_payload.items() if key != "schema"})

    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command({key: value for key, value in command_payload.items() if key != "records"})

    records = command_payload["records"]
    assert is_object_sequence(records)
    record = records[0]
    assert is_object_mapping(record)
    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command(
            {
                **command_payload,
                "records": [{**record, "adapter_detail": "base64:e30="}],
            }
        )


def test_cell_source_command_rejects_legacy_closed_source_shape() -> None:
    command_payload = encode_cell_source_command(_command((_record(),)))

    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command(
            {
                **command_payload,
                "source": {
                    "source_family": "ingestion",
                    "ingestion_kind": "book",
                    "book_key": "book-a",
                },
            }
        )


def test_eliminated_source_models_are_not_exported() -> None:
    removed = (
        "KnowledgeSourceRef",
        "BookSourceRef",
        "QaSourceRef",
        "VideoSourceRef",
        "WebSourceRef",
        "DocumentSourceRef",
        "KnowledgePresentation",
        "BookPresentation",
        "QaPresentation",
        "VideoPresentation",
        "WebPresentation",
        "DocumentationPresentation",
        "CellSourcePresentation",
        "IngestionKind",
    )

    assert all(name not in cell_source_module.__all__ for name in removed)
    assert all(not hasattr(cell_source_module, name) for name in removed)


@pytest.mark.parametrize("value", (float("nan"), float("inf"), float("-inf")))
def test_payload_rejects_non_finite_numbers(value: float) -> None:
    with pytest.raises(ValueError, match="must not contain non-finite numbers"):
        CellSourceRef(source_uri="urn:test:uri", source_key="k", payload={"bad": value})

    with pytest.raises(ValueError, match="must not contain non-finite numbers"):
        CellSourceRecord(record_key="k", search_text="txt", payload={"nested": {"bad": value}})


@pytest.mark.parametrize("value", (9_007_199_254_740_992, -9_007_199_254_740_992, 10**20))
def test_payload_rejects_integers_exceeding_struct_lossless_range(value: int) -> None:
    with pytest.raises(ValueError, match="exceeds Struct lossless integer range"):
        CellSourceRef(source_uri="urn:test:uri", source_key="k", payload={"overflow": value})

    with pytest.raises(ValueError, match="exceeds Struct lossless integer range"):
        CellSourceRecord(record_key="k", search_text="txt", payload={"nested": {"overflow": value}})


def test_source_payload_bytes_bounded_by_record_limit() -> None:
    oversized: JsonDict = {"big": "x" * (CELL_SOURCE_MAX_RECORD_BYTES + 1)}
    with pytest.raises(ValueError, match="source metadata exceeds the UTF-8 byte budget"):
        CellSourceRef(source_uri="urn:test:uri", source_key="k", payload=oversized)


def test_command_revision_budget_includes_source_metadata() -> None:
    # 5 MB source payload + 6 MB record text exceeds 10 MB CELL_SOURCE_MAX_REVISION_BYTES
    big_source = CellSourceRef(
        source_uri="urn:test:uri",
        source_key="k",
        payload={"data": "x" * (500_000)},  # 500 KB
    )
    # create records that together with big_source fit within max record, but exceed revision budget if we had 10 MB total
    # Let's test exact boundary:
    from contextunity.core.cell_source import CELL_SOURCE_MAX_REVISION_BYTES, cell_source_ref_bytes

    source_bytes = cell_source_ref_bytes(big_source)
    # Make record bytes consume the rest plus 10 bytes
    rec_text_len = CELL_SOURCE_MAX_RECORD_BYTES - 1000
    # Create enough records to push over CELL_SOURCE_MAX_REVISION_BYTES
    num_records = (CELL_SOURCE_MAX_REVISION_BYTES - source_bytes) // rec_text_len + 1
    records = tuple(CellSourceRecord(record_key=f"rec-{i}", search_text="y" * rec_text_len) for i in range(num_records))
    with pytest.raises(ValueError, match="source revision exceeds the UTF-8 byte budget"):
        CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a"),
            expected_revision_id=None,
            source=big_source,
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="test", profile_version="1.0.0"),
            records=records,
        )


def test_payload_canonicalizes_float_integers() -> None:
    source = CellSourceRef(source_uri="urn:test:uri", source_key="k", payload={"count": 42.0})
    assert isinstance(source.payload["count"], int)
    assert source.payload["count"] == 42

    record = CellSourceRecord(record_key="k", search_text="txt", payload={"nested": {"n": 0.0}})
    from typing import cast

    nested = cast(dict[str, object], record.payload["nested"])
    assert isinstance(nested["n"], int)
    assert nested["n"] == 0


def test_contextunit_payload_number_round_trip_preserves_hashes_and_types() -> None:
    from contextunity.core.cell_source import cell_source_command_hash

    command = _command(
        (_record(payload={"count": 42, "ratio": 3.14, "nested": {"zero": 0}}),),
    )
    wire = ContextUnit.from_protobuf(
        ContextUnit(payload=encode_cell_source_command(command)).to_protobuf(contextunit_pb2)
    ).payload
    decoded = decode_cell_source_command_from_contextunit(wire)

    rec_payload = decoded.records[0].payload
    assert rec_payload["count"] == 42
    assert isinstance(rec_payload["count"], int)
    assert rec_payload["ratio"] == 3.14
    assert isinstance(rec_payload["ratio"], float)
    from typing import cast

    nested = cast(dict[str, object], rec_payload["nested"])
    assert nested["zero"] == 0
    assert isinstance(nested["zero"], int)

    assert cell_source_command_hash(command) == cell_source_command_hash(decoded)
    assert command == decoded


def test_record_page_coordinates_enforce_safe_integer_bounds() -> None:
    from contextunity.core.cell_source import (
        PROTOBUF_STRUCT_MAX_SAFE_INTEGER,
        cell_source_command_hash,
    )
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _record(page_start=PROTOBUF_STRUCT_MAX_SAFE_INTEGER + 2)

    with pytest.raises(ValidationError):
        _record(page_end=PROTOBUF_STRUCT_MAX_SAFE_INTEGER + 2)

    command = _command(
        (
            _record(
                page_start=PROTOBUF_STRUCT_MAX_SAFE_INTEGER,
                page_end=PROTOBUF_STRUCT_MAX_SAFE_INTEGER,
            ),
        )
    )
    wire = ContextUnit.from_protobuf(
        ContextUnit(payload=encode_cell_source_command(command)).to_protobuf(contextunit_pb2)
    ).payload
    decoded = decode_cell_source_command_from_contextunit(wire)

    rec = decoded.records[0]
    assert rec.page_start == PROTOBUF_STRUCT_MAX_SAFE_INTEGER
    assert isinstance(rec.page_start, int)
    assert rec.page_end == PROTOBUF_STRUCT_MAX_SAFE_INTEGER
    assert isinstance(rec.page_end, int)

    assert cell_source_command_hash(command) == cell_source_command_hash(decoded)
    assert command == decoded


def test_codecs_reject_non_json_or_invalid_key_payloads() -> None:
    from datetime import date
    from typing import cast

    from contextunity.core.cell_source import (
        CELL_SOURCE_COMMAND_SCHEMA,
        CELL_SOURCE_DELETE_SCHEMA,
        CELL_SOURCE_RESULT_SCHEMA,
        decode_cell_source_result,
        decode_delete_cell_source_command,
    )

    bad_dict = cast(dict[str, object], {1: "non-string-key", "schema": CELL_SOURCE_COMMAND_SCHEMA})
    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command(bad_dict)

    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command({"schema": CELL_SOURCE_COMMAND_SCHEMA, "invalid_val": date(2026, 1, 1)})

    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command({"schema": CELL_SOURCE_COMMAND_SCHEMA, "invalid_val": b"bytes-not-json"})

    bad_delete = cast(dict[str, object], {1: "key", "schema": CELL_SOURCE_DELETE_SCHEMA})
    with pytest.raises(ValueError, match="invalid Cell-source delete payload"):
        decode_delete_cell_source_command(bad_delete)

    bad_result = cast(dict[str, object], {1: "key", "schema": CELL_SOURCE_RESULT_SCHEMA})
    with pytest.raises(ValueError, match="invalid Cell-source result payload"):
        decode_cell_source_result(bad_result)
