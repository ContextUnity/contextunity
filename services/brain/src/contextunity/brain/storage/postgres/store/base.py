"""Base class with connection pool management and schema isolation."""

from __future__ import annotations

import logging
from abc import ABC
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from contextunity.core import get_contextunit_logger
from psycopg import AsyncConnection, sql
from psycopg_pool import AsyncConnectionPool

from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.embedding_space import DEFAULT_EMBEDDING_DIMENSION
from contextunity.brain.storage.tenant_context import require_concrete_tenant_id

from ..._braincell_hash_rows import validate_persisted_braincell_hash_rows
from ..models import BrainStorageInterface
from ..schema import catalog_validation_query, validate_catalog_snapshot

logger = get_contextunit_logger(__name__)

# psycopg.pool emits WARNING per pool-worker on every connection issue;
# one error-level message is enough — suppress repetitive warnings.
get_contextunit_logger("psycopg.pool").setLevel(logging.ERROR)

__all__ = ("PostgresStoreBase",)


class PostgresStoreBase(BrainStorageInterface, ABC):
    """Base PostgreSQL store with connection pool and schema isolation.

    Supports schema isolation for unified database deployments where
    multiple services (Brain, Commerce) share the same PostgreSQL instance.
    The constructor receives the schema and pool settings. Vector dimension
    starts at ``DEFAULT_EMBEDDING_DIMENSION`` until runtime initialization.
    """

    def __init__(
        self,
        *,
        dsn: str,
        pool_min_size: int = 5,
        pool_max_size: int = 20,
        schema: str = "brain",
    ):
        """Store pool settings and defer opening connections until first use.

        Args:
            dsn: PostgreSQL connection string.
            pool_min_size: Minimum pool size.
            pool_max_size: Maximum pool size.
            schema: Search-path schema applied to each pooled connection.
        """
        self._dsn: str = dsn
        self._pool_min_size: int = pool_min_size
        self._pool_max_size: int = pool_max_size
        self._schema: str = schema
        self._pool: AsyncConnectionPool | None = None
        self._closed = False
        self._vector_dim: int = DEFAULT_EMBEDDING_DIMENSION

    def vector_backend_available(self) -> bool:
        """Postgres store startup provisions and requires the pgvector backend."""
        return True

    async def _get_pool(self) -> AsyncConnectionPool:
        """Create or reopen the asynchronous PostgreSQL connection pool.

        Returns:
            Open pool configured with this store's schema search path.

        Raises:
            BrainStorageError: If the store has already been closed.
        """
        if self._closed:
            raise BrainStorageError("PostgreSQL store is closed")
        if self._pool is None:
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
        self, tenant_id: str, user_id: str | None = None, *, repeatable_read: bool = False
    ) -> AbstractAsyncContextManager[AsyncConnection[object]]:
        """Async context manager: pool connection with RLS tenant context.

        Usage::

            async with self.tenant_connection("nszu", "patient_123") as conn:
                await execute(conn, "SELECT ...", params)

        Sets ``app.current_tenant`` and ``app.current_user`` for PostgreSQL RLS policies.
        The setting is transaction-scoped (SET LOCAL via set_config)
        and reverts automatically on COMMIT/ROLLBACK.

        Args:
            tenant_id: Concrete project/tenant ID.
            user_id: Optional user ID for intra-tenant isolation.
            repeatable_read: Give every statement one read-only snapshot, so a
                multi-statement read never combines different committed states.
        """
        concrete_tenant_id = require_concrete_tenant_id(tenant_id)
        from .helpers import set_tenant_context

        async def establish_context(conn: AsyncConnection[object]) -> None:
            if repeatable_read:
                # PostgreSQL accepts this only before the transaction's first query.
                _ = await conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            await set_tenant_context(
                conn,
                concrete_tenant_id,
                user_id,
                search_path=self._rls_search_path(),
            )

        return self._connection_with_context(establish_context)

    async def admin_connection(self) -> AbstractAsyncContextManager[AsyncConnection[object]]:
        """Return the explicit privileged connection for authorized admin operations."""
        from .helpers import set_admin_context

        async def establish_context(conn: AsyncConnection[object]) -> None:
            await set_admin_context(conn, search_path=self._rls_search_path())

        return self._connection_with_context(establish_context)

    def _rls_search_path(self) -> str:
        """Return the trusted, transaction-local search path for RLS operations."""
        return '"' + self._schema.replace('"', '""') + '", public'

    def _connection_with_context(
        self,
        establish_context: Callable[[AsyncConnection[object]], Awaitable[None]],
    ) -> AbstractAsyncContextManager[AsyncConnection[object]]:
        """Yield a transaction-scoped connection after authority is established."""

        @asynccontextmanager
        async def _ctx() -> AsyncGenerator[AsyncConnection[object]]:
            pool = await self._get_pool()
            async with pool.connection() as conn:
                await establish_context(conn)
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
    ) -> None:
        """Verify the sole migration-owned Brain v1 schema."""
        # Reject incompatible runtime configuration before opening a pool.
        _ = catalog_validation_query(vector_dimension=vector_dim)
        self._vector_dim = vector_dim
        pool = await self._get_pool()
        async with pool.connection() as conn:
            try:
                # The validator must be database-enforced read-only, not merely
                # an inspected SELECT string. Always roll it back on success too.
                _ = await conn.execute("BEGIN READ ONLY")
                schema_result = await conn.execute("SELECT to_regnamespace(%s)", (self._schema,))
                if await schema_result.fetchone() == (None,):
                    raise BrainStorageError(
                        "Brain schema requires the v1 baseline Alembic revision"
                    )
                _ = await conn.execute(
                    sql.SQL("SET LOCAL search_path TO {}, public").format(
                        sql.Identifier(self._schema)
                    )
                )
                result = await conn.execute(
                    catalog_validation_query(vector_dimension=vector_dim).encode()
                )
                row = await result.fetchone()
                if row is None or not isinstance(row[0], str):
                    raise BrainStorageError("PostgreSQL v1 catalog query returned no snapshot")
                validate_catalog_snapshot(
                    row[0], vector_dimension=vector_dim, schema_name=self._schema
                )
                hash_rows = await (
                    await conn.execute(
                        "SELECT tenant_id, user_id, cell_kind, source_type, content, "
                        "struct_data::text, content_hash FROM cells"
                    )
                ).fetchall()
                validate_persisted_braincell_hash_rows(hash_rows)

                logger.info(
                    "Schema verification complete: %s (v1 baseline)",
                    self._schema,
                )
            except Exception:
                logger.error("Failed to ensure schema '%s'", self._schema, exc_info=True)
                raise
            finally:
                if not conn.closed:
                    await conn.rollback()

    async def close(self) -> None:
        """Close the connection pool."""
        self._closed = True
        if self._pool and not self._pool.closed:
            await self._pool.close()

    @property
    def schema(self) -> str:
        """Return the PostgreSQL schema configured for this store.

        Returns:
            str: Schema name supplied at construction.
        """
        return self._schema

    @property
    def vector_dim(self) -> int:
        """Configured embedding vector dimension."""
        return self._vector_dim
