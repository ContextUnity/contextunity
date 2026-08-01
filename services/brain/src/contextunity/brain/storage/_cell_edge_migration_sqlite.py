"""SQLite CellEdge offline migration."""

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from contextunity.brain.storage._cell_edge_migration_common import (
    EMPTY_REVIEW,
    LegacyCellEdge,
    eligible_endpoint_cell,
    metadata_value,
    migration_report,
    parse_uuid,
    reconcile_legacy_edges,
    write_json_artifact,
)


def migrate_sqlite_legacy_cell_edges(
    *, db_path: Path, backup_path: Path, report_path: Path
) -> dict[str, object]:
    """Replace one SQLite legacy edge table after complete offline reconciliation."""
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    try:
        columns = {row[1] for row in db.execute("PRAGMA table_info(cell_edges)")}
        if "edge_id" in columns:
            raise RuntimeError("cell_edges is already canonical")
        required = {"tenant_id", "source_id", "target_id", "relation", "weight", "metadata"}
        if not required <= columns:
            raise RuntimeError("cell_edges does not have the expected legacy composite shape")
        rows = tuple(
            LegacyCellEdge(
                tenant_id=str(row["tenant_id"]),
                source_id=str(row["source_id"]),
                target_id=str(row["target_id"]),
                relation=str(row["relation"]),
                weight=row["weight"],
                metadata=metadata_value(row["metadata"]),
            )
            for row in db.execute(
                "SELECT tenant_id, source_id, target_id, relation, weight, metadata "
                "FROM cell_edges ORDER BY tenant_id, source_id, target_id, relation"
            )
        )
        cells = {
            (str(row["tenant_id"]), cell_id)
            for row in db.execute("SELECT tenant_id, id, scope_path, source_type FROM cells")
            if (cell_id := eligible_endpoint_cell(row)) is not None
        }
        aliases: dict[tuple[str, str], list[UUID]] = {}
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'cell_aliases'"
        ).fetchone():
            for row in db.execute("SELECT tenant_id, alias, node_id FROM cell_aliases"):
                node_id = parse_uuid(str(row["node_id"]))
                if node_id is not None:
                    aliases.setdefault((str(row["tenant_id"]), str(row["alias"])), []).append(
                        node_id
                    )
        decisions = reconcile_legacy_edges(
            rows, canonical_cells=cells, aliases={k: tuple(v) for k, v in aliases.items()}
        )
        report = migration_report(decisions)
        write_json_artifact(
            backup_path,
            {
                "schema": "contextunity.celledge-legacy-backup/v1",
                "rows": [asdict(row) for row in rows],
            },
        )
        write_json_artifact(report_path, report)
        now = datetime.now(UTC).isoformat()
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            db.execute("DROP TABLE cell_edges")
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_cells_tenant_id ON cells (tenant_id, id)"
            )
            db.execute(
                "CREATE TABLE cell_edge_revisions (tenant_id TEXT NOT NULL, edge_id TEXT NOT NULL, revision_id TEXT NOT NULL, revision_number INTEGER NOT NULL CHECK (revision_number >= 1), source_cell_id TEXT NOT NULL, target_cell_id TEXT NOT NULL, relation TEXT NOT NULL, weight REAL NOT NULL CHECK (weight >= 0 AND weight <= 1), evidence_refs TEXT NOT NULL, review TEXT NOT NULL, origin TEXT NOT NULL CHECK (origin IN ('api','ingestion','migration')), content_hash TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, revision_number), FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id), FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id))"
            )
            db.execute(
                "CREATE TABLE cell_edges (tenant_id TEXT NOT NULL, edge_id TEXT NOT NULL, source_cell_id TEXT NOT NULL, target_cell_id TEXT NOT NULL, relation TEXT NOT NULL, current_revision_id TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (tenant_id, edge_id), UNIQUE (tenant_id, source_cell_id, target_cell_id, relation), FOREIGN KEY (tenant_id, edge_id, current_revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) DEFERRABLE INITIALLY DEFERRED, FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id), FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id))"
            )
            db.execute(
                "CREATE INDEX idx_cell_edges_source ON cell_edges (tenant_id, source_cell_id)"
            )
            db.execute(
                "CREATE INDEX idx_cell_edges_target ON cell_edges (tenant_id, target_cell_id)"
            )
            db.execute(
                "CREATE TABLE cell_edge_commands (tenant_id TEXT NOT NULL, command_id TEXT NOT NULL, semantic_digest TEXT NOT NULL, format_version TEXT NOT NULL, canonical_payload_bytes BLOB NOT NULL, decision TEXT NOT NULL CHECK (decision IN ('applied','rejected')), result_payload TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (tenant_id, command_id))"
            )
            inserted: set[UUID] = set()
            for decision in decisions:
                edge = decision.canonical
                if edge is None or edge.edge_id in inserted:
                    continue
                inserted.add(edge.edge_id)
                db.execute(
                    "INSERT INTO cell_edge_revisions VALUES (?, ?, ?, 1, ?, ?, ?, ?, '[]', ?, 'migration', ?, ?)",
                    (
                        edge.tenant_id,
                        str(edge.edge_id),
                        str(edge.revision_id),
                        str(edge.source_cell_id),
                        str(edge.target_cell_id),
                        edge.relation.value,
                        edge.weight,
                        json.dumps(EMPTY_REVIEW, separators=(",", ":")),
                        edge.content_hash,
                        now,
                    ),
                )
                db.execute(
                    "INSERT INTO cell_edges VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        edge.tenant_id,
                        str(edge.edge_id),
                        str(edge.source_cell_id),
                        str(edge.target_cell_id),
                        edge.relation.value,
                        str(edge.revision_id),
                        now,
                        now,
                    ),
                )
        return report
    finally:
        db.close()
