"""Strict Core contract checks for canonical source-document lifecycle."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceResult,
    CellSourceSubject,
    CellSourceVisibility,
    NormalizationProfile,
    cell_source_command_hash,
    decode_cell_source_command,
    decode_cell_source_command_from_contextunit,
    decode_cell_source_result,
    decode_cell_source_result_from_contextunit,
    decode_delete_cell_source_command,
    encode_cell_source_command,
    encode_cell_source_result,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import JsonDict

pytestmark = pytest.mark.unit


def _source(kind: str | None = "documentation") -> CellSourceRef:
    return CellSourceRef(
        kind=kind,
        source_uri="urn:example:source-a",
        source_key="source-a",
        payload={"adapter": "contract-test"},
    )


def _record(
    *,
    page_start: int | None = None,
    page_end: int | None = None,
    payload: JsonDict | None = None,
) -> CellSourceRecord:
    return CellSourceRecord(
        record_key="root",
        search_text="strict source contract",
        title="Source title",
        url="https://example.test/source",
        locator="docs/architecture.md",
        anchor="source.record",
        page_start=page_start,
        page_end=page_end,
        raw_content_hash="sha256:raw",
        payload=payload or {"source_path": "docs/architecture.md", "symbol": "root"},
    )


def _command(
    *,
    source: CellSourceRef | None = None,
    record: CellSourceRecord | None = None,
    visibility: CellSourceVisibility = "tenant",
    subject: CellSourceSubject | None = None,
) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=subject or CellSourceSubject(tenant_id="tenant-a"),
        expected_revision_id=None,
        source=source or _source(),
        scope_path="source.contract",
        visibility=visibility,
        normalization_profile=NormalizationProfile(
            profile_id="contract-test",
            profile_version="1.0.0",
        ),
        records=(record or _record(),),
    )


@pytest.mark.parametrize("kind", ("knowledge", "book", "qa", "video", "web", "audio", None))
def test_generic_source_and_open_record_json_round_trip(kind: str | None) -> None:
    command = _command(
        source=_source(kind),
        record=_record(
            page_start=3,
            page_end=4,
            payload={"source_path": "docs/architecture.md", "symbol": "root"},
        ),
    )

    assert decode_cell_source_command(encode_cell_source_command(command)) == command
    assert cell_source_command_hash(command).startswith("sha256:")


def test_open_cell_source_ref_and_record_contract() -> None:
    source_ref = CellSourceRef(
        kind="book",
        source_uri="urn:isbn:9780131103627",
        source_key="k-and-r",
        payload={"edition": 2},
    )
    assert source_ref.kind == "book"
    assert source_ref.source_uri == "urn:isbn:9780131103627"
    assert source_ref.source_key == "k-and-r"
    assert source_ref.payload == {"edition": 2}

    record = CellSourceRecord(
        record_key="ch1-p5",
        search_text="A tutorial introduction to C.",
        title="The C Programming Language",
        url="https://example.com/k-and-r",
        locator="chapter-1",
        anchor="section-1.1",
        page_start=5,
        page_end=6,
        raw_content_hash="sha256:abcd",
        payload={"notes": "sample"},
    )
    assert record.title == "The C Programming Language"
    assert record.url == "https://example.com/k-and-r"
    assert record.locator == "chapter-1"
    assert record.anchor == "section-1.1"
    assert record.page_start == 5
    assert record.page_end == 6
    assert record.raw_content_hash == "sha256:abcd"
    assert record.payload == {"notes": "sample"}

    import contextunity.core.cell_source as cs

    removed = (
        "KnowledgePresentation",
        "BookPresentation",
        "QaPresentation",
        "VideoPresentation",
        "WebPresentation",
        "DocumentationPresentation",
        "CellSourcePresentation",
        "KnowledgeSourceRef",
        "BookSourceRef",
        "QaSourceRef",
        "VideoSourceRef",
        "WebSourceRef",
        "DocumentSourceRef",
        "IngestionKind",
    )
    assert all(not hasattr(cs, name) for name in removed)


def test_public_cell_source_command_rejects_unrecognized_record_fields() -> None:
    command = _command().model_dump(mode="json")
    forged_record = {**command["records"][0], "adapter_detail": "base64:e30="}

    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**command, "records": [forged_record]})


def test_unknown_or_legacy_cell_source_payloads_reject() -> None:
    valid = _command().model_dump(mode="json")

    with pytest.raises(ValueError):
        decode_cell_source_command({**valid, "content": "legacy"})
    invalid_source = {
        **valid,
        "source": {"source_family": "ingestion", "ingestion_kind": "audio"},
    }
    with pytest.raises(ValueError):
        decode_cell_source_command(invalid_source)
    with pytest.raises(ValueError):
        decode_cell_source_result({"schema": "contextunity.cell-source-result/v0"})


def test_cell_source_wire_decoders_require_schema_and_required_fields() -> None:
    command_payload = encode_cell_source_command(_command())
    with pytest.raises(ValueError):
        decode_cell_source_command({key: value for key, value in command_payload.items() if key != "schema"})
    with pytest.raises(ValueError):
        decode_cell_source_command({key: value for key, value in command_payload.items() if key != "source"})
    with pytest.raises(ValueError):
        decode_cell_source_command(
            {
                **command_payload,
                "source": {"kind": "book", "source_uri": "urn:book:item"},
            }
        )

    delete = decode_delete_cell_source_command(
        {
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": str(uuid4()),
            "subject": {"tenant_id": "tenant-a"},
            "source": {
                "kind": "knowledge",
                "source_uri": "urn:knowledge:item",
                "source_key": "knowledge-a",
            },
            "scope_path": None,
            "expected_revision_id": str(uuid4()),
        }
    )
    delete_payload = delete.model_dump(mode="json")
    with pytest.raises(ValueError):
        decode_delete_cell_source_command({key: value for key, value in delete_payload.items() if key != "scope_path"})
    with pytest.raises(ValueError):
        decode_delete_cell_source_command({key: value for key, value in delete_payload.items() if key != "schema"})

    result = decode_cell_source_result(
        {
            "schema": "contextunity.cell-source-result/v1",
            "outcome": "created",
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "state": "active",
            "record_count": 1,
        }
    )
    result_payload = encode_cell_source_result(result)
    with pytest.raises(ValueError):
        decode_cell_source_result({key: value for key, value in result_payload.items() if key != "schema"})
    with pytest.raises(ValueError):
        decode_cell_source_result({key: value for key, value in result_payload.items() if key != "record_count"})


def test_cell_source_wire_decoders_reject_scalar_coercion() -> None:
    command_payload = encode_cell_source_command(_command())
    with pytest.raises(ValueError):
        decode_cell_source_command({**command_payload, "reactivate_deleted": 1})

    delete_payload = {
        "schema": "contextunity.cell-source-delete/v1",
        "operation_id": str(uuid4()),
        "subject": {"tenant_id": "tenant-a"},
        "source": {
            "kind": "knowledge",
            "source_uri": "urn:knowledge:item",
            "source_key": "knowledge-a",
        },
        "scope_path": None,
        "expected_revision_id": str(uuid4()),
        "purge": "false",
    }
    with pytest.raises(ValueError):
        decode_delete_cell_source_command(delete_payload)

    result_payload = encode_cell_source_result(
        CellSourceResult(
            outcome="created",
            source_id=uuid4(),
            revision_id=uuid4(),
            previous_revision_id=None,
            state="active",
            record_count=1,
        )
    )
    with pytest.raises(ValueError):
        decode_cell_source_result({**result_payload, "record_count": "1"})
    with pytest.raises(ValueError):
        decode_cell_source_result({**result_payload, "record_count": 1.0})


def test_contextunit_decoders_restore_lossless_integer_fields() -> None:
    command = _command(record=_record(page_start=3, page_end=4))
    command_wire_payload = ContextUnit.from_protobuf(
        ContextUnit(payload=encode_cell_source_command(command)).to_protobuf(contextunit_pb2)
    ).payload
    assert decode_cell_source_command_from_contextunit(command_wire_payload) == command

    result = CellSourceResult(
        outcome="created",
        source_id=uuid4(),
        revision_id=uuid4(),
        previous_revision_id=None,
        state="active",
        record_count=1,
    )
    result_wire_payload = ContextUnit.from_protobuf(
        ContextUnit(payload=encode_cell_source_result(result)).to_protobuf(contextunit_pb2)
    ).payload
    assert decode_cell_source_result_from_contextunit(result_wire_payload) == result


def test_cell_source_payloads_reject_nul_before_backend_specific_storage() -> None:
    with pytest.raises(ValueError, match="must not contain NUL"):
        CellSourceRecord(record_key="record", search_text="not portable\x00text")


def test_user_visibility_requires_a_subject_user() -> None:
    command = _command().model_dump(mode="json")
    with pytest.raises(ValueError):
        decode_cell_source_command({**command, "visibility": "user"})
