"""Add immutable private graph-enrichment batch publication state.

Revision ID: 0033_graph_enrichment_batches
Revises: 0032_graph_enrichment_jobs
"""

from __future__ import annotations

from alembic import op

revision = "0033_graph_enrichment_batches"
down_revision = "0032_graph_enrichment_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the private immutable graph aggregate and exact tenant fences."""
    op.execute(
        """
        CREATE TABLE graph_enrichment_batches (
            batch_id UUID PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            job_id UUID NOT NULL,
            batch_digest TEXT NOT NULL CHECK (batch_digest ~ '^[0-9a-f]{64}$'),
            canonical_bytes BYTEA NOT NULL,
            extractor_id TEXT NOT NULL CHECK (length(extractor_id) BETWEEN 1 AND 128),
            model_profile_id TEXT NOT NULL CHECK (length(model_profile_id) BETWEEN 1 AND 128),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_digest),
            UNIQUE (tenant_id, source_id, source_revision_id, batch_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, source_id, source_revision_id, job_id)
                REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id)
                ON DELETE RESTRICT
        );
        ALTER TABLE graph_enrichment_jobs DROP CONSTRAINT graph_enrichment_jobs_state_check;
        ALTER TABLE graph_enrichment_jobs ADD CONSTRAINT graph_enrichment_jobs_state_check CHECK (
            state IN ('queued','leased','extracting','publishable','retryable','stale','failed','published')
        );
        CREATE INDEX graph_enrichment_batches_source_idx
            ON graph_enrichment_batches (tenant_id, source_id, source_revision_id);
        CREATE TABLE graph_enrichment_batch_cells (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            source_local_node_key TEXT NOT NULL,
            cell_id TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key),
            UNIQUE (tenant_id, batch_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, cell_id) REFERENCES cells(tenant_id, id) ON DELETE RESTRICT
        );
        CREATE TABLE graph_enrichment_batch_edges (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            source_local_node_key TEXT NOT NULL,
            target_local_node_key TEXT NOT NULL,
            relation TEXT NOT NULL,
            edge_id UUID NOT NULL,
            revision_id UUID NOT NULL,
            content_hash TEXT NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
            PRIMARY KEY (tenant_id, batch_id, source_local_node_key, target_local_node_key, relation),
            UNIQUE (tenant_id, batch_id, edge_id, revision_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id)
                ON DELETE RESTRICT,
            FOREIGN KEY (tenant_id, edge_id, revision_id)
                REFERENCES cell_edge_revisions(tenant_id, edge_id, revision_id) ON DELETE RESTRICT
        );
        CREATE TABLE graph_enrichment_heads (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_revision_id UUID NOT NULL,
            batch_id UUID NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (tenant_id, source_id),
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
                REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id)
                ON DELETE RESTRICT
        );
        CREATE FUNCTION reject_graph_enrichment_immutable_update()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'graph enrichment batches and mappings are immutable'; END $$;
        CREATE TRIGGER graph_enrichment_batches_no_update BEFORE UPDATE ON graph_enrichment_batches
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_cells_no_update BEFORE UPDATE ON graph_enrichment_batch_cells
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_edges_no_update BEFORE UPDATE ON graph_enrichment_batch_edges
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        ALTER TABLE graph_enrichment_batches ENABLE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_batches FORCE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_batch_cells ENABLE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_batch_cells FORCE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_batch_edges ENABLE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_batch_edges FORCE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_heads ENABLE ROW LEVEL SECURITY;
        ALTER TABLE graph_enrichment_heads FORCE ROW LEVEL SECURITY;
        CREATE POLICY graph_enrichment_batches_tenant_isolation ON graph_enrichment_batches
            USING (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*')
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*');
        CREATE POLICY graph_enrichment_batch_cells_tenant_isolation ON graph_enrichment_batch_cells
            USING (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*')
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*');
        CREATE POLICY graph_enrichment_batch_edges_tenant_isolation ON graph_enrichment_batch_edges
            USING (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*')
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*');
        CREATE POLICY graph_enrichment_heads_tenant_isolation ON graph_enrichment_heads
            USING (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*')
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*');
        DROP POLICY IF EXISTS cells_tenant_isolation_select ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_update ON cells;
        CREATE POLICY cells_tenant_isolation_select ON cells FOR SELECT USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true)
                 OR visibility IN ('tenant', 'public'))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL
                  AND NOT EXISTS (SELECT 1 FROM graph_enrichment_batch_cells graph_cell
                                  WHERE graph_cell.tenant_id = cells.tenant_id AND graph_cell.cell_id = cells.id))
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        );
        CREATE POLICY cells_tenant_isolation_update ON cells FOR UPDATE USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true)
                 OR visibility IN ('tenant', 'public'))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL
                  AND NOT EXISTS (SELECT 1 FROM graph_enrichment_batch_cells graph_cell
                                  WHERE graph_cell.tenant_id = cells.tenant_id AND graph_cell.cell_id = cells.id))
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        ) WITH CHECK (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL
                  AND NOT EXISTS (SELECT 1 FROM graph_enrichment_batch_cells graph_cell
                                  WHERE graph_cell.tenant_id = cells.tenant_id AND graph_cell.cell_id = cells.id))
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        );
        DO $$
        DECLARE table_name TEXT; unexpected_role TEXT;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'graph_enrichment_batches', 'graph_enrichment_batch_cells',
                'graph_enrichment_batch_edges', 'graph_enrichment_heads'
            ] LOOP
                EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
                FOR unexpected_role IN
                    SELECT role.rolname
                    FROM pg_class AS table_class
                    CROSS JOIN LATERAL aclexplode(table_class.relacl) AS privilege
                    JOIN pg_roles AS role ON role.oid = privilege.grantee
                    WHERE table_class.oid = to_regclass(format('%I.%I', current_schema(), table_name))
                      AND role.rolname NOT IN ('brain_app', 'brain_admin')
                    GROUP BY role.rolname
                LOOP
                    EXECUTE format('REVOKE ALL ON %I FROM %I', table_name, unexpected_role);
                END LOOP;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                    EXECUTE format('REVOKE ALL ON %I FROM brain_app', table_name);
                    EXECUTE format('GRANT SELECT, INSERT, DELETE ON %I TO brain_app', table_name);
                    IF table_name = 'graph_enrichment_heads' THEN
                        EXECUTE 'GRANT UPDATE (batch_id, updated_at) ON graph_enrichment_heads TO brain_app';
                    END IF;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                    EXECUTE format('REVOKE ALL ON %I FROM brain_admin', table_name);
                    EXECUTE format('GRANT ALL ON %I TO brain_admin', table_name);
                END IF;
            END LOOP;
        END $$;
        CREATE POLICY graph_enrichment_batches_purge_delete_guard ON graph_enrichment_batches
            AS RESTRICTIVE FOR DELETE USING (current_setting('app.source_purge_authorized', true) = 'allow');
        CREATE POLICY graph_enrichment_batch_cells_purge_delete_guard ON graph_enrichment_batch_cells
            AS RESTRICTIVE FOR DELETE USING (current_setting('app.source_purge_authorized', true) = 'allow');
        CREATE POLICY graph_enrichment_batch_edges_purge_delete_guard ON graph_enrichment_batch_edges
            AS RESTRICTIVE FOR DELETE USING (current_setting('app.source_purge_authorized', true) = 'allow');
        CREATE POLICY graph_enrichment_heads_purge_delete_guard ON graph_enrichment_heads
            AS RESTRICTIVE FOR DELETE USING (current_setting('app.source_purge_authorized', true) = 'allow');
        """
    )


def downgrade() -> None:
    """Drop the unreleased private graph aggregate child-first."""
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM graph_enrichment_heads)
               OR EXISTS (SELECT 1 FROM graph_enrichment_batch_edges)
               OR EXISTS (SELECT 1 FROM graph_enrichment_batch_cells)
               OR EXISTS (SELECT 1 FROM graph_enrichment_batches)
               OR EXISTS (SELECT 1 FROM graph_enrichment_jobs)
               OR EXISTS (SELECT 1 FROM cells WHERE source_type = 'graph_enrichment') THEN
                RAISE EXCEPTION
                    'cannot downgrade graph enrichment batches while published or partial private graph state exists';
            END IF;
        END $$;
        DROP POLICY IF EXISTS cells_tenant_isolation_select ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_update ON cells;
        CREATE POLICY cells_tenant_isolation_select ON cells FOR SELECT USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true)
                 OR visibility IN ('tenant', 'public'))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        );
        CREATE POLICY cells_tenant_isolation_update ON cells FOR UPDATE USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true)
                 OR visibility IN ('tenant', 'public'))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        ) WITH CHECK (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (current_setting('app.current_user', true) = '*' OR user_id = current_setting('app.current_user', true))
            AND ((source_id IS NULL AND source_revision_id IS NULL AND source_record_key IS NULL)
                 OR EXISTS (SELECT 1 FROM cell_sources current_source
                            JOIN cell_source_revision_cells current_manifest
                              ON current_manifest.tenant_id = current_source.tenant_id
                             AND current_manifest.source_id = current_source.source_id
                             AND current_manifest.revision_id = current_source.current_revision_id
                             AND current_manifest.cell_id = cells.id
                             AND current_manifest.record_key = cells.source_record_key
                             AND current_manifest.content_hash = cells.content_hash
                            WHERE current_source.tenant_id = cells.tenant_id
                              AND current_source.source_id = cells.source_id
                              AND current_source.state = 'active'
                              AND current_source.current_revision_id = cells.source_revision_id))
        );
        ALTER TABLE graph_enrichment_jobs DROP CONSTRAINT graph_enrichment_jobs_state_check;
        ALTER TABLE graph_enrichment_jobs ADD CONSTRAINT graph_enrichment_jobs_state_check CHECK (
            state IN ('queued','leased','extracting','publishable','retryable','stale','failed')
        );
        DROP TABLE graph_enrichment_heads;
        DROP TABLE graph_enrichment_batch_edges;
        DROP TABLE graph_enrichment_batch_cells;
        DROP TABLE graph_enrichment_batches;
        DROP FUNCTION reject_graph_enrichment_immutable_update();
        """
    )
