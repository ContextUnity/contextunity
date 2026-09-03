"""Live PostgreSQL immutable-snapshot tamper contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.brain.storage.postgres import PostgresBrainStore

from services.brain.tests.backend_contract_snapshot_tamper_support import (
    assert_snapshot_tamper_rejected,
)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.integration_live
@pytest.mark.parametrize(
    "tamper",
    ("manifest_reference", "manifest_hash", "cell_content", "cell_provenance"),
)
async def test_postgres_immutable_source_reread_rejects_durable_tamper(
    postgres_store: PostgresBrainStore,
    brain_test_dsn: str,
    tamper: str,
) -> None:
    await assert_snapshot_tamper_rejected(
        postgres_store,
        tenant_id=f"postgres-tamper-{uuid4().hex}",
        tamper=tamper,
        postgres_dsn=brain_test_dsn,
    )
