"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from services.brain.tests.backend_contract_business_support import (
    assert_allowlisted_profile_kind_pairs,
    assert_embedding_transition_contract,
    assert_udb_mutation_idempotency,
)
from services.brain.tests.backend_contract_cell_support import assert_cell_contract

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_embedding_queue_parity(sqlite_store: SqliteBrainStore) -> None:
    await assert_embedding_transition_contract(
        sqlite_store, tenant_id=f"sqlite-embed-{uuid4().hex}"
    )


@pytest.mark.asyncio
async def test_sqlite_business_contract(
    sqlite_store: SqliteBrainStore,
) -> None:
    tenant_id = f"sqlite-parity-{uuid4().hex}"
    await assert_cell_contract(sqlite_store, tenant_id=tenant_id)
    await assert_udb_mutation_idempotency(sqlite_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_sqlite_accepts_every_allowlisted_profile_kind_pair(
    sqlite_store: SqliteBrainStore,
) -> None:
    await assert_allowlisted_profile_kind_pairs(sqlite_store, tenant_id="profile-proof-sqlite")
