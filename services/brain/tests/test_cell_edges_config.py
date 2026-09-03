"""CellEdge rollout configuration contract."""

from __future__ import annotations

import pytest
from contextunity.core.cell_edges import CellRelation

from contextunity.brain.core.config.main import CellEdgesConfig


def test_cell_edges_default_off_with_complete_relation_allowlist() -> None:
    config = CellEdgesConfig()

    assert config.enabled is False
    assert config.allowed_relations == tuple(CellRelation)


def test_cell_edges_rejects_duplicate_relation_allowlist() -> None:
    with pytest.raises(ValueError, match="must not contain duplicates"):
        CellEdgesConfig(allowed_relations=(CellRelation.SUPPORTS, CellRelation.SUPPORTS))
