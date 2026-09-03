"""Live PostgreSQL graph-snapshot contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.test_backend_contract_graph_snapshot import (
    assert_graph_job_binds_to_reread_snapshot,
    assert_invalid_source_owner_rejects_graph_trigger,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_graph_job_binds_to_reread_snapshot(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_graph_job_binds_to_reread_snapshot(
        postgres_store,
        tenant_id=f"postgres-snapshot-digest-{uuid4().hex}",
    )


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_invalid_source_owner_rejects_graph_trigger(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_invalid_source_owner_rejects_graph_trigger(
        postgres_store,
        tenant_id=f"postgres-invalid-graph-owner-{uuid4().hex}",
    )
