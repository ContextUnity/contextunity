from __future__ import annotations

import hashlib

import pytest

from contextunity.forge.documentation.models import (
    ApiDocumentDetail,
    ApiDocumentRecord,
    ConfigDocumentDetail,
    ConfigDocumentRecord,
    MarkdownDocumentDetail,
    MarkdownDocumentRecord,
    ProtoDocumentDetail,
    ProtoDocumentRecord,
    RunbookDocumentDetail,
    RunbookDocumentRecord,
    decode_forge_document_record,
    encode_forge_document_record,
)

_INPUT_REVISION = hashlib.sha256(b"source").hexdigest()


def test_forge_document_records_have_one_canonical_byte_representation() -> None:
    records = (
        ApiDocumentRecord(
            schema="forge-document-record/v1",
            kind="api",
            workspace_path="services/forge/src/example.py",
            input_revision=_INPUT_REVISION,
            record_key="api:line:10",
            line_start=10,
            line_end=10,
            detail=ApiDocumentDetail(api_kind="comment", symbol="refresh", signature=None),
        ),
        MarkdownDocumentRecord(
            schema="forge-document-record/v1",
            kind="markdown",
            workspace_path="docs/guide.md",
            input_revision=_INPUT_REVISION,
            record_key="markdown:1",
            line_start=1,
            line_end=4,
            detail=MarkdownDocumentDetail(section_path=["Guide"], heading_level=1),
        ),
        ProtoDocumentRecord(
            schema="forge-document-record/v1",
            kind="proto",
            workspace_path="packages/core/protos/brain.proto",
            input_revision=_INPUT_REVISION,
            record_key="proto:Brain.SearchCells",
            line_start=12,
            line_end=16,
            detail=ProtoDocumentDetail(
                member_kind="rpc",
                service="Brain",
                rpc="SearchCells",
                request_type="ContextUnit",
                response_type="ContextUnit",
            ),
        ),
        ConfigDocumentRecord(
            schema="forge-document-record/v1",
            kind="config",
            workspace_path="services/forge/config.yaml",
            input_revision=_INPUT_REVISION,
            record_key="config:forge.docs.root",
            line_start=3,
            line_end=3,
            detail=ConfigDocumentDetail(
                config_kind="yaml_key",
                key="forge.docs.root",
                owner=None,
                annotation=None,
            ),
        ),
        RunbookDocumentRecord(
            schema="forge-document-record/v1",
            kind="runbook",
            workspace_path="docs/runbooks/deploy.md",
            input_revision=_INPUT_REVISION,
            record_key="runbook:deploy",
            line_start=6,
            line_end=9,
            detail=RunbookDocumentDetail(runbook_kind="runbook", step_key="deploy"),
        ),
    )
    golden = (
        b'{"detail":{"api_kind":"comment","signature":null,"symbol":"refresh"},'
        b'"input_revision":"41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d",'
        b'"kind":"api","line_end":10,"line_start":10,"record_key":"api:line:10",'
        b'"schema":"forge-document-record/v1","workspace_path":"services/forge/src/example.py"}',
        b'{"detail":{"heading_level":1,"section_path":["Guide"]},'
        b'"input_revision":"41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d",'
        b'"kind":"markdown","line_end":4,"line_start":1,"record_key":"markdown:1",'
        b'"schema":"forge-document-record/v1","workspace_path":"docs/guide.md"}',
        b'{"detail":{"member_kind":"rpc","request_type":"ContextUnit",'
        b'"response_type":"ContextUnit","rpc":"SearchCells","service":"Brain"},'
        b'"input_revision":"41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d",'
        b'"kind":"proto","line_end":16,"line_start":12,'
        b'"record_key":"proto:Brain.SearchCells","schema":"forge-document-record/v1",'
        b'"workspace_path":"packages/core/protos/brain.proto"}',
        b'{"detail":{"annotation":null,"config_kind":"yaml_key",'
        b'"key":"forge.docs.root","owner":null},'
        b'"input_revision":"41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d",'
        b'"kind":"config","line_end":3,"line_start":3,'
        b'"record_key":"config:forge.docs.root","schema":"forge-document-record/v1",'
        b'"workspace_path":"services/forge/config.yaml"}',
        b'{"detail":{"runbook_kind":"runbook","step_key":"deploy"},'
        b'"input_revision":"41cf6794ba4200b839c53531555f0f3998df4cbb01a4d5cb0b94e3ca5e23947d",'
        b'"kind":"runbook","line_end":9,"line_start":6,"record_key":"runbook:deploy",'
        b'"schema":"forge-document-record/v1","workspace_path":"docs/runbooks/deploy.md"}',
    )

    for record, expected in zip(records, golden, strict=True):
        encoded = encode_forge_document_record(record)

        assert encoded == expected
        assert decode_forge_document_record(encoded) == record
        assert encoded == encode_forge_document_record(decode_forge_document_record(encoded))


def test_forge_document_record_rejects_noncanonical_bytes_and_cross_variant_detail() -> None:
    record = ApiDocumentRecord(
        schema="forge-document-record/v1",
        kind="api",
        workspace_path="services/forge/src/example.py",
        input_revision=_INPUT_REVISION,
        record_key="api:line:10",
        line_start=10,
        line_end=10,
        detail=ApiDocumentDetail(api_kind="comment", symbol="refresh", signature=None),
    )
    canonical = encode_forge_document_record(record)

    with pytest.raises(ValueError, match="canonical"):
        decode_forge_document_record(canonical.replace(b",", b", ", 1))

    cross_variant = canonical.replace(b'"api_kind"', b'"section_path"')
    with pytest.raises(ValueError):
        decode_forge_document_record(cross_variant)
