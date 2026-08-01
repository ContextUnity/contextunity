"""Canonical BrainCell handler contract tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.permissions import Permissions
from contextunity.core.types import JsonDict

from contextunity.brain.core.config import reset_core_config
from contextunity.brain.service.handlers.cell_search import CellSearchHandlersMixin
from contextunity.brain.service.handlers.cell_write import CellWriteHandlersMixin
from contextunity.brain.storage.postgres.models import CellSearchResult, StoredCell


@pytest.fixture(autouse=True)
def _reset_brain_config():
    reset_core_config()
    yield
    reset_core_config()


class _CellStorage:
    def __init__(self) -> None:
        self.last_upsert: dict[str, object] | None = None

    def vector_backend_available(self) -> bool:
        return False

    async def hybrid_search(self, **kwargs: object) -> list[CellSearchResult]:
        assert kwargs["tenant_id"] == "tenant-a"
        assert kwargs["cell_kinds"] is None
        assert kwargs["source_types"] == ["documentation"]
        assert kwargs["metadata_filter"] == {"service": "contextunity.docs"}
        return [
            CellSearchResult(
                node=StoredCell(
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

    async def upsert_cell(self, **kwargs: object) -> JsonDict:
        self.last_upsert = dict(kwargs)
        return {
            "id": "cell-1",
            "tenant_id": "tenant-a",
            "cell_kind": "fact",
            "source_type": kwargs.get("source_type") or "manual",
            "scope_path": "tenant_a.memory",
            "content_hash": kwargs["content_hash"],
            "confidence": 0.75,
            "visibility": "tenant",
            "created_at": "2026-07-13T00:00:00Z",
            "updated_at": "2026-07-13T00:00:00Z",
        }


class _CorruptUpsertStorage(_CellStorage):
    async def upsert_cell(self, **kwargs: object) -> JsonDict:
        result = await super().upsert_cell(**kwargs)
        result["visibility"] = "internal"
        return result


class _CorruptQueryStorage(_CellStorage):
    async def query_cells(self, **_kwargs: object) -> list[JsonDict]:
        return [
            {
                "id": "valid-first",
                "tenant_id": "tenant-a",
                "cell_kind": "documentation",
                "content": "must not stream",
                "visibility": "tenant",
            },
            {
                "id": "corrupt-second",
                "tenant_id": "tenant-a",
                "cell_kind": "documentation",
                "content": "must not leak",
                "visibility": "internal",
            },
        ]


class _CellService(CellSearchHandlersMixin, CellWriteHandlersMixin):
    def __init__(self, storage: _CellStorage | None = None) -> None:
        from contextunity.brain.core.config import get_core_config
        from contextunity.brain.search_cells import build_search_cells_use_case
        from contextunity.brain.service.read_bulkhead import get_brain_read_bulkhead

        self.storage = storage or _CellStorage()
        self.embedder = object()
        self.search_cells_use_case = build_search_cells_use_case(
            storage=self.storage,
            embedder=self.embedder,
            bulkhead=get_brain_read_bulkhead(),
            config=get_core_config(),
        )


def _canonical_request(
    *,
    tenant_id: str = "tenant-a",
    scope: JsonDict | None = None,
) -> contextunit_pb2.ContextUnit:
    return ContextUnit(
        payload={
            "tenant_id": tenant_id,
            "query_text": "canonical result",
            "scope": scope or {"mode": "tenant"},
            "source_types": ["documentation"],
            "metadata_filter": {"service": "contextunity.docs"},
            "limit": 10,
        }
    ).to_protobuf(contextunit_pb2)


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


@pytest.mark.asyncio
async def test_query_cells_validates_complete_page_before_first_streamed_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="query-test",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(payload={"tenant_id": "tenant-a", "limit": 10}).to_protobuf(
        contextunit_pb2
    )
    responses: list[contextunit_pb2.ContextUnit] = []

    with pytest.raises(_AbortCalled) as exc_info:
        async for response in _CellService(_CorruptQueryStorage()).QueryCells(
            request,
            _GrpcContext(),
        ):
            responses.append(response)

    assert responses == []
    assert "BRAIN_CELL_DATA_CONTRACT_ERROR" in exc_info.value.details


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

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in _CellService().SearchCells(
            _canonical_request(),
            SimpleNamespace(),
        )
    ]

    assert responses == [
        {
            "kind": "cell",
            "cell": {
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
                "content_hash": "sha256:result",
                "confidence": 0.8,
                "visibility": "tenant",
                "metadata": {"section": "contract"},
            },
        },
        {
            "kind": "summary",
            "summary": {
                "decision": "applied",
                "effective_scope": {"mode": "tenant"},
            },
        },
    ]


@pytest.mark.asyncio
async def test_empty_search_still_returns_one_applied_summary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.service.handlers import cell_search

    class _EmptyStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[CellSearchResult]:
            return []

    service = _CellService(_EmptyStorage())
    token = ContextToken(
        token_id="empty-scope",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    set_core_config(BrainConfig(search_cells={"enabled": True, "max_descendant_depth": 4}))

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in service.SearchCells(
            _canonical_request(
                scope={
                    "mode": "descendants",
                    "path": "system.blueprints",
                    "max_depth": 2,
                }
            ),
            SimpleNamespace(),
        )
    ]

    assert responses == [
        {
            "kind": "summary",
            "summary": {
                "decision": "applied",
                "effective_scope": {
                    "mode": "descendants",
                    "path": "system.blueprints",
                    "max_depth": 2,
                },
            },
        }
    ]


@pytest.mark.asyncio
async def test_gate_off_returns_only_one_typed_summary_after_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import BrainConfig, set_core_config
    from contextunity.brain.service.handlers import cell_search

    class _ForbiddenStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[CellSearchResult]:
            raise AssertionError("gate-off must precede storage")

    set_core_config(BrainConfig(search_cells={"enabled": False, "max_descendant_depth": 4}))
    service = _CellService(_ForbiddenStorage())
    token = ContextToken(
        token_id="gate-off",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)

    responses = [
        ContextUnit.from_protobuf(response).payload
        async for response in service.SearchCells(
            _canonical_request(),
            SimpleNamespace(),
        )
    ]

    assert responses == [{"kind": "summary", "summary": {"decision": "gate_off"}}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    (
        {
            "tenant_id": "tenant-a",
            "query_text": "",
            "scope": {"mode": "tenant"},
        },
        {
            "tenant_id": "tenant-a",
            "query_text": "q",
            "scope_path": "system.blueprints",
            "scope_policy_capability": "v1",
        },
    ),
)
async def test_search_cells_rejects_stale_payload_before_storage(
    monkeypatch: pytest.MonkeyPatch,
    payload: JsonDict,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_search

    token = ContextToken(
        token_id="invalid-query",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        _ = [response async for response in _CellService().SearchCells(request, _GrpcContext())]
    assert error.value.code == grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_search_cells_rejects_tenant_spoof_before_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_search

    class _ForbiddenStorage(_CellStorage):
        async def hybrid_search(self, **_kwargs: object) -> list[CellSearchResult]:
            raise AssertionError("storage must not be called for denied tenant")

    service = _CellService(_ForbiddenStorage())
    token = ContextToken(
        token_id="tenant-a-only",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_search, "extract_token_from_context", lambda _context: token)

    with pytest.raises(_AbortCalled) as error:
        _ = [
            response
            async for response in service.SearchCells(
                _canonical_request(tenant_id="tenant-b"),
                _GrpcContext(),
            )
        ]
    assert error.value.code == grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
async def test_ingest_document_resolves_token_tenant_and_preserves_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain import ingest
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="document-brain-service",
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
            "source_type": "document",
            "metadata": {"source_path": "docs/test.md"},
        }
    ).to_protobuf(contextunit_pb2)

    response = await _CellService().IngestDocument(request, SimpleNamespace())

    assert ContextUnit.from_protobuf(response).payload == {"id": "document-1", "success": True}
    assert captured["tenant_id"] == "tenant-a"
    assert captured["content"] == "bounded document"
    assert captured["source_type"] == "document"


@pytest.mark.asyncio
async def test_public_ingest_cannot_forge_synthesis_source_mode_before_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain import ingest
    from contextunity.brain.service.handlers import cell_write

    class _ForbiddenIngestionService:
        def __init__(self, _storage: object) -> None:
            raise AssertionError("source mismatch must reject before ingestion")

    token = ContextToken(
        token_id="public-client",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    monkeypatch.setattr(ingest, "IngestionService", _ForbiddenIngestionService)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "content": "A forged synthesized document",
            "source_type": "synthesis",
            "metadata": {"fact_key": "preference"},
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await _CellService().IngestDocument(request, _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED
    assert "producer authority" in error.value.details


@pytest.mark.asyncio
async def test_ingest_document_accepts_canonical_doc_tenant_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain import ingest
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="doc-ingest-test",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    captured: dict[str, object] = {}

    class _IngestionService:
        def __init__(self, storage: object) -> None:
            captured["storage"] = storage

        async def ingest_document(self, **kwargs: object) -> str:
            captured.update(kwargs)
            return "doc-cell"

    monkeypatch.setattr(ingest, "IngestionService", _IngestionService)
    request = ContextUnit(
        payload={
            "tenant_id": "_doc",
            "content": "canonical docs",
            "source_type": "documentation",
            "metadata": {"source_path": "docs/test.md"},
        }
    ).to_protobuf(contextunit_pb2)

    response = await _CellService().IngestDocument(request, SimpleNamespace())

    assert ContextUnit.from_protobuf(response).payload == {"id": "doc-cell", "success": True}
    assert captured["tenant_id"] == "_doc"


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
            "scope_path": "tenant_a.memory",
            "confidence": 1.0,
        }
    )
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="A bounded fact",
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
        "source_type": "manual",
        "scope_path": "tenant_a.memory",
        "content_hash": expected_hash,
        "confidence": 0.75,
        "visibility": "tenant",
        "created_at": "2026-07-13T00:00:00Z",
        "updated_at": "2026-07-13T00:00:00Z",
    }


@pytest.mark.asyncio
async def test_upsert_cell_rejects_corrupt_storage_projection(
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
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as exc_info:
        await _CellService(_CorruptUpsertStorage()).UpsertCell(request, _GrpcContext())

    assert "BRAIN_CELL_DATA_CONTRACT_ERROR" in exc_info.value.details


@pytest.mark.asyncio
async def test_public_upsert_cannot_assert_arbitrary_content_hash_before_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_write

    class _ForbiddenStorage(_CellStorage):
        async def upsert_cell(self, **_kwargs: object) -> JsonDict:
            raise AssertionError("hash mismatch must reject before storage")

    token = ContextToken(
        token_id="public-client",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "cell_kind": "fact",
            "content": "A bounded fact",
            "content_hash": "sha256:" + "0" * 64,
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await _CellService(_ForbiddenStorage()).UpsertCell(request, _GrpcContext())

    assert error.value.code is grpc.StatusCode.INVALID_ARGUMENT
    assert "content_hash assertion" in error.value.details


@pytest.mark.asyncio
async def test_public_upsert_cannot_forge_synthesis_source_mode_before_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_write

    class _ForbiddenStorage(_CellStorage):
        async def upsert_cell(self, **_kwargs: object) -> JsonDict:
            raise AssertionError("source mismatch must reject before storage")

    token = ContextToken(
        token_id="public-client",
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
            "metadata": {"fact_key": "preference"},
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await _CellService(_ForbiddenStorage()).UpsertCell(request, _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED
    assert "producer authority" in error.value.details


@pytest.mark.asyncio
async def test_worker_upsert_owns_synthesis_hash_with_required_fact_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    storage = _CellStorage()
    token = ContextToken(
        token_id="worker-brain-service",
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
            "metadata": {"fact_key": "preference"},
        }
    ).to_protobuf(contextunit_pb2)

    await _CellService(storage).UpsertCell(request, _GrpcContext())

    assert storage.last_upsert is not None
    assert storage.last_upsert["source_type"] == "synthesis"
    assert storage.last_upsert["content_hash"] == canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(
            source_type="synthesis",
            fact_key="preference",
        ),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="A bounded fact",
    )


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
