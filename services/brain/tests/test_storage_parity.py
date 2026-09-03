"""Shared parity tests split into bounded domain mixins."""

from __future__ import annotations

from services.brain.tests._storage_parity_blackboard import BlackboardParityMixin
from services.brain.tests._storage_parity_bulk_cells import BulkCellParityMixin
from services.brain.tests._storage_parity_cell_edges import CellEdgeParityMixin
from services.brain.tests._storage_parity_schema import EnsureSchemaMixin
from services.brain.tests._storage_parity_search_core import SearchParityMixin1
from services.brain.tests._storage_parity_search_policy import SearchParityMixin2
from services.brain.tests._storage_parity_support import run, sqlite_schema_template, sqlite_store
from services.brain.tests._storage_parity_synapses_query import SynapsesParityMixin1
from services.brain.tests._storage_parity_synapses_update import SynapsesParityMixin2
from services.brain.tests._storage_parity_traces import TracesParityMixin

__all__ = ["run", "sqlite_schema_template", "sqlite_store"]


class TestBlackboardParity(BlackboardParityMixin):
    """Collected BlackboardParity parity cases."""


class TestTracesParity(TracesParityMixin):
    """Collected TracesParity parity cases."""


class TestCellEdgeParity(CellEdgeParityMixin):
    """Collected CellEdgeParity parity cases."""


class TestBulkCellParity(BulkCellParityMixin):
    """Collected transactional bulk BrainCell parity cases."""


class TestSearchParity(SearchParityMixin1, SearchParityMixin2):
    """Collected SearchParity parity cases."""


class TestSynapsesParity(SynapsesParityMixin1, SynapsesParityMixin2):
    """Collected SynapsesParity parity cases."""


class TestEnsureSchema(EnsureSchemaMixin):
    """Collected EnsureSchema parity cases."""
