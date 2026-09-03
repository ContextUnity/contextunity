"""Canonical imports for migrated disposable Brain PostgreSQL stores.

The migration implementation remains owned by the Brain test suite until its
callers move. Root integration tests import it through this package rather
than mutating ``sys.path`` or recreating a schema lifecycle.
"""

from services.brain.tests.postgres_test_store import (
    migrated_postgres_store,
    restricted_schema_owner_connection,
)

__all__ = (
    "migrated_postgres_store",
    "restricted_schema_owner_connection",
)
