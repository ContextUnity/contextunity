"""Revisioned canonical CellEdge storage for the SQLite backend."""

from ._cell_edges_traversal import SqliteCellEdgeTraversalLayer


class CellEdgesMixin(SqliteCellEdgeTraversalLayer):
    """Compose SQLite CellEdge validation, mutation, and traversal storage."""


__all__ = ["CellEdgesMixin"]
