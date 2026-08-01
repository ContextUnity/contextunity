"""Align Cell RLS reads with canonical visibility without widening mutation authority.

Revision ID: 0030_cell_visibility_rls
Revises: 0029_cell_source_ref_cutover
"""

from __future__ import annotations

from alembic import op

revision = "0030_cell_visibility_rls"
down_revision = "0029_cell_source_ref_cutover"
branch_labels = None
depends_on = None


def _replace_cells_rls() -> str:
    """Install distinct read and mutation policies for canonical Cells."""
    return """
        ALTER TABLE cells ENABLE ROW LEVEL SECURITY;
        ALTER TABLE cells FORCE ROW LEVEL SECURITY;

        DROP POLICY IF EXISTS cells_tenant_isolation ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_select ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_insert ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_update ON cells;
        DROP POLICY IF EXISTS cells_tenant_isolation_delete ON cells;

        CREATE POLICY cells_tenant_isolation_select ON cells
            FOR SELECT
            USING (
                (
                    tenant_id = current_setting('app.current_tenant', true)
                    OR current_setting('app.current_tenant', true) = '*'
                )
                AND (
                    current_setting('app.current_user', true) = '*'
                    OR user_id = current_setting('app.current_user', true)
                    OR visibility IN ('tenant', 'public')
                )
            );

        CREATE POLICY cells_tenant_isolation_insert ON cells
            FOR INSERT
            WITH CHECK (
                (
                    tenant_id = current_setting('app.current_tenant', true)
                    OR current_setting('app.current_tenant', true) = '*'
                )
                AND (
                    current_setting('app.current_user', true) = '*'
                    OR user_id = current_setting('app.current_user', true)
                )
            );

        CREATE POLICY cells_tenant_isolation_update ON cells
            FOR UPDATE
            USING (
                (
                    tenant_id = current_setting('app.current_tenant', true)
                    OR current_setting('app.current_tenant', true) = '*'
                )
                AND (
                    current_setting('app.current_user', true) = '*'
                    OR user_id = current_setting('app.current_user', true)
                    OR visibility IN ('tenant', 'public')
                )
            )
            WITH CHECK (
                (
                    tenant_id = current_setting('app.current_tenant', true)
                    OR current_setting('app.current_tenant', true) = '*'
                )
                AND (
                    current_setting('app.current_user', true) = '*'
                    OR user_id = current_setting('app.current_user', true)
                )
            );

        CREATE POLICY cells_tenant_isolation_delete ON cells
            FOR DELETE
            USING (
                (
                    tenant_id = current_setting('app.current_tenant', true)
                    OR current_setting('app.current_tenant', true) = '*'
                )
                AND (
                    current_setting('app.current_user', true) = '*'
                    OR user_id = current_setting('app.current_user', true)
                )
            );

        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'brain_app') THEN
                REVOKE UPDATE ON cells FROM brain_app;
                GRANT SELECT, INSERT, DELETE ON cells TO brain_app;
                GRANT UPDATE (
                    cell_kind, source_type, source_ref, title, content, struct_data,
                    keywords_text, content_hash, scope_path, embedding, updated_at,
                    confidence, visibility
                ) ON cells TO brain_app;
            END IF;
        END
        $$;
    """


def upgrade() -> None:
    """Apply the canonical Cell visibility and mutation boundary."""
    op.execute(_replace_cells_rls())


def downgrade() -> None:
    """Reject restoration of the over-restrictive legacy Cell policy."""
    raise RuntimeError("Cell visibility RLS cutover is irreversible")
