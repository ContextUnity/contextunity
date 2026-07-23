"""CP-5A indexed scope-path predicate baseline."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from contextunity.brain.storage.postgres import ScopePath
from contextunity.brain.storage.sqlite.search import _scope_filter


def test_scope_path_exact_predicate_p95_under_10ms_for_50k_cells(tmp_path: Path) -> None:
    db = sqlite3.connect(tmp_path / "scope-benchmark.sqlite3")
    try:
        db.execute(
            "CREATE TABLE cells (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, "
            "scope_path TEXT, content TEXT NOT NULL)"
        )
        db.execute("CREATE INDEX idx_cells_tenant_scope ON cells (tenant_id, scope_path)")
        db.executemany(
            "INSERT INTO cells (id, tenant_id, scope_path, content) VALUES (?, ?, ?, ?)",
            (
                (str(index), "tenant-a", f"system.blueprints.s{index % 100}", "marker")
                for index in range(50_000)
            ),
        )
        db.commit()
        scope_sql, scope_params = _scope_filter(
            ScopePath(path="system.blueprints.s42"),
            scope_match="exact",
            max_depth=0,
        )
        query = "SELECT id FROM cells WHERE tenant_id = ?" + scope_sql + " LIMIT 100"
        params = ["tenant-a", *scope_params]

        samples_ms: list[float] = []
        for _ in range(20):
            started = time.perf_counter()
            rows = list(db.execute(query, params))
            samples_ms.append((time.perf_counter() - started) * 1000.0)
            assert len(rows) == 100

        samples_ms.sort()
        p95_ms = samples_ms[int(len(samples_ms) * 0.95) - 1]
        assert p95_ms <= 10.0, {"p95_ms": p95_ms, "samples_ms": samples_ms}
    finally:
        db.close()
