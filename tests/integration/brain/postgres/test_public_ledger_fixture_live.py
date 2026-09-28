"""Live public Alembic-ledger fixture contract proof."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from psycopg import AsyncConnection, sql

from services.brain.tests import postgres_test_store
from tests.integration.brain.postgres.support import disposable_postgres_database, migrated_postgres_store

pytestmark = [pytest.mark.integration, pytest.mark.integration_live, pytest.mark.asyncio]

type LedgerCatalogSnapshot = tuple[tuple[str, str], ...]

_MATERIAL_LEDGER_CATALOG_SQL = """
WITH ledger AS (
    SELECT c.oid FROM pg_class AS c JOIN pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = 'alembic_version'
), snapshot AS (
    SELECT 1 AS ordinal, 'relation' AS kind, jsonb_build_object(
        'acl', to_jsonb(c.relacl), 'current_user', current_user, 'hasrules', c.relhasrules,
        'hassubclass', c.relhassubclass,
        'hastriggers', c.relhastriggers, 'ispartition', c.relispartition, 'kind', c.relkind,
        'owner', pg_get_userbyid(c.relowner), 'persistence', c.relpersistence,
        'forcerowsecurity', c.relforcerowsecurity, 'rowsecurity', c.relrowsecurity) AS value
    FROM ledger AS l JOIN pg_class AS c ON c.oid = l.oid
    UNION ALL
    SELECT 2, 'column', jsonb_build_object(
        'collation', a.attcollation::regcollation::text, 'default', pg_get_expr(d.adbin, d.adrelid),
        'dropped', a.attisdropped, 'generated', a.attgenerated, 'identity', a.attidentity,
        'name', a.attname, 'notnull', a.attnotnull, 'number', a.attnum,
        'type', format_type(a.atttypid, a.atttypmod))
    FROM ledger AS l JOIN pg_attribute AS a ON a.attrelid = l.oid
    LEFT JOIN pg_attrdef AS d ON d.adrelid = a.attrelid AND d.adnum = a.attnum WHERE a.attnum > 0
    UNION ALL
    SELECT 3, 'constraint', jsonb_build_object(
        'conkey', con.conkey, 'deferred', con.condeferred, 'deferrable', con.condeferrable,
        'definition', pg_get_constraintdef(con.oid, true), 'name', con.conname,
        'type', con.contype, 'validated', con.convalidated)
    FROM ledger AS l JOIN pg_constraint AS con ON con.conrelid = l.oid
    UNION ALL
    SELECT 4, 'index', jsonb_build_object(
        'access_method', am.amname, 'check_xmin', idx.indcheckxmin, 'clustered', idx.indisclustered,
        'collation', idx.indcollation[0]::regcollation::text, 'definition', pg_get_indexdef(idx.indexrelid),
        'descending', (idx.indoption[0] & 1) <> 0, 'expression', pg_get_expr(idx.indexprs, idx.indrelid),
        'immediate', idx.indimmediate, 'key_attributes', idx.indnkeyatts, 'keys', idx.indkey,
        'live', idx.indislive, 'name', c.relname, 'nulls_first', (idx.indoption[0] & 2) <> 0,
        'opclass', opc.opcname, 'opclass_default', opc.opcdefault, 'options', idx.indoption[0],
        'predicate', pg_get_expr(idx.indpred, idx.indrelid), 'primary', idx.indisprimary,
        'ready', idx.indisready, 'replica_identity', idx.indisreplident,
        'total_attributes', idx.indnatts, 'unique', idx.indisunique, 'valid', idx.indisvalid)
    FROM ledger AS l JOIN pg_index AS idx ON idx.indrelid = l.oid
    JOIN pg_class AS c ON c.oid = idx.indexrelid JOIN pg_am AS am ON am.oid = c.relam
    JOIN pg_opclass AS opc ON opc.oid = idx.indclass[0]
    UNION ALL
    SELECT 5, 'trigger', jsonb_build_object(
        'definition', pg_get_triggerdef(t.oid, true), 'enabled', t.tgenabled,
        'internal', t.tgisinternal, 'name', t.tgname)
    FROM ledger AS l JOIN pg_trigger AS t ON t.tgrelid = l.oid
    UNION ALL
    SELECT 6, 'rule', jsonb_build_object(
        'definition', pg_get_ruledef(r.oid, true), 'enabled', r.ev_enabled, 'name', r.rulename)
    FROM ledger AS l JOIN pg_rewrite AS r ON r.ev_class = l.oid
    UNION ALL SELECT 7, 'row', jsonb_build_object('version_num', version_num) FROM public.alembic_version
)
SELECT kind, value::text FROM snapshot ORDER BY ordinal, value::text
"""


async def _material_ledger_catalog(connection: AsyncConnection) -> LedgerCatalogSnapshot:
    catalog = await connection.execute(_MATERIAL_LEDGER_CATALOG_SQL)
    return tuple((str(kind), str(value)) for kind, value in await catalog.fetchall())


async def _assert_no_isolated_ledger(connection: AsyncConnection, schema: str) -> None:
    isolated = await connection.execute("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)", (schema,))
    assert await isolated.fetchone() == (False,)
    ledger = await connection.execute("SELECT to_regclass(%s) IS NULL", (f"{schema}.alembic_version",))
    assert await ledger.fetchone() == (True,)


async def _assert_ledger_rejected_without_mutation(
    connection: AsyncConnection, database_dsn: str, schema: str, error: str
) -> None:
    before = await _material_ledger_catalog(connection)
    with pytest.raises(RuntimeError, match=error):
        async with migrated_postgres_store(database_dsn, schema, pool_min_size=1, pool_max_size=1):
            pass
    assert await _material_ledger_catalog(connection) == before
    await _assert_no_isolated_ledger(connection, schema)


async def _exact_empty_ledger(connection: AsyncConnection) -> None:
    await connection.execute("CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)")


async def _assert_public_ledger_production_shape(connection: AsyncConnection, schema: str) -> None:
    catalog = await _material_ledger_catalog(connection)
    assert [kind for kind, _ in catalog] == ["relation", "column", "constraint", "index", "row"]
    relation, column, constraint, index, row = (value for _, value in catalog)
    relation_metadata = json.loads(relation)
    current_user = relation_metadata["current_user"]
    assert isinstance(current_user, str)
    assert relation_metadata == {
        "acl": None,
        "current_user": current_user,
        "forcerowsecurity": False,
        "hasrules": False,
        "hassubclass": False,
        "hastriggers": False,
        "ispartition": False,
        "kind": "r",
        "owner": current_user,
        "persistence": "p",
        "rowsecurity": False,
    }
    constraint_metadata = json.loads(constraint)
    assert constraint_metadata["type"] == "p"
    assert constraint_metadata["conkey"] == [1]
    assert row == '{"version_num": "0001_brain_v1_canonical"}'
    column_metadata = json.loads(column)
    assert column_metadata["name"] == "version_num"
    assert json.loads(column_metadata["collation"]) == "default"
    expected = {
        "access_method": "btree",
        "check_xmin": False,
        "clustered": False,
        "collation": "default",
        "descending": False,
        "expression": None,
        "immediate": True,
        "key_attributes": 1,
        "live": True,
        "nulls_first": False,
        "opclass": "text_ops",
        "opclass_default": True,
        "options": 0,
        "predicate": None,
        "primary": True,
        "ready": True,
        "replica_identity": False,
        "total_attributes": 1,
        "unique": True,
        "valid": True,
    }
    index_metadata = json.loads(index)
    index_metadata["collation"] = json.loads(index_metadata["collation"])
    assert {field: index_metadata[field] for field in expected} == expected
    ledger = await connection.execute("SELECT to_regclass(%s) IS NULL", (f"{schema}.alembic_version",))
    assert await ledger.fetchone() == (True,)


async def test_postgres_absent_public_ledger_is_created_with_production_shape(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await connection.execute("CREATE TABLE public.unrelated_migration_marker (value text)")
            async with migrated_postgres_store(database_dsn, schema, pool_min_size=1, pool_max_size=1):
                await _assert_public_ledger_production_shape(connection, schema)
                marker = await connection.execute("SELECT to_regclass('public.unrelated_migration_marker') IS NOT NULL")
                assert await marker.fetchone() == (True,)
        finally:
            await connection.close()


async def test_postgres_exact_empty_public_ledger_is_initialized_with_production_shape(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    second_schema = f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            async with migrated_postgres_store(database_dsn, schema, pool_min_size=1, pool_max_size=1):
                revisions = await connection.execute("SELECT version_num FROM public.alembic_version")
                assert await revisions.fetchall() == [("0001_brain_v1_canonical",)]
                schema_exists = await connection.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = %s)", (schema,)
                )
                assert await schema_exists.fetchone() == (True,)
                await _assert_public_ledger_production_shape(connection, schema)
            await _assert_no_isolated_ledger(connection, schema)
            async with migrated_postgres_store(database_dsn, second_schema, pool_min_size=1, pool_max_size=1):
                await _assert_public_ledger_production_shape(connection, second_schema)
            await _assert_no_isolated_ledger(connection, second_schema)
        finally:
            await connection.close()


async def test_postgres_fixture_rejects_nonempty_target_before_ledger_creation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            await connection.execute(
                sql.SQL("CREATE TABLE {}.prior_marker (value text NOT NULL)").format(sql.Identifier(schema))
            )
            await connection.execute(
                sql.SQL("INSERT INTO {}.prior_marker VALUES ('preserve')").format(sql.Identifier(schema))
            )
            with pytest.raises(RuntimeError, match="migrated test schema must be empty"):
                await postgres_test_store.apply_v1_baseline(database_dsn, schema)

            ledger = await connection.execute("SELECT to_regclass('public.alembic_version')")
            assert await ledger.fetchone() == (None,)
            marker = await connection.execute(
                sql.SQL("SELECT value FROM {}.prior_marker").format(sql.Identifier(schema))
            )
            assert await marker.fetchone() == ("preserve",)
        finally:
            await connection.close()


async def test_postgres_triggered_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute(
                "CREATE FUNCTION public.ledger_trigger() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END; $$"
            )
            await connection.execute(
                "CREATE TRIGGER ledger_before_insert BEFORE INSERT ON public.alembic_version FOR EACH ROW EXECUTE FUNCTION public.ledger_trigger()"
            )
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_internal_triggered_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute(
                "CREATE TABLE public.ledger_reference (version_num VARCHAR(128) REFERENCES public.alembic_version(version_num))"
            )
            assert any(kind == "trigger" for kind, _ in await _material_ledger_catalog(connection))
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_non_default_collation_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await connection.execute('CREATE COLLATION public.ledger_nondefault FROM "C"')
            await connection.execute(
                "CREATE TABLE public.alembic_version (version_num VARCHAR(128) COLLATE public.ledger_nondefault NOT NULL PRIMARY KEY)"
            )
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_empty_malformed_public_ledger_fails_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await connection.execute(
                "CREATE TABLE public.alembic_version (version_num TEXT, legacy_marker INTEGER, CHECK (legacy_marker IS NULL))"
            )
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_rewritten_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute(
                "CREATE RULE ledger_insert_rule AS ON INSERT TO public.alembic_version DO INSTEAD NOTHING"
            )
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


@pytest.mark.parametrize(
    "revision",
    (
        "0001_brain_v1_baseline",
        "0002_consolidation_run_ledger",
        "0003_consolidation_evidence_snapshots",
        "0004_consolidation_dispatch_claims",
        "0005_canonical_execution_trace_v1",
        "0006_engram_source_grants",
        "0007_engram_typed_owners",
        "0008_engram_operation_receipts",
        "0009_retire_cu384_consolidation",
        "not_v1",
    ),
)
async def test_postgres_unsupported_public_ledger_revision_fails_closed_without_mutation(
    brain_test_dsn: str, revision: str
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute("INSERT INTO public.alembic_version (version_num) VALUES (%s)", (revision,))
            await _assert_ledger_rejected_without_mutation(
                connection,
                database_dsn,
                schema,
                "empty or contain the canonical Brain revision",
            )
        finally:
            await connection.close()


async def test_postgres_extra_public_ledger_index_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute("CREATE INDEX ledger_user_created_index ON public.alembic_version (version_num)")
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_granted_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute("GRANT SELECT ON public.alembic_version TO PUBLIC")
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


async def test_postgres_clustered_public_ledger_fails_closed_without_mutation(
    brain_test_dsn: str,
) -> None:
    database, schema = f"ledger_{uuid4().hex}", f"ledger_schema_{uuid4().hex}"
    async with disposable_postgres_database(brain_test_dsn, database) as database_dsn:
        connection = await AsyncConnection.connect(database_dsn, autocommit=True)
        try:
            await _exact_empty_ledger(connection)
            await connection.execute("CLUSTER public.alembic_version USING alembic_version_pkey")
            await _assert_ledger_rejected_without_mutation(connection, database_dsn, schema, "production shape")
        finally:
            await connection.close()


class _CleanupFailureResult:
    async def fetchone(self) -> tuple[bool]:
        return (False,)


class _CleanupFailureConnection:
    def __init__(self) -> None:
        self.executions = 0

    async def execute(self, _statement: object, *_parameters: object) -> _CleanupFailureResult | None:
        self.executions += 1
        if self.executions == 2:
            return _CleanupFailureResult()
        if self.executions == 3:
            raise RuntimeError("ledger preparation failed")
        if self.executions == 4:
            raise RuntimeError("advisory unlock failed")

    async def close(self) -> None:
        raise RuntimeError("connection close failed")


async def test_apply_v1_baseline_preserves_preparation_and_cleanup_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _CleanupFailureConnection()

    async def connect(_dsn: str, *, autocommit: bool) -> _CleanupFailureConnection:
        assert autocommit
        return connection

    monkeypatch.setattr(postgres_test_store.AsyncConnection, "connect", connect)
    with pytest.raises(BaseExceptionGroup) as raised:
        await postgres_test_store.apply_v1_baseline("postgresql://fixture", "isolated")
    errors = [str(error) for error in raised.value.exceptions]
    assert errors == [
        "ledger preparation failed",
        "advisory unlock failed",
        "connection close failed",
    ]
    assert connection.executions == 4
