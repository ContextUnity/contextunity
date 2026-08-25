"""Current-generation scheduling regressions for bounded Code Map reads."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.forge.jobs.contracts import EnqueueResult
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", "current-query-bounds")


def _prepare(root: Path) -> LocalWorkspace:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    source = root / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        "def target() -> str:\n"
        "    return 'current'\n",
        encoding="utf-8",
    )
    workspace = _workspace(root)
    index_builder.build(root, code_map_currentness.index_database(workspace), force=True)
    return workspace


def _enqueue(*_args: object, **_kwargs: object) -> EnqueueResult:
    raise AssertionError("a verified current query must not enqueue refresh work")


@pytest.mark.parametrize(
    ("operation", "selector", "depth", "profile"),
    [
        ("doctor", None, None, None),
        ("explain", "function:target", 1, "runtime"),
    ],
)
def test_current_query_reuses_preflight_generation_without_rechecking_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: Literal["doctor", "explain"],
    selector: str | None,
    depth: int | None,
    profile: Literal["runtime"] | None,
) -> None:
    """Current doctor and narrow explain keep certificate and final source fences only."""
    from contextunity.forge.workspace import code_map_currentness, code_map_verification
    from contextunity.forge.workspace.code_map_query import query_code_map

    workspace = _prepare(tmp_path)
    certificate = asyncio.run(code_map_verification.verify(workspace))
    original_source_revision = code_map_currentness.source_revision
    source_revision_calls = 0

    def counted_source_revision(
        root: Path, database: Path, *, check: Callable[[], None] | None = None
    ) -> tuple[str, str]:
        nonlocal source_revision_calls
        source_revision_calls += 1
        return original_source_revision(root, database, check=check)

    def unexpected_currentness(_workspace: LocalWorkspace, _database: Path) -> bool:
        raise AssertionError("preflight already verified the current generation")

    monkeypatch.setattr(code_map_currentness, "source_revision", counted_source_revision)
    monkeypatch.setattr(code_map_currentness, "index_current", unexpected_currentness)
    token = code_map_verification.activate(certificate)
    try:
        response = query_code_map(
            workspace,
            operation=operation,
            selector=selector,
            selector_to=None,
            depth=depth,
            limit=10,
            direction=None,
            view=None,
            profile=profile,
            with_rationale=None,
            refresh="never",
            enqueue_refresh=_enqueue,
        )
    finally:
        code_map_verification.deactivate(token)

    assert response.index_state == "current"
    assert response.result_available is True
    assert source_revision_calls == 2


def test_doctor_batches_rpc_evidence_for_a_large_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Doctor must not repeat graph traversals once for every sampled RPC."""
    from contextunity.forge.workspace.code_map import index_builder, index_queries
    from contextunity.forge.workspace.code_map import index_query_diagnostics as diagnostics

    methods = "\n".join(
        f"  rpc Method{number} (Request) returns (Reply);" for number in range(32)
    )
    source = tmp_path / "packages/core/protos/demo.proto"
    source.parent.mkdir(parents=True)
    source.write_text(
        'syntax = "proto3";\n'
        "service Demo {\n"
        f"{methods}\n"
        "}\n"
        "message Request {}\n"
        "message Reply {}\n",
        encoding="utf-8",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    def unexpected_per_rpc_traversal(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("doctor must project sampled RPC evidence in one SQL pass")

    monkeypatch.setattr(diagnostics, "_edges_for_ids", unexpected_per_rpc_traversal)
    with sqlite3.connect(database) as connection:
        result = index_queries.doctor(connection, limit=32)

    classifications = result["rpc_classifications"]
    diagnostic_counts = result["diagnostic_counts"]
    assert is_object_list(classifications)
    assert is_json_dict(diagnostic_counts)
    assert len(classifications) == 32
    assert diagnostic_counts["rpc_classifications"] == 32


def test_overview_bounds_boundary_evidence_in_sql(tmp_path: Path) -> None:
    """Overview must not materialize every cross-component edge before truncation."""
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    source = tmp_path / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    return None\n", encoding="utf-8")
    consumer = tmp_path / "packages/demo/client.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text(
        "from services.demo.runtime import target\n\n"
        "def call() -> None:\n"
        "    target()\n",
        encoding="utf-8",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        result = architecture_overview(
            connection,
            component=None,
            path_prefix=None,
            source_class="production",
            profile="runtime",
            limit=1,
        )

    evidence_statement = next(
        statement
        for statement in statements
        if "FROM cross_component ORDER BY edge_path" in statement
    )
    assert "LIMIT 2" in evidence_statement
    assert result["boundaries_truncated"] is False


def test_overview_projects_topology_without_full_node_materialization(
    tmp_path: Path,
) -> None:
    """Topology counts must remain in bounded aggregate SQL, not a node-row fetchall."""
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.code_map_overview import architecture_overview

    source = tmp_path / "services/demo/runtime.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    return None\n", encoding="utf-8")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        result = architecture_overview(
            connection,
            component=None,
            path_prefix=None,
            source_class="production",
            profile="runtime",
            limit=1,
        )

    assert any("json_group_object" in statement for statement in statements)
    assert not any("SELECT kind, path, is_test FROM nodes" in statement for statement in statements)
    topology = result["topology"]
    assert is_json_dict(topology)
    assert type(topology["node_count"]) is int
    assert topology["node_count"] > 0


@pytest.mark.parametrize("operation", ["impact", "explain"])
def test_selector_candidates_are_limited_before_ambiguous_query_response(
    tmp_path: Path, operation: Literal["impact", "explain"]
) -> None:
    """Ambiguous selectors keep an exact count without fetching every candidate."""
    from contextunity.forge.workspace.code_map import index_builder
    from contextunity.forge.workspace.code_map.index_query_impact import explain, impact

    for number in range(17):
        source = tmp_path / "services" / "demo" / f"candidate_{number:02d}.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("def duplicate() -> None:\n    return None\n", encoding="utf-8")
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    statements: list[str] = []
    with sqlite3.connect(database) as connection:
        connection.set_trace_callback(statements.append)
        if operation == "impact":
            result = impact(connection, "function:duplicate", limit=2)
        else:
            result = explain(connection, "function:duplicate", limit=2)

    resolution = result["resolution"]
    assert is_json_dict(resolution)
    assert resolution["status"] == "ambiguous"
    assert resolution["candidate_count"] == 17
    candidates = resolution["candidates"]
    assert is_object_list(candidates)
    assert len(candidates) == 2
    selector_statements = [
        statement
        for statement in statements
        if "FROM nodes WHERE kind IN ('function', 'test')" in statement
        and "COUNT(*)" not in statement
    ]
    assert selector_statements
    assert all("LIMIT 3" in statement for statement in selector_statements)
    assert any("COUNT(*)" in statement for statement in statements)


def test_overview_caps_import_graph_before_scc_analysis() -> None:
    """An over-bound import projection cannot reach the SCC algorithm."""
    from contextunity.forge.workspace import code_map_overview as overview

    module_count = 2_049
    modules = [f"services.demo.module_{number:04d}" for number in range(module_count)]
    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY, kind TEXT, name TEXT, qualname TEXT,
                path TEXT, line INTEGER, end_line INTEGER, is_test INTEGER
            );
            CREATE TABLE edge_relations (
                id INTEGER PRIMARY KEY, src INTEGER, dst INTEGER, kind TEXT,
                path TEXT, line INTEGER, evidence TEXT, confidence TEXT
            );
            """
        )
        connection.executemany(
            "INSERT INTO nodes VALUES (?, 'module', ?, ?, ?, 1, 1, 0)",
            [
                (number + 1, module.rsplit(".", 1)[-1], module, f"services/demo/{number:04d}.py")
                for number, module in enumerate(modules)
            ],
        )
        connection.executemany(
            "INSERT INTO edge_relations VALUES (?, ?, ?, 'imports', ?, 1, '', 'exact')",
            [
                (
                    number + 1,
                    number + 1,
                    (number + 1) % module_count + 1,
                    f"services/demo/{number:04d}.py",
                )
                for number in range(module_count)
            ],
        )
        statements: list[str] = []
        connection.set_trace_callback(statements.append)
        result = overview.architecture_overview(
            connection,
            component=None,
            path_prefix=None,
            source_class="production",
            profile="runtime",
            limit=10,
        )

    assert result["dependency_cycles_truncated"] is True
    assert any(
        "AND s.kind = 'module' AND d.kind = 'module'" in statement
        for statement in statements
    )
    assert any("LIMIT 2049" in statement for statement in statements)


def test_currentness_snapshot_imports_remain_stable_and_current(tmp_path: Path) -> None:
    """Currentness snapshot extraction keeps the existing import and freshness contract."""
    from contextunity.forge.workspace.code_map import index_inventory
    from contextunity.forge.workspace.code_map_currentness import (
        current,
        current_in_snapshot,
        index_database,
        is_current,
        source_revision,
    )

    workspace = _prepare(tmp_path)
    database = index_database(workspace)
    revision_kind, revision = source_revision(workspace.root, database)
    result = current(
        database,
        revision if revision_kind == "corpus" else None,
        index_inventory.INDEX_VERSION,
        workspace.root.resolve(),
        revision if revision_kind == "worktree" else None,
    )
    with sqlite3.connect(database) as connection:
        snapshot, state = current_in_snapshot(
            connection,
            digest=revision if revision_kind == "corpus" else None,
            version=index_inventory.INDEX_VERSION,
            root=workspace.root.resolve(),
            git_fingerprint=revision if revision_kind == "worktree" else None,
        )

    assert result is not None
    assert snapshot is not None
    assert state == "current"
    assert is_current(workspace.root, database) is True


def test_overview_topology_counts_all_nodes_across_kinds() -> None:
    """Topology node_count is the total population, not its distinct-kind cardinality."""
    from contextunity.forge.workspace.code_map_overview_topology import overview_topology

    with sqlite3.connect(":memory:") as connection:
        connection.executescript(
            """
            CREATE TABLE nodes (
                id INTEGER PRIMARY KEY, kind TEXT, path TEXT, is_test INTEGER
            );
            INSERT INTO nodes VALUES
                (1, 'module', 'services/demo/module.py', 0),
                (2, 'function', 'services/demo/module.py', 0),
                (3, 'function', 'services/demo/module.py', 0),
                (4, 'test', 'services/demo/test_module.py', 1);
            """
        )
        topology = overview_topology(connection, where="", scope_values=[], limit=10)

    assert topology["node_count"] == 4
    assert topology["node_kinds"] == {"function": 2, "module": 1, "test": 1}
