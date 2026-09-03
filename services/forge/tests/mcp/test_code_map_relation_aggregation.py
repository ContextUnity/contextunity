from __future__ import annotations

import sqlite3
from pathlib import Path

from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace.code_map import index_builder, index_queries


def test_code_map_persists_compact_logical_relations(tmp_path: Path) -> None:
    write_test_file(
        tmp_path,
        "services/demo/worker.py",
        """
        def target() -> None:
            return None

        def caller() -> None:
            target()
            target()
        """,
    )
    database = tmp_path / ".cache" / "code-map.sqlite"

    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        edge_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(edges)")}
        edge_kinds = {str(row[0]) for row in connection.execute("SELECT DISTINCT kind FROM edges")}
        duplicate_relations = int(
            connection.execute(
                "SELECT count(*) FROM ("
                "SELECT src_node_id, dst_node_id, kind FROM edges "
                "GROUP BY src_node_id, dst_node_id, kind HAVING count(*) > 1"
                ")"
            ).fetchone()[0]
        )
        repeated_call = connection.execute(
            "SELECT edges.occurrence_count, edges.path, edges.line, edges.evidence "
            "FROM edges "
            "JOIN nodes AS src ON src.node_id = edges.src_node_id "
            "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id "
            "WHERE src.name = 'caller' AND dst.name = 'target' AND edges.kind = 'calls'"
        ).fetchone()
        foreign_key_errors = list(connection.execute("PRAGMA foreign_key_check"))
        target = index_queries.explain(connection, "function:target")

    assert {"src_node_id", "dst_node_id", "occurrence_count"} <= edge_columns
    assert "owns" not in edge_kinds
    assert {"contains", "defines"} <= edge_kinds
    assert duplicate_relations == 0
    assert repeated_call is not None
    assert int(repeated_call[0]) == 2
    assert (str(repeated_call[1]), int(repeated_call[2]), str(repeated_call[3])) == (
        "services/demo/worker.py",
        6,
        "services.demo.worker.target",
    )
    assert foreign_key_errors == []
    assert "services/demo" in str(target)


def test_identical_raw_relation_occurrences_are_not_lost_before_aggregation(tmp_path: Path) -> None:
    write_test_file(tmp_path, "services/demo/target.py", "def target() -> None: pass\n")
    write_test_file(
        tmp_path,
        "services/demo/caller.py",
        "from .target import target, target\n",
    )
    database = tmp_path / ".cache" / "code-map.sqlite"

    index_builder.build(tmp_path, database, force=True)

    with sqlite3.connect(database) as connection:
        occurrence_count = connection.execute(
            "SELECT edges.occurrence_count FROM edges "
            "JOIN nodes AS src ON src.node_id = edges.src_node_id "
            "JOIN nodes AS dst ON dst.node_id = edges.dst_node_id "
            "WHERE src.kind = 'module' AND src.path = 'services/demo/caller.py' "
            "AND dst.qualname = 'services.demo.target.target' AND edges.kind = 'imports'"
        ).fetchone()

    assert occurrence_count == (2,)
