"""Migration-backed ephemeral PostgreSQL stores for Brain tests."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace

from psycopg import AsyncConnection, sql

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_V1_BASELINE = "0001_brain_v1_baseline"
_PUBLIC_ALEMBIC_LEDGER_LOCK = 489_000_001


def _migration_sql(filename: str) -> tuple[str, ...]:
    statements: list[str] = []

    class _CatalogResult:
        def scalar_one(self) -> str:
            return json.dumps(CATALOG_ARTIFACT.catalog)

    class _CatalogBind:
        def execute(self, _statement: object) -> _CatalogResult:
            return _CatalogResult()

    fake_alembic = ModuleType("alembic")
    setattr(
        fake_alembic,
        "op",
        SimpleNamespace(execute=statements.append, get_bind=lambda: _CatalogBind()),
    )
    real_alembic = sys.modules.get("alembic")
    sys.modules["alembic"] = fake_alembic
    try:
        path = _VERSIONS / filename
        spec = importlib.util.spec_from_file_location(f"_{path.stem}_test_store", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        upgrade = module.__dict__.get("upgrade")
        if not isinstance(upgrade, Callable):
            raise RuntimeError(f"migration {filename} must define callable upgrade()")
        upgrade()
    finally:
        if real_alembic is None:
            del sys.modules["alembic"]
        else:
            sys.modules["alembic"] = real_alembic
    return tuple(statements)


async def _public_ledger_revisions(connection: AsyncConnection) -> tuple[str, ...]:
    ledger = await connection.execute("SELECT version_num FROM public.alembic_version")
    return tuple(str(row[0]) for row in await ledger.fetchall())


async def _public_ledger_has_production_shape(connection: AsyncConnection) -> bool:
    catalog = await connection.execute(
        "WITH ledger AS ("
        "SELECT c.oid FROM pg_class AS c "
        "JOIN pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = 'alembic_version'"
        ") "
        "SELECT EXISTS ("
        "SELECT 1 FROM ledger AS l "
        "JOIN pg_class AS c ON c.oid = l.oid "
        "WHERE c.relkind = 'r' AND c.relpersistence = 'p' "
        "AND NOT c.relispartition AND NOT c.relrowsecurity "
        "AND NOT c.relforcerowsecurity AND NOT c.relhassubclass "
        "AND c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user) "
        "AND c.relacl IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM pg_trigger AS t WHERE t.tgrelid = l.oid) "
        "AND NOT EXISTS (SELECT 1 FROM pg_rewrite AS r WHERE r.ev_class = l.oid) "
        "AND (SELECT count(*) FROM pg_attribute AS a "
        "WHERE a.attrelid = l.oid AND a.attnum > 0) = 1 "
        "AND EXISTS (SELECT 1 FROM pg_attribute AS a "
        "WHERE a.attrelid = l.oid AND a.attnum > 0 AND NOT a.attisdropped "
        "AND a.attname = 'version_num' AND a.atttypid = 'varchar'::regtype "
        "AND a.atttypmod = 132 AND a.attnotnull AND NOT a.atthasdef "
        "AND a.attidentity = '' AND a.attgenerated = '' "
        "AND a.attcollation = 'default'::regcollation) "
        "AND (SELECT count(*) FROM pg_constraint AS con "
        "WHERE con.conrelid = l.oid) = 1 "
        "AND EXISTS (SELECT 1 FROM pg_constraint AS con "
        "JOIN pg_attribute AS a ON a.attrelid = l.oid "
        "AND a.attnum > 0 AND NOT a.attisdropped "
        "WHERE con.conrelid = l.oid AND con.contype = 'p' "
        "AND con.conkey = ARRAY[a.attnum]::smallint[] "
        "AND NOT con.condeferrable AND NOT con.condeferred)"
        "AND (SELECT count(*) FROM pg_index AS idx WHERE idx.indrelid = l.oid) = 1 "
        "AND EXISTS (SELECT 1 FROM pg_index AS idx "
        "JOIN pg_constraint AS con ON con.conindid = idx.indexrelid "
        "JOIN pg_attribute AS a ON a.attrelid = l.oid "
        "AND a.attnum > 0 AND NOT a.attisdropped "
        "JOIN pg_class AS index_class ON index_class.oid = idx.indexrelid "
        "JOIN pg_am AS access_method ON access_method.oid = index_class.relam "
        "JOIN pg_opclass AS opclass ON opclass.oid = idx.indclass[0] "
        "WHERE idx.indrelid = l.oid AND idx.indisprimary AND idx.indisunique "
        "AND idx.indisvalid AND idx.indisready AND idx.indislive AND idx.indimmediate "
        "AND NOT idx.indisclustered AND NOT idx.indisreplident AND NOT idx.indcheckxmin "
        "AND idx.indnkeyatts = 1 AND idx.indnatts = 1 AND idx.indkey[0] = a.attnum "
        "AND access_method.amname = 'btree' AND idx.indcollation[0] = 'default'::regcollation "
        "AND opclass.opcdefault AND opclass.opcname = 'text_ops' "
        "AND opclass.opcnamespace = 'pg_catalog'::regnamespace "
        "AND opclass.opcintype = 'text'::regtype AND opclass.opcmethod = index_class.relam "
        "AND idx.indoption[0] = 0 "
        "AND idx.indexprs IS NULL AND idx.indpred IS NULL "
        "AND con.conrelid = l.oid AND con.contype = 'p' "
        "AND con.conkey = ARRAY[a.attnum]::smallint[] "
        "AND NOT con.condeferrable AND NOT con.condeferred)"
        ")"
    )
    return await catalog.fetchone() == (True,)


async def _prepare_public_alembic_ledger(connection: AsyncConnection) -> None:
    ledger_table = await connection.execute("SELECT to_regclass('public.alembic_version')")
    ledger_table_row = await ledger_table.fetchone()
    if ledger_table_row is None or ledger_table_row[0] is None:
        await connection.execute(
            "CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
        )
    if not await _public_ledger_has_production_shape(connection):
        raise RuntimeError("public Alembic ledger must have the exact production shape")

    revisions = await _public_ledger_revisions(connection)
    if not revisions:
        await connection.execute(
            "INSERT INTO public.alembic_version (version_num) VALUES (%s)",
            (_V1_BASELINE,),
        )
        revisions = await _public_ledger_revisions(connection)
    if revisions != (_V1_BASELINE,):
        raise RuntimeError("public Alembic ledger must contain only the v1 baseline")


async def apply_v1_baseline(dsn: str, schema: str) -> None:
    """Create an isolated database from the sole v1 baseline migration."""
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    lock_acquired = False
    primary_error: BaseException | None = None
    cleanup_errors: list[BaseException] = []
    try:
        lock = sql.SQL("SELECT pg_advisory_lock({})").format(
            sql.Literal(_PUBLIC_ALEMBIC_LEDGER_LOCK)
        )
        await connection.execute(lock)
        lock_acquired = True
        try:
            await _prepare_public_alembic_ledger(connection)
        finally:
            if lock_acquired:
                try:
                    await connection.execute(
                        sql.SQL("SELECT pg_advisory_unlock({})").format(
                            sql.Literal(_PUBLIC_ALEMBIC_LEDGER_LOCK)
                        )
                    )
                except BaseException as error:
                    cleanup_errors.append(error)
        if not cleanup_errors:
            await connection.execute(sql.SQL("CREATE SCHEMA {} ").format(sql.Identifier(schema)))
            await connection.execute(
                sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
            )
            for statement in _migration_sql("0001_brain_v1_baseline.py"):
                await connection.execute(statement.encode())
    except BaseException as error:
        primary_error = error
    finally:
        try:
            await connection.close()
        except BaseException as error:
            cleanup_errors.append(error)
    if primary_error is not None:
        if cleanup_errors:
            raise BaseExceptionGroup(
                "applying v1 baseline and cleaning up its connection failed",
                [primary_error, *cleanup_errors],
            )
        raise primary_error
    if cleanup_errors:
        if len(cleanup_errors) == 1:
            raise cleanup_errors[0]
        raise BaseExceptionGroup("cleaning up v1 baseline connection failed", cleanup_errors)


@asynccontextmanager
async def migrated_postgres_store(
    dsn: str,
    schema: str,
    *,
    vector_dim: int = 8,
    pool_min_size: int = 1,
    pool_max_size: int = 1,
) -> AsyncGenerator[PostgresBrainStore]:
    """Yield an isolated store provisioned from the sole v1 baseline."""
    store = PostgresBrainStore(
        dsn=dsn,
        schema=schema,
        pool_min_size=pool_min_size,
        pool_max_size=pool_max_size,
    )
    try:
        _ = vector_dim
        await apply_v1_baseline(dsn, schema)
        yield store
    finally:
        try:
            await store.close()
        finally:
            admin = await AsyncConnection.connect(dsn, autocommit=True)
            try:
                await admin.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
                )
            finally:
                await admin.close()
