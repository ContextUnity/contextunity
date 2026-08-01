"""Revisioned canonical CellEdge storage for the PostgreSQL backend."""

from ._cell_edges_traversal import PostgresCellEdgeTraversalLayer


class CellEdgesMixin(PostgresCellEdgeTraversalLayer):
    """Compose PostgreSQL CellEdge validation, mutation, and traversal storage."""


__all__ = ["CellEdgesMixin"]
