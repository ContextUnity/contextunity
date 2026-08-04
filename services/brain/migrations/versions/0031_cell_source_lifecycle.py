"""Add canonical Cell-source aggregate authority and revision-scoped Cells.

Revision ID: 0031_cell_source_lifecycle
Revises: 0030_cell_visibility_rls
"""

from __future__ import annotations

from alembic import op

revision = "0031_cell_source_lifecycle"
down_revision = "0030_cell_visibility_rls"
branch_labels = None
depends_on = None


def _cell_source_schema() -> str:
    return """
        ALTER TABLE cells ADD COLUMN IF NOT EXISTS source_id TEXT NULL;
        ALTER TABLE cells ADD COLUMN IF NOT EXISTS source_revision_id UUID NULL;
        ALTER TABLE cells ADD COLUMN IF NOT EXISTS source_record_key TEXT NULL;
        CREATE INDEX IF NOT EXISTS cells_source_id_idx ON cells (source_id);
        CREATE INDEX IF NOT EXISTS cells_source_revision_idx
            ON cells (tenant_id, source_id, source_revision_id);
        CREATE UNIQUE INDEX IF NOT EXISTS cells_source_manifest_provenance_uq
            ON cells (
                tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
            );

        CREATE TABLE IF NOT EXISTS cell_sources (
            source_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            user_id TEXT NULL,
            identity_hash TEXT NOT NULL,
            source_family TEXT NOT NULL CHECK (source_family IN ('ingestion','documentation')),
            ingestion_kind TEXT NULL CHECK (
                ingestion_kind IS NULL OR ingestion_kind IN ('knowledge','book','qa','video','web')
            ),
            source_key TEXT NOT NULL,
            scope_path LTREE NULL,
            visibility TEXT NOT NULL CHECK (visibility IN ('tenant','user')),
            owner_source_type TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('active','deleted','purged')),
            current_revision_id UUID NULL,
            revision_number BIGINT NOT NULL CHECK (revision_number >= 0),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at TIMESTAMPTZ NULL,
            purged_at TIMESTAMPTZ NULL,
            UNIQUE (tenant_id, identity_hash),
            UNIQUE (tenant_id, source_id),
            CHECK (
                (source_family = 'documentation' AND ingestion_kind IS NULL)
                OR (source_family = 'ingestion' AND ingestion_kind IS NOT NULL)
            )
        );
        CREATE INDEX IF NOT EXISTS cell_sources_lookup_idx
            ON cell_sources (tenant_id, source_family, ingestion_kind, source_key);

        CREATE TABLE IF NOT EXISTS cell_source_revisions (
            revision_id UUID PRIMARY KEY,
            source_id TEXT NOT NULL,
            tenant_id TEXT NOT NULL,
            revision_number BIGINT NOT NULL CHECK (revision_number >= 1),
            operation_id UUID NOT NULL,
            command_hash TEXT NOT NULL,
            operation_kind TEXT NOT NULL CHECK (
                operation_kind IN ('ingest','delete','purge','reactivate')
            ),
            normalization_profile_id TEXT NOT NULL,
            normalization_profile_version TEXT NOT NULL,
            producer_source_type TEXT NOT NULL,
            resolved_adapter_name TEXT NULL,
            resolved_adapter_version TEXT NULL,
            resolved_adapter_digest TEXT NULL,
            manifest_hash TEXT NOT NULL,
            applied_outcome TEXT NOT NULL CHECK (
                applied_outcome IN ('created','replaced','reactivated','deleted','purged')
            ),
            result_state TEXT NOT NULL CHECK (result_state IN ('active','deleted','purged')),
            previous_revision_id UUID NULL,
            record_count INTEGER NOT NULL CHECK (record_count >= 0 AND record_count <= 10000),
            embedding_jobs_queued INTEGER NOT NULL DEFAULT 0 CHECK (embedding_jobs_queued >= 0),
            accepted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, operation_id),
            UNIQUE (source_id, revision_number),
            UNIQUE (tenant_id, source_id, revision_id),
            FOREIGN KEY (tenant_id, source_id)
                REFERENCES cell_sources(tenant_id, source_id) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS cell_source_revisions_source_idx
            ON cell_source_revisions (tenant_id, source_id, revision_number);

        CREATE TABLE IF NOT EXISTS cell_source_revision_cells (
            tenant_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            revision_id UUID NOT NULL,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            record_key TEXT NOT NULL,
            cell_id TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            PRIMARY KEY (revision_id, ordinal),
            UNIQUE (revision_id, record_key),
            UNIQUE (revision_id, cell_id),
            FOREIGN KEY (tenant_id, source_id, revision_id)
                REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                ON DELETE RESTRICT,
            CONSTRAINT cell_source_revision_cells_provenance_fk
            FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                REFERENCES cells(
                    tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                ) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS cell_source_revision_cells_source_idx
            ON cell_source_revision_cells (tenant_id, source_id, revision_id);

        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cell_sources_current_revision_fk'
                  AND conrelid = 'cell_sources'::regclass
            ) THEN
                ALTER TABLE cell_sources ADD CONSTRAINT cell_sources_current_revision_fk
                    FOREIGN KEY (tenant_id, source_id, current_revision_id)
                    REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                    DEFERRABLE INITIALLY DEFERRED;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cells_source_revision_fk'
                  AND conrelid = 'cells'::regclass
            ) THEN
                ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk
                    FOREIGN KEY (tenant_id, source_id, source_revision_id)
                    REFERENCES cell_source_revisions(tenant_id, source_id, revision_id)
                    DEFERRABLE INITIALLY DEFERRED;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'cell_source_revision_cells_provenance_fk'
                  AND conrelid = 'cell_source_revision_cells'::regclass
            ) THEN
                ALTER TABLE cell_source_revision_cells
                    ADD CONSTRAINT cell_source_revision_cells_provenance_fk
                    FOREIGN KEY (tenant_id, source_id, revision_id, record_key, cell_id, content_hash)
                    REFERENCES cells(
                        tenant_id, source_id, source_revision_id, source_record_key, id, content_hash
                    ) ON DELETE RESTRICT;
            END IF;
            ALTER TABLE cells DROP CONSTRAINT IF EXISTS cells_source_revision_shape_check;
            ALTER TABLE cells ADD CONSTRAINT cells_source_revision_shape_check CHECK (
                (
                    source_id IS NULL
                    AND source_revision_id IS NULL
                    AND source_record_key IS NULL
                )
                OR (
                    source_id IS NOT NULL
                    AND source_revision_id IS NOT NULL
                    AND source_record_key IS NOT NULL
                )
            );
        END $$;
    """


def _cell_source_rls() -> str:
    return """
        ALTER TABLE cells ENABLE ROW LEVEL SECURITY;
        ALTER TABLE cells FORCE ROW LEVEL SECURITY;
        ALTER TABLE cell_sources ENABLE ROW LEVEL SECURITY;
        ALTER TABLE cell_sources FORCE ROW LEVEL SECURITY;
        ALTER TABLE cell_source_revisions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE cell_source_revisions FORCE ROW LEVEL SECURITY;
        ALTER TABLE cell_source_revision_cells ENABLE ROW LEVEL SECURITY;
        ALTER TABLE cell_source_revision_cells FORCE ROW LEVEL SECURITY;

        DROP POLICY IF EXISTS cells_tenant_isolation ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_select ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_insert ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_update ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_delete ON cells;
        DROP POLICY IF EXISTS cell_sources_tenant_isolation ON cell_sources;
        DROP POLICY IF EXISTS cell_sources_tenant_isolation_select ON cell_sources;
        DROP POLICY IF EXISTS cell_sources_tenant_isolation_insert ON cell_sources;
        DROP POLICY IF EXISTS cell_sources_tenant_isolation_update ON cell_sources;
        DROP POLICY IF EXISTS cell_sources_tenant_isolation_delete ON cell_sources;
        DROP POLICY IF EXISTS cell_source_revisions_tenant_isolation
            ON cell_source_revisions;
        DROP POLICY IF EXISTS cell_source_revision_cells_tenant_isolation
            ON cell_source_revision_cells;

        CREATE POLICY cells_tenant_isolation_select ON cells
        FOR SELECT
        USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR visibility IN ('tenant', 'public')
                OR user_id = current_setting('app.current_user', true)
            )
        );

        CREATE POLICY cells_tenant_isolation_insert ON cells
        FOR INSERT
        WITH CHECK (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id = current_setting('app.current_user', true)
            )
        );

        CREATE POLICY cells_tenant_isolation_update ON cells
        FOR UPDATE
        USING (
            source_revision_id IS NULL
            AND source_id IS NULL
            AND source_record_key IS NULL
            AND (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR visibility IN ('tenant', 'public')
                OR user_id = current_setting('app.current_user', true)
            )
        )
        WITH CHECK (
            source_revision_id IS NULL
            AND source_id IS NULL
            AND source_record_key IS NULL
            AND (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id = current_setting('app.current_user', true)
            )
        );

        CREATE POLICY cells_tenant_isolation_delete ON cells
        FOR DELETE
        USING (
            (
                (
                    source_id IS NULL
                    AND source_revision_id IS NULL
                    AND source_record_key IS NULL
                )
                OR current_setting('app.source_purge_authorized', true) = 'allow'
            )
            AND (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id = current_setting('app.current_user', true)
            )
        );
        CREATE POLICY cell_sources_tenant_isolation_select ON cell_sources
        FOR SELECT
        USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR visibility = 'tenant'
                OR user_id = current_setting('app.current_user', true)
            )
        );
        CREATE POLICY cell_sources_tenant_isolation_insert ON cell_sources
        FOR INSERT
        WITH CHECK (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id IS NULL
                OR user_id = current_setting('app.current_user', true)
            )
        );
        CREATE POLICY cell_sources_tenant_isolation_update ON cell_sources
        FOR UPDATE
        USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id IS NULL
                OR user_id = current_setting('app.current_user', true)
            )
        )
        WITH CHECK (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id IS NULL
                OR user_id = current_setting('app.current_user', true)
            )
        );
        CREATE POLICY cell_sources_tenant_isolation_delete ON cell_sources
        FOR DELETE
        USING (
            (tenant_id = current_setting('app.current_tenant', true)
             OR current_setting('app.current_tenant', true) = '*')
            AND (
                current_setting('app.current_user', true) = '*'
                OR user_id IS NULL
                OR user_id = current_setting('app.current_user', true)
            )
        );
        CREATE POLICY cell_source_revisions_tenant_isolation ON cell_source_revisions
        USING (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        )
        WITH CHECK (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        );
        CREATE POLICY cell_source_revision_cells_tenant_isolation
        ON cell_source_revision_cells
        USING (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        )
        WITH CHECK (
            tenant_id = current_setting('app.current_tenant', true)
            OR current_setting('app.current_tenant', true) = '*'
        );
        CREATE POLICY cell_source_revisions_purge_delete_guard
        ON cell_source_revisions AS RESTRICTIVE FOR DELETE
        USING (current_setting('app.source_purge_authorized', true) = 'allow');
        CREATE POLICY cell_source_revision_cells_purge_delete_guard
        ON cell_source_revision_cells AS RESTRICTIVE FOR DELETE
        USING (current_setting('app.source_purge_authorized', true) = 'allow');

        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                REVOKE UPDATE ON cells FROM brain_app;
                GRANT SELECT, INSERT, DELETE ON cells TO brain_app;
                GRANT UPDATE (cell_kind, source_type, source_ref, title, content, struct_data,
                    keywords_text, content_hash, scope_path, embedding, updated_at,
                    confidence, visibility
                ) ON cells TO brain_app;
                REVOKE ALL ON
                    cell_sources, cell_source_revisions, cell_source_revision_cells
                    FROM brain_app;
        GRANT SELECT, INSERT, DELETE ON
            cell_source_revisions, cell_source_revision_cells
                    TO brain_app;
                GRANT SELECT, INSERT ON cell_sources TO brain_app;
                GRANT UPDATE (
                    state, current_revision_id, revision_number, visibility,
                    deleted_at, purged_at, updated_at
                ) ON cell_sources TO brain_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_admin') THEN
                GRANT ALL ON
                    cell_sources, cell_source_revisions, cell_source_revision_cells
                    TO brain_admin;
            END IF;
        END $$;
    """


def upgrade() -> None:
    """Install the canonical source aggregate, revision provenance, and RLS."""
    op.execute(_cell_source_schema())
    op.execute(_cell_source_rls())


def downgrade() -> None:
    """Reject rollback because accepted source revisions are durable authority."""
    raise RuntimeError("Cell-source lifecycle migration is irreversible")
