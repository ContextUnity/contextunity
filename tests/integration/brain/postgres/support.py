"""Canonical imports for migrated disposable Brain PostgreSQL stores.

The migration implementation remains owned by the Brain test suite until its
callers move. Root integration tests import it through this package rather
than mutating ``sys.path`` or recreating a schema lifecycle.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import AsyncConnection, sql

from services.brain.tests.postgres_test_store import (
    migrated_postgres_store,
    restricted_schema_owner_connection,
)


def _database_dsn(dsn: str, database: str) -> str:
    return f"{dsn.rsplit('/', 1)[0]}/{database}"


@asynccontextmanager
async def disposable_postgres_database(admin_dsn: str, database: str) -> AsyncGenerator[str]:
    """Yield one unique PostgreSQL database and force-drop it after its test closes."""
    created = False
    admin = await AsyncConnection.connect(admin_dsn, autocommit=True)
    try:
        await admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        created = True
        yield _database_dsn(admin_dsn, database)
    finally:
        try:
            if created:
                await admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database)))
        finally:
            await admin.close()


__all__ = (
    "migrated_postgres_store",
    "restricted_schema_owner_connection",
    "disposable_postgres_database",
)
