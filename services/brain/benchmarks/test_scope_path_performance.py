"""CP-5A indexed scope-path predicate baseline."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from contextunity.brain.storage.postgres import ScopePath
from contextunity.brain.storage.protocols.cells import CellUpsertInput
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_exact_scope_path_hybrid_search_p95_under_10ms_for_50k_cells(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-benchmark.sqlite3"), vector_dim=8)
    try:
        persisted = await store.upsert_cells(
            tenant_id="tenant-a",
            cells=tuple(
                CellUpsertInput(
                    cell_id=str(index),
                    cell_kind="fact",
                    content=f"scope benchmark marker {index % 500}",
                    source_type="manual",
                    scope_path=f"system.blueprints.s{index % 500}",
                )
                for index in range(50_000)
            ),
        )
        assert len(persisted) == 50_000

        _ = await store.hybrid_search(
            query_text="scope benchmark marker 42",
            query_vec=[],
            tenant_id="tenant-a",
            candidate_k=100,
            limit=100,
            scope=ScopePath(path="system.blueprints.s42"),
            scope_match="exact",
            max_depth=0,
        )

        samples_ms: list[float] = []
        for _ in range(20):
            started = time.perf_counter()
            rows = await store.hybrid_search(
                query_text="scope benchmark marker 42",
                query_vec=[],
                tenant_id="tenant-a",
                candidate_k=100,
                limit=100,
                scope=ScopePath(path="system.blueprints.s42"),
                scope_match="exact",
                max_depth=0,
            )
            samples_ms.append((time.perf_counter() - started) * 1000.0)
            assert len(rows) == 100

        samples_ms.sort()
        p95_ms = samples_ms[int(len(samples_ms) * 0.95) - 1]
        assert p95_ms <= 10.0, {"p95_ms": p95_ms, "samples_ms": samples_ms}
    finally:
        await store.close()
