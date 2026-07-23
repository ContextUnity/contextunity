"""Add the tenant-qualified BrainCell scope-path index without blocking writes.

Revision ID: 0023_scope_path_retrieval
Revises: 0022_outcome_observations
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import text

revision = "0023_scope_path_retrieval"
down_revision = "0022_outcome_observations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX_NAME = "cells_tenant_scope_path_idx"
_INDEX_VALID_SQL = """
SELECT idx.indisvalid
FROM pg_catalog.pg_index AS idx
JOIN pg_catalog.pg_class AS index_class ON index_class.oid = idx.indexrelid
JOIN pg_catalog.pg_namespace AS namespace ON namespace.oid = index_class.relnamespace
WHERE namespace.nspname = current_schema()
  AND index_class.relname = :index_name
"""


def _existing_index_is_valid() -> bool | None:
    result = op.get_bind().execute(text(_INDEX_VALID_SQL), {"index_name": _INDEX_NAME})
    return result.scalar_one_or_none()


def upgrade() -> None:
    migration_context = op.get_context()
    if context.is_offline_mode():
        with migration_context.autocommit_block():
            op.execute(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS "
                "cells_tenant_scope_path_idx ON cells (tenant_id, scope_path)"
            )
        return

    existing_valid = _existing_index_is_valid()
    if existing_valid is True:
        return
    with migration_context.autocommit_block():
        if existing_valid is False:
            op.execute("DROP INDEX CONCURRENTLY IF EXISTS cells_tenant_scope_path_idx")
        op.execute(
            "CREATE INDEX CONCURRENTLY cells_tenant_scope_path_idx ON cells (tenant_id, scope_path)"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS cells_tenant_scope_path_idx")
