"""Canonical v1 scope-path index contract."""

from contextunity.brain.storage.postgres.schema import build_schema_sql


def test_scope_path_indexes_are_part_of_the_canonical_v1_schema() -> None:
    schema = "\n".join(build_schema_sql(vector_dim=768))

    assert "CREATE INDEX IF NOT EXISTS cells_scope_path_gist" in schema
    assert "ON cells USING GIST (scope_path);" in schema
    assert "CREATE INDEX IF NOT EXISTS cells_tenant_scope_path_idx" in schema
    assert "ON cells (tenant_id, scope_path);" in schema
