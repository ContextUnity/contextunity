"""Overview topology and bounded SQL projection tests for Code Map."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from support.code_map_current_query_bounds import json_object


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
        "from services.demo.runtime import target\n\ndef call() -> None:\n    target()\n",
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


def test_overview_projects_topology_without_full_node_materialization(tmp_path: Path) -> None:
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
    topology = json_object(result["topology"], "topology")
    assert type(topology["node_count"]) is int
    assert topology["node_count"] > 0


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
        "AND s.kind = 'module' AND d.kind = 'module'" in statement for statement in statements
    )
    assert any("LIMIT 2049" in statement for statement in statements)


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
