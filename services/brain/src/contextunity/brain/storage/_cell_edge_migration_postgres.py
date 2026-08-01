"""PostgreSQL CellEdge offline migration."""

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
    postgres_cell_edge_rls_targets,
    reconcile_legacy_edges,
    write_json_artifact,
)
from contextunity.brain.storage.postgres._schema_cell_edges import cell_edge_schema


def migrate_postgres_legacy_cell_edges(
    *, dsn: str, schema: str, backup_path: Path, report_path: Path
) -> dict[str, object]:
    """Replace one PostgreSQL legacy edge table after complete reconciliation.

    ``schema`` is supplied by the operator-owned Brain configuration, not by
    an archive or a legacy row.  Identifiers are quoted after strict validation
    because PostgreSQL parameters cannot bind identifiers.
    """
    if not schema.replace("_", "a").isalnum() or schema[0].isdigit():
        raise ValueError("schema must be a PostgreSQL identifier")
    from psycopg import Connection, sql
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb

    with Connection[dict[str, object]].connect(dsn, row_factory=dict_row) as db:
        with db.cursor() as cur:
            cur.execute(
                sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema))
            )
            # This operator-owned migration must inspect every legacy tenant and
            # private Cell.  It never runs through a request-scoped store
            # connection, so establish the bounded admin context explicitly
            # before any RLS-protected read.
            cur.execute(
                "SELECT set_config('app.current_tenant', '*', true), "
                "set_config('app.current_user', '*', true)"
            )
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'cell_edges'"
            )
            columns = {str(row["column_name"]) for row in cur.fetchall()}
            if "edge_id" in columns:
                raise RuntimeError("cell_edges is already canonical")
            required = {"tenant_id", "source_id", "target_id", "relation", "weight", "metadata"}
            if not required <= columns:
                raise RuntimeError("cell_edges does not have the expected legacy composite shape")
            cur.execute(
                "SELECT tenant_id, source_id, target_id, relation, weight, metadata "
                "FROM cell_edges ORDER BY tenant_id, source_id, target_id, relation"
            )
            rows = tuple(
                LegacyCellEdge(
                    tenant_id=str(row["tenant_id"]),
                    source_id=str(row["source_id"]),
                    target_id=str(row["target_id"]),
                    relation=str(row["relation"]),
                    weight=row["weight"],
                    metadata=metadata_value(row["metadata"]),
                )
                for row in cur.fetchall()
            )
            cur.execute(
                "SELECT tenant_id, id::text AS id, scope_path::text AS scope_path, source_type FROM cells"
            )
            cells = {
                (str(row["tenant_id"]), cell_id)
                for row in cur.fetchall()
                if (cell_id := eligible_endpoint_cell(row)) is not None
            }
            cur.execute("SELECT tenant_id, alias, node_id FROM cell_aliases")
            aliases: dict[tuple[str, str], list[UUID]] = {}
            for row in cur.fetchall():
                node_id = parse_uuid(str(row["node_id"]))
                if node_id is not None:
                    aliases.setdefault((str(row["tenant_id"]), str(row["alias"])), []).append(
                        node_id
                    )
            decisions = reconcile_legacy_edges(
                rows,
                canonical_cells=cells,
                aliases={key: tuple(value) for key, value in aliases.items()},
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
            cur.execute("DROP TABLE cell_edges")
            cur.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS cells_tenant_id_uq ON cells (tenant_id, id)"
            )
            for statement in cell_edge_schema(if_not_exists=False):
                cur.execute(statement.encode())
            now = datetime.now(UTC)
            inserted: set[UUID] = set()
            for decision in decisions:
                edge = decision.canonical
                if edge is None or edge.edge_id in inserted:
                    continue
                inserted.add(edge.edge_id)
                cur.execute(
                    "INSERT INTO cell_edge_revisions (tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash, created_at) VALUES (%s, %s, %s, 1, %s, %s, %s, %s, %s, %s, 'migration', %s, %s)",
                    (
                        edge.tenant_id,
                        edge.edge_id,
                        edge.revision_id,
                        edge.source_cell_id,
                        edge.target_cell_id,
                        edge.relation.value,
                        edge.weight,
                        Jsonb([]),
                        Jsonb(EMPTY_REVIEW),
                        edge.content_hash,
                        now,
                    ),
                )
                cur.execute(
                    "INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id, relation, current_revision_id, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        edge.tenant_id,
                        edge.edge_id,
                        edge.source_cell_id,
                        edge.target_cell_id,
                        edge.relation.value,
                        edge.revision_id,
                        now,
                        now,
                    ),
                )
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for table, policy in postgres_cell_edge_rls_targets():
                for statement in (
                    sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(
                        sql.Identifier(table)
                    ),
                    sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(
                        sql.Identifier(table)
                    ),
                    sql.SQL("DROP POLICY IF EXISTS {} ON {}").format(
                        sql.Identifier(policy), sql.Identifier(table)
                    ),
                    sql.SQL(
                        "CREATE POLICY {} ON {} USING "
                        "(tenant_id = current_setting('app.current_tenant', true) "
                        "OR current_setting('app.current_tenant', true) = '*') WITH CHECK "
                        "(tenant_id = current_setting('app.current_tenant', true) "
                        "OR current_setting('app.current_tenant', true) = '*')"
                    ).format(sql.Identifier(policy), sql.Identifier(table)),
                ):
                    cur.execute(statement)
        db.commit()
    return report
