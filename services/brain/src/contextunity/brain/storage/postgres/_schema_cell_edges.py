"""Canonical PostgreSQL CellEdge DDL shared by bootstrap and offline cutover."""


def cell_edge_schema(*, if_not_exists: bool) -> list[str]:
    """Return the sole PostgreSQL CellEdge table and index definitions."""
    guard = " IF NOT EXISTS" if if_not_exists else ""
    return [
        f"""
        CREATE TABLE{guard} cell_edge_revisions (
            tenant_id       TEXT NOT NULL,
            edge_id         UUID NOT NULL,
            revision_id     UUID NOT NULL,
            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
            source_cell_id  TEXT NOT NULL CHECK (source_cell_id ~ '^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$'),
            target_cell_id  TEXT NOT NULL CHECK (target_cell_id ~ '^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$'),
            relation        TEXT NOT NULL,
            weight          DOUBLE PRECISION NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0),
            evidence_refs   JSONB NOT NULL,
            review          JSONB NOT NULL,
            origin          TEXT NOT NULL CHECK (origin IN ('api','ingestion','migration')),
            content_hash    TEXT NOT NULL,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, edge_id, revision_id),
            UNIQUE (tenant_id, edge_id, revision_number),
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );
        """,
        f"""
        CREATE TABLE{guard} cell_edges (
            tenant_id           TEXT NOT NULL,
            edge_id             UUID NOT NULL,
            source_cell_id      TEXT NOT NULL CHECK (source_cell_id ~ '^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$'),
            target_cell_id      TEXT NOT NULL CHECK (target_cell_id ~ '^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$'),
            relation            TEXT NOT NULL,
            current_revision_id UUID NOT NULL,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, edge_id),
            UNIQUE (tenant_id, source_cell_id, target_cell_id, relation),
            FOREIGN KEY (tenant_id, edge_id, current_revision_id)
                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );
        """,
        f"CREATE INDEX{guard} cell_edges_source_idx ON cell_edges (tenant_id, source_cell_id);",
        f"CREATE INDEX{guard} cell_edges_target_idx ON cell_edges (tenant_id, target_cell_id);",
        f"""
        CREATE TABLE{guard} cell_edge_commands (
            tenant_id               TEXT NOT NULL,
            command_id              UUID NOT NULL,
            semantic_digest         TEXT NOT NULL,
            format_version          TEXT NOT NULL,
            canonical_payload_bytes BYTEA NOT NULL,
            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),
            result_payload          JSONB NOT NULL,
            created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, command_id)
        );
        """,
    ]


__all__ = ["cell_edge_schema"]
