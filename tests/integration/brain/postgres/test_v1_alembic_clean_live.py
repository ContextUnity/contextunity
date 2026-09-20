"""Live clean-install and mutation proofs for the PostgreSQL v1 catalog."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres._schema_catalog_snapshot import catalog_ddl_digest
from contextunity.brain.storage.postgres._schema_catalog_validation import (
    catalog_validation_query,
    validate_catalog_snapshot,
)
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT
from contextunity.brain.storage.postgres.store import base as store_base
from psycopg import Connection, connect, errors, pq, sql

_BRAIN_ROOT = Path(__file__).resolve().parents[4] / "services" / "brain"
_BASELINE_REVISION = "0001_brain_v1_baseline"
_RUN_LEDGER_REVISION = "0002_consolidation_run_ledger"
_SNAPSHOT_REVISION = "0003_consolidation_evidence_snapshots"
_DISPATCH_CLAIMS_REVISION = "0004_consolidation_dispatch_claims"
_CURRENT_REVISION = "0005_canonical_execution_trace_v1"

_LEDGER_SHAPE_MUTATIONS = (
    ("version_num type", "ALTER TABLE public.alembic_version ALTER COLUMN version_num TYPE text"),
    (
        "version_num length",
        "ALTER TABLE public.alembic_version ALTER COLUMN version_num TYPE VARCHAR(127)",
    ),
    (
        "version_num nullable",
        "ALTER TABLE public.alembic_version DROP CONSTRAINT alembic_version_pkey; "
        "ALTER TABLE public.alembic_version ALTER COLUMN version_num DROP NOT NULL",
    ),
    ("missing primary key", "ALTER TABLE public.alembic_version DROP CONSTRAINT alembic_version_pkey"),
    (
        "deferrable primary key",
        "ALTER TABLE public.alembic_version DROP CONSTRAINT alembic_version_pkey; "
        "ALTER TABLE public.alembic_version ADD CONSTRAINT alembic_version_pkey "
        "PRIMARY KEY (version_num) DEFERRABLE INITIALLY IMMEDIATE",
    ),
    ("extra column", "ALTER TABLE public.alembic_version ADD COLUMN unexpected integer"),
    ("extra index", "CREATE INDEX alembic_version_extra_idx ON public.alembic_version (version_num)"),
    (
        "trigger",
        "CREATE FUNCTION public.alembic_version_trigger() RETURNS trigger LANGUAGE plpgsql "
        "AS $$ BEGIN RETURN NEW; END $$; "
        "CREATE TRIGGER alembic_version_trigger BEFORE INSERT ON public.alembic_version "
        "FOR EACH ROW EXECUTE FUNCTION public.alembic_version_trigger()",
    ),
    ("ACL", "GRANT SELECT ON public.alembic_version TO PUBLIC"),
    ("persistence", "ALTER TABLE public.alembic_version SET UNLOGGED"),
    ("owner", None),
)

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
        "UPDATE pg_index SET indisvalid = FALSE WHERE indexrelid = 'cells_source_revision_idx'::regclass",
    ),
    (
        "index readiness",
        "UPDATE pg_index SET indisready = FALSE WHERE indexrelid = 'cells_source_revision_idx'::regclass",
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
        "ALTER TABLE cells ALTER CONSTRAINT cells_source_revision_fk DEFERRABLE INITIALLY IMMEDIATE",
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


def _assert_canonical_revision_tree() -> None:
    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    revisions = ScriptDirectory.from_config(config)
    baseline = revisions.get_revision(_BASELINE_REVISION)
    consolidation = revisions.get_revision(_RUN_LEDGER_REVISION)
    snapshots = revisions.get_revision(_SNAPSHOT_REVISION)
    dispatch_claims = revisions.get_revision(_DISPATCH_CLAIMS_REVISION)
    cutover = revisions.get_revision(_CURRENT_REVISION)
    assert revisions.get_current_head() == _CURRENT_REVISION
    assert tuple(revision.revision for revision in revisions.walk_revisions()) == (
        _CURRENT_REVISION,
        _DISPATCH_CLAIMS_REVISION,
        _SNAPSHOT_REVISION,
        _RUN_LEDGER_REVISION,
        _BASELINE_REVISION,
    )
    assert baseline is not None and baseline.down_revision is None
    assert consolidation is not None and consolidation.down_revision == baseline.revision
    assert snapshots is not None and snapshots.down_revision == consolidation.revision
    assert dispatch_claims is not None and dispatch_claims.down_revision == snapshots.revision
    assert cutover is not None and cutover.down_revision == dispatch_claims.revision


def _assert_execute_failure_without_partial_effect(
    connection: Connection[tuple[str]], clean_state: tuple[str, str]
) -> None:
    """A failed multi-statement query rolls back and leaves autocommit usable."""
    connection.execute("BEGIN")
    try:
        with pytest.raises(errors.SyntaxError):
            connection.execute("CREATE TABLE malformed_catalog_mutation (id integer); THIS IS NOT VALID SQL")
    finally:
        connection.execute("ROLLBACK")

    assert connection.autocommit
    assert connection.info.transaction_status == pq.TransactionStatus.IDLE
    assert _database_state(connection) == clean_state
    assert connection.execute("SELECT 1").fetchone() == (1,)


async def _ensure_schema_then_close(store: PostgresBrainStore) -> None:
    try:
        await store.ensure_schema()
    finally:
        await store.close()


def _run_alembic_upgrade(
    database_dsn: str,
    *,
    revision: str = "head",
    vector_dimension: int = 768,
    offline_sql: bool = False,
    credentials_directory: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", revision]
    if offline_sql:
        command.append("--sql")
    environment = {
        **os.environ,
        "POSTGRES_DSN": database_dsn,
        "BRAIN_SCHEMA": "brain",
        "PGVECTOR_DIM": str(vector_dimension),
    }
    if credentials_directory is not None:
        environment["CREDENTIALS_DIRECTORY"] = str(credentials_directory)
    return subprocess.run(
        command,
        cwd=_BRAIN_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )


def _upgrade_clean_database(database_dsn: str) -> None:
    result = _run_alembic_upgrade(database_dsn)
    assert result.returncode == 0, result.stderr


@pytest.mark.integration
def test_alembic_offline_sql_is_rejected_before_emitting_ddl(tmp_path: Path) -> None:
    """Offline SQL is rejected before resolving PostgreSQL credentials."""
    empty_credentials = tmp_path / "empty-credentials"
    empty_credentials.mkdir()
    result = _run_alembic_upgrade("", offline_sql=True, credentials_directory=empty_credentials)

    assert result.returncode != 0
    assert (
        "Brain offline migrations are unsupported: online migration is required for ledger validation" in result.stderr
    )
    assert "PostgreSQL DSN is not configured" not in result.stderr
    assert result.stdout == ""


def _ledger_catalog_state(connection: Connection[tuple[str]]) -> str:
    """Return the typed public-ledger catalog state used for non-mutation proof."""
    row = connection.execute(
        "WITH ledger AS ("
        "SELECT c.oid FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = 'alembic_version'"
        ") "
        "SELECT jsonb_build_object("
        "'relation', (SELECT jsonb_build_array(c.relkind, c.relpersistence, c.relowner::regrole::text, "
        "c.relacl::text, c.relispartition, c.relrowsecurity, c.relforcerowsecurity, c.relhassubclass) "
        "FROM ledger AS l JOIN pg_class AS c ON c.oid = l.oid), "
        "'columns', (SELECT COALESCE(jsonb_agg(jsonb_build_array(a.attnum, a.attname, "
        "format_type(a.atttypid, a.atttypmod), a.attnotnull, a.atthasdef, a.attidentity, "
        "a.attgenerated, a.attcollation::regcollation::text) ORDER BY a.attnum), '[]'::jsonb) "
        "FROM ledger AS l JOIN pg_attribute AS a ON a.attrelid = l.oid "
        "WHERE a.attnum > 0 AND NOT a.attisdropped), "
        "'constraints', (SELECT COALESCE(jsonb_agg(jsonb_build_array(con.contype, con.conkey, "
        "con.condeferrable, con.condeferred, pg_get_constraintdef(con.oid, true)) ORDER BY con.oid), "
        "'[]'::jsonb) FROM ledger AS l JOIN pg_constraint AS con ON con.conrelid = l.oid), "
        "'indexes', (SELECT COALESCE(jsonb_agg(pg_get_indexdef(idx.indexrelid) ORDER BY idx.indexrelid), "
        "'[]'::jsonb) FROM ledger AS l JOIN pg_index AS idx ON idx.indrelid = l.oid), "
        "'triggers', (SELECT COALESCE(jsonb_agg(pg_get_triggerdef(t.oid, true) ORDER BY t.oid), '[]'::jsonb) "
        "FROM ledger AS l JOIN pg_trigger AS t ON t.tgrelid = l.oid)"
        ")::text FROM ledger"
    ).fetchone()
    assert row is not None and isinstance(row[0], str)
    return row[0]


def _ledger_and_brain_state(connection: Connection[tuple[str]]) -> tuple[str, tuple[tuple[str], ...], str, str | None]:
    """Capture only public-ledger and pre-existing Brain state for a rejected upgrade."""
    marker = connection.execute("SELECT value FROM brain.prior_schema_marker").fetchone()
    assert marker is not None and isinstance(marker[0], str)
    execution_traces = connection.execute("SELECT to_regclass('brain.execution_traces')").fetchone()
    assert execution_traces is not None
    return (
        _ledger_catalog_state(connection),
        tuple(connection.execute("SELECT version_num FROM public.alembic_version ORDER BY version_num").fetchall()),
        marker[0],
        execution_traces[0],
    )


def _mutate_ledger_owner(connection: Connection[tuple[str]], owner_role: str) -> None:
    """Create the sole noncanonical owner form without relying on server errors."""
    connection.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(owner_role)))
    connection.execute(sql.SQL("GRANT {} TO CURRENT_USER").format(sql.Identifier(owner_role)))
    connection.execute(sql.SQL("ALTER TABLE public.alembic_version OWNER TO {}").format(sql.Identifier(owner_role)))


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
    """Dispose despite PostgreSQL's delayed observation of client disconnects."""
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
def test_alembic_clean_install_startup_and_catalog_mutation_matrix(brain_test_dsn: str) -> None:
    """A clean baseline and startup pass; material catalog changes all fail closed."""
    database = f"brain_v1_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        _upgrade_clean_database(database_dsn)
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("SET search_path TO brain, public")
            _assert_canonical_revision_tree()
            assert connection.execute("SELECT version_num FROM public.alembic_version").fetchone() == (
                _CURRENT_REVISION,
            )
            indexes = {
                row[0]
                for row in connection.execute(
                    "SELECT indexname FROM pg_indexes WHERE schemaname = 'brain' AND tablename = 'execution_traces'"
                ).fetchall()
            }
            assert {
                "execution_traces_tenant_graph_created_idx",
                "execution_traces_tenant_user_created_idx",
                "execution_traces_tenant_session_created_idx",
            } <= indexes
            assert CATALOG_ARTIFACT.ddl_digest == catalog_ddl_digest()
            clean_before = _database_state(connection)
            _validate(connection)
            assert _database_state(connection) == clean_before
            ledger_before = _ledger_catalog_state(connection)
            retained_upgrade = _run_alembic_upgrade(database_dsn)
            assert retained_upgrade.returncode == 0, retained_upgrade.stderr
            assert _database_state(connection) == clean_before
            assert _ledger_catalog_state(connection) == ledger_before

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
            assert _database_state(connection) == clean_before

            store = PostgresBrainStore(dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1)
            asyncio.run(_ensure_schema_then_close(store))
            assert _database_state(connection) == clean_before

            for dimension, mutation in _CATALOG_MUTATIONS:
                _assert_rejected_without_validator_write(connection, clean_before[0], dimension, mutation)

            _assert_execute_failure_without_partial_effect(connection, clean_before)

            connection.execute("CREATE TABLE startup_catalog_mutation (id integer)")
            startup_before = _snapshot(connection)
            rejected_store = PostgresBrainStore(dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1)
            with pytest.raises(RuntimeError, match="complete v1 catalog"):
                asyncio.run(_ensure_schema_then_close(rejected_store))
            assert _snapshot(connection) == startup_before
            connection.execute("DROP TABLE startup_catalog_mutation")
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
@pytest.mark.parametrize(
    "ledger_rows",
    (
        ("legacy_brain_release",),
        (_BASELINE_REVISION, "legacy_brain_release"),
    ),
)
def test_noncanonical_ledger_to_head_is_rejected_without_state_change(
    brain_test_dsn: str, ledger_rows: tuple[str, ...]
) -> None:
    """Unsupported or multi-row ledgers are rejected without guessed conversion."""
    database = f"brain_v1_prior_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("CREATE SCHEMA brain")
            connection.execute("CREATE TABLE brain.prior_schema_marker (value text NOT NULL)")
            connection.execute("INSERT INTO brain.prior_schema_marker VALUES ('preserve')")
            connection.execute("CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)")
            for revision in ledger_rows:
                connection.execute("INSERT INTO public.alembic_version (version_num) VALUES (%s)", (revision,))
            result = _run_alembic_upgrade(database_dsn)
            assert result.returncode != 0
            assert "empty ledger or one supported Brain revision" in result.stderr
            assert connection.execute("SELECT value FROM brain.prior_schema_marker").fetchone() == ("preserve",)
            assert connection.execute(
                "SELECT version_num FROM public.alembic_version ORDER BY version_num"
            ).fetchall() == [(revision,) for revision in sorted(ledger_rows)]
            assert connection.execute("SELECT to_regclass('brain.execution_traces')").fetchone() == (None,)
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
def test_canonical_empty_ledger_installs_the_current_brain_head(brain_test_dsn: str) -> None:
    """A present exact empty ledger installs the current Brain migration head."""
    database = f"brain_v1_empty_ledger_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)")
            before_ledger = _ledger_catalog_state(connection)
            result = _run_alembic_upgrade(database_dsn)
            assert result.returncode == 0, result.stderr
            assert connection.execute("SELECT version_num FROM public.alembic_version").fetchall() == [
                (_CURRENT_REVISION,)
            ]
            assert _ledger_catalog_state(connection) == before_ledger
            assert connection.execute("SELECT to_regclass('brain.execution_traces')").fetchone() != (None,)
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
def test_snapshot_predecessor_upgrades_to_dispatch_claim_head_without_rewriting_prior_shape(
    brain_test_dsn: str,
) -> None:
    """The actual 0003 database gains only 0004's durable dispatch-claim delta."""
    database = f"brain_v1_snapshot_predecessor_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            predecessor = _run_alembic_upgrade(database_dsn, revision=_SNAPSHOT_REVISION)
            assert predecessor.returncode == 0, predecessor.stderr
            assert connection.execute("SELECT version_num FROM public.alembic_version").fetchall() == [
                (_SNAPSHOT_REVISION,)
            ]
            prior_columns = {
                row[0]
                for row in connection.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'brain' AND table_name = 'consolidation_runs'"
                ).fetchall()
            }
            assert {"dispatch_claim_id", "dispatch_claim_expires_at"}.isdisjoint(prior_columns)
            assert connection.execute("SELECT to_regclass('brain.consolidation_evidence_snapshots')").fetchone() != (
                None,
            )

            upgraded = _run_alembic_upgrade(database_dsn)
            assert upgraded.returncode == 0, upgraded.stderr
            assert connection.execute("SELECT version_num FROM public.alembic_version").fetchall() == [
                (_CURRENT_REVISION,)
            ]
            current_columns = {
                row[0]
                for row in connection.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'brain' AND table_name = 'consolidation_runs'"
                ).fetchall()
            }
            assert current_columns == prior_columns | {"dispatch_claim_id", "dispatch_claim_expires_at"}
            assert connection.execute(
                "SELECT to_regclass('brain.idx_consolidation_runs_dispatch_claim')"
            ).fetchone() != (None,)
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
@pytest.mark.parametrize("ledger_rows", ((), (_BASELINE_REVISION,)))
@pytest.mark.parametrize("mutation, statement", _LEDGER_SHAPE_MUTATIONS)
def test_malformed_ledger_is_rejected_without_any_migration_mutation(
    brain_test_dsn: str,
    ledger_rows: tuple[str, ...],
    mutation: str,
    statement: str | None,
) -> None:
    """Malformed empty and baseline ledgers fail before Brain schema mutation."""
    database = f"brain_v1_bad_ledger_{uuid4().hex}"
    owner_role = f"brain_alembic_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("CREATE SCHEMA brain")
            connection.execute("CREATE TABLE brain.prior_schema_marker (value text NOT NULL)")
            connection.execute("INSERT INTO brain.prior_schema_marker VALUES ('preserve')")
            connection.execute("CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)")
            for revision in ledger_rows:
                connection.execute("INSERT INTO public.alembic_version (version_num) VALUES (%s)", (revision,))
            if statement is None:
                _mutate_ledger_owner(connection, owner_role)
            else:
                connection.execute(statement.encode())
            before = _ledger_and_brain_state(connection)
            result = _run_alembic_upgrade(database_dsn)
            assert result.returncode != 0, mutation
            assert _ledger_and_brain_state(connection) == before, mutation
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(owner_role)))


@pytest.mark.integration_live
@pytest.mark.integration
def test_failed_baseline_migration_preserves_existing_state(brain_test_dsn: str) -> None:
    """A baseline precondition failure leaves existing schema state and ledger rows untouched."""
    database = f"brain_v1_failed_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("CREATE SCHEMA brain")
            connection.execute("CREATE TABLE brain.prior_schema_marker (value text NOT NULL)")
            connection.execute("INSERT INTO brain.prior_schema_marker VALUES ('preserve')")
            result = _run_alembic_upgrade(database_dsn, vector_dimension=1)
            assert result.returncode != 0
            assert "PGVECTOR_DIM=768" in result.stderr
            assert connection.execute("SELECT value FROM brain.prior_schema_marker").fetchone() == ("preserve",)
            assert connection.execute("SELECT version_num FROM public.alembic_version").fetchall() == []
            assert connection.execute("SELECT to_regclass('brain.execution_traces')").fetchone() == (None,)
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))


@pytest.mark.integration_live
@pytest.mark.integration
def test_startup_validator_runs_in_a_database_enforced_read_only_transaction(
    monkeypatch: pytest.MonkeyPatch,
    brain_test_dsn: str,
) -> None:
    """A validator DML injection cannot commit and leaves catalog and data untouched."""
    database = f"brain_v1_read_only_{uuid4().hex}"
    admin_dsn = _database_dsn(brain_test_dsn, "postgres")
    database_dsn = _database_dsn(brain_test_dsn, database)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    try:
        _upgrade_clean_database(database_dsn)
        with connect(database_dsn, autocommit=True) as connection:
            connection.execute("SET search_path TO brain, public")
            before = _database_state(connection)
            monkeypatch.setattr(store_base, "catalog_validation_query", _validator_dml_injection)
            store = PostgresBrainStore(dsn=database_dsn, schema="brain", pool_min_size=1, pool_max_size=1)
            with pytest.raises(Exception, match="read-only"):
                asyncio.run(_ensure_schema_then_close(store))
            assert _database_state(connection) == before
    finally:
        with connect(admin_dsn, autocommit=True) as admin:
            _assert_no_disposable_database_sessions(admin, database)
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database)))
