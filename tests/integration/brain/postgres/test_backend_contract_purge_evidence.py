"""Live PostgreSQL purge-evidence contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.test_backend_contract_purge_evidence import (
    assert_purge_removes_cell_edge_evidence_dependency,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
async def test_postgres_purge_removes_cell_edge_evidence_dependency(
    postgres_store: PostgresBrainStore,
) -> None:
    await assert_purge_removes_cell_edge_evidence_dependency(
        postgres_store,
        tenant_id=f"postgres-wave2-purge-evidence-{uuid4().hex}",
    )
