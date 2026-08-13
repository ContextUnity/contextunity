from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.core import ContextToken, contextunit_pb2
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain.knowledge import KnowledgeMixin

from contextunity.brain.ingestion.publisher import publish_private_ingestion
from contextunity.brain.service.handlers import cell_write
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.source_lifecycle import compose_source_lifecycle_use_case
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


class _Service(CellWriteHandlersMixin):
    pass


class _Context:
    def set_trailing_metadata(self, metadata: object) -> None:
        del metadata

    async def abort(self, code: object, details: str) -> None:
        del code
        raise RuntimeError(details)

    def set_code(self, code: object) -> None:
        del code

    def set_details(self, details: str) -> None:
        del details

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


class _Stub:
    def __init__(self, service: _Service) -> None:
        self._service = service

    async def IngestDocument(self, request: object, metadata: object = ()) -> object:
        del metadata
        return await self._service.IngestDocument(request, _Context())


class _Client(KnowledgeMixin):
    def __init__(self, stub: _Stub) -> None:
        self._stub = stub
        self._cu_pb2 = contextunit_pb2

    def _get_metadata(self) -> tuple[tuple[str, str], ...]:
        return ()


@pytest.mark.asyncio
async def test_private_ingestion_publishes_through_sdk_handler_and_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shadow = tmp_path / "shadow" / "knowledge.jsonl"
    shadow.parent.mkdir(parents=True)
    shadow.write_text(
        json.dumps(
            {
                "id": "knowledge:root",
                "input_text": "private ingestion production marker",
                "struct_data": {"filename": "knowledge.md", "description": "Knowledge"},
                "source_type": "knowledge",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    service = _Service.__new__(_Service)
    service.storage = store
    service.source_lifecycle_use_case = compose_source_lifecycle_use_case(store)
    service.embedder = None
    token = ContextToken(
        token_id="private-ingestion-proof",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
        agent_id="service:brain-ingestion",
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)

    [result] = await publish_private_ingestion(
        assets_root=tmp_path,
        brain=_Client(_Stub(service)),
        tenant_id="tenant-a",
        scope_path="private.ingestion",
    )

    assert result.outcome == "created"
    [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="private.ingestion")
    assert cell["content"] == "private ingestion production marker"
    assert cell["metadata"]["ingestion_kind"] == "knowledge"
