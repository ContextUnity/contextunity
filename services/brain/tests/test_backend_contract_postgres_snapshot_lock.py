"""Backend contract behavior tests."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.types import JsonDict

from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import PgConnection


@pytest.mark.asyncio
async def test_postgres_immutable_source_reread_holds_replacement_lock(
    brain_test_dsn: str,
    postgres_store: PostgresBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from psycopg import AsyncConnection

    from contextunity.brain.storage.postgres.store import (
        source_lifecycle_ingest,
        source_lifecycle_snapshot,
    )

    tenant_id = f"postgres-snapshot-lock-{uuid4().hex}"
    source = KnowledgeSourceRef(source_key=f"snapshot-lock-{uuid4().hex}")
    first_command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="snapshot.lock",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="snapshot lock A",
                presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
            ),
        ),
    )
    accepted = await postgres_store.apply_cell_source_command(
        command=first_command,
        producer_source_type="manual",
    )
    replacement = first_command.model_copy(
        update={
            "operation_id": uuid4(),
            "expected_revision_id": accepted.revision_id,
            "records": (
                CellSourceRecord(
                    record_key="root",
                    search_text="snapshot lock B",
                    presentation=KnowledgePresentation(filename="snapshot-lock.txt"),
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
    monitor = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
    reader_lookup = asyncio.Event()
    contender_lookup = asyncio.Event()
    release_reader = asyncio.Event()
    reader_backend_pid: int | None = None
    contender_backend_pid: int | None = None
    original_fetch_all = source_lifecycle_snapshot.fetch_all
    original_contender_fetch_all = source_lifecycle_ingest.fetch_all

    async def paused_snapshot_source_lookup(
        conn: PgConnection,
        query: str,
        params: Mapping[str, object],
    ) -> list[JsonDict]:
        nonlocal reader_backend_pid
        result = await original_fetch_all(conn, query, params)
        statement = query
        if "FROM cell_sources" in statement and "FOR NO KEY UPDATE" in statement:
            pid_result = await conn.execute("SELECT pg_backend_pid()")
            pid_row = await pid_result.fetchone()
            if not pid_row or not isinstance(pid_row[0], int):
                raise AssertionError("reader backend PID was not reported by PostgreSQL")
            reader_backend_pid = pid_row[0]
            reader_lookup.set()
            await release_reader.wait()
        return result

    async def captured_contender_source_lookup(
        conn: PgConnection,
        query: str,
        params: Mapping[str, object],
    ) -> list[JsonDict]:
        nonlocal contender_backend_pid
        statement = query
        if "FROM cell_sources" in statement and "FOR UPDATE" in statement:
            pid_result = await conn.execute("SELECT pg_backend_pid()")
            pid_row = await pid_result.fetchone()
            if not pid_row or not isinstance(pid_row[0], int):
                raise AssertionError("contender backend PID was not reported by PostgreSQL")
            contender_backend_pid = pid_row[0]
            contender_lookup.set()
        return await original_contender_fetch_all(conn, query, params)

    monkeypatch.setattr(
        source_lifecycle_snapshot,
        "fetch_all",
        paused_snapshot_source_lookup,
    )
    monkeypatch.setattr(source_lifecycle_ingest, "fetch_all", captured_contender_source_lookup)
    reader_task = asyncio.create_task(
        postgres_store.read_immutable_source_revision(
            tenant_id=tenant_id,
            source_id=accepted.source_id,
            source_revision_id=accepted.revision_id,
        )
    )
    replacement_task: asyncio.Task[CellSourceResult] | None = None
    try:
        await asyncio.wait_for(reader_lookup.wait(), timeout=5)
        replacement_task = asyncio.create_task(
            contender.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            )
        )
        try:
            await asyncio.wait_for(asyncio.shield(replacement_task), timeout=0.2)
        except TimeoutError:
            pass
        else:
            raise AssertionError("replacement committed before the snapshot lock was released")

        await asyncio.wait_for(contender_lookup.wait(), timeout=5)
        assert reader_backend_pid is not None
        assert contender_backend_pid is not None
        blocked = False
        async with asyncio.timeout(5):
            while not blocked:
                cursor = await monitor.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_stat_activity AS activity
                        WHERE activity.pid = %(contender_pid)s
                          AND activity.wait_event_type = 'Lock'
                          AND activity.state = 'active'
                          AND activity.query ILIKE '%%FROM cell_sources%%'
                          AND activity.query ILIKE '%%FOR UPDATE%%'
                          AND %(reader_pid)s = ANY(pg_blocking_pids(activity.pid))
                    )
                    """,
                    {
                        "contender_pid": contender_backend_pid,
                        "reader_pid": reader_backend_pid,
                    },
                )
                row = await cursor.fetchone()
                blocked = bool(row and row[0])
                if not blocked:
                    await asyncio.sleep(0)
        assert not replacement_task.done()

        release_reader.set()
        snapshot, replaced = await asyncio.wait_for(
            asyncio.gather(reader_task, replacement_task), timeout=5
        )
        assert snapshot.members[0].content == "snapshot lock A"
        assert replaced.revision_id != accepted.revision_id
        current = await postgres_store.query_cells(
            tenant_id=tenant_id,
            scope_path="snapshot.lock",
        )
        assert [row["content"] for row in current] == ["snapshot lock B"]
    finally:
        release_reader.set()
        tasks = (reader_task, replacement_task)
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
        await asyncio.gather(*(task for task in tasks if task is not None), return_exceptions=True)
        monkeypatch.setattr(source_lifecycle_snapshot, "fetch_all", original_fetch_all)
        await monitor.close()
        await contender.close()
