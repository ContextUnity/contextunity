"""Install the canonical unreleased Brain v1 schema baseline.

Revision ID: 0001_brain_v1_baseline
Revises: None
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

from contextunity.brain.core.config import get_env
from contextunity.brain.storage.postgres._schema_catalog_snapshot import VECTOR_DIMENSION
from contextunity.brain.storage.postgres.schema import (
    build_extension_sql,
    build_rls_sql,
    build_schema_sql,
    catalog_validation_query,
    validate_catalog_snapshot,
)

revision = "0001_brain_v1_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create exactly the current schema; historical data is unsupported."""
    vector_dim = int(get_env("PGVECTOR_DIM") or 768)
    if vector_dim != VECTOR_DIMENSION:
        raise RuntimeError(f"PostgreSQL v1 baseline requires PGVECTOR_DIM={VECTOR_DIMENSION}")
    for statement in build_extension_sql():
        op.execute(statement)
    for statement in build_schema_sql(vector_dim=vector_dim):
        op.execute(statement)
    for statement in build_rls_sql():
        op.execute(statement)
    snapshot = (
        op.get_bind()
        .execute(text(catalog_validation_query(vector_dimension=vector_dim)))
        .scalar_one()
    )
    if not isinstance(snapshot, str):
        raise RuntimeError("PostgreSQL v1 catalog query returned no snapshot")
    validate_catalog_snapshot(snapshot, vector_dimension=vector_dim)
