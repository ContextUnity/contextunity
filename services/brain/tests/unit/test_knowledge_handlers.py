"""Canonical BrainCell handler contract tests."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID

import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_source import CellSourceResult, DocumentSourceRef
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
        self.last_source_command: dict[str, object] | None = None
        self.last_source_delete: dict[str, object] | None = None
        self.last_source_purge: dict[str, object] | None = None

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

    async def current_cell_ids(
        self,
        *,
        tenant_id: str,
        cell_ids: list[str],
    ) -> frozenset[str]:
        assert tenant_id == "tenant-a"
        return frozenset(cell_ids)

    async def get_cell_source_replay(self, **_kwargs: object) -> CellSourceResult | None:
        return None

    async def apply_cell_source_command(self, **kwargs: object) -> CellSourceResult:
        self.last_source_command = dict(kwargs)
        return CellSourceResult(
            outcome="created",
            source_id=UUID("11111111-1111-4111-8111-111111111111"),
            revision_id=UUID("22222222-2222-4222-8222-222222222222"),
            previous_revision_id=None,
            state="active",
            record_count=1,
        )

    async def delete_cell_source(self, **kwargs: object) -> CellSourceResult:
        self.last_source_delete = dict(kwargs)
        return CellSourceResult(
            outcome="deleted",
            source_id=UUID("11111111-1111-4111-8111-111111111111"),
            revision_id=UUID("33333333-3333-4333-8333-333333333333"),
            previous_revision_id=UUID("22222222-2222-4222-8222-222222222222"),
            state="deleted",
            record_count=0,
        )

    async def purge_cell_source(self, **kwargs: object) -> CellSourceResult:
        self.last_source_purge = dict(kwargs)
        return CellSourceResult(
            outcome="purged",
            source_id=UUID("11111111-1111-4111-8111-111111111111"),
            revision_id=UUID("44444444-4444-4444-8444-444444444444"),
            previous_revision_id=UUID("22222222-2222-4222-8222-222222222222"),
            state="purged",
            record_count=0,
        )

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
        from contextunity.brain.source_lifecycle import compose_source_lifecycle_use_case

        self.storage = storage or _CellStorage()
        self.source_lifecycle_use_case = compose_source_lifecycle_use_case(self.storage)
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
                "ranking_mode": "lexical",
                "degraded_reason": "vector_backend_unavailable",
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
                "ranking_mode": "lexical",
                "degraded_reason": "vector_backend_unavailable",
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
async def test_ingest_document_applies_strict_source_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="document-brain-service",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-command/v1",
            "operation_id": "44444444-4444-4444-8444-444444444444",
            "subject": {"tenant_id": " tenant-a ", "user_id": None},
            "expected_revision_id": None,
            "reactivate_deleted": False,
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "document-1",
            },
            "scope_path": "tenant_a.documents",
            "visibility": "tenant",
            "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
            "records": [
                {
                    "record_key": "root",
                    "search_text": "bounded document",
                    "presentation": {"kind": "knowledge", "filename": "test.md"},
                }
            ],
        }
    ).to_protobuf(contextunit_pb2)

    storage = _CellStorage()
    response = await _CellService(storage).IngestDocument(request, SimpleNamespace())

    result = ContextUnit.from_protobuf(response).payload
    assert result["schema"] == "contextunity.cell-source-result/v1"
    assert result["outcome"] == "created"
    assert result["state"] == "active"
    assert storage.last_source_command is not None
    command = storage.last_source_command["command"]
    assert command.subject.tenant_id == "tenant-a"
    assert command.records[0].search_text == "bounded document"
    assert storage.last_source_command["producer_source_type"] == "document"


@pytest.mark.asyncio
async def test_public_ingest_reaches_authorization_with_valid_strict_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_write

    class _ForbiddenStorage(_CellStorage):
        async def apply_cell_source_command(self, **_kwargs: object) -> CellSourceResult:
            raise AssertionError("authorization must reject before source storage")

    token = ContextToken(
        token_id="public-client",
        permissions=(Permissions.BRAIN_READ,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-command/v1",
            "operation_id": "55555555-5555-4555-8555-555555555555",
            "subject": {"tenant_id": "tenant-a", "user_id": None},
            "expected_revision_id": None,
            "reactivate_deleted": False,
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "forged-producer",
            },
            "scope_path": "tenant_a.documents",
            "visibility": "tenant",
            "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
            "records": [
                {
                    "record_key": "root",
                    "search_text": "a forged producer cannot reach storage",
                    "presentation": {"kind": "knowledge"},
                }
            ],
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await _CellService(_ForbiddenStorage()).IngestDocument(request, _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED
    assert "brain:write" in error.value.details


@pytest.mark.asyncio
async def test_document_purge_requires_brain_purge_before_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import grpc

    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="purge-without-capability",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": "55555555-5555-4555-8555-555555555556",
            "subject": {"tenant_id": "tenant-a", "user_id": None},
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "purge-without-capability",
            },
            "scope_path": None,
            "expected_revision_id": "22222222-2222-4222-8222-222222222222",
            "purge": True,
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(_AbortCalled) as error:
        await _CellService(_CellStorage()).DeleteDocument(request, _GrpcContext())

    assert error.value.code is grpc.StatusCode.PERMISSION_DENIED
    assert "brain:purge" in error.value.details


@pytest.mark.asyncio
async def test_document_purge_wires_operator_allow_policy_to_production_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core import config as brain_config
    from contextunity.brain.core.config.main import set_core_config
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="authorized-production-purge",
        permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE),
        allowed_tenants=("tenant-a",),
    )
    current_config = brain_config.get_core_config()
    lifecycle_config = current_config.source_lifecycle.model_copy(update={"purge_enabled": True})
    configured = current_config.model_copy(update={"source_lifecycle": lifecycle_config})
    set_core_config(configured)
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": "55555555-5555-4555-8555-555555555557",
            "subject": {"tenant_id": "tenant-a", "user_id": None},
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "authorized-production-purge",
            },
            "scope_path": None,
            "expected_revision_id": "22222222-2222-4222-8222-222222222222",
            "purge": True,
        }
    ).to_protobuf(contextunit_pb2)
    storage = _CellStorage()

    response = await _CellService(storage).DeleteDocument(request, _GrpcContext())

    result = ContextUnit.from_protobuf(response).payload
    assert result["outcome"] == "purged"
    assert result["state"] == "purged"
    assert storage.last_source_purge is not None


@pytest.mark.asyncio
async def test_ingest_document_accepts_canonical_doc_tenant_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="doc-ingest-test",
        permissions=(Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE),
        allowed_tenants=("_doc",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-command/v1",
            "operation_id": "66666666-6666-4666-8666-666666666666",
            "subject": {"tenant_id": "_doc", "user_id": None},
            "expected_revision_id": None,
            "reactivate_deleted": False,
            "source": {
                "source_family": "documentation",
                "source_path": "docs/test.md",
            },
            "scope_path": "docs.test",
            "visibility": "tenant",
            "normalization_profile": {
                "profile_id": "documentation-symbols",
                "profile_version": "1.0.0",
            },
            "records": [
                {
                    "record_key": "root",
                    "search_text": "canonical docs",
                    "presentation": {
                        "kind": "documentation",
                        "source_path": "docs/test.md",
                        "symbol": "root",
                        "doc_type": "architecture",
                    },
                }
            ],
        }
    ).to_protobuf(contextunit_pb2)

    storage = _CellStorage()
    response = await _CellService(storage).IngestDocument(request, SimpleNamespace())

    result = ContextUnit.from_protobuf(response).payload
    assert result["outcome"] == "created"
    assert storage.last_source_command is not None
    command = storage.last_source_command["command"]
    assert command.subject.tenant_id == "_doc"
    assert isinstance(command.source, DocumentSourceRef)
    assert command.source.source_path == "docs/test.md"
    assert storage.last_source_command["producer_source_type"] == "documentation"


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
async def test_delete_document_uses_exact_source_head_and_doc_tenant_policy(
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
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": "77777777-7777-4777-8777-777777777777",
            "subject": {"tenant_id": "_doc", "user_id": None},
            "source": {
                "source_family": "documentation",
                "source_path": "docs/test.md",
            },
            "scope_path": "docs.test",
            "expected_revision_id": "22222222-2222-4222-8222-222222222222",
            "purge": False,
        }
    )

    storage = _CellStorage()
    response = await _CellService(storage).DeleteDocument(
        request.to_protobuf(contextunit_pb2),
        SimpleNamespace(),
    )

    result = ContextUnit.from_protobuf(response).payload
    assert result["schema"] == "contextunity.cell-source-result/v1"
    assert result["outcome"] == "deleted"
    assert result["state"] == "deleted"
    assert storage.last_source_delete is not None
    command = storage.last_source_delete["command"]
    assert command.subject.tenant_id == "_doc"
    assert isinstance(command.source, DocumentSourceRef)
    assert command.source.source_path == "docs/test.md"
    assert command.scope_path == "docs.test"
    assert str(command.expected_revision_id) == "22222222-2222-4222-8222-222222222222"


@pytest.mark.asyncio
async def test_delete_document_persists_canonicalized_tenant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.service.handlers import cell_write

    token = ContextToken(
        token_id="canonical-delete-tenant",
        permissions=(Permissions.BRAIN_WRITE,),
        allowed_tenants=("tenant-a",),
    )
    monkeypatch.setattr(cell_write, "extract_token_from_context", lambda _context: token)
    request = ContextUnit(
        payload={
            "schema": "contextunity.cell-source-delete/v1",
            "operation_id": "88888888-8888-4888-8888-888888888888",
            "subject": {"tenant_id": " tenant-a ", "user_id": None},
            "source": {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "canonical-delete",
            },
            "scope_path": None,
            "expected_revision_id": "33333333-3333-4333-8333-333333333333",
            "purge": False,
        }
    ).to_protobuf(contextunit_pb2)

    storage = _CellStorage()
    await _CellService(storage).DeleteDocument(request, SimpleNamespace())

    assert storage.last_source_delete is not None
    command = storage.last_source_delete["command"]
    assert command.subject.tenant_id == "tenant-a"
