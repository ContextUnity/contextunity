"""Backend contract behavior tests."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)

from contextunity.brain.core.exceptions import SourceOperationConflictError
from contextunity.brain.storage.postgres import PostgresBrainStore


@pytest.mark.asyncio
async def test_postgres_concurrent_first_create_replays_exact_operation(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent first creation with one operation returns one applied receipt and replay."""
    from contextunity.brain.storage.postgres.store import source_lifecycle_ingest

    tenant_id = f"postgres-concurrent-{uuid4().hex}"
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id="atomic-graph-owner"),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key=f"first-create-{uuid4().hex}"),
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
                presentation=KnowledgePresentation(filename="concurrent.txt"),
            ),
        ),
    )
    contender = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=postgres_store.schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle_ingest.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", synchronized_source_lookup)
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
                    presentation=KnowledgePresentation(filename="concurrent.txt"),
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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Different commands sharing an operation UUID conflict without partial state."""
    from contextunity.brain.storage.postgres.store import source_lifecycle_ingest

    tenant_id = f"postgres-operation-conflict-{uuid4().hex}"
    operation_id = uuid4()
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")

    def command_for(source_key: str) -> CellSourceCommand:
        return CellSourceCommand(
            operation_id=operation_id,
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key=source_key),
            scope_path="concurrent.operation_conflict",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text=f"operation conflict {source_key}",
                    presentation=KnowledgePresentation(filename="conflict.txt"),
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
    barrier = asyncio.Barrier(2)
    original_fetch_all = source_lifecycle_ingest.fetch_all

    async def synchronized_source_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "identity_hash" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", synchronized_source_lookup)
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
    source = KnowledgeSourceRef(source_key=f"delete-replay-{uuid4().hex}")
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
                    presentation=KnowledgePresentation(filename="delete.txt"),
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

    async def synchronized_delete_lookup(*args: object, **kwargs: object) -> object:
        statement = str(args[1])
        if (
            "FROM cell_sources" in statement
            and "current_revision_id" in statement
            and "FOR UPDATE" in statement
        ):
            await barrier.wait()
        return await original_fetch_all(*args, **kwargs)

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
    assert first.revision_id == second.revision_id
    assert sorted((first.replayed, second.replayed)) == [False, True]
