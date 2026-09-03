"""Doctor quality projection parity."""

from __future__ import annotations

from pathlib import Path

from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_object


def test_doctor_reports_inventory_and_rpc_quality_from_indexed_edges(
    sample_repo: tuple[Path, Path],
) -> None:
    root, database = sample_repo
    index_builder.build(root, database)

    with _connection(database) as connection:
        indexes = {str(row[1]) for row in connection.execute("PRAGMA index_list(edges)")}
        doctor = index_queries.doctor(connection, detail=True)

    assert "edges_kind" in indexes
    quality = require_json_object(doctor["quality"], field="quality")
    quality_files = require_json_object(quality["files"], field="quality files")
    quality_nodes = require_json_object(quality["nodes"], field="quality nodes")
    assert quality_files == {
        "indexed": 5,
        "excluded_files": 0,
        "pruned_directories": 0,
    }
    assert quality_nodes["isolated"] == 0
    quality_rpcs = require_json_object(quality["rpcs"], field="quality rpcs")
    assert quality_rpcs == {
        "total": 2,
        "with_caller": 1,
        "with_handler": 1,
        "with_test": 1,
        "complete": 1,
    }
