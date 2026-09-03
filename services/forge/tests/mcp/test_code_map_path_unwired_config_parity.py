"""Path, unwired-RPC, and config-read query parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects


def test_find_path_returns_ranked_path_output_and_reads_only_reached_frontiers(
    full_repo: tuple[Path, Path],
) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    statements: list[str] = []

    with _connection(database) as connection:
        connection.set_trace_callback(statements.append)
        result = index_queries.find_path(
            connection,
            "function:do_ping",
            "handler:Ping",
        )

    path_nodes = require_json_objects(result["nodes"], field="path nodes")
    path_edges = require_json_objects(result["edges"], field="path edges")
    assert result["found"] is True
    assert {"do_ping", "Ping"} <= {str(node["name"]) for node in path_nodes}
    assert [edge["kind"] for edge in path_edges] == ["calls_rpc", "handles"]
    assert result["ranking"] == {
        "profile": "runtime",
        "score": 2,
        "edge_kinds": ["calls_rpc", "handles"],
        "confidence": "exact",
        "heuristics_used": False,
    }
    assert not any("SELECT * FROM edges ORDER BY id" in statement for statement in statements)
    frontier_queries = [statement for statement in statements if "WHERE src IN" in statement]
    assert frontier_queries
    assert all("LIMIT" in statement for statement in frontier_queries)


def test_unwired_returns_only_the_missing_rpc(sample_repo: tuple[Path, Path]) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with _connection(database) as connection:
        unwired = index_queries.unwired(connection)

    unwired_rpcs = require_json_objects(unwired["rpcs"], field="unwired rpcs")
    assert [item["name"] for item in unwired_rpcs] == ["Missing"]


def test_query_returns_config_read_edges(sample_repo: tuple[Path, Path]) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with _connection(database) as connection:
        config = index_queries.query(connection, "FEATURE_GATE")

    config_edges = require_json_objects(config["edges"], field="config edges")
    assert {str(edge["kind"]) for edge in config_edges} == {"reads_config"}
    assert any(str(edge["dst"]).endswith(":FEATURE_GATE") for edge in config_edges)
