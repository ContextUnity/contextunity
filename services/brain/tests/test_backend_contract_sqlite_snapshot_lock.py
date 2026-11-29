"""Backend contract behavior tests."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceResult,
    CellSourceSubject,
    NormalizationProfile,
)

from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _SnapshotTransactionGate:
    """Pause the reader after its owner transaction acquires the write lock."""

    def __init__(self, loop: asyncio.AbstractEventLoop, started: asyncio.Event) -> None:
        self._loop = loop
        self.started = started
        self.release = Event()

    def transaction_started(self) -> None:
        """Signal the real transaction boundary and wait for the test release."""
        self._loop.call_soon_threadsafe(self.started.set)
        if not self.release.wait(timeout=5):
            raise TimeoutError("SQLite snapshot transaction was not released")


@pytest.mark.asyncio
async def test_sqlite_snapshot_read_holds_source_replacement_lock(
    sqlite_store: SqliteBrainStore,
) -> None:
    """The snapshot reader's immediate transaction blocks replacement until release.

    Sensitivity mutation: changing the owner ``BEGIN IMMEDIATE`` to deferred
    ``BEGIN`` lets the public replacement commit before the reader is released.
    """

    tenant_id = f"sqlite-snapshot-lock-{uuid4().hex}"
    source_key = f"snapshot-lock-{uuid4().hex}"
    source = CellSourceRef(
        source_key=source_key,
        source_uri=f"source://{source_key}",
        kind="knowledge",
    )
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
                title="snapshot-lock.txt",
                payload={"filename": "snapshot-lock.txt"},
            ),
        ),
    )
    loop = asyncio.get_running_loop()
    started = asyncio.Event()
    replacement_started = asyncio.Event()
    transaction_gate = _SnapshotTransactionGate(loop, started)
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sqlite-snapshot-test")
    reader_task: asyncio.Future[ImmutableSourceRevisionSnapshot] | None = None
    replacement_task: asyncio.Future[CellSourceResult] | None = None
    contender: SqliteBrainStore | None = None

    try:
        accepted = await asyncio.wrap_future(
            executor.submit(
                asyncio.run,
                sqlite_store.apply_cell_source_command(
                    command=first_command,
                    producer_source_type="manual",
                ),
            )
        )
        replacement = first_command.model_copy(
            update={
                "operation_id": uuid4(),
                "expected_revision_id": accepted.revision_id,
                "records": (
                    CellSourceRecord(
                        record_key="root",
                        search_text="snapshot lock B",
                        title="snapshot-lock.txt",
                        payload={"filename": "snapshot-lock.txt"},
                    ),
                ),
            }
        )
        contender = await asyncio.wrap_future(
            executor.submit(
                SqliteBrainStore,
                db_path=str(sqlite_store.db_path),
                vector_dim=sqlite_store.vector_dim,
            )
        )
        sqlite_store.set_immutable_source_revision_transaction_observer_for_testing(
            transaction_gate
        )
        reader_task = asyncio.wrap_future(
            executor.submit(
                asyncio.run,
                sqlite_store.read_immutable_source_revision(
                    tenant_id=tenant_id,
                    source_id=accepted.source_id,
                    source_revision_id=accepted.revision_id,
                ),
            )
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        assert contender is not None
        replacement_store = contender

        async def replace_source() -> CellSourceResult:
            """Signal that the contender is entering the public replacement call."""
            loop.call_soon_threadsafe(replacement_started.set)
            return await replacement_store.apply_cell_source_command(
                command=replacement,
                producer_source_type="manual",
            )

        replacement_task = asyncio.wrap_future(
            executor.submit(
                asyncio.run,
                replace_source(),
            )
        )
        await asyncio.wait_for(replacement_started.wait(), timeout=5)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(replacement_task), timeout=0.2)
        assert not replacement_task.done()

        transaction_gate.release.set()
        snapshot, replaced = await asyncio.wait_for(
            asyncio.gather(reader_task, replacement_task), timeout=5
        )
        assert snapshot.members[0].content == "snapshot lock A"
        assert snapshot.source_revision_id == accepted.revision_id
        assert replaced.revision_id != accepted.revision_id
        assert replaced.previous_revision_id == accepted.revision_id
        current = await asyncio.wrap_future(
            executor.submit(
                asyncio.run,
                sqlite_store.query_cells(tenant_id=tenant_id, scope_path="snapshot.lock"),
            )
        )
        assert [row["content"] for row in current] == ["snapshot lock B"]
    finally:
        transaction_gate.release.set()
        tasks = tuple(task for task in (reader_task, replacement_task) if task is not None)
        pending_tasks = set(tasks)
        if tasks:
            _, pending_tasks = await asyncio.wait(tasks, timeout=5)
            if pending_tasks:
                _, pending_tasks = await asyncio.wait(pending_tasks, timeout=5)
            assert not pending_tasks, "SQLite snapshot workers did not drain after release"
            for task in tasks:
                if task.done() and not task.cancelled():
                    _ = task.exception()
        if contender is not None:
            await asyncio.wrap_future(executor.submit(asyncio.run, contender.close()))
        executor.shutdown(wait=True)
