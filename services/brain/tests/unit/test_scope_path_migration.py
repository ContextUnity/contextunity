"""Operational contract for the additive scope-path index migration."""

from pathlib import Path


def test_scope_path_index_migration_is_online_and_retry_safe() -> None:
    migration = (
        Path(__file__).parents[2] / "migrations" / "versions" / "0023_scope_path_retrieval.py"
    ).read_text(encoding="utf-8")

    assert "autocommit_block" in migration
    assert "CREATE INDEX CONCURRENTLY" in migration
    assert "DROP INDEX CONCURRENTLY" in migration
    assert "indisvalid" in migration
