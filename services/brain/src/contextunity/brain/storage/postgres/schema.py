"""Stable PostgreSQL schema facade."""

from ._schema_blackboard import _blackboard_schema
from ._schema_catalog_validation import (
    catalog_validation_query,
    validate_catalog_snapshot,
)
from ._schema_ddl import build_extension_sql, build_schema_sql
from ._schema_rls import build_rls_sql
from ._schema_validation import (
    build_graph_enrichment_batch_schema_validation_sql,
)

__all__ = (
    "_blackboard_schema",
    "build_extension_sql",
    "catalog_validation_query",
    "build_graph_enrichment_batch_schema_validation_sql",
    "build_rls_sql",
    "build_schema_sql",
    "validate_catalog_snapshot",
)
