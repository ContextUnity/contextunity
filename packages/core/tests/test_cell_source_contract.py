"""Strict Core contract checks for canonical source-document lifecycle."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.cell_source import (
    BookPresentation,
    BookSourceRef,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    DocumentationPresentation,
    DocumentSourceRef,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    QaPresentation,
    QaSourceRef,
    VideoPresentation,
    VideoSourceRef,
    WebPresentation,
    WebSourceRef,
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


def _command(source: object, presentation: object) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a"),
        expected_revision_id=None,
        source=source,
        scope_path="source.contract",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="contract-test",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="strict source contract",
                presentation=presentation,
            ),
        ),
    )


@pytest.mark.parametrize(
    ("source", "presentation"),
    [
        (
            KnowledgeSourceRef(source_key="knowledge-a"),
            KnowledgePresentation(filename="knowledge.txt"),
        ),
        (
            BookSourceRef(book_key="book-a"),
            BookPresentation(book_title="Book", chapter="One"),
        ),
        (
            QaSourceRef(session_key="qa-a"),
            QaPresentation(question="Question?", answer="Answer."),
        ),
        (
            VideoSourceRef(video_id="video-a"),
            VideoPresentation(video_id="video-a", timestamp_seconds=1.5),
        ),
        (
            WebSourceRef(crawl_seed_url="https://example.test"),
            WebPresentation(url="https://example.test/page"),
        ),
    ],
)
def test_ingestion_source_and_presentation_unions_round_trip(
    source: object,
    presentation: object,
) -> None:
    command = _command(source, presentation)
    assert decode_cell_source_command(encode_cell_source_command(command)) == command
    assert cell_source_command_hash(command).startswith("sha256:")


def test_documentation_source_requires_matching_typed_presentation() -> None:
    command = CellSourceCommand(
        schema="contextunity.cell-source-command/v1",
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="_doc"),
        expected_revision_id=None,
        source=DocumentSourceRef(source_path="docs/architecture.md"),
        scope_path="docs.architecture",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="documentation-symbols",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="architecture",
                presentation=DocumentationPresentation(
                    source_path="docs/architecture.md",
                    symbol="root",
                    doc_type="architecture",
                ),
            ),
        ),
    )
    assert decode_cell_source_command(command.model_dump(mode="json")) == command


def test_public_cell_source_command_rejects_adapter_detail() -> None:
    command = _command(
        DocumentSourceRef(source_path="docs/guide.md"),
        DocumentationPresentation(
            source_path="docs/guide.md",
            symbol="markdown:1",
            doc_type="guide",
        ),
    ).model_dump(mode="json")
    forged_record = {**command["records"][0], "adapter_detail": "base64:e30="}

    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**command, "records": [forged_record]})


@pytest.mark.parametrize("source_path", ("/docs/guide.md", "docs/../guide.md", "docs\\guide.md"))
def test_documentation_source_path_must_be_normalized(source_path: str) -> None:
    with pytest.raises(ValueError, match="normalized repository-relative POSIX path"):
        DocumentSourceRef(source_path=source_path)


def test_unknown_or_legacy_cell_source_payloads_reject() -> None:
    valid = _command(
        KnowledgeSourceRef(source_key="knowledge-a"),
        KnowledgePresentation(filename="knowledge.txt"),
    ).model_dump(mode="json")
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**valid, "content": "legacy"})
    invalid_source = {**valid, "source": {"source_family": "ingestion", "ingestion_kind": "audio"}}
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command(invalid_source)
    with pytest.raises(ValueError, match="invalid Cell-source result"):
        decode_cell_source_result({"schema": "contextunity.cell-source-result/v0"})


def test_cell_source_wire_decoders_require_explicit_schema_discriminators() -> None:
    command = _command(
        KnowledgeSourceRef(source_key="knowledge-a"),
        KnowledgePresentation(filename="knowledge.txt"),
    )
    command_payload = encode_cell_source_command(command)
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({key: value for key, value in command_payload.items() if key != "schema"})

    delete = DeleteCellSourceCommand(
        schema="contextunity.cell-source-delete/v1",
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a"),
        source=KnowledgeSourceRef(source_key="knowledge-a"),
        scope_path=None,
        expected_revision_id=uuid4(),
    )
    delete_payload = delete.model_dump(mode="json")
    with pytest.raises(ValueError, match="invalid Cell-source delete"):
        decode_delete_cell_source_command(
            {key: value for key, value in delete_payload.items() if key != "scope_path"}
        )
    with pytest.raises(ValueError, match="invalid Cell-source delete"):
        decode_delete_cell_source_command(
            {key: value for key, value in delete.model_dump(mode="json").items() if key != "schema"}
        )

    result = CellSourceResult(
        schema="contextunity.cell-source-result/v1",
        outcome="created",
        source_id=uuid4(),
        revision_id=uuid4(),
        previous_revision_id=None,
        state="active",
        record_count=1,
    )
    result_payload = encode_cell_source_result(result)
    with pytest.raises(ValueError, match="invalid Cell-source result"):
        decode_cell_source_result({key: value for key, value in result_payload.items() if key != "schema"})


def test_cell_source_wire_decoders_reject_scalar_coercion() -> None:
    command_payload = encode_cell_source_command(
        _command(
            KnowledgeSourceRef(source_key="knowledge-a"),
            KnowledgePresentation(filename="knowledge.txt"),
        )
    )
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**command_payload, "reactivate_deleted": 1})

    delete_payload = {
        "schema": "contextunity.cell-source-delete/v1",
        "operation_id": str(uuid4()),
        "subject": {"tenant_id": "tenant-a"},
        "source": {
            "source_family": "ingestion",
            "ingestion_kind": "knowledge",
            "source_key": "knowledge-a",
        },
        "scope_path": None,
        "expected_revision_id": str(uuid4()),
        "purge": "false",
    }
    with pytest.raises(ValueError, match="invalid Cell-source delete"):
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
    with pytest.raises(ValueError, match="invalid Cell-source result"):
        decode_cell_source_result({**result_payload, "record_count": "1"})
    with pytest.raises(ValueError, match="invalid Cell-source result"):
        decode_cell_source_result({**result_payload, "record_count": 1.0})


def test_contextunit_decoders_restore_only_lossless_struct_integers() -> None:
    command = _command(
        BookSourceRef(book_key="book-a"),
        BookPresentation(book_title="Book", page_start=3, page_end=4),
    )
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
    payload = _command(
        KnowledgeSourceRef(source_key="knowledge-a"),
        KnowledgePresentation(filename="knowledge.txt"),
    ).model_dump(mode="json")
    nul_record = {**payload["records"][0], "search_text": "not portable\x00text"}
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**payload, "records": [nul_record]})


def test_user_visibility_requires_a_subject_user() -> None:
    payload = _command(
        KnowledgeSourceRef(source_key="knowledge-user"),
        KnowledgePresentation(filename="knowledge.txt"),
    ).model_dump(mode="json")
    with pytest.raises(ValueError, match="invalid Cell-source command"):
        decode_cell_source_command({**payload, "visibility": "user"})
