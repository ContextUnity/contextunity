"""CU-393 bounded SQLite CellEdge traversal performance proof."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder

from contextunity.brain.core.config import (
    BrainConfig,
    EmbeddingProviderConfig,
    PostgresConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.core.config.main import CellEdgesConfig
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


def _plan_detail(plan: Sequence[Sequence[object]]) -> str:
    return " | ".join(str(row[-1]) for row in plan)


async def _seed_1k_three_hop_graph(
    store: SqliteBrainStore,
) -> tuple[str, list[str], list[str], list[tuple[str, str]]]:
    source_id = str(uuid4())
    level_one = [str(uuid4()) for _ in range(10)]
    level_two = [str(uuid4()) for _ in range(90)]
    level_three = [str(uuid4()) for _ in range(900)]
    for cell_id in (source_id, *level_one, *level_two, *level_three):
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            cell_kind="concept",
            content="safe",
            source_type="benchmark",
            scope_path="project.edges",
        )
    edge_pairs = [
        *((source_id, target_id) for target_id in level_one),
        *((level_one[index // 9], target_id) for index, target_id in enumerate(level_two)),
        *((level_two[index // 10], target_id) for index, target_id in enumerate(level_three)),
    ]
    created = await store.create_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=CreateCellEdgesInput(
            tenant_id="tenant-a",
            mutations=tuple(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=UUID(edge_source_id),
                    target_cell_id=UUID(target_id),
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                )
                for edge_source_id, target_id in edge_pairs
            ),
        ),
    )
    assert created.decision == "applied"
    return source_id, level_one, level_two, edge_pairs


@pytest.mark.asyncio
@pytest.mark.slow
async def test_authenticated_cell_edge_traversal_p95_under_50ms_after_warmup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret="cell-edge-benchmark-secret"),
        postgres=PostgresConfig(vector_dim=8),
        cell_edges=CellEdgesConfig(enabled=True, max_results=100),
        embeddings=EmbeddingProviderConfig(
            provider="deterministic",
            dimension=8,
            space_id="cell-edge-benchmark-v1",
        ),
    )
    set_core_config(config)
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    server = grpc.aio.server(
        interceptors=[BrainPermissionInterceptor(shield_url="", config=config)]
    )
    try:
        source_id, level_one, level_two, edge_pairs = await _seed_1k_three_hop_graph(store)
        traversal_input = TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(UUID(source_id),),
            scope=SearchScope(mode="tenant"),
            max_hops=3,
            limit=100,
        )
        full_traversal_input = traversal_input.model_copy(update={"limit": 1_000})
        authorized_scope = AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="benchmark",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        )
        brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(storage=store), server)
        port = server.add_insecure_port("127.0.0.1:0")
        await server.start()
        token: ContextToken = TokenBuilder().mint_root(
            user_ctx={},
            permissions=("brain:read",),
            ttl_s=60,
            project_binding=ProjectBound("cell-edge-benchmark"),
            allowed_tenants=("tenant-a",),
            user_id="benchmark",
            agent_id="cell-edge-benchmark",
        )
        async with BrainClient(
            host=f"127.0.0.1:{port}",
            token=token,
            tenant_id="tenant-a",
            auth_backend=HmacBackend(
                "cell-edge-benchmark", project_secret="cell-edge-benchmark-secret"
            ),
        ) as client:
            warmup_traversal = await client.traverse_cell_graph(traversal_input)
            assert len(warmup_traversal.edges) == 100
            assert warmup_traversal.truncated is True

            samples_ms: list[float] = []
            for _ in range(20):
                started = time.perf_counter()
                traversal = await client.traverse_cell_graph(traversal_input)
                samples_ms.append((time.perf_counter() - started) * 1_000)
                assert len(traversal.edges) == 100
                assert traversal.truncated is True

            trace_statements: list[str] = []
            original_connect = sqlite3.connect

            def traced_connect(
                database: str,
                *,
                check_same_thread: bool,
                factory: type[sqlite3.Connection],
                timeout: float,
            ) -> sqlite3.Connection:
                db = original_connect(
                    database,
                    check_same_thread=check_same_thread,
                    factory=factory,
                    timeout=timeout,
                )
                db.set_trace_callback(trace_statements.append)
                return db

            monkeypatch.setattr(sqlite3, "connect", traced_connect)
            try:
                full_traversal = await store.traverse_cell_graph(
                    authorized_scope=authorized_scope,
                    project_id=None,
                    request=full_traversal_input,
                    allowed_relations=(CellRelation.SUPPORTS,),
                )
            finally:
                monkeypatch.setattr(sqlite3, "connect", original_connect)

        assert len(full_traversal.edges) == len(edge_pairs) == 1_000
        assert full_traversal.truncated is False
        frontier_plans: dict[str, str] = {}
        edge_queries = [
            statement
            for statement in trace_statements
            if "FROM cell_edges AS e INDEXED BY idx_cell_edges_source_relation_edge" in statement
        ]
        with store.get_sqlite_connection() as db:
            for label, expected_source_ids in (
                ("1", (source_id,)),
                ("10", tuple(level_one)),
                ("90", tuple(level_two)),
            ):
                matching_queries = [
                    statement
                    for statement in edge_queries
                    if all(f"'{source_id}'" in statement for source_id in expected_source_ids)
                ]
                assert len(matching_queries) == 1, label
                plan = [
                    tuple(str(value) for value in row)
                    for row in db.execute("EXPLAIN QUERY PLAN " + matching_queries[0]).fetchall()
                ]
                plan_text = _plan_detail(plan)
                frontier_plans[label] = plan_text
                assert "SEARCH e USING INDEX idx_cell_edges_source_relation_edge" in plan_text, {
                    "frontier": label,
                    "plan": plan_text,
                }
                assert "SCAN cell_edges" not in plan_text, {"frontier": label, "plan": plan_text}

        p95_ms = sorted(samples_ms)[18]
        print(
            {
                "p95_ms": p95_ms,
                "operation": "traverse_cell_graph_authenticated",
                "target_ms": 50.0,
                "target_met": p95_ms <= 50.0,
                "samples_ms": samples_ms,
                "frontier_plans": frontier_plans,
                "seeded_edges": len(edge_pairs),
                "result_limit": traversal_input.limit,
                "max_hops": traversal_input.max_hops,
            }
        )
        assert p95_ms <= 50.0, {"p95_ms": p95_ms, "samples_ms": samples_ms}
    finally:
        await server.stop(0)
        await store.close()
        reset_core_config()
