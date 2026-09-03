"""Narrow live PostgreSQL physical-purge parity against the backend contract.

Live proof requires ``BRAIN_TEST_DSN`` (or ``--brain-test-dsn``). The
``postgres_store`` fixture skips with ``BRAIN_TEST_DSN not set — skipping
live-Postgres Brain test`` when the DSN is absent. ``POSTGRES_DSN`` is never a
fallback. ``CU_REQUIRE_LIVE=1`` fails that skip at the live gate.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.backend_contract_source_lifecycle_support import (
    assert_postgres_purge_fault_rolls_back_and_does_not_leak_authorization,
    assert_source_lifecycle_contract,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_authorized_purge_is_physical_absence_and_stale_cas(
    postgres_store: PostgresBrainStore,
    brain_test_dsn: str,
) -> None:
    await assert_source_lifecycle_contract(
        postgres_store,
        tenant_id=f"postgres-purge-parity-{uuid4().hex}",
        postgres_dsn=brain_test_dsn,
    )


@pytest.mark.asyncio
async def test_postgres_authorized_purge_fault_rolls_back_and_does_not_leak_guc(
    postgres_store: PostgresBrainStore,
    brain_test_dsn: str,
) -> None:
    """Inject failure after authorized dependent delete; rollback must isolate GUC."""
    await assert_postgres_purge_fault_rolls_back_and_does_not_leak_authorization(
        postgres_store,
        tenant_id=f"postgres-purge-fault-{uuid4().hex}",
        postgres_dsn=brain_test_dsn,
    )
