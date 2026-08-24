"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from backend_contract_business_support import (
    _assert_allowlisted_profile_kind_pairs,
    _assert_embedding_transition_contract,
    _assert_udb_mutation_idempotency,
)
from backend_contract_cell_support import assert_cell_contract
from backend_contract_source_lifecycle_support import _assert_source_lifecycle_contract

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_business_contract(sqlite_store: SqliteBrainStore) -> None:
    tenant_id = f"sqlite-parity-{uuid4().hex}"
    await assert_cell_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_embedding_transition_contract(sqlite_store, tenant_id=tenant_id)
    await _assert_udb_mutation_idempotency(sqlite_store, tenant_id=tenant_id)
    await _assert_source_lifecycle_contract(sqlite_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_sqlite_accepts_every_allowlisted_profile_kind_pair(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_allowlisted_profile_kind_pairs(sqlite_store, tenant_id="profile-proof-sqlite")


@pytest.mark.asyncio
async def test_postgres_business_contract(postgres_store: PostgresBrainStore) -> None:
    tenant_id = f"postgres-parity-{uuid4().hex}"
    await assert_cell_contract(postgres_store, tenant_id=tenant_id)
    await _assert_embedding_transition_contract(postgres_store, tenant_id=tenant_id)
    await _assert_udb_mutation_idempotency(postgres_store, tenant_id=tenant_id)
    await _assert_source_lifecycle_contract(postgres_store, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_postgres_accepts_every_allowlisted_profile_kind_pair(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_allowlisted_profile_kind_pairs(postgres_store, tenant_id="profile-proof-postgres")
