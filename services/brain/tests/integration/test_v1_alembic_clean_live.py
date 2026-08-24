"""Live clean-install and mutation proofs for the PostgreSQL v1 catalog."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import Connection, connect, sql

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres._schema_catalog_snapshot import catalog_ddl_digest
from contextunity.brain.storage.postgres._schema_catalog_validation import (
    catalog_validation_query,
    validate_catalog_snapshot,
)
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT
from contextunity.brain.storage.postgres.store import base as store_base

pytestmark = pytest.mark.integration_live
_DSN = (os.environ.get("BRAIN_TEST_DSN") or "").strip()
_BRAIN_ROOT = Path(__file__).resolve().parents[2]

_CATALOG_MUTATIONS = (
    ("profile bytea output", "SET LOCAL bytea_output TO escape"),
    ("profile standard strings", "SET LOCAL standard_conforming_strings TO off"),
    ("profile schema", "SET LOCAL search_path TO public"),
    ("schema owner", "ALTER SCHEMA brain OWNER TO brain_app"),
    ("schema ACL", "GRANT CREATE ON SCHEMA brain TO brain_app"),
    ("role superuser", "ALTER ROLE brain_app SUPERUSER"),
    ("role attributes", "ALTER ROLE brain_app NOINHERIT"),
    ("role create-role", "ALTER ROLE brain_app CREATEROLE"),
    ("role create-database", "ALTER ROLE brain_app CREATEDB"),
    ("role login", "ALTER ROLE brain_app LOGIN"),
    ("role bypass-RLS", "ALTER ROLE brain_app BYPASSRLS"),
    ("role configuration", "ALTER ROLE brain_app SET application_name TO 'catalog-proof'"),
    ("role membership", "GRANT brain_app TO brain_admin"),
    ("membership admin option", "GRANT brain_app TO brain_admin WITH ADMIN OPTION"),
    ("relation kind", "CREATE TABLE unexpected_brain_catalog (id integer)"),
    ("relation persistence", "ALTER TABLE blackboard SET LOGGED"),
    ("relation replica identity", "ALTER TABLE cells REPLICA IDENTITY FULL"),
    ("relation options", "ALTER TABLE cells SET (fillfactor = 70)"),
    ("relation ACL", "GRANT UPDATE ON cells TO brain_app"),
    ("relation owner", "ALTER TABLE cells OWNER TO brain_app"),
    ("relation RLS", "ALTER TABLE cells DISABLE ROW LEVEL SECURITY"),
    ("relation force RLS", "ALTER TABLE cells NO FORCE ROW LEVEL SECURITY"),
    ("column default", "ALTER TABLE cells ALTER COLUMN content SET DEFAULT 'catalog-proof'"),
    ("column nullability", "ALTER TABLE cells ALTER COLUMN content DROP NOT NULL"),
    ("column collation", 'ALTER TABLE cells ADD COLUMN catalog_collation text COLLATE "C"'),
    ("column generated", "ALTER TABLE synapses ALTER COLUMN q_composite DROP EXPRESSION"),
    (
        "column identity",
        "ALTER TABLE cells ADD COLUMN catalog_identity bigint GENERATED ALWAYS AS IDENTITY",
    ),
    ("column type", "ALTER TABLE blackboard ALTER COLUMN embedding TYPE vector(767)"),
    ("index absence", "DROP INDEX cells_source_revision_idx"),
    ("index constraint backing", "DROP INDEX synapses_tenant_id_uq CASCADE"),
    (
        "index uniqueness",
        "CREATE UNIQUE INDEX cells_catalog_unique_idx ON cells (content_hash, id)",
    ),
    (
        "index validity",
        "UPDATE pg_index SET indisvalid = FALSE "
        "WHERE indexrelid = 'cells_source_revision_idx'::regclass",
    ),
    (
        "index readiness",
        "UPDATE pg_index SET indisready = FALSE "
        "WHERE indexrelid = 'cells_source_revision_idx'::regclass",
    ),
    (
        "index opclass",
        "CREATE INDEX cells_catalog_opclass_idx ON cells (tenant_id text_pattern_ops)",
    ),
    (
        "index predicate",
        "CREATE INDEX cells_catalog_predicate_idx ON cells (tenant_id) WHERE tenant_id <> ''",
    ),
    (
        "extension version",
        "UPDATE pg_extension SET extversion = 'catalog-version-proof' WHERE extname = 'pgcrypto'",
    ),
    (
        "extension owner",
        "UPDATE pg_extension SET extowner = 'brain_app'::regrole WHERE extname = 'pgcrypto'",
    ),
    (
        "function security",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() SECURITY DEFINER",
    ),
    (
        "function volatility",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() STABLE",
    ),
    (
        "function parallel safety",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() PARALLEL SAFE",
    ),
    (
        "function language and result",
        "CREATE FUNCTION catalog_signature_mutation() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$",
    ),
    (
        "function owner",
        "ALTER FUNCTION reject_graph_enrichment_immutable_update() OWNER TO brain_app",
    ),
    (
        "function kind and signature",
        "CREATE PROCEDURE catalog_kind_mutation(IN value integer) LANGUAGE sql AS $$ SELECT value $$",
    ),
    (
        "function body",
        "CREATE FUNCTION catalog_body_mutation() RETURNS integer LANGUAGE sql AS $$ SELECT 2 $$",
    ),
    ("trigger enabled", "ALTER TABLE cells DISABLE TRIGGER cells_source_managed_immutable_guard"),
    (
        "trigger timing",
        "DROP TRIGGER cells_source_managed_immutable_guard ON cells; "
        "CREATE TRIGGER cells_source_managed_immutable_guard AFTER UPDATE ON cells "
        "FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update()",
    ),
    (
        "trigger event",
        "DROP TRIGGER cells_source_managed_immutable_guard ON cells; "
        "CREATE TRIGGER cells_source_managed_immutable_guard BEFORE INSERT ON cells "
        "FOR EACH ROW EXECUTE FUNCTION reject_source_managed_cell_payload_update()",
    ),
    (
        "trigger function",
        "DROP TRIGGER cells_source_managed_immutable_guard ON cells; "
        "CREATE TRIGGER cells_source_managed_immutable_guard BEFORE UPDATE ON cells "
        "FOR EACH ROW EXECUTE FUNCTION reject_graph_enrichment_immutable_update()",
    ),
    (
        "trigger deferrability",
        "CREATE CONSTRAINT TRIGGER cells_catalog_deferred_trigger AFTER UPDATE ON cells "
        "DEFERRABLE INITIALLY IMMEDIATE FOR EACH ROW "
        "EXECUTE FUNCTION reject_graph_enrichment_immutable_update()",
    ),
    (
        "trigger initial timing",
        "CREATE CONSTRAINT TRIGGER cells_catalog_initially_deferred_trigger AFTER UPDATE ON cells "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION reject_graph_enrichment_immutable_update()",
    ),
    (
        "constraint deferrability",
        "ALTER TABLE cells ALTER CONSTRAINT cells_source_revision_fk NOT DEFERRABLE",
    ),
    (
        "constraint initial timing",
        "ALTER TABLE cells ALTER CONSTRAINT cells_source_revision_fk "
        "DEFERRABLE INITIALLY IMMEDIATE",
    ),
    (
        "constraint validation",
        "ALTER TABLE cells DROP CONSTRAINT cells_source_type_check; "
        "ALTER TABLE cells ADD CONSTRAINT cells_source_type_check "
        "CHECK (source_type IS NULL OR length(source_type) >= 1) NOT VALID",
    ),
    (
        "constraint type",
        "ALTER TABLE cells DROP CONSTRAINT cells_source_revision_fk; "
        "ALTER TABLE cells ADD CONSTRAINT cells_source_revision_fk CHECK (true)",
    ),
    (
        "constraint name",
        "ALTER TABLE cells RENAME CONSTRAINT cells_cell_kind_check TO cells_cell_kind_catalog_name",
    ),
    (
        "constraint multiplicity",
        "ALTER TABLE synapses ADD CONSTRAINT synapses_catalog_extra CHECK (id IS NOT NULL)",
    ),
    (
        "policy command",
        "DROP POLICY cells_tenant_isolation_update ON cells; "
        "CREATE POLICY cells_tenant_isolation_update ON cells FOR DELETE USING (true)",
    ),
    (
        "policy permissiveness",
        "DROP POLICY cells_tenant_isolation_update ON cells; "
        "CREATE POLICY cells_tenant_isolation_update ON cells AS RESTRICTIVE FOR UPDATE "
        "USING (true) WITH CHECK (true)",
    ),
    ("policy roles", "ALTER POLICY cells_tenant_isolation_update ON cells TO brain_app"),
    ("policy using", "ALTER POLICY cells_tenant_isolation_update ON cells USING (false)"),
    ("policy with check", "ALTER POLICY cells_tenant_isolation_update ON cells WITH CHECK (false)"),
)


def _database_dsn(dsn: str, database: str) -> str:
    return f"{dsn.rsplit('/', 1)[0]}/{database}"


def _snapshot(connection: Connection[tuple[str]]) -> str:
    row = connection.execute(catalog_validation_query().encode()).fetchone()
    assert row is not None
    return row[0]


def _validate(connection: Connection[tuple[str]]) -> None:
    validate_catalog_snapshot(_snapshot(connection))


def _database_state(connection: Connection[tuple[str]]) -> tuple[str, str]:
    """Capture catalog and durable data so validator writes cannot be hidden."""
    row = connection.execute(
        "SELECT COALESCE(jsonb_agg(jsonb_build_array(id::text, content_hash) ORDER BY id), "
        "'[]'::jsonb)::text FROM brain.cells"
    ).fetchone()
    assert row is not None and isinstance(row[0], str)
    return _snapshot(connection), row[0]


def _assert_rejected_without_validator_write(
    connection: Connection[tuple[str]], clean_snapshot: str, dimension: str, mutation: str
) -> None:
    connection.execute("BEGIN")
    try:
        connection.execute(mutation.encode())
        before_validation = _database_state(connection)
        assert before_validation[0] != clean_snapshot, dimension
        with pytest.raises(
            (RuntimeError, ValueError),
            match="complete v1 catalog|unsupported server or session settings",
        ):
            _validate(connection)
        assert _database_state(connection) == before_validation, dimension
    finally:
        connection.execute("ROLLBACK")


async def _ensure_schema_then_close(store: PostgresBrainStore) -> None:
    try:
        await store.ensure_schema()
    finally:
        await store.close()


def _upgrade_clean_database(database_dsn: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
        cwd=_BRAIN_ROOT,
        env={**os.environ, "POSTGRES_DSN": database_dsn, "BRAIN_SCHEMA": "brain"},
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 0, result.stderr


def _validator_dml_injection(*, vector_dimension: int = 768) -> str:
    """Simulate a compromised validator query without relying on query inspection."""
    assert vector_dimension == 768
    return (
        "WITH validator_write AS ("
        "INSERT INTO cells (id, tenant_id, cell_kind, content, content_hash) "
        "VALUES (gen_random_uuid(), 'validator-injection', 'concept', 'injected', 'sha256:injected')"
        ") SELECT '{}'::text"
    )


def _assert_no_disposable_database_sessions(admin: Connection[tuple[int]], database: str) -> None:
    assert admin.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
        (database,),
    ).fetchone() == (0,)


def test_alembic_clean_install_startup_and_catalog_mutation_matrix() -> None:
    """A clean baseline and startup pass; material catalog changes all fail closed."""
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")
    database = f"brain_v1_{uuid4().hex}"
    admin_dsn = _database_dsn(_DSN, "postgres")
    database_dsn = _database_dsn(_DSN, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        _upgrade_clean_database(database_dsn)
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("SET search_path TO brain, public")
            assert connection.execute(
                "SELECT version_num FROM public.alembic_version"
            ).fetchone() == ("0001_brain_v1_baseline",)
            assert CATALOG_ARTIFACT.ddl_digest == catalog_ddl_digest()
            clean_before = _snapshot(connection)
            _validate(connection)
            assert _snapshot(connection) == clean_before

            connection.execute("BEGIN")
            try:
                before_data_write = _database_state(connection)
                connection.execute(
                    "INSERT INTO cells (id, tenant_id, cell_kind, content, content_hash) "
                    "VALUES (gen_random_uuid(), 'state-proof', 'concept', 'proof', 'sha256:proof')"
                )
                assert _database_state(connection) != before_data_write
            finally:
                connection.execute("ROLLBACK")

            store = PostgresBrainStore(
                dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1
            )
            asyncio.run(_ensure_schema_then_close(store))
            assert _snapshot(connection) == clean_before

            for dimension, mutation in _CATALOG_MUTATIONS:
                _assert_rejected_without_validator_write(
                    connection, clean_before, dimension, mutation
                )

            connection.execute("CREATE TABLE startup_catalog_mutation (id integer)")
            startup_before = _snapshot(connection)
            rejected_store = PostgresBrainStore(
                dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1
            )
            with pytest.raises(RuntimeError, match="complete v1 catalog"):
                asyncio.run(_ensure_schema_then_close(rejected_store))
            assert _snapshot(connection) == startup_before
            connection.execute("DROP TABLE startup_catalog_mutation")
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


def test_startup_validator_runs_in_a_database_enforced_read_only_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A validator DML injection cannot commit and leaves catalog and data untouched."""
    if not _DSN:
        pytest.skip("BRAIN_TEST_DSN not set")
    database = f"brain_v1_read_only_{uuid4().hex}"
    admin_dsn = _database_dsn(_DSN, "postgres")
    database_dsn = _database_dsn(_DSN, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        _upgrade_clean_database(database_dsn)
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("SET search_path TO brain, public")
            before = _database_state(connection)
            monkeypatch.setattr(store_base, "catalog_validation_query", _validator_dml_injection)
            store = PostgresBrainStore(
                dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1
            )
            with pytest.raises(Exception, match="read-only"):
                asyncio.run(_ensure_schema_then_close(store))
            assert _database_state(connection) == before
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))
