"""Correct the unreleased graph job schema to the closed CU-489 contract.

Revision ID: 0034_document_graph_strict_fail_closed
Revises: 0033_graph_enrichment_batches
"""

from __future__ import annotations

from alembic import op

revision = "0034_document_graph_strict_fail_closed"
down_revision = "0033_graph_enrichment_batches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Remove rejected semantic surfaces and install fenced lifecycle identity."""
    op.execute(
        """
        DO $$
        DECLARE constraint_name TEXT;
        BEGIN
            SELECT conname INTO constraint_name
            FROM pg_constraint
            WHERE conrelid = 'graph_enrichment_batch_edges'::regclass
              AND confrelid = 'graph_enrichment_batches'::regclass
              AND contype = 'f';
            IF constraint_name IS NOT NULL THEN
                EXECUTE format(
                    'ALTER TABLE graph_enrichment_batch_edges DROP CONSTRAINT %I',
                    constraint_name
                );
            END IF;
        END $$;
        DROP INDEX IF EXISTS graph_enrichment_jobs_source_revision_uq;
        DROP POLICY IF EXISTS graph_enrichment_jobs_tenant_isolation ON graph_enrichment_jobs;
        DROP POLICY IF EXISTS graph_enrichment_batches_tenant_isolation ON graph_enrichment_batches;
        DROP POLICY IF EXISTS graph_enrichment_batch_cells_tenant_isolation ON graph_enrichment_batch_cells;
        DROP POLICY IF EXISTS graph_enrichment_batch_edges_tenant_isolation ON graph_enrichment_batch_edges;
        DROP POLICY IF EXISTS graph_enrichment_heads_tenant_isolation ON graph_enrichment_heads;
        DROP POLICY IF EXISTS graph_enrichment_jobs_purge_delete_guard ON graph_enrichment_jobs;
        DROP POLICY IF EXISTS graph_enrichment_batches_purge_delete_guard ON graph_enrichment_batches;
        DROP POLICY IF EXISTS graph_enrichment_batch_cells_purge_delete_guard ON graph_enrichment_batch_cells;
        DROP POLICY IF EXISTS graph_enrichment_batch_edges_purge_delete_guard ON graph_enrichment_batch_edges;
        DROP POLICY IF EXISTS graph_enrichment_heads_purge_delete_guard ON graph_enrichment_heads;
        DROP TRIGGER IF EXISTS graph_enrichment_batches_no_update ON graph_enrichment_batches;
        DROP TRIGGER IF EXISTS graph_enrichment_batch_cells_no_update ON graph_enrichment_batch_cells;
        DROP TRIGGER IF EXISTS graph_enrichment_batch_edges_no_update ON graph_enrichment_batch_edges;
        DROP FUNCTION IF EXISTS reject_graph_enrichment_immutable_update();
        REVOKE ALL ON graph_enrichment_jobs, graph_enrichment_batches,
            graph_enrichment_batch_cells, graph_enrichment_batch_edges,
            graph_enrichment_heads FROM PUBLIC;
        DO $$
        DECLARE constraint_name TEXT;
        BEGIN
            SELECT conname INTO constraint_name
            FROM pg_constraint
            WHERE conrelid = 'graph_enrichment_batches'::regclass
              AND confrelid = 'graph_enrichment_jobs'::regclass
              AND contype = 'f';
            IF constraint_name IS NOT NULL THEN
                EXECUTE format(
                    'ALTER TABLE graph_enrichment_batches DROP CONSTRAINT %I',
                    constraint_name
                );
            END IF;
        END $$;
        ALTER TABLE graph_enrichment_jobs
            DROP CONSTRAINT graph_enrichment_jobs_state_check,
            DROP CONSTRAINT graph_enrichment_jobs_check,
            DROP CONSTRAINT graph_enrichment_jobs_check1,
            DROP CONSTRAINT IF EXISTS graph_enrichment_jobs_error_code_check,
            DROP COLUMN model_profile_id,
            DROP COLUMN policy_digest;
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM graph_enrichment_jobs) THEN
                RAISE EXCEPTION
                    'cannot migrate graph jobs without the required snapshot digest';
            END IF;
        END $$;
        ALTER TABLE graph_enrichment_jobs
            ADD COLUMN snapshot_digest TEXT NOT NULL CHECK (snapshot_digest ~ '^[0-9a-f]{64}$');
        ALTER TABLE graph_enrichment_batches DROP COLUMN model_profile_id;
        UPDATE graph_enrichment_jobs
        SET state = CASE state
            WHEN 'leased' THEN 'claimed'
            WHEN 'extracting' THEN 'publishing'
            WHEN 'publishable' THEN 'publishing'
            WHEN 'retryable' THEN 'queued'
            WHEN 'stale' THEN 'skipped'
            ELSE state
        END,
        claimant_id = CASE WHEN state IN ('leased', 'extracting', 'publishable') THEN claimant_id ELSE NULL END,
        lease_expires_at = CASE WHEN state IN ('leased', 'extracting', 'publishable') THEN lease_expires_at ELSE NULL END,
        error_code = CASE
            WHEN state = 'stale' THEN COALESCE(error_code, 'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED')
            WHEN state = 'retryable' THEN NULL
            ELSE error_code
        END;
        ALTER TABLE graph_enrichment_jobs
            ADD CONSTRAINT graph_enrichment_jobs_state_check CHECK (
                state IN ('queued','claimed','publishing','published','skipped','failed')
            ),
            ADD CONSTRAINT graph_enrichment_jobs_lease_check CHECK (
                (state IN ('claimed','publishing')
                 AND claimant_id IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_epoch > 0)
                OR (state NOT IN ('claimed','publishing')
                    AND claimant_id IS NULL AND lease_expires_at IS NULL)
            ),
            ADD CONSTRAINT graph_enrichment_jobs_failed_error_check CHECK (
                state <> 'failed' OR error_code IS NOT NULL
            ),
            ADD CONSTRAINT graph_enrichment_jobs_error_code_check CHECK (
                error_code IS NULL OR error_code IN (
                    'BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED',
                    'BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED',
                    'BRAIN_GRAPH_ENRICHMENT_LEASE_LOST',
                    'BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT',
                    'BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED',
                    'BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED',
                    'BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED',
                    'BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED'
                )
            ),
            ADD CONSTRAINT graph_enrichment_jobs_semantic_identity_key UNIQUE (
                tenant_id, source_id, source_revision_id, extractor_id, snapshot_digest
            );
        ALTER TABLE graph_enrichment_batches
            ADD CONSTRAINT graph_enrichment_batches_tenant_id_source_id_source_revision_id_job_id_fkey
            FOREIGN KEY (tenant_id, source_id, source_revision_id, job_id)
            REFERENCES graph_enrichment_jobs(tenant_id, source_id, source_revision_id, job_id)
            ON DELETE RESTRICT;
        ALTER TABLE graph_enrichment_batch_edges
            ADD CONSTRAINT graph_enrichment_batch_edges_tenant_id_source_id_source_revision_id_batch_id_fkey
            FOREIGN KEY (tenant_id, source_id, source_revision_id, batch_id)
            REFERENCES graph_enrichment_batches(tenant_id, source_id, source_revision_id, batch_id)
            ON DELETE RESTRICT;
        CREATE FUNCTION reject_graph_enrichment_immutable_update()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'graph enrichment batches and mappings are immutable'; END $$;
        CREATE TRIGGER graph_enrichment_batches_no_update BEFORE UPDATE ON graph_enrichment_batches
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_cells_no_update BEFORE UPDATE ON graph_enrichment_batch_cells
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE TRIGGER graph_enrichment_batch_edges_no_update BEFORE UPDATE ON graph_enrichment_batch_edges
            FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update();
        CREATE POLICY graph_enrichment_jobs_tenant_isolation ON graph_enrichment_jobs
            USING (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*')
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true)
                OR current_setting('app.current_tenant', true) = '*');
        CREATE POLICY graph_enrichment_jobs_purge_delete_guard ON graph_enrichment_jobs
            AS RESTRICTIVE FOR DELETE
            USING (current_setting('app.source_purge_authorized', true) = 'allow');
        DO $$
        DECLARE table_name TEXT;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'graph_enrichment_batches', 'graph_enrichment_batch_cells',
                'graph_enrichment_batch_edges', 'graph_enrichment_heads'
            ] LOOP
                EXECUTE format(
                    'CREATE POLICY %I ON %I USING (tenant_id = current_setting(''app.current_tenant'', true) OR current_setting(''app.current_tenant'', true) = ''*'') WITH CHECK (tenant_id = current_setting(''app.current_tenant'', true) OR current_setting(''app.current_tenant'', true) = ''*'')',
                    table_name || '_tenant_isolation', table_name
                );
                EXECUTE format(
                    'CREATE POLICY %I ON %I AS RESTRICTIVE FOR DELETE USING (current_setting(''app.source_purge_authorized'', true) = ''allow'')',
                    table_name || '_purge_delete_guard', table_name
                );
            END LOOP;
        END $$;
        DO $$
        DECLARE table_name TEXT; unexpected_role TEXT; column_list TEXT;
        BEGIN
            FOREACH table_name IN ARRAY ARRAY[
                'graph_enrichment_jobs', 'graph_enrichment_batches',
                'graph_enrichment_batch_cells', 'graph_enrichment_batch_edges',
                'graph_enrichment_heads'
            ] LOOP
                SELECT string_agg(quote_ident(column_def.attname), ', ' ORDER BY column_def.attnum)
                INTO column_list
                FROM pg_attribute AS column_def
                WHERE column_def.attrelid = to_regclass(
                          format('%I.%I', current_schema(), table_name)
                      )
                  AND column_def.attnum > 0
                  AND NOT column_def.attisdropped;
                EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
                EXECUTE format(
                    'REVOKE SELECT (%s), INSERT (%s), UPDATE (%s), REFERENCES (%s) '
                    'ON %I FROM PUBLIC',
                    column_list, column_list, column_list, column_list, table_name
                );
                FOR unexpected_role IN
                    SELECT role_name
                    FROM (
                        SELECT role.rolname AS role_name
                        FROM pg_class AS table_class
                        CROSS JOIN LATERAL aclexplode(table_class.relacl) AS privilege
                        JOIN pg_roles AS role ON role.oid = privilege.grantee
                        WHERE table_class.oid = to_regclass(
                                  format('%I.%I', current_schema(), table_name)
                              )
                        UNION
                        SELECT role.rolname AS role_name
                        FROM pg_attribute AS column_def
                        CROSS JOIN LATERAL aclexplode(column_def.attacl) AS privilege
                        JOIN pg_roles AS role ON role.oid = privilege.grantee
                        WHERE column_def.attrelid = to_regclass(
                                  format('%I.%I', current_schema(), table_name)
                              )
                          AND column_def.attnum > 0
                          AND NOT column_def.attisdropped
                    ) AS granted_role
                    WHERE role_name NOT IN ('brain_app', 'brain_admin')
                LOOP
                    EXECUTE format('REVOKE ALL ON %I FROM %I', table_name, unexpected_role);
                    EXECUTE format(
                        'REVOKE SELECT (%s), INSERT (%s), UPDATE (%s), REFERENCES (%s) '
                        'ON %I FROM %I',
                        column_list, column_list, column_list, column_list,
                        table_name, unexpected_role
                    );
                END LOOP;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                    EXECUTE format('REVOKE ALL ON %I FROM brain_app', table_name);
                    EXECUTE format(
                        'REVOKE SELECT (%s), INSERT (%s), UPDATE (%s), REFERENCES (%s) '
                        'ON %I FROM brain_app',
                        column_list, column_list, column_list, column_list, table_name
                    );
                    EXECUTE format('GRANT SELECT, INSERT, DELETE ON %I TO brain_app', table_name);
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                    EXECUTE format('REVOKE ALL ON %I FROM brain_admin', table_name);
                    EXECUTE format(
                        'REVOKE SELECT (%s), INSERT (%s), UPDATE (%s), REFERENCES (%s) '
                        'ON %I FROM brain_admin',
                        column_list, column_list, column_list, column_list, table_name
                    );
                    EXECUTE format('GRANT ALL ON %I TO brain_admin', table_name);
                END IF;
            END LOOP;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                GRANT UPDATE ON graph_enrichment_jobs TO brain_app;
                GRANT UPDATE (source_revision_id, batch_id, updated_at)
                    ON graph_enrichment_heads TO brain_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    """Reject downgrade because removed surfaces have no safe reconstruction."""
    op.execute(
        """
        DO $$
        BEGIN
            RAISE EXCEPTION
                'cannot downgrade strict document graph schema after rejected fields were removed';
        END $$;
        """
    )
