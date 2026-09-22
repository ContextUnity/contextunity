"""Canonical imports for migrated disposable Brain PostgreSQL stores.

The migration implementation remains owned by the Brain test suite until its
callers move. Root integration tests import it through this package rather
than mutating ``sys.path`` or recreating a schema lifecycle.
"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from psycopg import AsyncConnection, sql
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from services.brain.tests.postgres_test_store import (
    migrated_postgres_store,
    restricted_schema_owner_connection,
)


def _database_url(dsn: str, database: str) -> str:
    """Replace only the database component of a PostgreSQL SQLAlchemy URL."""
    try:
        url = make_url(dsn)
    except ArgumentError as error:
        raise ValueError("disposable_postgres_database requires a SQLAlchemy PostgreSQL URL") from error
    if url.get_backend_name() != "postgresql":
        raise ValueError("disposable_postgres_database requires a SQLAlchemy PostgreSQL URL")
    return url.set(database=database).render_as_string(hide_password=False)


@asynccontextmanager
async def disposable_postgres_database(admin_dsn: str, database: str) -> AsyncGenerator[str]:
    """Yield one unique PostgreSQL database and force-drop it after its test closes."""
    database_dsn = _database_url(admin_dsn, database)
    created = False
    admin = await AsyncConnection.connect(admin_dsn, autocommit=True)
    primary_error: BaseException | None = None
    cleanup_errors: list[BaseException] = []
    try:
        await admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        created = True
        yield database_dsn
    except BaseException as error:
        primary_error = error
    try:
        if created:
            await admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database)))
    except BaseException as error:
        cleanup_errors.append(error)
    try:
        await admin.close()
    except BaseException as error:
        cleanup_errors.append(error)
    if primary_error is not None:
        if cleanup_errors:
            raise BaseExceptionGroup(
                "creating a disposable PostgreSQL database and cleaning it up failed",
                [primary_error, *cleanup_errors],
            )
        raise primary_error
    if cleanup_errors:
        if len(cleanup_errors) == 1:
            raise cleanup_errors[0]
        raise BaseExceptionGroup("cleaning up a disposable PostgreSQL database failed", cleanup_errors)


__all__ = (
    "migrated_postgres_store",
    "restricted_schema_owner_connection",
    "disposable_postgres_database",
)
