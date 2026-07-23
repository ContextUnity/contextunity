"""Canonical BrainCell handler contract tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.permissions import Permissions
from contextunity.core.types import JsonDict

from contextunity.brain.core.config import reset_core_config
from contextunity.brain.service.handlers.cell_search import CellSearchHandlersMixin
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.storage.postgres.models import GraphNode, SearchResult


@pytest.fixture(autouse=True)
def _reset_brain_config():
    reset_core_config()
    yield
    reset_core_config()


class _CellStorage:
    def vector_backend_available(self) -> bool:
        return False

    async def hybrid_search(self, **kwargs: object) -> list[SearchResult]:
        assert kwargs["tenant_id"] == "tenant-a"
        assert kwargs["source_types"] == ["documentation"]
        assert kwargs["metadata_filter"] == {"service": "contextunity.docs"}
        return [
            SearchResult(
                node=GraphNode(
                    id="cell-search-1",
                    tenant_id="tenant-a",
                    cell_kind="chunk",
                    content="bounded canonical result",
                    source_type="documentation",
                    source_ref="docs/test.md",
                    scope_path="docs.test",
                    content_hash="sha256:result",
                    confidence=0.8,
                    visibility="tenant",
                    metadata={"section": "contract"},
                ),
                score=0.75,
                vector_score=0.7,
                text_score=0.5,
            )
        ]

    async def delete_documentation_cells(self, **kwargs: object) -> JsonDict:
        assert kwargs["tenant_id"] == "_doc"
        assert kwargs["targets"] == [("doc-1", "hash-1")]
        return {"status": "deleted", "deleted_count": 1, "expected_count": 1}

    async def upsert_cell(self, **_kwargs: object) -> JsonDict:
        return {
            "id": "cell-1",
            "tenant_id": "tenant-a",
            "cell_kind": "fact",
            "source_type": "synthesis",
            "scope_path": "tenant_a.memory",
            "content_hash": "sha256:test",
            "confidence": 0.75,
            "visibility": "tenant",
            "created_at": "2026-07-13T00:00:00Z",
            "updated_at": "2026-07-13T00:00:00Z",
        }


class _CellService(CellSearchHandlersMixin, CellWriteHandlersMixin):
    def __init__(self) -> None:
        self.storage = _CellStorage()
        self.embedder = object()


@pytest.mark.asyncio
async def test_search_cells_returns_ranked_canonical_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_search

    token = ContextToken(
        token_id="search-test",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "query_text": "canonical result",
            "source_types": ["documentation"],
            "metadata_filter": {"service": "contextunity.docs"},
            "min_score": 0.5,
        }
    ).to_protobuf(contextunit_pb2)

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in _CellService().SearchCells(request, SimpleNamespace())
    ]

    assert responses == [
        {
            "id": "cell-search-1",
            "tenant_id": "tenant-a",
            "cell_kind": "chunk",
            "content": "bounded canonical result",
            "score": 0.75,
            "vector_score": 0.7,
            "text_score": 0.5,
            "source_type": "documentation",
            "source_ref": "docs/test.md",
            "scope_path": "docs.test",
            "scope_policy_decision": "gate_off_legacy",
            "scope_policy_max_depth": None,
            "content_hash": "sha256:result",
            "confidence": 0.8,
            "visibility": "tenant",
            "metadata": {"section": "contract"},
        }
    ]


def test_scope_policy_rejects_malformed_and_excess_depth_before_storage() -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.payloads import SearchCellsPayload
    from contextunity.brain.service.handlers.cell_search import _resolve_scope_policy

    with pytest.raises(ValueError, match="ltree-compatible"):
        SearchCellsPayload.model_validate(
            {"tenant_id": "tenant-a", "query_text": "q", "scope_path": "bad..scope"}
        )

    set_core_config(BrainConfig(scope_paths={"enabled": True, "max_depth": 2}))
    params = SearchCellsPayload.model_validate(
        {
            "tenant_id": "tenant-a",
            "query_text": "q",
            "scope_path": "system.blueprints",
            "scope_match": "descendants",
            "max_depth": 3,
        }
    )
    with pytest.raises(ValueError, match="exceeds Brain policy"):
        _resolve_scope_policy(params)


def test_scope_policy_gate_off_preserves_descendants_legacy() -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.payloads import SearchCellsPayload
    from contextunity.brain.service.handlers.cell_search import _resolve_scope_policy

    set_core_config(BrainConfig(scope_paths={"enabled": False, "max_depth": 8}))
    params = SearchCellsPayload.model_validate(
        {
            "tenant_id": "tenant-a",
            "query_text": "q",
            "scope_path": "system.blueprints",
            "scope_match": "exact",
        }
    )
    assert _resolve_scope_policy(params) == ("descendants", None, "gate_off_legacy")


@pytest.mark.asyncio
async def test_empty_scope_result_retains_applied_policy_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.service.handlers import cell_search

    class _EmptyStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[SearchResult]:
            return []

    service = _CellService()
    service.storage = _EmptyStorage()
    token = ContextToken(
        token_id="empty-scope",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    set_core_config(BrainConfig(scope_paths={"enabled": True, "max_depth": 4}))
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "query_text": "missing",
            "scope_path": "system.blueprints",
            "scope_match": "descendants",
            "scope_policy_capability": "v1",
            "max_depth": 2,
        }
    ).to_protobuf(contextunit_pb2)

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in service.SearchCells(request, SimpleNamespace())
    ]
    assert responses == [
        {
            "scope_policy_only": True,
            "scope_policy_decision": "applied",
            "scope_policy_max_depth": 2,
        }
    ]


@pytest.mark.asyncio
async def test_legacy_empty_search_keeps_the_pre_policy_empty_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.service.handlers import cell_search

    class _EmptyStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[SearchResult]:
            return []

    service = _CellService()
    service.storage = _EmptyStorage()
    token = ContextToken(
        token_id="legacy-empty",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    set_core_config(BrainConfig(scope_paths={"enabled": True, "max_depth": 4}))
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "query_text": "missing",
            "scope_path": "system.blueprints",
        }
    ).to_protobuf(contextunit_pb2)

    responses = [response async for response in service.SearchCells(request, SimpleNamespace())]
    assert responses == []


@pytest.mark.asyncio
async def test_non_scope_payload_validation_preserves_invalid_argument(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_search

    class _AbortCalled(RuntimeError):
        def __init__(self, code: object, details: str) -> None:
            self.code = code
            self.details = details
            super().__init__(details)

    class _GrpcContext:
        def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
            del metadata

        async def abort(self, code: object, details: str) -> None:
            raise _AbortCalled(code, details)

        def set_code(self, code: object) -> None:
            del code

        def set_details(self, details: str) -> None:
            del details

        def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
            return ()

    service = _CellService()
    token = ContextToken(
        token_id="invalid-query",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "query_text": "",
            "scope_match": "descendants",
            "scope_policy_capability": "v1",
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        _ = [response async for response in service.SearchCells(request, _GrpcContext())]
    assert error.value.code == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_tenant_spoof_returns_denied_before_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_search

    class _ForbiddenStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[SearchResult]:
            raise AssertionError("storage must not be called for denied scope")

    service = _CellService()
    service.storage = _ForbiddenStorage()
    token = ContextToken(
        token_id="tenant-a-only",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-b",
            "query_text": "spoof",
            "scope_path": "system.blueprints",
            "scope_match": "descendants",
            "scope_policy_capability": "v1",
        }
    ).to_protobuf(contextunit_pb2)

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in service.SearchCells(request, SimpleNamespace())
    ]
    assert responses == [
        {
            "scope_policy_only": True,
            "scope_policy_decision": "denied",
            "scope_policy_max_depth": None,
        }
    ]


def test_documentation_scope_requires_docs_authority_and_bounded_metadata() -> None:
    from contextunity.core.exceptions import SecurityError

    from contextunity.brain.payloads import SearchCellsPayload
    from contextunity.brain.service.handlers.cell_search import _validate_documentation_read

    params = SearchCellsPayload.model_validate(
        {
            "tenant_id": "_doc",
            "query_text": "architecture",
            "source_types": ["documentation"],
            "metadata_filter": {"service": "contextunity.docs"},
        }
    )
    brain_only = ContextToken(
        token_id="brain-only",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("_doc",),
    )
    with pytest.raises(SecurityError, match="docs:read"):
        _validate_documentation_read(token=brain_only, tenant_id="_doc", params=params)

    docs_token = ContextToken(
        token_id="docs",
        permissions=(Permissions.DOCS_READ,),
        allowed_tenants=("_doc",),
    )
    _validate_documentation_read(token=docs_token, tenant_id="_doc", params=params)


@pytest.mark.asyncio
async def test_ingest_document_resolves_token_tenant_and_preserves_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain import ingest
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="ingest-test",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    captured: dict[str, object] = {}

    class _IngestionService:
        def __init__(self, storage: object) -> None:
            captured["storage"] = storage

        async def ingest_document(self, **kwargs: object) -> str:
            captured.update(kwargs)
            return "document-1"

    monkeypatch.setattr(ingest, "IngestionService", _IngestionService)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "content": "bounded document",
            "source_type": "documentation",
            "metadata": {"source_path": "docs/test.md"},
        }
    ).to_protobuf(contextunit_pb2)

    response = await _CellService().IngestDocument(request, SimpleNamespace())

    assert ContextUnit.from_protobuf(response).payload == {"id": "document-1", "success": True}
    assert captured["tenant_id"] == "tenant-a"
    assert captured["content"] == "bounded document"
    assert captured["source_type"] == "documentation"


@pytest.mark.asyncio
async def test_upsert_cell_returns_canonical_storage_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="test",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "cell_kind": "fact",
            "content": "A bounded fact",
            "source_type": "synthesis",
            "scope_path": "tenant_a.memory",
            "content_hash": "sha256:test",
            "confidence": 1.0,
        }
    )

    response = await _CellService().UpsertCell(
        request.to_protobuf(contextunit_pb2),
        SimpleNamespace(),
    )
    payload = ContextUnit.from_protobuf(response).payload

    assert payload == {
        "id": "cell-1",
        "tenant_id": "tenant-a",
        "cell_kind": "fact",
        "source_type": "synthesis",
        "scope_path": "tenant_a.memory",
        "content_hash": "sha256:test",
        "confidence": 0.75,
        "visibility": "tenant",
        "created_at": "2026-07-13T00:00:00Z",
        "updated_at": "2026-07-13T00:00:00Z",
    }


@pytest.mark.asyncio
async def test_delete_documentation_cells_uses_exact_targets_and_doc_tenant_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="test",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "_doc",
            "targets": [{"cell_id": "doc-1", "content_hash": "hash-1"}],
        }
    )

    response = await _CellService().DeleteDocumentationCells(
        request.to_protobuf(contextunit_pb2),
        SimpleNamespace(),
    )

    assert ContextUnit.from_protobuf(response).payload == {
        "status": "deleted",
        "deleted_count": 1,
        "expected_count": 1,
    }
