"""Migration-backed ephemeral PostgreSQL stores for Brain tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path

from alembic import command
from alembic.config import Config
from psycopg import AsyncConnection, sql

from contextunity.brain.storage.postgres import PostgresBrainStore

_BRAIN_ROOT = Path(__file__).resolve().parents[1]
_CURRENT_BRAIN_REVISION = "0001_brain_v1_canonical"
_PUBLIC_ALEMBIC_LEDGER_LOCK = 489_000_001
_SOURCE_MANIFEST_TABLE = "cell_source_revision_cells"


async def _public_ledger_revisions(connection: AsyncConnection) -> tuple[str, ...]:
    ledger = await connection.execute("SELECT version_num FROM public.alembic_version")
    return tuple(str(row[0]) for row in await ledger.fetchall())


async def _brain_schema_has_objects(connection: AsyncConnection, schema: str) -> bool:
    result = await connection.execute(
        "SELECT EXISTS ("
        "SELECT 1 FROM pg_depend AS dependency "
        "JOIN pg_namespace AS brain_namespace "
        "ON dependency.refclassid = 'pg_namespace'::regclass "
        "AND dependency.refobjid = brain_namespace.oid "
        "WHERE brain_namespace.nspname = %s"
        ")",
        (schema,),
    )
    return await result.fetchone() == (True,)


async def _require_empty_brain_schema(connection: AsyncConnection, schema: str) -> None:
    if await _brain_schema_has_objects(connection, schema):
        raise RuntimeError("a migrated test schema must be empty before baseline setup")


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


async def _prepare_public_alembic_ledger(connection: AsyncConnection) -> tuple[str, ...]:
    ledger_table = await connection.execute("SELECT to_regclass('public.alembic_version')")
    ledger_table_row = await ledger_table.fetchone()
    if ledger_table_row is None or ledger_table_row[0] is None:
        await connection.execute(
            "CREATE TABLE public.alembic_version (version_num VARCHAR(128) NOT NULL PRIMARY KEY)"
        )
    if not await _public_ledger_has_production_shape(connection):
        raise RuntimeError("public Alembic ledger must have the exact production shape")

    revisions = await _public_ledger_revisions(connection)
    if revisions and revisions != (_CURRENT_BRAIN_REVISION,):
        raise RuntimeError(
            "public Alembic ledger must be empty or contain the canonical Brain revision"
        )
    return revisions


async def _reset_current_head_ledger(
    connection: AsyncConnection, revisions: tuple[str, ...]
) -> None:
    """Clear only the known test head so Alembic provisions a fresh schema fully."""
    if revisions == (_CURRENT_BRAIN_REVISION,):
        await connection.execute("DELETE FROM public.alembic_version")


async def _require_current_head_ledger(connection: AsyncConnection) -> None:
    """Verify Alembic restored the shared ledger after a disposable-schema upgrade."""
    if await _public_ledger_revisions(connection) != (_CURRENT_BRAIN_REVISION,):
        raise RuntimeError("public Alembic ledger must return to the current Brain revision")


def _upgrade_ephemeral_schema(*, dsn: str, schema: str) -> None:
    """Run the repository Alembic entrypoint against one disposable schema."""
    config = Config(str(_BRAIN_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BRAIN_ROOT / "migrations"))
    previous_dsn = os.environ.get("POSTGRES_DSN")
    previous_schema = os.environ.get("BRAIN_SCHEMA")
    os.environ["POSTGRES_DSN"] = dsn
    os.environ["BRAIN_SCHEMA"] = schema
    try:
        command.upgrade(config, "head")
    finally:
        if previous_dsn is None:
            del os.environ["POSTGRES_DSN"]
        else:
            os.environ["POSTGRES_DSN"] = previous_dsn
        if previous_schema is None:
            del os.environ["BRAIN_SCHEMA"]
        else:
            os.environ["BRAIN_SCHEMA"] = previous_schema


async def apply_v1_baseline(dsn: str, schema: str) -> None:
    """Create an isolated schema by replaying the canonical Brain migration."""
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
            await _require_empty_brain_schema(connection, schema)
            revisions = await _prepare_public_alembic_ledger(connection)
            await _reset_current_head_ledger(connection, revisions)
            _upgrade_ephemeral_schema(dsn=dsn, schema=schema)
            await _require_current_head_ledger(connection)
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
        raise BaseExceptionGroup("cleaning up Brain migration connection failed", cleanup_errors)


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


class _RestrictedFixtureLifecycle:
    """Own restricted fixture acquisition and unconditional compensation."""

    def __init__(self, dsn: str, schema: str) -> None:
        self._dsn = dsn
        self._schema = schema
        self._role = _restricted_schema_owner_role(schema)
        self._canonical_catalog: str | None = None
        self._provision_connection: AsyncConnection[object] | None = None
        self._restricted_connection: AsyncConnection[object] | None = None
        self._compensation_connection: AsyncConnection[object] | None = None
        self._role_creation_attempted = False
        self._role_cleanup_required = False
        self._membership_grant_attempted = False
        self._public_acl_revoke_attempted = False
        self._schema_owner_mutation_attempted = False
        self._manifest_owner_mutation_attempted = False
        self._provision_connection_close_attempted = False
        self._restricted_connection_close_attempted = False
        self._compensation_connection_close_attempted = False
        self._cleanup_errors: list[BaseException] = []

    @property
    def restricted_connection(self) -> AsyncConnection[object]:
        if self._restricted_connection is None:
            raise RuntimeError("restricted fixture connection was not acquired")
        return self._restricted_connection

    @property
    def cleanup_errors(self) -> tuple[BaseException, ...]:
        return tuple(self._cleanup_errors)

    @property
    def _has_mutable_effect(self) -> bool:
        return any(
            (
                self._role_creation_attempted,
                self._membership_grant_attempted,
                self._public_acl_revoke_attempted,
                self._schema_owner_mutation_attempted,
                self._manifest_owner_mutation_attempted,
            )
        )

    async def acquire(self) -> AsyncConnection[object]:
        """Acquire the restricted connection after recording each mutable effect."""
        self._provision_connection = await AsyncConnection.connect(self._dsn, autocommit=True)
        self._canonical_catalog = await _fixture_catalog(
            self._provision_connection, schema=self._schema
        )
        role_exists = await self._provision_connection.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %(role)s)",
            {"role": self._role},
        )
        self._role_cleanup_required = True
        if await role_exists.fetchone() != (True,):
            self._role_creation_attempted = True
            await self._provision_connection.execute(
                sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOINHERIT NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(self._role))
            )
        self._membership_grant_attempted = True
        await self._provision_connection.execute(
            sql.SQL("GRANT {} TO CURRENT_USER").format(sql.Identifier(self._role))
        )
        self._public_acl_revoke_attempted = True
        await self._provision_connection.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {}").format(
                sql.Identifier(self._role)
            )
        )
        self._schema_owner_mutation_attempted = True
        await self._provision_connection.execute(
            sql.SQL("ALTER SCHEMA {} OWNER TO {}").format(
                sql.Identifier(self._schema), sql.Identifier(self._role)
            )
        )
        self._manifest_owner_mutation_attempted = True
        await self._provision_connection.execute(
            sql.SQL("ALTER TABLE {}.{} OWNER TO {}").format(
                sql.Identifier(self._schema),
                sql.Identifier(_SOURCE_MANIFEST_TABLE),
                sql.Identifier(self._role),
            )
        )
        await self._close_provision_connection()
        self._restricted_connection = await AsyncConnection.connect(self._dsn)
        await self.restricted_connection.execute(
            sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(self._role))
        )
        await self.restricted_connection.execute(
            sql.SQL("SET LOCAL search_path TO {}, public").format(sql.Identifier(self._schema))
        )
        await _assert_restricted_schema_owner_bounds(
            self.restricted_connection, schema=self._schema
        )
        return self.restricted_connection

    async def compensate(self, *, rollback_restricted_connection: bool) -> None:
        """Attempt every reverse action once without bypassing later cleanup."""
        if rollback_restricted_connection and self._restricted_connection is not None:
            await self._attempt(self._restricted_connection.rollback)
        await self._close_restricted_connection()
        if self._has_mutable_effect and self._canonical_catalog is not None:
            await self._restore_catalog()
        await self._close_provision_connection(record_error=True)

    async def _restore_catalog(self) -> None:
        canonical_catalog = self._canonical_catalog
        if canonical_catalog is None:
            return
        try:
            self._compensation_connection = await AsyncConnection.connect(
                self._dsn, autocommit=True
            )
        except BaseException as error:
            self._cleanup_errors.append(error)
            return
        connection = self._compensation_connection
        if self._manifest_owner_mutation_attempted:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("ALTER TABLE {}.{} OWNER TO CURRENT_USER").format(
                        sql.Identifier(self._schema), sql.Identifier(_SOURCE_MANIFEST_TABLE)
                    )
                )
            )
        if self._schema_owner_mutation_attempted:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("ALTER SCHEMA {} OWNER TO CURRENT_USER").format(
                        sql.Identifier(self._schema)
                    )
                )
            )
        if self._role_cleanup_required:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("REASSIGN OWNED BY {} TO CURRENT_USER;").format(
                        sql.Identifier(self._role)
                    )
                )
            )
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("DROP OWNED BY {};").format(sql.Identifier(self._role))
                )
            )
        if self._public_acl_revoke_attempted:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA public FROM {};").format(
                        sql.Identifier(self._role)
                    )
                )
            )
        if self._role_cleanup_required:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("REVOKE ALL PRIVILEGES ON SCHEMA {} FROM {};").format(
                        sql.Identifier(self._schema), sql.Identifier(self._role)
                    )
                )
            )
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("REVOKE ALL PRIVILEGES ON TABLE {}.{} FROM {};").format(
                        sql.Identifier(self._schema),
                        sql.Identifier(_SOURCE_MANIFEST_TABLE),
                        sql.Identifier(self._role),
                    )
                )
            )
        if self._membership_grant_attempted:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("REVOKE {} FROM CURRENT_USER;").format(sql.Identifier(self._role))
                )
            )
        if self._role_cleanup_required:
            await self._attempt(
                lambda: connection.execute(
                    sql.SQL("DROP ROLE IF EXISTS {};").format(sql.Identifier(self._role))
                )
            )
        await self._attempt(
            lambda: _assert_restricted_fixture_released(
                connection,
                schema=self._schema,
                canonical_catalog=canonical_catalog,
            )
        )
        await self._close_compensation_connection()

    async def _attempt(self, action: Callable[[], Awaitable[object]]) -> None:
        try:
            await action()
        except BaseException as error:
            self._cleanup_errors.append(error)

    async def _close_provision_connection(self, *, record_error: bool = False) -> None:
        if self._provision_connection is None or self._provision_connection_close_attempted:
            return
        self._provision_connection_close_attempted = True
        if record_error:
            await self._attempt(self._provision_connection.close)
        else:
            await self._provision_connection.close()

    async def _close_restricted_connection(self) -> None:
        if self._restricted_connection is None or self._restricted_connection_close_attempted:
            return
        self._restricted_connection_close_attempted = True
        await self._attempt(self._restricted_connection.close)

    async def _close_compensation_connection(self) -> None:
        if self._compensation_connection is None or self._compensation_connection_close_attempted:
            return
        self._compensation_connection_close_attempted = True
        await self._attempt(self._compensation_connection.close)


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
    lifecycle = _RestrictedFixtureLifecycle(dsn, schema)
    primary_error: BaseException | None = None
    try:
        connection = await lifecycle.acquire()
        yield connection
        await connection.commit()
    except BaseException as error:
        primary_error = error
    await lifecycle.compensate(rollback_restricted_connection=primary_error is not None)
    if primary_error is not None:
        if lifecycle.cleanup_errors:
            raise BaseExceptionGroup(
                "using restricted schema ownership and cleaning it up failed",
                [primary_error, *lifecycle.cleanup_errors],
            )
        raise primary_error
    if len(lifecycle.cleanup_errors) == 1:
        raise lifecycle.cleanup_errors[0]
    if lifecycle.cleanup_errors:
        raise BaseExceptionGroup(
            "cleaning up restricted schema ownership failed", lifecycle.cleanup_errors
        )


@asynccontextmanager
async def migrated_postgres_store(
    dsn: str,
    schema: str,
    *,
    pool_min_size: int = 1,
    pool_max_size: int = 1,
) -> AsyncGenerator[PostgresBrainStore]:
    """Yield an isolated store provisioned from the canonical Brain migration."""
    store = PostgresBrainStore(
        dsn=dsn,
        schema=schema,
        pool_min_size=pool_min_size,
        pool_max_size=pool_max_size,
    )
    primary_error: BaseException | None = None
    cleanup_errors: list[BaseException] = []
    try:
        await apply_v1_baseline(dsn, schema)
        yield store
    except BaseException as error:
        primary_error = error
    try:
        await store.close()
    except BaseException as error:
        cleanup_errors.append(error)
    try:
        admin = await AsyncConnection.connect(dsn, autocommit=True)
    except BaseException as error:
        cleanup_errors.append(error)
    else:
        try:
            await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        except BaseException as error:
            cleanup_errors.append(error)
        try:
            await admin.execute(
                sql.SQL("DROP ROLE IF EXISTS {}").format(
                    sql.Identifier(_restricted_schema_owner_role(schema))
                )
            )
        except BaseException as error:
            cleanup_errors.append(error)
        finally:
            try:
                await admin.close()
            except BaseException as error:
                cleanup_errors.append(error)
    if primary_error is not None:
        if cleanup_errors:
            raise BaseExceptionGroup(
                "migrating a Brain test schema and cleaning it up failed",
                [primary_error, *cleanup_errors],
            )
        raise primary_error
    if cleanup_errors:
        if len(cleanup_errors) == 1:
            raise cleanup_errors[0]
        raise BaseExceptionGroup("cleaning up a Brain test schema failed", cleanup_errors)
