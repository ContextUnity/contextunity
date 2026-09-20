"""Migration-backed ephemeral PostgreSQL stores for Brain tests."""

from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from types import ModuleType

from psycopg import AsyncConnection, sql

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres._schema_v1_catalog_artifact import CATALOG_ARTIFACT

_VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"
_V1_BASELINE = "0001_brain_v1_baseline"
_RUN_LEDGER_REVISION = "0002_consolidation_run_ledger"
_SNAPSHOT_REVISION = "0003_consolidation_evidence_snapshots"
_DISPATCH_CLAIMS_REVISION = "0004_consolidation_dispatch_claims"
_CURRENT_BRAIN_REVISION = "0005_canonical_execution_trace_v1"
_MIGRATION_FILENAMES = (
    "0001_brain_v1_baseline.py",
    "0002_consolidation_run_ledger.py",
    "0003_consolidation_evidence_snapshots.py",
    "0004_consolidation_dispatch_claims.py",
    "0005_canonical_execution_trace_v1.py",
)
_PUBLIC_ALEMBIC_LEDGER_LOCK = 489_000_001
_SOURCE_MANIFEST_TABLE = "cell_source_revision_cells"


class _CatalogResult:
    def scalar_one(self) -> str:
        return json.dumps(CATALOG_ARTIFACT.catalog)

    def mappings(self) -> "_CatalogResult":
        return self

    def all(self) -> list[dict[str, object]]:
        return []


class _CatalogBind:
    def execute(self, _statement: object, _params: object | None = None) -> _CatalogResult:
        return _CatalogResult()


class _RecordingAlembicOperations:
    """Narrow concrete Alembic operation recorder for the v1 migration."""

    def __init__(self, statements: list[str]) -> None:
        self._statements = statements

    def execute(self, statement: str) -> None:
        self._statements.append(statement)

    def get_bind(self) -> _CatalogBind:
        return _CatalogBind()


class _RecordingAlembicModule(ModuleType):
    def __init__(self, statements: list[str]) -> None:
        super().__init__("alembic")
        self.op = _RecordingAlembicOperations(statements)


def migration_sql_for_test(filename: str) -> tuple[str, ...]:
    statements: list[str] = []
    fake_alembic = _RecordingAlembicModule(statements)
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
    if len(revisions) != 1 or revisions[0] not in {
        _V1_BASELINE,
        _RUN_LEDGER_REVISION,
        _SNAPSHOT_REVISION,
        _DISPATCH_CLAIMS_REVISION,
        _CURRENT_BRAIN_REVISION,
    }:
        raise RuntimeError("public Alembic ledger must contain one supported Brain revision")


async def apply_v1_baseline(dsn: str, schema: str) -> None:
    """Create an isolated schema by replaying the current Brain migration chain."""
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
            for filename in _MIGRATION_FILENAMES:
                for statement in migration_sql_for_test(filename):
                    await connection.execute(statement.encode())
            await connection.execute(
                "UPDATE public.alembic_version SET version_num = %s "
                "WHERE version_num IN (%s, %s, %s, %s)",
                (
                    _CURRENT_BRAIN_REVISION,
                    _V1_BASELINE,
                    _RUN_LEDGER_REVISION,
                    _SNAPSHOT_REVISION,
                    _DISPATCH_CLAIMS_REVISION,
                ),
            )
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
                "applying Brain migrations and cleaning up its connection failed",
                [primary_error, *cleanup_errors],
            )
        raise primary_error
    if cleanup_errors:
        if len(cleanup_errors) == 1:
            raise cleanup_errors[0]
            raise BaseExceptionGroup(
                "cleaning up Brain migration connection failed", cleanup_errors
            )


def _restricted_schema_owner_role(schema: str) -> str:
    """Return the deterministic NOLOGIN role for one disposable schema."""
    return "brain_test_schema_" + sha256(schema.encode()).hexdigest()[:32]


async def _fixture_catalog(connection: AsyncConnection[object], *, schema: str) -> str:
    """Read ownership and ACL values which must survive a restricted fixture."""
    result = await connection.execute(
        """
        SELECT jsonb_build_array(
            schema_owner.rolname,
            namespace.nspacl::text,
            table_owner.rolname,
            relation.relacl::text
        )::text
        FROM pg_namespace AS namespace
        JOIN pg_roles AS schema_owner ON schema_owner.oid = namespace.nspowner
        JOIN pg_class AS relation ON relation.relnamespace = namespace.oid
        JOIN pg_roles AS table_owner ON table_owner.oid = relation.relowner
        WHERE namespace.nspname = %(schema)s
          AND relation.relname = %(manifest_table)s
        """,
        {"manifest_table": _SOURCE_MANIFEST_TABLE, "schema": schema},
    )
    catalog = await result.fetchone()
    if catalog is None:
        raise RuntimeError(f"fixture catalog is invalid: {catalog!r}")
    return repr(catalog)


async def _assert_restricted_fixture_released(
    connection: AsyncConnection[object],
    *,
    schema: str,
    canonical_catalog: str,
) -> None:
    """Prove cleanup removed the role and restored the precise catalog state."""
    role = _restricted_schema_owner_role(schema)
    role_result = await connection.execute(
        """
        SELECT
            NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %(role)s),
            NOT EXISTS (
                SELECT 1
                FROM pg_auth_members AS membership
                JOIN pg_roles AS granted_role ON granted_role.oid = membership.roleid
                JOIN pg_roles AS member_role ON member_role.oid = membership.member
                WHERE granted_role.rolname = %(role)s OR member_role.rolname = %(role)s
            )
        """,
        {"role": role},
    )
    if await role_result.fetchone() != (True, True):
        raise RuntimeError("restricted fixture role or membership remains after cleanup")
    if await _fixture_catalog(connection, schema=schema) != canonical_catalog:
        raise RuntimeError("restricted fixture cleanup did not restore the canonical catalog")


async def _provision_restricted_schema_owner(dsn: str, schema: str) -> str:
    """Transfer only source-manifest fixture authority to a disposable role."""
    role = _restricted_schema_owner_role(schema)
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    try:
        canonical_catalog = await _fixture_catalog(connection, schema=schema)
        role_exists = await connection.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %(role)s)", {"role": role}
        )
        if await role_exists.fetchone() != (True,):
            await connection.execute(
                sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOINHERIT NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(role))
            )
        await connection.execute(sql.SQL("GRANT {} TO CURRENT_USER").format(sql.Identifier(role)))
        await connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(sql.Identifier(role))
        )
        await connection.execute(
            sql.SQL("ALTER SCHEMA {} OWNER TO {}").format(
                sql.Identifier(schema), sql.Identifier(role)
            )
        )
        await connection.execute(
            sql.SQL("ALTER TABLE {}.{} OWNER TO {}").format(
                sql.Identifier(schema),
                sql.Identifier(_SOURCE_MANIFEST_TABLE),
                sql.Identifier(role),
            )
        )
        return canonical_catalog
    finally:
        await connection.close()


async def _restore_canonical_fixture_catalog(
    dsn: str,
    schema: str,
    *,
    canonical_catalog: str,
) -> None:
    """Return disposable fixture ownership and ACL provenance to the application role."""
    role = _restricted_schema_owner_role(schema)
    connection = await AsyncConnection.connect(dsn, autocommit=True)
    try:
        await connection.execute(
            sql.SQL("ALTER SCHEMA {} OWNER TO CURRENT_USER").format(sql.Identifier(schema))
        )
        await connection.execute(
            sql.SQL("ALTER TABLE {}.{} OWNER TO CURRENT_USER").format(
                sql.Identifier(schema), sql.Identifier(_SOURCE_MANIFEST_TABLE)
            )
        )
        await connection.execute(
            sql.SQL("REASSIGN OWNED BY {} TO CURRENT_USER;").format(sql.Identifier(role))
        )
        await connection.execute(sql.SQL("DROP OWNED BY {};").format(sql.Identifier(role)))
        await connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {};").format(sql.Identifier(role))
        )
        await connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA {} FROM {};").format(
                sql.Identifier(schema), sql.Identifier(role)
            )
        )
        await connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON TABLE {}.{} FROM {};").format(
                sql.Identifier(schema),
                sql.Identifier(_SOURCE_MANIFEST_TABLE),
                sql.Identifier(role),
            )
        )
        await connection.execute(
            sql.SQL("REVOKE {} FROM CURRENT_USER;").format(sql.Identifier(role))
        )
        await connection.execute(sql.SQL("DROP ROLE {};").format(sql.Identifier(role)))
        await _assert_restricted_fixture_released(
            connection, schema=schema, canonical_catalog=canonical_catalog
        )
    finally:
        await connection.close()


async def _assert_restricted_schema_owner_bounds(
    connection: AsyncConnection[object], *, schema: str
) -> None:
    """Prove the fixture role owns only its disposable schema authority."""
    role = _restricted_schema_owner_role(schema)
    result = await connection.execute(
        """
        SELECT
            current_user = %(role)s,
            NOT roles.rolsuper,
            NOT roles.rolcreatedb,
            NOT roles.rolcreaterole,
            NOT roles.rolcanlogin,
            NOT roles.rolinherit,
            NOT roles.rolreplication,
            NOT roles.rolbypassrls,
            NOT has_database_privilege(current_user, current_database(), 'CREATE'),
            NOT has_schema_privilege(current_user, 'public', 'CREATE'),
            has_schema_privilege(current_user, %(schema)s, 'CREATE'),
            NOT EXISTS (
                SELECT 1
                FROM pg_database AS database
                WHERE database.datdba = roles.oid
            ),
            NOT EXISTS (
                SELECT 1
                FROM pg_auth_members AS membership
                JOIN pg_roles AS application_role ON application_role.oid = membership.roleid
                WHERE membership.member = roles.oid
                  AND application_role.rolname IN ('brain_app', 'brain_admin')
            ),
            (SELECT array_agg(namespace.nspname::text ORDER BY namespace.nspname)
             FROM pg_namespace AS namespace
             WHERE namespace.nspowner = roles.oid) = ARRAY[%(schema)s]::text[],
            NOT EXISTS (
                SELECT 1
                FROM pg_class AS relation
                JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
                WHERE relation.relowner = roles.oid
                  AND relation.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
                  AND namespace.nspname <> %(schema)s
            ),
            EXISTS (
                SELECT 1
                FROM pg_class AS relation
                JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
                WHERE namespace.nspname = %(schema)s
                  AND relation.relname = %(manifest_table)s
                  AND relation.relowner = roles.oid
            )
        FROM pg_roles AS roles
        WHERE roles.rolname = %(role)s
        """,
        {"manifest_table": _SOURCE_MANIFEST_TABLE, "role": role, "schema": schema},
    )
    bounds = await result.fetchone()
    if bounds != (True,) * 16:
        raise RuntimeError(f"restricted schema owner has unexpected authority: {bounds!r}")


@asynccontextmanager
async def restricted_schema_owner_connection(
    dsn: str, schema: str
) -> AsyncGenerator[AsyncConnection[object]]:
    """Yield the least-authority connection for isolated-schema fixture mutation."""
    role = _restricted_schema_owner_role(schema)
    canonical_catalog = await _provision_restricted_schema_owner(dsn, schema)
    connection = await AsyncConnection.connect(dsn)
    try:
        await connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        await connection.execute(
            sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(schema))
        )
        await _assert_restricted_schema_owner_bounds(connection, schema=schema)
        yield connection
    except BaseException:
        await connection.rollback()
        raise
    else:
        await connection.commit()
    finally:
        try:
            await connection.close()
        finally:
            await _restore_canonical_fixture_catalog(
                dsn, schema, canonical_catalog=canonical_catalog
            )


@asynccontextmanager
async def migrated_postgres_store(
    dsn: str,
    schema: str,
    *,
    pool_min_size: int = 1,
    pool_max_size: int = 1,
) -> AsyncGenerator[PostgresBrainStore]:
    """Yield an isolated store provisioned from the current Brain migration chain."""
    store = PostgresBrainStore(
        dsn=dsn,
        schema=schema,
        pool_min_size=pool_min_size,
        pool_max_size=pool_max_size,
    )
    try:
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
                await admin.execute(
                    sql.SQL("DROP ROLE IF EXISTS {}").format(
                        sql.Identifier(_restricted_schema_owner_role(schema))
                    )
                )
            finally:
                await admin.close()
