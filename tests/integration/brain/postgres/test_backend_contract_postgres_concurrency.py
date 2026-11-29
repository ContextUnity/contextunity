"""Backend contract behavior tests."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from uuid import uuid4

import pytest
from contextunity.brain.core.exceptions import SourceOperationConflictError
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import PgConnection
from contextunity.brain.storage.postgres.store.source_lifecycle_common import manifest_hash
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
    cell_source_command_hash,
)
from contextunity.core.types import JsonDict

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_concurrent_first_create_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
) -> None:
    """Concurrent first creation with one operation returns one applied receipt and replay."""
    tenant_id = f"postgres-concurrent-{uuid4().hex}"
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id="atomic-graph-owner"),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key=f"first-create-{uuid4().hex}",
            source_uri="source://first-create",
            kind="knowledge",
        ),
        scope_path="concurrent.first_create",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="knowledge",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="concurrent first creation",
                title="concurrent.txt",
                payload={"filename": "concurrent.txt"},
            ),
        ),
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        first, second = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=command,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=command,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert len({first.source_id, second.source_id}) == 1
    assert len({first.revision_id, second.revision_id}) == 1
    assert sorted((first.replayed, second.replayed)) == [False, True]

    replacement = command.model_copy(
        update={
            "operation_id": uuid4(),
            "expected_revision_id": first.revision_id,
            "records": (
                CellSourceRecord(
                    record_key="root",
                    search_text="concurrent replacement",
                    title="concurrent.txt",
                    payload={"filename": "concurrent.txt"},
                ),
            ),
        }
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        replaced, replayed = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert len({replaced.revision_id, replayed.revision_id}) == 1
    assert sorted((replaced.replayed, replayed.replayed)) == [False, True]


@pytest.mark.asyncio
async def test_postgres_concurrent_operation_reuse_with_different_commands_is_typed(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
) -> None:
    """Different commands sharing an operation UUID conflict without partial state."""
    tenant_id = f"postgres-operation-conflict-{uuid4().hex}"
    operation_id = uuid4()
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    def command_for(source_key: str) -> CellSourceCommand:
        return CellSourceCommand(
            operation_id=operation_id,
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=source_key,
                source_uri=f"source://{source_key}",
                kind="knowledge",
            ),
            scope_path="concurrent.operation_conflict",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text=f"operation conflict {source_key}",
                    title="conflict.txt",
                    payload={"filename": "conflict.txt"},
                ),
            ),
        )

    first_command = command_for(f"first-{uuid4().hex}")
    second_command = command_for(f"second-{uuid4().hex}")
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        results = await asyncio.gather(
            postgres_store.apply_cell_source_command(
                command=first_command,
                producer_source_type="manual",
            ),
            contender.apply_cell_source_command(
                command=second_command,
                producer_source_type="manual",
            ),
            return_exceptions=True,
        )
    finally:
        await contender.close()

    accepted = [result for result in results if isinstance(result, CellSourceResult)]
    rejected = [result for result in results if isinstance(result, SourceOperationConflictError)]
    assert len(accepted) == 1
    assert len(rejected) == 1
    async with await postgres_store.tenant_connection(tenant_id) as conn:
        cursor = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM cell_sources WHERE tenant_id = %(tenant_id)s),
                (SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s),
                (SELECT COUNT(*) FROM cells WHERE tenant_id = %(tenant_id)s)
            """,
            {"tenant_id": tenant_id},
        )
        assert await cursor.fetchone() == (1, 1, 1)


@pytest.mark.asyncio
async def test_postgres_concurrent_delete_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent DeleteDocument CAS calls return one deletion receipt and one replay."""
    from contextunity.brain.storage.postgres.store import source_lifecycle_delete

    tenant_id = f"postgres-delete-replay-{uuid4().hex}"
    source_key = f"delete-replay-{uuid4().hex}"
    source = CellSourceRef(
        source_key=source_key,
        source_uri=f"source://{source_key}",
        kind="knowledge",
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await postgres_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="concurrent.delete_replay",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="concurrent delete replay",
                    title="delete.txt",
                    payload={"filename": "delete.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    delete_command = DeleteCellSourceCommand(
        operation_id=uuid4(),
        subject=subject,
        source=source,
        scope_path="concurrent.delete_replay",
        expected_revision_id=created.revision_id,
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle_delete.fetch_all

    async def synchronized_delete_lookup(
        conn: PgConnection,
        statement: str,
        params: Mapping[str, object],
    ) -> list[JsonDict]:
        if "FROM cell_sources" in statement and "current_revision_id" in statement and "FOR UPDATE" in statement:
            await barrier.wait()
        return await original_fetch_all(conn, statement, params)

    monkeypatch.setattr(source_lifecycle_delete, "fetch_all", synchronized_delete_lookup)
    try:
        first, second = await asyncio.gather(
            postgres_store.delete_cell_source(
                command=delete_command,
                producer_source_type="manual",
            ),
            contender.delete_cell_source(
                command=delete_command,
                producer_source_type="manual",
            ),
        )
    finally:
        await contender.close()

    assert first.outcome == second.outcome == "deleted"
    assert first.source_id == second.source_id == created.source_id
    assert first.revision_id == second.revision_id
    assert first.previous_revision_id == second.previous_revision_id == created.revision_id
    assert first.state == second.state == "deleted"
    assert first.record_count == second.record_count == 0
    assert first.embedding_jobs_queued == second.embedding_jobs_queued == 0
    assert sorted((first.replayed, second.replayed)) == [False, True]

    async with await postgres_store.tenant_connection(tenant_id) as conn:
        cursor = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT current_revision_id::text FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT state FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT COUNT(*) FROM cell_source_revisions
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT COUNT(*) FROM cell_source_revisions
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                   AND operation_kind = 'delete'),
                (SELECT COUNT(*) FROM cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT COUNT(*) FROM cell_source_revision_cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
            """,
            {"tenant_id": tenant_id, "source_id": str(created.source_id)},
        )
        assert await cursor.fetchone() == (
            1,
            str(first.revision_id),
            "deleted",
            2,
            1,
            0,
            1,
        )

    async with await postgres_store.admin_connection() as conn:
        _ = await conn.execute("SELECT set_config('app.source_purge_authorized', 'allow', true)")
        cursor = await conn.execute(
            """
            SELECT
                revision.operation_id::text,
                revision.command_hash,
                revision.manifest_hash,
                revision.previous_revision_id::text,
                revision.record_count,
                revision.embedding_jobs_queued,
                (SELECT COUNT(*) FROM cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s),
                (SELECT COUNT(*) FROM cell_source_revision_cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                   AND revision_id = %(revision_id)s),
                (SELECT COUNT(*) FROM cell_source_revision_cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                   AND revision_id = %(previous_revision_id)s)
            FROM cell_source_revisions AS revision
            WHERE revision.tenant_id = %(tenant_id)s
              AND revision.source_id = %(source_id)s
              AND revision.revision_id = %(revision_id)s
            """,
            {
                "tenant_id": tenant_id,
                "source_id": str(created.source_id),
                "revision_id": str(first.revision_id),
                "previous_revision_id": str(created.revision_id),
            },
        )
        assert await cursor.fetchone() == (
            str(delete_command.operation_id),
            cell_source_command_hash(delete_command),
            manifest_hash([]),
            str(created.revision_id),
            0,
            0,
            1,
            0,
            1,
        )
