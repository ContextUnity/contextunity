"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from backend_contract_snapshot_tamper_support import _assert_snapshot_tamper_rejected

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tamper",
    ("manifest_reference", "manifest_hash", "cell_content", "cell_provenance"),
)
async def test_sqlite_immutable_source_reread_rejects_durable_tamper(
    sqlite_store: SqliteBrainStore,
    tamper: str,
) -> None:
    await _assert_snapshot_tamper_rejected(
        sqlite_store,
        tenant_id=f"sqlite-tamper-{uuid4().hex}",
        tamper=tamper,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tamper",
    ("manifest_reference", "manifest_hash", "cell_content", "cell_provenance"),
)
async def test_postgres_immutable_source_reread_rejects_durable_tamper(
    postgres_store: PostgresBrainStore,
    tamper: str,
) -> None:
    await _assert_snapshot_tamper_rejected(
        postgres_store,
        tenant_id=f"postgres-tamper-{uuid4().hex}",
        tamper=tamper,
    )
