"""Backend contract behavior tests."""

from __future__ import annotations

import re

from contextunity.brain.storage.postgres.schema import build_rls_sql, build_schema_sql
from contextunity.brain.storage.sqlite.schema import build_core_ddl

_SOURCE_AUTHORITY_TABLES = {
    "cell_sources",
    "cell_source_revisions",
    "cell_source_revision_cells",
}


def test_source_lifecycle_schema_has_exact_authority_tables_and_postgres_rls() -> None:
    """Both backends expose only the three frozen source-authority tables."""
    sqlite_ddl = "\n".join(build_core_ddl())
    postgres_ddl = "\n".join(build_schema_sql(vector_dim=8))
    table_pattern = re.compile(
        r"CREATE TABLE IF NOT EXISTS\s+(cell_sources|cell_source_revisions|cell_source_revision_cells)\b"
    )

    assert set(table_pattern.findall(sqlite_ddl)) == _SOURCE_AUTHORITY_TABLES
    assert set(table_pattern.findall(postgres_ddl)) == _SOURCE_AUTHORITY_TABLES

    rls_ddl = "\n".join(build_rls_sql())
    for table_name in _SOURCE_AUTHORITY_TABLES:
        assert f"ALTER TABLE IF EXISTS {table_name} ENABLE ROW LEVEL SECURITY" in rls_ddl
        assert f"ALTER TABLE IF EXISTS {table_name} FORCE ROW LEVEL SECURITY" in rls_ddl
    select_policy = next(
        statement
        for statement in build_rls_sql()
        if "CREATE POLICY cells_tenant_isolation_select ON cells" in statement
    )
    assert "JOIN cell_source_revision_cells AS current_manifest" in select_policy
    assert "current_source.current_revision_id = cells.source_revision_id" in select_policy
    assert "current_source.state = 'active'" in select_policy
    for table_name in ("cell_source_revisions", "cell_source_revision_cells"):
        source_policy = next(
            statement
            for statement in build_rls_sql()
            if f"CREATE POLICY {table_name}_tenant_isolation_select ON {table_name}" in statement
        )
        assert "FROM cell_sources AS source" in source_policy
        assert "source.visibility = 'tenant'" in source_policy
        assert f"{table_name}_tenant_isolation_insert" in source_policy
        assert "source.user_id IS NULL" in source_policy
