"""Postgres restart and concurrency proof for source-purge Engram cleanup."""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import StaleSourceRevisionError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.admin import fetch_all

from services.brain.tests.engram_source_purge_support import advance_source, apply_source, command, purge
from tests.integration.brain.postgres.test_engram_source_purge_live import engram_counts, engram_subject

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_active_source_purge_survives_store_restart(
    postgres_store: PostgresBrainStore, brain_test_dsn: str
) -> None:
    tenant_id = f"engram-source-purge-restart-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source(postgres_store, tenant_id=tenant_id, source_key="restart-source")
    await postgres_store.curate_engram(
        subject=engram_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command(cell_id=cell_id),
    )
    await postgres_store.close()
    restarted = PostgresBrainStore(dsn=brain_test_dsn, schema=postgres_store.schema, pool_min_size=1, pool_max_size=1)
    try:
        await purge(restarted, tenant_id=tenant_id, source=source, revision_id=revision_id, max_dependency_rows=50_000)
        assert await engram_counts(restarted, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    finally:
        await restarted.close()


@pytest.mark.asyncio
async def test_postgres_source_head_race_has_one_committed_revision(
    concurrent_postgres_store: PostgresBrainStore,
) -> None:
    tenant_id = f"engram-source-purge-head-race-{uuid4().hex}"
    source, revision_id, _ = await apply_source(
        concurrent_postgres_store, tenant_id=tenant_id, source_key="head-race-source"
    )
    outcomes = await asyncio.gather(
        *(
            advance_source(concurrent_postgres_store, tenant_id=tenant_id, source=source, revision_id=revision_id)
            for _ in range(2)
        ),
        return_exceptions=True,
    )
    winner_revision_ids = [outcome for outcome in outcomes if isinstance(outcome, UUID)]
    assert len(winner_revision_ids) == 1
    assert sum(isinstance(outcome, StaleSourceRevisionError) for outcome in outcomes) == 1
    async with await concurrent_postgres_store.tenant_connection(tenant_id) as connection:
        head_rows = await fetch_all(
            connection,
            "SELECT current_revision_id, revision_number, (SELECT COUNT(*)::integer FROM cell_source_revisions AS revisions WHERE revisions.tenant_id = cell_sources.tenant_id AND revisions.source_id = cell_sources.source_id) AS revision_count FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_key = %(source_key)s",
            {"tenant_id": tenant_id, "source_key": source.source_key},
        )
    assert len(head_rows) == 1
    assert str(head_rows[0]["current_revision_id"]) == str(winner_revision_ids[0])
    assert head_rows[0]["revision_number"] == 2
    assert head_rows[0]["revision_count"] == 2
