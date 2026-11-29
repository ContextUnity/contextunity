"""Live PostgreSQL storage parity scenarios."""

from __future__ import annotations

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests._storage_parity_blackboard_postgres import (
    BlackboardPostgresParityMixin,
)
from services.brain.tests._storage_parity_bulk_cells import (
    assert_authority_conflict_rolls_back,
    assert_bulk_round_trip,
    assert_currentness_conflict_rolls_back,
    assert_exact_subject_query_parity,
    assert_hash_rejection_rolls_back,
    assert_singleton_bulk_matches_upsert_cell,
    assert_tenant_conflict_rolls_back,
)
from services.brain.tests._storage_parity_cell_edges import assert_public_storage_matrix
from services.brain.tests._storage_parity_search_postgres import SearchPostgresParityMixin
from services.brain.tests._storage_parity_synapses_postgres import SynapsesPostgresParityMixin
from services.brain.tests._storage_parity_traces_postgres import (
    ExecutionTracePostgresParityMixin,
)
from services.brain.tests._storage_parity_user_rls_postgres import (
    UserWildcardRlsPostgresMixin,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


class TestBlackboardPostgresParity(BlackboardPostgresParityMixin):
    """Collected live Blackboard parity cases."""


class TestUserWildcardRlsPostgres(UserWildcardRlsPostgresMixin):
    """Collected live user-RLS parity cases."""


class TestExecutionTracePostgresParity(ExecutionTracePostgresParityMixin):
    """Collected live execution-trace parity cases."""


class TestSearchPostgresParity(SearchPostgresParityMixin):
    """Collected live search parity cases."""


class TestSynapsesPostgresParity(SynapsesPostgresParityMixin):
    """Collected live synapse parity cases."""


class TestBulkCellPostgresParity:
    """Collected live transactional bulk BrainCell parity cases."""

    async def test_postgres_bulk_upsert_round_trips_canonical_cells(self, postgres_store: PostgresBrainStore) -> None:
        await assert_bulk_round_trip(postgres_store)

    async def test_postgres_query_filters_exact_subject_without_changing_visibility(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_exact_subject_query_parity(postgres_store)

    async def test_postgres_singleton_bulk_matches_upsert_cell_canonical_outcome(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_singleton_bulk_matches_upsert_cell(postgres_store)

    async def test_postgres_bulk_upsert_hash_rejection_has_no_partial_mutation(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_hash_rejection_rolls_back(postgres_store)

    async def test_postgres_bulk_upsert_authority_conflict_has_no_partial_mutation(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_authority_conflict_rolls_back(postgres_store)

    async def test_postgres_bulk_upsert_tenant_conflict_has_no_partial_mutation(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_tenant_conflict_rolls_back(postgres_store)

    async def test_postgres_bulk_upsert_currentness_conflict_has_no_partial_mutation(
        self, postgres_store: PostgresBrainStore
    ) -> None:
        await assert_currentness_conflict_rolls_back(postgres_store)


class TestCellEdgePostgresParity:
    """Collected live CellEdge create/revise/traversal parity case."""

    async def test_postgres_create_and_exact_limit_traversal(self, postgres_store: PostgresBrainStore) -> None:
        await assert_public_storage_matrix(postgres_store, traversal_limit=2, check_missing_endpoint=True)
