from __future__ import annotations

import sqlite3

# Compatibility surface for current production callers; query owners import each other directly.
from . import index_query_impact as _index_query_impact
from .index_inventory import counts
from .index_query_diagnostics import (
    doctor,
    dump,
    export_graph,
    status,
    unwired,
)
from .index_query_discovery import (
    MAX_DISCOVERY_TERMS,
    decode_discovery_cursor,
    discover,
    discovery_terms,
    encode_discovery_cursor,
    validate_discovery_path,
)
from .index_query_impact import diff_impact, impact
from .index_query_relations import (
    MAX_GRAPH_NODES,
    edges_for_ids,
    outgoing_impact_boundary_edges,
)
from .index_query_search import inspect_symbol, query
from .index_query_selectors import resolve_one, resolve_selector
from .index_query_slices import slice_evidence, slice_rpc
from .index_query_traversal import find_path, neighbors
from .index_types import JsonObject

# Retain the old module attributes for regression tests while new callers use
# the public owner names above.
_discovery_terms = discovery_terms
_validate_discovery_path = validate_discovery_path
_edges_for_ids = edges_for_ids
_resolve_one = resolve_one
_outgoing_impact_boundary_edges = outgoing_impact_boundary_edges


def explain(
    connection: sqlite3.Connection,
    selector: str,
    *,
    depth: int = 2,
    limit: int = 80,
    profile: str = "runtime",
) -> JsonObject:
    """Forward compatibility calls to the canonical explain owner."""
    return _index_query_impact.explain(
        connection,
        selector,
        depth=depth,
        limit=limit,
        profile=profile,
    )


__all__ = [
    "MAX_DISCOVERY_TERMS",
    "MAX_GRAPH_NODES",
    "counts",
    "decode_discovery_cursor",
    "diff_impact",
    "discover",
    "doctor",
    "dump",
    "encode_discovery_cursor",
    "explain",
    "export_graph",
    "find_path",
    "impact",
    "inspect_symbol",
    "neighbors",
    "outgoing_impact_boundary_edges",
    "query",
    "resolve_one",
    "resolve_selector",
    "slice_evidence",
    "slice_rpc",
    "status",
    "unwired",
]
