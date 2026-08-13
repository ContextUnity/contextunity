"""Brain-owned CellEdge policy and lifecycle use case.

This module is the only application boundary allowed to select CellEdge
create/revise semantics.  Storage ports persist already-validated aggregates;
they never infer a replace, merge, or provenance policy themselves.
"""

from contextunity.brain._cell_edge_contracts import (
    CellEdgeAuthority,
    CellEdgePolicySettings,
    CellEdgeStoragePort,
    DocumentGraphCellEdgeAuthority,
)
from contextunity.brain._cell_edge_use_case import CellEdgeUseCase

__all__ = [
    "CellEdgeAuthority",
    "CellEdgePolicySettings",
    "CellEdgeStoragePort",
    "DocumentGraphCellEdgeAuthority",
    "CellEdgeUseCase",
]
