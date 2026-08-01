"""Shared parity tests split into bounded domain mixins."""

from __future__ import annotations

import pytest

from ._storage_parity_blackboard import BlackboardParityMixin
from ._storage_parity_blackboard_postgres import BlackboardPostgresParityMixin
from ._storage_parity_cell_edges import CellEdgeParityMixin
from ._storage_parity_schema import EnsureSchemaMixin
from ._storage_parity_search_core import SearchParityMixin1
from ._storage_parity_search_policy import SearchParityMixin2
from ._storage_parity_search_postgres import SearchPostgresParityMixin
from ._storage_parity_support import BRAIN_TEST_DSN, postgres_store, run, sqlite_store
from ._storage_parity_synapses_postgres import SynapsesPostgresParityMixin
from ._storage_parity_synapses_query import SynapsesParityMixin1
from ._storage_parity_synapses_update import SynapsesParityMixin2
from ._storage_parity_traces import TracesParityMixin
from ._storage_parity_traces_postgres import ExecutionTracePostgresParityMixin
from ._storage_parity_user_rls_postgres import UserWildcardRlsPostgresMixin

__all__ = ["postgres_store", "run", "sqlite_store"]


class TestBlackboardParity(BlackboardParityMixin):
    """Collected BlackboardParity parity cases."""


class TestBlackboardPostgresParity(BlackboardPostgresParityMixin):
    """Collected BlackboardPostgresParity parity cases."""


@pytest.mark.skipif(
    not BRAIN_TEST_DSN,
    reason="BRAIN_TEST_DSN not set — skipping Postgres RLS test",
)
class TestUserWildcardRlsPostgres(UserWildcardRlsPostgresMixin):
    """Collected UserWildcardRlsPostgres parity cases."""


class TestTracesParity(TracesParityMixin):
    """Collected TracesParity parity cases."""


@pytest.mark.skipif(
    not BRAIN_TEST_DSN,
    reason="BRAIN_TEST_DSN not set — skipping Postgres execution trace parity",
)
class TestExecutionTracePostgresParity(ExecutionTracePostgresParityMixin):
    """Collected ExecutionTracePostgresParity parity cases."""


class TestCellEdgeParity(CellEdgeParityMixin):
    """Collected CellEdgeParity parity cases."""


class TestSearchParity(SearchParityMixin1, SearchParityMixin2):
    """Collected SearchParity parity cases."""


@pytest.mark.skipif(
    not BRAIN_TEST_DSN,
    reason="BRAIN_TEST_DSN not set — skipping Postgres parity test",
)
class TestSearchPostgresParity(SearchPostgresParityMixin):
    """Collected SearchPostgresParity parity cases."""


class TestSynapsesParity(SynapsesParityMixin1, SynapsesParityMixin2):
    """Collected SynapsesParity parity cases."""


class TestSynapsesPostgresParity(SynapsesPostgresParityMixin):
    """Collected SynapsesPostgresParity parity cases."""


class TestEnsureSchema(EnsureSchemaMixin):
    """Collected EnsureSchema parity cases."""
