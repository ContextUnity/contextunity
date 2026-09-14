"""Private ddl owner."""

from __future__ import annotations

from collections.abc import Sequence

from contextunity.brain.core.exceptions import BrainValidationError

from ._schema_blackboard import _blackboard_schema
from ._schema_cells_catalog import cells_catalog_statements
from ._schema_consolidation import consolidation_schema
from ._schema_engrams import engrams_schema
from ._schema_extensions import build_extension_sql
from ._schema_graph_catalog import graph_catalog_statements
from ._schema_history_catalog import history_catalog_statements
from ._schema_synapses import synapses_schema
from ._schema_udb import udb_schema


def build_schema_sql(*, vector_dim: int) -> Sequence[str]:
    """Build schema SQL statements."""
    if vector_dim <= 0:
        raise BrainValidationError("vector_dim must be positive")
    return list(
        cells_catalog_statements(vector_dim)
        + graph_catalog_statements(vector_dim)
        + history_catalog_statements(vector_dim)
        + tuple(_blackboard_schema(vector_dim))
        + tuple(synapses_schema(vector_dim))
        + tuple(udb_schema())
        + engrams_schema()
        + consolidation_schema()
    )


__all__ = (
    "build_extension_sql",
    "build_schema_sql",
)
