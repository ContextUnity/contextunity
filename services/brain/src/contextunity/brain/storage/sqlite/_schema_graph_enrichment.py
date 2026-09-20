"""Private graph enrichment DDL owner."""

from __future__ import annotations

import sqlite3

_EXECUTION_TRACES_PRE_V1_STATEMENT = """
CREATE TABLE IF NOT EXISTS execution_traces (
    id              TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    session_id      TEXT,
    user_id         TEXT,
    graph_name      TEXT,
    tool_calls      TEXT NOT NULL DEFAULT '[]',
    token_usage     TEXT NOT NULL DEFAULT '{}',
    timing_ms       INTEGER,
    security_flags  TEXT NOT NULL DEFAULT '{}',
    metadata        TEXT NOT NULL DEFAULT '{}',
    provenance      TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    graph_run_id    TEXT,
    payload_digest  TEXT,
    terminal_status TEXT CHECK (terminal_status IN ('succeeded','failed','cancelled')),
    terminal_reason TEXT,
    trace_schema_version TEXT NOT NULL DEFAULT 'v1',
    prompt_evidence TEXT NOT NULL DEFAULT '[]',
    steps           TEXT NOT NULL DEFAULT '[]',
    control_evidence TEXT NOT NULL DEFAULT '{}',
    final_verdict TEXT NOT NULL DEFAULT '{}'
)
"""
EXECUTION_TRACES_V1_STATEMENT = """
CREATE TABLE IF NOT EXISTS execution_traces (
    id              TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    session_id      TEXT,
    user_id         TEXT,
    graph_name      TEXT,
    tool_calls      TEXT NOT NULL DEFAULT '[]',
    token_usage     TEXT NOT NULL DEFAULT '{}',
    timing_ms       INTEGER,
    security_flags  TEXT NOT NULL DEFAULT '{}',
    metadata        TEXT NOT NULL DEFAULT '{}',
    provenance      TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    graph_run_id    TEXT,
    payload_digest  TEXT,
    terminal_status TEXT CHECK (terminal_status IN ('succeeded','failed','cancelled')),
    terminal_reason TEXT,
    trace_schema_version TEXT NOT NULL DEFAULT 'contextunity.execution-trace/v1'
        CHECK (trace_schema_version = 'contextunity.execution-trace/v1'),
    prompt_evidence TEXT NOT NULL DEFAULT '[]',
    steps           TEXT NOT NULL DEFAULT '[]',
    control_evidence TEXT NOT NULL DEFAULT '{}',
    final_verdict TEXT NOT NULL DEFAULT '{}'
)
"""

CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_cell_edges_source_relation_edge ON cell_edges "
    "(tenant_id, source_cell_id, relation, edge_id)",
    "CREATE INDEX IF NOT EXISTS idx_cell_edges_tenant_relation_edge_source ON cell_edges "
    "(tenant_id, relation, edge_id, source_cell_id)",
    "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batch_cells_cell ON "
    "graph_enrichment_batch_cells (tenant_id, cell_id)",
)

_PRE_CONSOLIDATION_CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_cell_edges_source_relation_edge ON cell_edges "
    "(tenant_id, source_cell_id, relation, edge_id)",
    "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batch_cells_cell ON "
    "graph_enrichment_batch_cells (tenant_id, cell_id)",
)


def graph_enrichment_statements(
    traversal_index_statements: tuple[str, ...] = CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS,
) -> tuple[str, ...]:
    return (
        "CREATE INDEX IF NOT EXISTS idx_embedding_jobs_claim ON cell_embedding_jobs (tenant_id, status, lease_until)",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_revisions (
            tenant_id TEXT NOT NULL, edge_id TEXT NOT NULL, revision_id TEXT NOT NULL,
            revision_number INTEGER NOT NULL CHECK (revision_number >= 1),
            source_cell_id TEXT NOT NULL, target_cell_id TEXT NOT NULL, relation TEXT NOT NULL,
            weight REAL NOT NULL CHECK (weight >= 0.0 AND weight <= 1.0), evidence_refs TEXT NOT NULL,
            review TEXT NOT NULL, origin TEXT NOT NULL CHECK (origin IN ('api','ingestion')),
            content_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id, revision_id), UNIQUE (tenant_id, edge_id, revision_number),
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_jobs (
            job_id             TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            operation_id       TEXT NOT NULL,
            semantic_digest    TEXT NOT NULL CHECK (
                length(semantic_digest) = 64
                AND semantic_digest NOT GLOB '*[^0-9a-f]*'
            ),
            extractor_id       TEXT NOT NULL CHECK (length(extractor_id) BETWEEN 1 AND 128),
            snapshot_digest    TEXT NOT NULL CHECK (
                length(snapshot_digest) = 64
                AND snapshot_digest NOT GLOB '*[^0-9a-f]*'
            ),
            retry_limit        INTEGER NOT NULL CHECK (retry_limit BETWEEN 0 AND 3),
            state              TEXT NOT NULL CHECK (
                state IN ('queued','claimed','publishing','published','skipped','failed')
            ),
            attempt            INTEGER NOT NULL DEFAULT 0 CHECK (attempt BETWEEN 0 AND 4),
            lease_epoch        INTEGER NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
            claimant_id        TEXT CHECK (claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256),
            lease_expires_at   TEXT,
            error_code         TEXT CHECK (error_code IS NULL OR error_code IN (
                'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',
                'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',
                'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',
                'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',
                'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'
            )),
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (tenant_id, source_id, source_revision_id, job_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            CHECK (
                (state IN ('claimed','publishing')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR
                (state NOT IN ('claimed','publishing')
                 AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            CHECK (state <> 'failed' OR error_code IS NOT NULL),
            UNIQUE (tenant_id, source_id, source_revision_id, extractor_id, snapshot_digest)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_jobs_claim ON graph_enrichment_jobs (tenant_id,\
 state, lease_expires_at, created_at)",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batches (
            batch_id           TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            job_id             TEXT NOT NULL,
            batch_digest       TEXT NOT NULL CHECK (length(batch_digest) = 64 AND batch_digest NOT GLOB '*[^0-9a-f]*'),
            canonical_bytes    BLOB NOT NULL,
            extractor_id       TEXT NOT NULL,
            created_at         TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_digest),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, source_revision_id, job_id)
                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_graph_enrichment_batches_source ON graph_enrichment_batches\
 (tenant_id, source_id, source_revision_id)",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_cells (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            cell_id               TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key),
            UNIQUE (tenant_id, batch_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON\
 DELETE RESTRICT,
            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_edges (
            tenant_id             TEXT NOT NULL,
            source_id             TEXT NOT NULL,
            source_revision_id    TEXT NOT NULL,
            batch_id              TEXT NOT NULL,
            source_local_node_key TEXT NOT NULL,
            target_local_node_key TEXT NOT NULL,
            relation              TEXT NOT NULL,
            edge_id               TEXT NOT NULL,
            revision_id           TEXT NOT NULL,
            content_hash          TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, relation),
            UNIQUE (tenant_id, batch_id, edge_id, revision_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON\
 DELETE RESTRICT,
            FOREIGN KEY (tenant_id, edge_id, revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id,\
 revision_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_heads (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id TEXT NOT NULL,
            batch_id TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, source_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON\
 DELETE RESTRICT
        )
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batches_no_update
        BEFORE UPDATE ON graph_enrichment_batches
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batches are immutable'); END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_cells_no_update
        BEFORE UPDATE ON graph_enrichment_batch_cells
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END
        """,
        """
        CREATE TRIGGER IF NOT EXISTS graph_enrichment_batch_edges_no_update
        BEFORE UPDATE ON graph_enrichment_batch_edges
        BEGIN SELECT RAISE(ABORT, 'graph enrichment batch mappings are immutable'); END
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_edges (
            tenant_id           TEXT NOT NULL,
            edge_id             TEXT NOT NULL,
            source_cell_id      TEXT NOT NULL,
            target_cell_id      TEXT NOT NULL,
            relation            TEXT NOT NULL,
            current_revision_id TEXT NOT NULL,
            created_at          TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, edge_id),
            UNIQUE (tenant_id, source_cell_id, target_cell_id, relation),
            FOREIGN KEY (tenant_id, edge_id, current_revision_id)
                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id)
                DEFERRABLE INITIALLY DEFERRED,
            FOREIGN KEY (tenant_id, source_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, target_cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_edges_source ON cell_edges (tenant_id, source_cell_id)",
        "CREATE INDEX IF NOT EXISTS idx_cell_edges_target ON cell_edges (tenant_id, target_cell_id)",
        *traversal_index_statements,
        """
        CREATE TABLE IF NOT EXISTS cell_edge_commands (
            tenant_id               TEXT NOT NULL,
            command_id              TEXT NOT NULL,
            semantic_digest         TEXT NOT NULL,
            format_version          TEXT NOT NULL,
            canonical_payload_bytes BLOB NOT NULL,
            decision                TEXT NOT NULL CHECK (decision IN ('applied','rejected')),
            result_payload          TEXT NOT NULL,
            created_at              TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, command_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_aliases (
            tenant_id   TEXT NOT NULL,
            alias       TEXT NOT NULL,
            node_id     TEXT NOT NULL,
            source      TEXT NOT NULL,
            created_at  TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, alias),
            FOREIGN KEY (tenant_id, node_id) REFERENCES cells(tenant_id, id) ON DELETE CASCADE
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cell_aliases_node_id ON cell_aliases (tenant_id, node_id)",
        """
        CREATE TABLE IF NOT EXISTS cell_edge_ingestions (
            tenant_id       TEXT NOT NULL,
            ingestion_id    TEXT NOT NULL,
            manifest_digest TEXT NOT NULL,
        batch_kind      TEXT NOT NULL CHECK (batch_kind IN ('cell_edge_batch','portable')),
            decision        TEXT NOT NULL CHECK (decision IN ('applied','no_change')),
            result_payload  TEXT NOT NULL,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (tenant_id, ingestion_id)
        )
        """,
        EXECUTION_TRACES_V1_STATEMENT,
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant ON execution_traces (tenant_id)",
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_session ON execution_traces (session_id)",
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_graph_created ON execution_traces \
(tenant_id, graph_name, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_user_created ON execution_traces \
(tenant_id, user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_execution_traces_tenant_session_created ON execution_traces \
(tenant_id, session_id, created_at DESC)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_run ON execution_traces (tenant_id,\
 graph_run_id) WHERE graph_run_id IS NOT NULL",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_traces_tenant_id_uq ON execution_traces (tenant_id, id)",
        """
        CREATE TABLE IF NOT EXISTS outcome_observations (
            observation_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            graph_run_id TEXT NOT NULL,
            verdict_digest TEXT NOT NULL,
            observation_kind TEXT NOT NULL CHECK (observation_kind IN\
 ('verified_success','verified_failure','neutral')),
            source_authority TEXT NOT NULL CHECK (source_authority = 'operator_review/v1'),
            source_ref TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            canonical_digest TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            resolution_receipt TEXT NOT NULL,

            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CONSTRAINT outcome_observations_trace_scope_fk
                FOREIGN KEY (tenant_id, trace_id)
                REFERENCES execution_traces(tenant_id, id) ON DELETE RESTRICT,
            UNIQUE (tenant_id, source_authority, idempotency_key)
        )
        """,
    )


def pre_consolidation_graph_enrichment_statements() -> tuple[str, ...]:
    """Return the released v1 graph-enrichment catalog without later indexes."""
    return graph_enrichment_statements(_PRE_CONSOLIDATION_CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS)


def pre_trace_v1_graph_enrichment_statements() -> tuple[str, ...]:
    """Return the exact predecessor catalog before canonical trace migration."""
    return _with_pre_v1_execution_traces(graph_enrichment_statements())


def _with_pre_v1_execution_traces(statements: tuple[str, ...]) -> tuple[str, ...]:
    """Replace only the trace DDL in an otherwise frozen predecessor catalog."""
    return tuple(
        _EXECUTION_TRACES_PRE_V1_STATEMENT
        if statement == EXECUTION_TRACES_V1_STATEMENT
        else statement
        for statement in statements
    )


def ensure_cell_edge_traversal_indexes(db: sqlite3.Connection) -> None:
    """Create the bounded CellEdge traversal indexes when the owner tables exist."""
    tables = {
        str(row[0])
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "cell_edges" not in tables or "graph_enrichment_batch_cells" not in tables:
        return
    for statement in CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS:
        db.execute(statement)


__all__ = (
    "CELL_EDGE_TRAVERSAL_INDEX_STATEMENTS",
    "EXECUTION_TRACES_V1_STATEMENT",
    "ensure_cell_edge_traversal_indexes",
    "graph_enrichment_statements",
    "pre_trace_v1_graph_enrichment_statements",
)
