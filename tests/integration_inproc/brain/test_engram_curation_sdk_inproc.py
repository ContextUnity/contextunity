"""Real gRPC SDK contracts for curated Engram curation."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramsConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.engrams import EngramQuery
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell_id
from tests.integration.brain.engram_test_support import (
    brain_client,
    brain_server,
    brain_service,
    engram_verified_subject,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def engram_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_curate_get_and_query_return_canonical_authorized_record(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "engrams.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            curated = await client.curate_engram(engram_command(cell_id))
            fetched = await client.get_engram(engram_id=str(curated.engram_id), scope=curated.provenance.scope)
            queried = [record async for record in client.query_engrams(EngramQuery(limit=1))]

    assert fetched == curated
    assert queried == [curated]
    assert curated.materialization_state == "active"
    assert curated.governance_state == "provisional"
    assert curated.eligibility.eligible is True
    assert curated.submitted_confidence == 0.8
    assert curated.effective_confidence == 0.5
    assert curated.provenance.dependencies[0].cell_id == cell_id
    assert curated.provenance.dependencies[0].content_hash.startswith("sha256:")
    assert curated.provenance.dependencies[0].manifest_hash.startswith("sha256:")


@pytest.mark.asyncio
async def test_curate_replays_same_operation_and_rejects_digest_conflict(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "replay.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    operation_id = uuid4()
    command = engram_command(cell_id, operation_id=operation_id)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            created = await client.curate_engram(command)
            replayed = await client.curate_engram(command)
            with pytest.raises(PlatformServiceError, match="different request"):
                await client.curate_engram(engram_command(cell_id, operation_id=operation_id, markdown="# Different"))

    assert replayed == created
    assert await store.query_engrams(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(),
    ) == (created,)


@pytest.mark.asyncio
async def test_gate_off_and_missing_admin_permission_reject_without_engram_mutation(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "denied.sqlite3"), vector_dim=8)
    cell_id = await source_cell_id(store)
    engram_config.engrams = EngramsConfig(enabled=False)
    set_core_config(engram_config)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="disabled by operator policy"):
                await client.curate_engram(engram_command(cell_id))
    engram_config.engrams = EngramsConfig(enabled=True)
    set_core_config(engram_config)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await client.curate_engram(engram_command(cell_id))

    assert (
        await store.query_engrams(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            query=EngramQuery(),
        )
        == ()
    )
