"""CU-393 bounded SQLite CellEdge traversal performance proof."""

from __future__ import annotations

import time
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


@pytest.mark.asyncio
async def test_cell_edge_traversal_p95_under_25ms_for_three_hops_and_1k_candidates(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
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
                    source_cell_id=edge_source_id,
                    target_cell_id=target_id,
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

    scope = SearchScope(mode="tenant")
    traversal_input = TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(UUID(source_id),),
        scope=scope,
        max_hops=3,
        limit=100,
    )
    authorized_scope = AuthorizedSearchScope(
        tenant_id="tenant-a",
        principal_id="benchmark",
        user_id=None,
        effective_permissions=("brain:read",),
        scope=scope,
    )
    await store.traverse_cell_graph(
        authorized_scope=authorized_scope,
        project_id=None,
        request=traversal_input,
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    samples_ms: list[float] = []
    for _ in range(20):
        started = time.perf_counter()
        traversal = await store.traverse_cell_graph(
            authorized_scope=authorized_scope,
            project_id=None,
            request=traversal_input,
            allowed_relations=(CellRelation.SUPPORTS,),
        )
        samples_ms.append((time.perf_counter() - started) * 1_000)
        assert len(traversal.edges) == 100
        assert traversal.truncated is True

    samples_ms.sort()
    p95_ms = samples_ms[18]
    print(
        {
            "p95_ms": p95_ms,
            "candidate_edges": len(edge_pairs),
            "result_limit": traversal_input.limit,
            "max_hops": traversal_input.max_hops,
        }
    )
    assert p95_ms <= 25.0, {"p95_ms": p95_ms, "samples_ms": samples_ms}
