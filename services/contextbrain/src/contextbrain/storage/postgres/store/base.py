"""Base class with connection pool management and schema isolation."""

from __future__ import annotations

import logging

from contextcore import get_context_unit_logger
from psycopg_pool import AsyncConnectionPool

from ..models import KnowledgeStoreInterface
from ..schema import build_column_backfill_sql, build_extension_sql, build_schema_sql

logger = get_context_unit_logger(__name__)

# psycopg.pool emits WARNING per pool-worker on every connection issue;
# one error-level message is enough — suppress repetitive warnings.
logging.getLogger("psycopg.pool").setLevel(logging.ERROR)


class PostgresStoreBase(KnowledgeStoreInterface):
    """Base PostgreSQL store with connection pool and schema isolation.

    Supports schema isolation for unified database deployments where
    multiple services (Brain, Commerce) share the same PostgreSQL instance.

    Environment:
        BRAIN_SCHEMA: Schema name (default: 'brain')
        PGVECTOR_DIM: Embedding dimension (default: 1536)
    """

    def __init__(
        self,
        *,
        dsn: str,
        pool_min_size: int = 5,
        pool_max_size: int = 20,
        schema: str = "brain",
    ):
        self._dsn = dsn
        self._pool_min_size = pool_min_size
        self._pool_max_size = pool_max_size
        self._schema = schema
        self._pool: AsyncConnectionPool | None = None

    async def _get_pool(self) -> AsyncConnectionPool:
        """Get or create async connection pool."""
        if self._pool is None or self._pool.closed:
            self._pool = AsyncConnectionPool(
                self._dsn,
                min_size=self._pool_min_size,
                max_size=self._pool_max_size,
                timeout=60.0,
                open=False,
                configure=self._configure_connection,
            )
        if not self._pool._opened:
            await self._pool.open()
        return self._pool

    async def _configure_connection(self, conn):
        """Configure each connection from the pool.

        Sets the search_path to use Brain schema + public (for extensions).
        This ensures schema isolation in unified database deployments.

        NOTE: psycopg3 defaults to autocommit=False, so any SQL here opens
        an implicit transaction. The pool expects idle connections after
        configure — use autocommit to avoid INTRANS state.
        """
        await conn.set_autocommit(True)
        await conn.execute(f"SET search_path TO {self._schema}, public")
        await conn.set_autocommit(False)
        logger.debug("Connection configured with schema: %s", self._schema)

    async def ensure_schema(
        self,
        *,
        include_commerce: bool = False,
        include_news_engine: bool = False,
        vector_dim: int = 768,
    ) -> None:
        """Ensure database schema and tables exist.

        Idempotent — safe to call on every startup.

        Steps:
            1. Create schema namespace
            2. Install extensions (vector, ltree)
            3. Set search_path
            4. Run CREATE TABLE IF NOT EXISTS (no-op for existing tables)
            5. Run column backfill (ALTER TABLE ADD COLUMN IF NOT EXISTS)
            6. Run constraint upgrades

        Args:
            include_commerce: Create commerce/taxonomy tables
            include_news_engine: Create news pipeline tables
            vector_dim: Embedding vector dimension (must match embedder output)
        """

        pool = await self._get_pool()
        async with pool.connection() as conn:
            # DDL requires autocommit — otherwise psycopg3 wraps
            # everything in a transaction and rollbacks on any error.
            await conn.set_autocommit(True)
            try:
                # 1. Ensure schema namespace exists
                await conn.execute(f"CREATE SCHEMA IF NOT EXISTS {self._schema}")

                # 2. Extensions (require superuser — graceful if pre-provisioned)
                for ext_stmt in build_extension_sql():
                    try:
                        await conn.execute(ext_stmt)
                    except Exception as ext_err:
                        logger.warning(
                            "Cannot create extension (needs superuser): %s — "
                            "ensure extensions are pre-provisioned",
                            ext_err,
                        )

                # 3. Set search_path for this session
                await conn.execute(f"SET search_path TO {self._schema}, public")

                # 4. Run all DDL statements (all use IF NOT EXISTS)
                statements = build_schema_sql(
                    vector_dim=vector_dim,
                    include_commerce=include_commerce,
                    include_news_engine=include_news_engine,
                )
                for stmt in statements:
                    await conn.execute(stmt)

                # 5. Column backfill + constraint upgrades
                # Handles columns/constraints added in code but missing
                # from tables that already existed on disk.
                for stmt in build_column_backfill_sql():
                    try:
                        await conn.execute(stmt)
                    except Exception as backfill_err:
                        logger.warning("Column backfill skipped: %s", backfill_err)

                logger.info(
                    "Schema ensured: %s (core=yes, commerce=%s, news=%s)",
                    self._schema,
                    include_commerce,
                    include_news_engine,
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
        """Current schema name."""
        return self._schema
