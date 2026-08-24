"""Private graph catalog DDL owner."""

from __future__ import annotations


def graph_catalog_statements(vector_dim: int) -> tuple[str, ...]:
    return (
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_jobs (
            job_id             UUID PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            source_id          TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            operation_id       UUID NOT NULL,
            semantic_digest    TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_semantic_digest_check CHECK (\
semantic_digest ~ '^[0-9a-f]{64}$'),
            extractor_id       TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_extractor_id_check CHECK (\
length(extractor_id) BETWEEN 1 AND 128),
            snapshot_digest    TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_snapshot_digest_check CHECK (\
snapshot_digest ~ '^[0-9a-f]{64}$'),
            retry_limit        INTEGER NOT NULL CONSTRAINT graph_enrichment_jobs_retry_limit_check CHECK (\
retry_limit BETWEEN 0 AND 3),
            state              TEXT NOT NULL CONSTRAINT graph_enrichment_jobs_state_check CHECK (
                state IN ('queued','claimed','publishing','published','skipped','failed')
            ),
            attempt            INTEGER NOT NULL DEFAULT 0 CONSTRAINT graph_enrichment_jobs_attempt_check \
CHECK (attempt BETWEEN 0 AND 4),
            lease_epoch        BIGINT NOT NULL DEFAULT 0 CONSTRAINT graph_enrichment_jobs_lease_epoch_check \
CHECK (lease_epoch >= 0),
            claimant_id        TEXT NULL CONSTRAINT graph_enrichment_jobs_claimant_id_check CHECK (
                claimant_id IS NULL OR length(claimant_id) BETWEEN 1 AND 256
            ),
            lease_expires_at   TIMESTAMPTZ NULL,
            error_code         TEXT NULL CONSTRAINT graph_enrichment_jobs_error_code_check CHECK (error_code \
IS NULL OR error_code IN (
                'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',
                'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',
                'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',
                'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',
                'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',
                'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'
            )),
            created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT graph_enrichment_jobs_tenant_id_operation_id_key UNIQUE (tenant_id, operation_id),
            CONSTRAINT graph_enrichment_jobs_tenant_id_source_id_source_revision_id_job_id_key UNIQUE (\
tenant_id, source_id, source_revision_id, job_id),
            CONSTRAINT graph_enrichment_jobs_tenant_id_source_id_source_revision_id_fkey FOREIGN KEY (\
tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                ON DELETE RESTRICT,
            CONSTRAINT graph_enrichment_jobs_lease_check CHECK (
                (state IN ('claimed','publishing')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR
                (state NOT IN ('claimed','publishing')
                 AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            CONSTRAINT graph_enrichment_jobs_failed_error_check CHECK (state <> 'failed' OR error_code IS NOT NULL),
            CONSTRAINT graph_enrichment_jobs_semantic_identity_key UNIQUE (tenant_id, source_id, \
source_revision_id, extractor_id, snapshot_digest)
        );
        """,
        "CREATE INDEX IF NOT EXISTS graph_enrichment_jobs_claim_idx ON graph_enrichment_jobs (tenant_id, \
state, lease_expires_at, created_at);",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batches (
            batch_id UUID PRIMARY KEY, tenant_id TEXT NOT NULL, source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL, job_id UUID NOT NULL,
            batch_digest TEXT NOT NULL CONSTRAINT graph_enrichment_batches_batch_digest_check CHECK (\
batch_digest ~ '^[0-9a-f]{64}$'), canonical_bytes BYTEA NOT NULL,
            extractor_id TEXT NOT NULL CONSTRAINT graph_enrichment_batches_extractor_id_check CHECK (length(\
extractor_id) BETWEEN 1 AND 128),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT graph_enrichment_batches_digest_uq \
UNIQUE (tenant_id, source_id, source_revision_id, batch_digest),
            CONSTRAINT graph_enrichment_batches_batch_uq UNIQUE (\
tenant_id, source_id, source_revision_id, batch_id),
            CONSTRAINT graph_enrichment_batches_source_fk FOREIGN KEY (\
tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id) ON DELETE RESTRICT,
            CONSTRAINT graph_enrichment_batches_job_fk FOREIGN \
KEY (tenant_id, source_id, source_revision_id, job_id)
                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id) ON DELETE RESTRICT
        );
        """,
        "CREATE INDEX IF NOT EXISTS graph_enrichment_batches_source_idx ON graph_enrichment_batches (\
tenant_id, source_id, source_revision_id);",
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_cells (
            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            source_local_node_key TEXT NOT NULL, cell_id TEXT NOT NULL, content_hash TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key), CONSTRAINT \
graph_enrichment_batch_cells_tenant_id_batch_id_cell_id_key UNIQUE (tenant_id, batch_id, cell_id),
            CONSTRAINT graph_enrichment_batch_cells_batch_fk \
FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON \
DELETE RESTRICT,
            CONSTRAINT graph_enrichment_batch_cells_tenant_id_cell_id_fkey FOREIGN KEY (tenant_id, cell_id) \
REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_batch_edges (
            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            source_local_node_key TEXT NOT NULL, target_local_node_key TEXT NOT NULL, relation TEXT NOT NULL,
            edge_id UUID NOT NULL, revision_id UUID NOT NULL,
            content_hash TEXT NOT NULL CONSTRAINT graph_enrichment_batch_edges_content_hash_check CHECK (\
content_hash ~ '^[0-9a-f]{64}$'),
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, relation),
            CONSTRAINT graph_enrichment_batch_edges_tenant_id_batch_id_edge_id_revision_id_key UNIQUE (\
tenant_id, batch_id, edge_id, revision_id),
            CONSTRAINT graph_enrichment_batch_edges_batch_fk \
FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON \
DELETE RESTRICT,
            CONSTRAINT graph_enrichment_batch_edges_edge_fk FOREIGN KEY (tenant_id,\
 edge_id, revision_id) REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) ON DELETE RESTRICT
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS graph_enrichment_heads (
            tenant_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, source_id),
            CONSTRAINT graph_enrichment_heads_batch_fk FOREIGN \
KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id) ON \
DELETE RESTRICT
        );
        """,
        """
        CREATE OR REPLACE FUNCTION reject_graph_enrichment_immutable_update()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'graph enrichment batches and mappings are immutable';
        END
        $$;
        DROP TRIGGER IF EXISTS graph_enrichment_batches_no_update ON graph_enrichment_batches;
        DROP TRIGGER IF EXISTS graph_enrichment_batch_cells_no_update ON graph_enrichment_batch_cells;
        DROP TRIGGER IF EXISTS graph_enrichment_batch_edges_no_update ON graph_enrichment_batch_edges;
        CREATE TRIGGER graph_enrichment_batches_no_update BEFORE UPDATE ON graph_enrichment_batches
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_cells_no_update BEFORE UPDATE ON graph_enrichment_batch_cells
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_edges_no_update BEFORE UPDATE ON graph_enrichment_batch_edges
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        """,
        """
        CREATE TABLE IF NOT EXISTS cell_edges (
            tenant_id           TEXT NOT NULL,
            edge_id             UUID NOT NULL,
            source_cell_id      TEXT NOT NULL CHECK (source_cell_id ~ \
'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
            target_cell_id      TEXT NOT NULL CHECK (target_cell_id ~ \
'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'),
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
    )
