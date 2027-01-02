"""External CellEdge curation and local embedding posture through Brain handlers over SQLite."""

from __future__ import annotations

from collections.abc import Iterator
from importlib.machinery import ModuleSpec
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import grpc
import pytest
import pytest_asyncio
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    decode_create_cell_edges_result,
    decode_revise_cell_edges_result,
    encode_create_cell_edges,
    encode_revise_cell_edges,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import ContextUnitPayload
from contextunity.core.tokens import ProjectBound, TokenBuilder
from contextunity.core.types import is_json_dict

import contextunity.brain.service.local as local_module
import contextunity.brain.storage.sqlite.connection as sqlite_connection
from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingEnrichmentConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import CellEdgesConfig
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

_NOT_REVIEWED = CellEdgeReviewInput(review_state="not_required")
_WRITER = (Permissions.BRAIN_WRITE,)


@pytest.fixture(autouse=True)
def isolated_brain_state() -> Iterator[None]:
    reset_auth_context()
    yield
    reset_auth_context()
    reset_core_config()


def _authenticate(*permissions: str, tenant_id: str = "tenant-a") -> None:
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("project-a"),
        allowed_tenants=(tenant_id,),
        user_id=None,
        agent_id="curation-test",
    )
    set_auth_context(VerifiedAuthContext.from_token(token, "unused", active_tenant=tenant_id))


def _handler_context(codes: list[grpc.StatusCode]) -> MagicMock:
    async def abort(code: grpc.StatusCode, _details: str) -> None:
        codes.append(code)
        raise grpc.RpcError()

    context = MagicMock(spec=grpc.ServicerContext)
    context.abort = abort
    return context


def _unit(payload: ContextUnitPayload) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _create(
    source: UUID,
    target: UUID,
    *,
    tenant_id: str = "tenant-a",
    relation: CellRelation = CellRelation.SUPPORTS,
    count: int = 1,
) -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id=tenant_id,
        mutations=tuple(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=source,
                target_cell_id=target,
                relation=relation,
                weight=0.5,
                evidence_refs=(),
                review=_NOT_REVIEWED,
            )
            for _ in range(count)
        ),
    )


def _revise(
    edge: CellEdgeProjection, *, weight: float, tenant_id: str = "tenant-a"
) -> ReviseCellEdgesInput:
    return ReviseCellEdgesInput(
        tenant_id=tenant_id,
        mutations=(
            ReviseCellEdgeMutation(
                command_id=uuid4(),
                edge_id=edge.edge_id,
                expected_revision_id=edge.revision_id,
                weight=weight,
                evidence_refs=(),
                review=_NOT_REVIEWED,
            ),
        ),
    )


class _Curation:
    """One Brain service over SQLite with two visible tenant-a Cells and one tenant-b Cell."""

    def __init__(self, store: SqliteBrainStore) -> None:
        set_core_config(
            BrainConfig(
                cell_edges=CellEdgesConfig(
                    enabled=True,
                    allowed_relations=(CellRelation.SUPPORTS,),
                    max_batch_size=2,
                )
            )
        )
        self.store = store
        self.service = BrainService(storage=store)
        self.source, self.target, self.foreign = uuid4(), uuid4(), uuid4()
        self.codes: list[grpc.StatusCode] = []

    async def seed(self) -> None:
        for tenant_id, cell_id in (
            ("tenant-a", self.source),
            ("tenant-a", self.target),
            ("tenant-b", self.foreign),
        ):
            _ = await self.store.upsert_cell(
                tenant_id=tenant_id,
                cell_id=str(cell_id),
                cell_kind="concept",
                content="curated endpoint",
                source_type="test",
                scope_path="project.edges",
            )

    async def create(self, request: CreateCellEdgesInput) -> CellEdgeBatchResult:
        response = await self.service.CreateCellEdges(
            _unit(encode_create_cell_edges(request)), _handler_context(self.codes)
        )
        return decode_create_cell_edges_result(ContextUnit.from_protobuf(response).payload)

    async def revise(self, request: ReviseCellEdgesInput) -> CellEdgeBatchResult:
        response = await self.service.ReviseCellEdges(
            _unit(encode_revise_cell_edges(request)), _handler_context(self.codes)
        )
        return decode_revise_cell_edges_result(ContextUnit.from_protobuf(response).payload)

    def revisions(self) -> list[tuple[str, int, float]]:
        with self.store.get_sqlite_connection() as db:
            rows = db.execute(
                "SELECT revision_id, revision_number, weight FROM cell_edge_revisions "
                "ORDER BY revision_number"
            ).fetchall()
        return [(str(row[0]), int(row[1]), float(row[2])) for row in rows]


@pytest_asyncio.fixture
async def curation(sqlite_store: SqliteBrainStore) -> _Curation:
    harness = _Curation(sqlite_store)
    await harness.seed()
    _authenticate(*_WRITER)
    return harness


def _edge(result: CellEdgeBatchResult) -> CellEdgeProjection:
    edge = result.items[0].edge
    assert edge is not None
    return edge


def _faults(result: CellEdgeBatchResult) -> set[CellEdgeFaultCode]:
    return {item.fault.code for item in result.items if item.fault is not None}


async def test_revision_appends_and_stale_head_cannot_rewrite_history(curation: _Curation) -> None:
    first = _edge(await curation.create(_create(curation.source, curation.target)))
    second = _edge(await curation.revise(_revise(first, weight=0.75)))

    stale = await curation.revise(_revise(first, weight=0.1))

    assert stale.decision == "rejected"
    assert _faults(stale) == {CellEdgeFaultCode.REVISION_CONFLICT}
    assert curation.revisions() == [
        (str(first.revision_id), 1, 0.5),
        (str(second.revision_id), 2, 0.75),
    ]


@pytest.mark.parametrize(
    ("case", "fault"),
    [
        ("foreign_endpoint", CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE),
        ("unknown_endpoint", CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE),
        ("relation", CellEdgeFaultCode.INVALID_RELATION),
        ("oversized", CellEdgeFaultCode.BUDGET_EXCEEDED),
    ],
)
async def test_noncanonical_create_batch_is_rejected_without_mutation(
    curation: _Curation, case: str, fault: CellEdgeFaultCode
) -> None:
    source, target = curation.source, curation.target
    request = {
        "foreign_endpoint": _create(source, curation.foreign),
        "unknown_endpoint": _create(source, uuid4()),
        "relation": _create(source, target, relation=CellRelation.CAUSES),
        "oversized": _create(source, target, count=3),
    }[case]

    result = await curation.create(request)

    assert result.decision == "rejected"
    assert fault in _faults(result)
    assert curation.revisions() == []


@pytest.mark.parametrize("operation", ["create", "revise"])
@pytest.mark.parametrize(
    ("permissions", "tenant_id", "code"),
    [
        pytest.param(
            (Permissions.BRAIN_READ,),
            "tenant-a",
            grpc.StatusCode.PERMISSION_DENIED,
            id="read-only-token",
        ),
        pytest.param(_WRITER, "tenant-b", grpc.StatusCode.PERMISSION_DENIED, id="tenant-spoof"),
        pytest.param(None, "tenant-a", grpc.StatusCode.UNAUTHENTICATED, id="anonymous"),
    ],
)
async def test_unauthorized_curation_is_denied_without_mutation(
    curation: _Curation,
    operation: str,
    permissions: tuple[str, ...] | None,
    tenant_id: str,
    code: grpc.StatusCode,
) -> None:
    edge = _edge(await curation.create(_create(curation.source, curation.target)))
    before = curation.revisions()
    reset_auth_context()
    if permissions is not None:
        _authenticate(*permissions)

    with pytest.raises(grpc.RpcError):
        if operation == "create":
            _ = await curation.create(
                _create(curation.target, curation.source, tenant_id=tenant_id)
            )
        else:
            _ = await curation.revise(_revise(edge, weight=0.9, tenant_id=tenant_id))

    assert curation.codes == [code]
    assert curation.revisions() == before


async def test_foreign_tenant_cannot_revise_another_tenants_edge(curation: _Curation) -> None:
    edge = _edge(await curation.create(_create(curation.source, curation.target)))
    before = curation.revisions()
    _authenticate(*_WRITER, tenant_id="tenant-b")

    result = await curation.revise(_revise(edge, weight=0.9, tenant_id="tenant-b"))

    assert _faults(result) == {CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE}
    assert curation.revisions() == before


class _Embedder:
    """Deterministic provider replacing the external model runtime."""

    async def embed_query_async(self, text: str) -> list[float]:
        _ = text
        return [1.0] + [0.0] * 7


@pytest.mark.parametrize(
    ("enabled", "has_vector", "has_provider", "reason", "ranking_mode", "degraded_reason"),
    [
        (
            True,
            False,
            True,
            "vector_backend_unavailable",
            "lexical",
            "vector_backend_unavailable",
        ),
        (
            True,
            True,
            False,
            "embedding_runtime_unavailable",
            "lexical",
            "embedding_runtime_unavailable",
        ),
        (True, True, True, None, "semantic", None),
        (False, True, True, "embedding_disabled", "lexical", "embedding_runtime_unavailable"),
    ],
    ids=["no-sqlite-vec", "no-provider", "ready", "default-off"],
)
async def test_local_brain_reports_capability_truthfully_and_keeps_searching(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    enabled: bool,
    has_vector: bool,
    has_provider: bool,
    reason: str | None,
    ranking_mode: str,
    degraded_reason: str | None,
) -> None:
    config = BrainConfig(
        port=0,
        sqlite_path=str(tmp_path / "local.sqlite3"),
        embedding_enrichment=(
            EmbeddingEnrichmentConfig(enabled=True) if enabled else EmbeddingEnrichmentConfig()
        ),
    )
    config.embeddings.dimension = 8
    set_core_config(config)
    if has_vector:
        _ = pytest.importorskip("sqlite_vec")
    else:
        monkeypatch.setattr(sqlite_connection, "_sqlite_vec_module", None)

    def find_provider(name: str) -> ModuleSpec | None:
        return ModuleSpec(name, None) if has_provider else None

    services: list[BrainService] = []

    def capture(servicer: BrainService, _server: object) -> None:
        services.append(servicer)

    def embedder(_config: BrainConfig) -> _Embedder:
        return _Embedder()

    monkeypatch.setattr(local_module, "find_spec", find_provider)
    monkeypatch.setattr(local_module, "get_embedder", embedder)
    monkeypatch.setattr(local_module.brain_pb2_grpc, "add_BrainServiceServicer_to_server", capture)
    server = await local_module.create_local_brain()
    await server.stop()
    service = services[0]
    _ = await service.storage.upsert_cell(
        tenant_id="tenant-a",
        cell_id=str(uuid4()),
        cell_kind="concept",
        content="lexical fallback runbook",
        source_type="test",
        scope_path="project.edges",
    )
    _authenticate(Permissions.BRAIN_READ)
    context = _handler_context([])

    response = await service.GetEmbeddingCapability(_unit({"tenant_id": "tenant-a"}), context)
    capability = ContextUnit.from_protobuf(response).payload
    search = _unit({"tenant_id": "tenant-a", "query_text": "fallback", "scope": {"mode": "tenant"}})
    items = [
        ContextUnit.from_protobuf(item).payload
        async for item in service.SearchCells(search, context)
    ]

    assert capability["status"] == ("ready" if reason is None else "unavailable")
    assert capability.get("reason_code") == reason
    assert capability["enabled"] is enabled
    assert capability["vector_backend_available"] is has_vector
    assert capability["runtime_available"] is (enabled and has_vector and has_provider)
    summary = items[-1]["summary"]
    assert is_json_dict(summary)
    assert summary["ranking_mode"] == ranking_mode
    assert summary.get("degraded_reason") == degraded_reason
    assert [item["kind"] for item in items] == ["cell", "summary"]


async def test_embedding_enrichment_is_off_by_default() -> None:
    assert BrainConfig().embedding_enrichment.enabled is False
