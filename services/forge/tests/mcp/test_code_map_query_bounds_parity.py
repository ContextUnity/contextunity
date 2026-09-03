"""Bounded public Code Map query, neighbors, slice, and inspection parity."""

from __future__ import annotations

import json
from pathlib import Path

from support.code_map_parity import _connection, _write

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import (
    require_json_object,
    require_json_objects,
)


def test_query_applies_one_coherent_node_and_edge_budget(tmp_path: Path) -> None:
    for number in range(40):
        _write(
            tmp_path,
            f"services/demo/module_{number}.py",
            f"def function_{number}():\n    return {number}\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with _connection(database) as connection:
        result = index_queries.query(connection, "services/demo", limit=10)

    nodes = require_json_objects(result["nodes"], field="nodes")
    edges = require_json_objects(result["edges"], field="edges")
    node_ids = {str(node["id"]) for node in nodes}
    assert len(nodes) <= 10
    assert len(edges) <= 10
    assert len(edges) == 9
    assert {str(edge["kind"]) for edge in edges} == {"contains"}
    assert result["truncated"] is True
    assert {"module_0", "module_1"} <= {str(node["name"]) for node in nodes}
    assert all(str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in edges)


def test_neighbors_applies_coherent_sql_and_graph_budgets(tmp_path: Path) -> None:
    for number in range(40):
        _write(
            tmp_path,
            f"services/demo/module_{number}.py",
            f"def function_{number}():\n    return {number}\n",
        )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with _connection(database) as connection:
        result = index_queries.neighbors(
            connection,
            "component:services/demo",
            depth=2,
            limit=10,
        )

    nodes = require_json_objects(result["nodes"], field="nodes")
    edges = require_json_objects(result["edges"], field="edges")
    node_ids = {str(node["id"]) for node in nodes}
    assert len(nodes) <= 10
    assert len(edges) <= 10
    assert result["truncated"] is True
    assert any(str(node["kind"]) == "component" for node in nodes)
    assert all(str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in edges)


def test_inspect_compacts_and_counts_many_indirect_test_paths(tmp_path: Path) -> None:
    wrappers = "\n\n".join(
        f"def wrapper_{index}() -> int:\n    return target({index})" for index in range(12)
    )
    tests = "\n\n".join(
        f"def test_wrapper_{index}() -> None:\n    assert wrapper_{index}() == {index + 1}"
        for index in range(12)
    )
    imports = ", ".join(f"wrapper_{index}" for index in range(12))
    _write(
        tmp_path,
        "services/demo/runtime.py",
        f"def target(value: int) -> int:\n    return value + 1\n\n{wrappers}\n",
    )
    _write(
        tmp_path,
        "services/demo/tests/test_runtime.py",
        f"from services.demo.runtime import {imports}\n\n{tests}\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database, force=True)

    with _connection(database) as connection:
        result = index_queries.inspect_symbol(connection, "function:target", limit=20)

    assert result["indirect_test_count"] == 12
    assert result["indirect_tests_truncated"] is True
    assert len(require_json_objects(result["indirect_tests"], field="indirect_tests")) == 8
    assert len(json.dumps(result, sort_keys=True).encode()) < 24_000


def test_slice_rpc_applies_one_coherent_budget(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    for number in range(30):
        _write(
            root,
            f"services/demo/src/contextunity/demo/caller_{number}.py",
            f"def caller_{number}(stub, request):\n    return stub.Ping(request)\n",
        )
    index_builder.build(root, database)

    with _connection(database) as connection:
        result = index_queries.slice_rpc(connection, "rpc:DemoService.Ping", limit=10)

    groups = require_json_object(result["groups"], field="groups")
    nodes = [
        node
        for group in groups.values()
        for node in require_json_objects(group, field="slice group")
    ]
    node_ids = {str(node["id"]) for node in nodes}
    edges = require_json_objects(result["edges"], field="edges")
    assert len(node_ids) <= 10
    assert len(edges) <= 10
    assert result["truncated"] is True
    assert [str(node["name"]) for node in require_json_objects(groups["rpcs"], field="rpcs")] == [
        "Ping"
    ]
    assert all(str(edge["src"]) in node_ids and str(edge["dst"]) in node_ids for edge in edges)


def test_file_projection_is_deterministically_bounded(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "services/demo/src/demo/many.py",
        "\n".join(f"def item_{index}(): return {index}" for index in range(20)),
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with _connection(database) as connection:
        result = index_queries.neighbors(
            connection,
            "file:services/demo/src/demo/many.py",
            limit=5,
        )

    nodes = require_json_objects(result["nodes"], field="nodes")
    assert len(nodes) <= 5
    assert result["truncated"] is True
    assert "module" in {str(node["kind"]) for node in nodes}
    assert "file" not in {str(node["kind"]) for node in nodes}
    resolution = require_json_object(result["resolution"], field="resolution")
    assert resolution["projection_truncated"] is True


def test_neighbors_deduplicate_relations_before_capacity(tmp_path: Path) -> None:
    repeated = "".join("    shared()\n" for _ in range(100))
    _write(
        tmp_path,
        "services/demo/src/demo/relations.py",
        "def shared(): return 1\n"
        "def other(): return 2\n"
        "def start():\n"
        f"{repeated}"
        "    return other()\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"
    index_builder.build(tmp_path, database)

    with _connection(database) as connection:
        result = index_queries.neighbors(connection, "function:start", direction="out", limit=3)

    destinations = {
        str(edge["dst"]) for edge in require_json_objects(result["edges"], field="edges")
    }
    assert any(destination.endswith(":shared") for destination in destinations)
    assert any(destination.endswith(":other") for destination in destinations)
    assert len(require_json_objects(result["edges"], field="edges")) == 2
