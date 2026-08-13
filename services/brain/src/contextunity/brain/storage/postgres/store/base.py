"""Base class with connection pool management and schema isolation."""

from __future__ import annotations

import logging
from abc import ABC
from contextlib import AbstractAsyncContextManager

from contextunity.core import get_contextunit_logger
from psycopg import AsyncConnection, sql
from psycopg_pool import AsyncConnectionPool

from contextunity.brain.embedding_space import DEFAULT_EMBEDDING_DIMENSION

from ...user_facts_guard import guard_and_drop_postgres_user_facts
from .._schema_braincell_hashes import validate_braincell_hashes
from ..models import BrainStorageInterface
from ..schema import (
    build_cell_source_bootstrap_backfill_sql,
    build_column_backfill_sql,
    build_document_clean_start_preflight_sql,
    build_extension_sql,
    build_graph_enrichment_batch_schema_validation_sql,
    build_graph_enrichment_schema_validation_sql,
    build_preflight_rename_sql,
    build_rls_sql,
    build_schema_sql,
)

logger = get_contextunit_logger(__name__)

# psycopg.pool emits WARNING per pool-worker on every connection issue;
# one error-level message is enough — suppress repetitive warnings.
get_contextunit_logger("psycopg.pool").setLevel(logging.ERROR)


class PostgresStoreBase(BrainStorageInterface, ABC):
    """Base PostgreSQL store with connection pool and schema isolation.

    Supports schema isolation for unified database deployments where
    multiple services (Brain, Commerce) share the same PostgreSQL instance.

    Environment:
        BRAIN_SCHEMA: Schema name (default: 'brain')
        PGVECTOR_DIM: Embedding dimension (default: 768)
    """

    def __init__(
        self,
        *,
        dsn: str,
        pool_min_size: int = 5,
        pool_max_size: int = 20,
        schema: str = "brain",
    ):
        """Initialize a new instance of PostgresStoreBase."""
        self._dsn: str = dsn
        self._pool_min_size: int = pool_min_size
        self._pool_max_size: int = pool_max_size
        self._schema: str = schema
        self._pool: AsyncConnectionPool | None = None
        self._vector_dim: int = DEFAULT_EMBEDDING_DIMENSION

    def vector_backend_available(self) -> bool:
        """Postgres store startup provisions and requires the pgvector backend."""
        return True

    async def _get_pool(self) -> AsyncConnectionPool:
        """Get or create async connection pool.

        Returns:
            AsyncConnectionPool: An instance of AsyncConnectionPool.
        """
        if self._pool is None or self._pool.closed:
            self._pool = AsyncConnectionPool(
                self._dsn,
                min_size=self._pool_min_size,
                max_size=self._pool_max_size,
                timeout=60.0,
                open=False,
                check=AsyncConnectionPool.check_connection,
                configure=self._configure_connection,
                kwargs={
                    # Fail fast when host→Docker routing is broken (e.g. Tailscale);
                    # avoids 60s hangs that look like a missing BRAIN_TEST_DSN.
                    "connect_timeout": 5,
                    "keepalives": 1,
                    "keepalives_idle": 60,
                    "keepalives_interval": 10,
                    "keepalives_count": 5,
                },
            )
        if self._pool.closed:
            await self._pool.open()
        return self._pool

    async def _configure_connection(self, conn: AsyncConnection[object]) -> None:
        """Configure each connection from the pool.

        Args:
            conn: The pool connection to configure.
        """
        await conn.set_autocommit(True)
        _ = await conn.execute(
            sql.SQL("SET search_path TO {}, public").format(sql.Identifier(self._schema))
        )
        await conn.set_autocommit(False)
        logger.debug("Connection configured with schema: %s", self._schema)

    async def tenant_connection(
        self, tenant_id: str, user_id: str | None = None
    ) -> AbstractAsyncContextManager[AsyncConnection[object]]:
        """Async context manager: pool connection with RLS tenant context.

        Usage::

            async with self.tenant_connection("nszu", "patient_123") as conn:
                await execute(conn, "SELECT ...", params)

        Sets ``app.current_tenant`` and ``app.current_user`` for PostgreSQL RLS policies.
        The setting is transaction-scoped (SET LOCAL via set_config)
        and reverts automatically on COMMIT/ROLLBACK.

        Args:
            tenant_id: Project/tenant ID. Use '*' for admin access.
            user_id: Optional user ID for intra-tenant isolation.
        """
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _ctx():
            """ctx."""
            pool = await self._get_pool()
            async with pool.connection() as conn:
                # Fail closed: if the RLS role/tenant context cannot be
                # established, the operation must not proceed with only
                # application-level filtering (a missing 'brain_app' role
                # is tolerated inside set_tenant_context with a warning).
                from .helpers import set_tenant_context

                # SET LOCAL ROLE may replace a connection's configured search
                # path. Reassert the trusted store schema in the same transaction-
                # local config call as tenant/user to avoid another round-trip.
                quoted_schema = '"' + self._schema.replace('"', '""') + '"'
                await set_tenant_context(
                    conn,
                    tenant_id,
                    user_id,
                    search_path=f"{quoted_schema}, public",
                )

                try:
                    yield conn
                except BaseException as primary:
                    if not conn.closed:
                        try:
                            await conn.rollback()
                        except BaseException as cleanup:
                            raise primary.with_traceback(primary.__traceback__) from cleanup
                    raise
                if not conn.closed:
                    try:
                        await conn.commit()
                    except BaseException as primary:
                        if not conn.closed:
                            try:
                                await conn.rollback()
                            except BaseException as cleanup:
                                raise primary.with_traceback(primary.__traceback__) from cleanup
                        raise

        return _ctx()

    async def ensure_schema(
        self,
        *,
        vector_dim: int = DEFAULT_EMBEDDING_DIMENSION,
        allow_canonical_lifecycle_bootstrap: bool = False,
    ) -> None:
        """Verify the migration-owned schema, with an explicit test bootstrap.

        Production startup creates no tables, columns, constraints, or policies;
        Alembic migration 0031 must have completed first. The opt-in bootstrap
        path retains the historical DDL sequence for isolated test databases.

        Args:
            vector_dim: Embedding vector dimension (must match embedder output)
            allow_canonical_lifecycle_bootstrap: Explicit development/test-only
                escape hatch. Production startup requires Alembic 0031 and
                leaves canonical lifecycle DDL to that migration.
        """

        self._vector_dim = vector_dim
        pool = await self._get_pool()
        async with pool.connection() as conn:
            # Provisioning starts in autocommit because extension installation
            # may require it; the breaking preflight opens its own atomic block.
            await conn.set_autocommit(True)
            try:
                # 1. Ensure schema namespace exists
                _ = await conn.execute(
                    sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self._schema))
                )

                # 2. Set search_path before the read-only clean-start preflight.
                _ = await conn.execute(
                    sql.SQL("SET search_path TO {}, public").format(sql.Identifier(self._schema))
                )

                # This must precede extensions, preflight renames, backfills,
                # and schema DDL: canonical document lifecycle has no legacy
                # adoption or migration path.
                _ = await conn.execute(
                    build_document_clean_start_preflight_sql(
                        allow_existing_canonical_lifecycle=True,
                        require_canonical_lifecycle=not allow_canonical_lifecycle_bootstrap,
                    ).encode()
                )

                if not allow_canonical_lifecycle_bootstrap:
                    _ = await conn.execute(build_graph_enrichment_schema_validation_sql().encode())
                    _ = await conn.execute(
                        build_graph_enrichment_batch_schema_validation_sql().encode()
                    )
                    logger.info(
                        "Schema verification complete: canonical lifecycle and graph jobs are migrated"
                    )
                    return

                # 3. Extensions (require superuser — graceful if pre-provisioned)
                for ext_stmt in build_extension_sql():
                    try:
                        _ = await conn.execute(ext_stmt.encode())
                    except Exception as ext_err:
                        logger.warning(
                            (
                                "Cannot create extension (needs superuser): %s — "
                                "ensure extensions are pre-provisioned"
                            ),
                            ext_err,
                        )

                # 4. CP-1 breaking preflight: rename legacy physical names to
                # canonical names before any CREATE TABLE IF NOT EXISTS runs.
                # Not wrapped in try/except — a failure here must fail startup
                # (fail closed) rather than leave a half-migrated schema.
                # PostgreSQL DDL is transactional. Keep the complete runtime
                # preflight in one transaction so any late collision or malformed
                # legacy row rolls back every earlier rename.
                async with conn.transaction():
                    for stmt in build_preflight_rename_sql():
                        _ = await conn.execute(stmt.encode())

                await guard_and_drop_postgres_user_facts(conn)

                # 5. Existing pre-Wave Cells tables must gain lifecycle
                # columns before the DDL below creates indexes/FKs naming them.
                for stmt in build_cell_source_bootstrap_backfill_sql():
                    _ = await conn.execute(stmt.encode())

                # 6. Run all DDL statements (all use IF NOT EXISTS)
                statements = build_schema_sql(vector_dim=vector_dim)
                for stmt in statements:
                    _ = await conn.execute(stmt.encode())

                # 7. Remaining column backfill + constraint upgrades
                # Handles columns/constraints added in code but missing
                # from tables that already existed on disk.
                for stmt in build_column_backfill_sql():
                    try:
                        _ = await conn.execute(stmt.encode())
                    except Exception as backfill_err:
                        if any(
                            constraint in stmt
                            for constraint in (
                                "cells_visibility_check",
                                "cells_cell_kind_check",
                                "cells_source_type_check",
                            )
                        ):
                            raise
                        logger.warning("Column backfill skipped: %s", backfill_err)

                # 7. Fail closed on pre-canonical durable hashes, then make
                # null hashes structurally impossible for subsequent writers.
                async with conn.transaction():
                    _ = await conn.execute(
                        "SELECT set_config('app.current_tenant', '*', true), "
                        "set_config('app.current_user', '*', true)"
                    )
                    await validate_braincell_hashes(conn)
                    _ = await conn.execute(
                        b"ALTER TABLE cells ALTER COLUMN content_hash SET NOT NULL"
                    )

                # 8. Apply Row-Level Security policies (tenant isolation)
                # RLS is defence-in-depth — even if app-level checks are
                # bypassed, PostgreSQL blocks cross-tenant data access.
                for stmt in build_rls_sql():
                    _ = await conn.execute(stmt.encode())

                _ = await conn.execute(build_graph_enrichment_schema_validation_sql().encode())
                _ = await conn.execute(
                    build_graph_enrichment_batch_schema_validation_sql().encode()
                )

                logger.info(
                    "Schema ensured: %s (core=yes, rls=yes)",
                    self._schema,
                )
            except Exception:
                logger.error("Failed to ensure schema '%s'", self._schema, exc_info=True)
                raise
            finally:
                await conn.set_autocommit(False)

    async def close(self) -> None:
        """Close the connection pool."""
        if self._pool and not self._pool.closed:
            await self._pool.close()

    @property
    def schema(self) -> str:
        """Current schema name.

        Returns:
            str: The resulting string value.
        """
        return self._schema

    @property
    def vector_dim(self) -> int:
        """Configured embedding vector dimension."""
        return self._vector_dim
