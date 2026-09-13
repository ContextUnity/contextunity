"""PostgreSQL CellEdge traversal projection regressions."""

from __future__ import annotations

from uuid import uuid4

from contextunity.core.cell_edges import CellGraphEdge
from contextunity.core.types import JsonDict

from contextunity.brain.storage.postgres.store._cell_edges_projection import (
    PostgresCellEdgeProjectionLayer,
)


class _ProjectionProbe(PostgresCellEdgeProjectionLayer):
    """Expose the inherited projection seam without external private-member access."""

    @staticmethod
    def graph_edge(row: JsonDict, *, depth: int) -> CellGraphEdge:
        return _ProjectionProbe._graph_edge(row, depth=depth)


def test_graph_edge_preserves_selected_revision_content_hash() -> None:
    """Traversal must expose the authoritative hash selected from the revision row."""
    content_hash = "a" * 64
    row: JsonDict = {
        "edge_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "content_hash": content_hash,
        "source_cell_id": str(uuid4()),
        "target_cell_id": str(uuid4()),
        "relation": "RELATED_TO",
        "weight": 0.5,
        "evidence_refs": [],
        "review": {"review_state": "not_required"},
        "origin": "api",
    }

    edge = _ProjectionProbe.graph_edge(row, depth=1)

    assert edge.content_hash == content_hash
