"""SQLite DDL coordinator; statement group order is canonical."""

from ._schema_consolidation import consolidation_catalog_statements
from ._schema_core_catalog import core_catalog_statements
from ._schema_engrams import engram_catalog_statements
from ._schema_graph_enrichment import graph_enrichment_statements
from ._schema_runtime_catalog import runtime_catalog_statements
from ._schema_vector import build_vector_ddl


def build_core_ddl() -> list[str]:
    """Core table DDL statements (idempotent)."""
    return list(
        core_catalog_statements()
        + graph_enrichment_statements()
        + runtime_catalog_statements()
        + engram_catalog_statements()
        + consolidation_catalog_statements()
    )


__all__ = ("build_core_ddl", "build_vector_ddl")
