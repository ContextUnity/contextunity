"""Purge-policy backend contract test support."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.permissions import Permissions

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.service.handlers import cell_write
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.source_lifecycle import compose_source_lifecycle_use_case
from contextunity.brain.storage.contracts import BrainStorageProtocol


class _CellWriteService(CellWriteHandlersMixin):
    pass


async def _assert_production_handler_purge(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = KnowledgeSourceRef(source_key="production-handler-purge")
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="purge.production_handler",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="production handler purge proof",
                    presentation=KnowledgePresentation(filename="purge-proof.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    configured = BrainConfig(
        source_lifecycle=SourceLifecycleConfig(
            purge_enabled=True,
            max_dependency_rows=50_000,
        )
    )
    set_core_config(configured)
    monkeypatch.setattr(
        cell_write,
        "extract_token_from_context",
        lambda _context: ContextToken(
            token_id="authorized-purge-client",
            permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE),
            allowed_tenants=(tenant_id,),
        ),
    )
    service = _CellWriteService.__new__(_CellWriteService)
    service.storage = store
    service.source_lifecycle_use_case = compose_source_lifecycle_use_case(store)
    service.embedder = None
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": str(uuid4()),
            "subject": {"tenant_id": tenant_id, "user_id": None},
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "production-handler-purge",
            },
            "scope_path": "purge.production_handler",
            "expected_revision_id": str(created.revision_id),
            "purge": True,
        }
    ).to_protobuf(contextunit_pb2)
    try:
        response = await service.DeleteDocument(request, SimpleNamespace())
        result = ContextUnit.from_protobuf(response).payload
        assert result["outcome"] == "purged"
        assert result["state"] == "purged"
        assert await store.query_cells(tenant_id=tenant_id) == []
    finally:
        reset_core_config()
