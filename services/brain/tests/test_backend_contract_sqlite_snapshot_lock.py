"""Backend contract behavior tests."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import threading
from collections.abc import Callable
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

from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_immutable_source_reread_holds_replacement_lock(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SQLite rereads hold the source head stable until their transaction commits.

    Sensitivity mutation: changing the reader's ``BEGIN IMMEDIATE`` to deferred
    ``BEGIN`` lets the replacement commit while the reader is paused.
    """

    class CursorProxy:
        def __init__(
            self,
            cursor: sqlite3.Cursor,
            *,
            after_begin: threading.Event | None = None,
            before_begin: threading.Event | None = None,
            release: threading.Event | None = None,
        ) -> None:
            self._cursor = cursor
            self._after_begin = after_begin
            self._before_begin = before_begin
            self._release = release

        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
        ) -> sqlite3.Cursor:
            normalized = " ".join(statement.split()).upper()
            if normalized in {"BEGIN", "BEGIN IMMEDIATE"}:
                if self._before_begin is not None:
                    self._before_begin.set()
                result = self._cursor.execute(statement, parameters)
                if self._after_begin is not None:
                    self._after_begin.set()
                if self._release is not None:
                    self._release.wait()
                return result
            return self._cursor.execute(statement, parameters)

        def executemany(
            self,
            statement: str,
            parameters: list[tuple[object, ...]],
        ) -> sqlite3.Cursor:
            return self._cursor.executemany(statement, parameters)

        def fetchone(self) -> sqlite3.Row | None:
            return self._cursor.fetchone()

        def fetchall(self) -> list[sqlite3.Row]:
            return self._cursor.fetchall()

    class ConnectionProxy:
        def __init__(self, connection: sqlite3.Connection, cursor: CursorProxy) -> None:
            self._connection = connection
            self._cursor = cursor

        def cursor(self) -> CursorProxy:
            return self._cursor

        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
        ) -> sqlite3.Cursor:
            return self._connection.execute(statement, parameters)

        def commit(self) -> None:
            self._connection.commit()

        def rollback(self) -> None:
            self._connection.rollback()

        def close(self) -> None:
            self._connection.close()

    tenant_id = f"sqlite-snapshot-lock-{uuid4().hex}"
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
    accepted = await asyncio.to_thread(
        asyncio.run,
        sqlite_store.apply_cell_source_command(
            command=first_command,
            producer_source_type="manual",
        ),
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
    contender = await asyncio.to_thread(
        SqliteBrainStore,
        db_path=str(sqlite_store.db_path),
        vector_dim=sqlite_store.vector_dim,
    )
    reader_after_begin = threading.Event()
    contender_before_begin = threading.Event()
    contender_after_begin = threading.Event()
    release_reader = threading.Event()
    reader_connection: sqlite3.Connection | None = None
    contender_connection: sqlite3.Connection | None = None
    reader_task: asyncio.Task[ImmutableSourceRevisionSnapshot] | None = None
    replacement_task: asyncio.Task[CellSourceResult] | None = None
    original_reader_connection = sqlite_store._get_connection
    original_contender_connection = contender._get_connection

    def open_with_busy_timeout(
        opener: Callable[[], sqlite3.Connection],
    ) -> sqlite3.Connection:
        connection = opener()
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    try:
        reader_connection = await asyncio.to_thread(
            open_with_busy_timeout,
            original_reader_connection,
        )
        contender_connection = await asyncio.to_thread(
            open_with_busy_timeout,
            original_contender_connection,
        )
        reader_cursor = CursorProxy(
            reader_connection.cursor(),
            after_begin=reader_after_begin,
            release=release_reader,
        )
        contender_cursor = CursorProxy(
            contender_connection.cursor(),
            before_begin=contender_before_begin,
            after_begin=contender_after_begin,
        )
        assert reader_connection is not None
        assert contender_connection is not None
        monkeypatch.setattr(
            sqlite_store,
            "_get_connection",
            lambda: ConnectionProxy(reader_connection, reader_cursor),
        )
        monkeypatch.setattr(
            contender,
            "_get_connection",
            lambda: ConnectionProxy(contender_connection, contender_cursor),
        )

        reader_task = asyncio.create_task(
            asyncio.to_thread(
                asyncio.run,
                sqlite_store.read_immutable_source_revision(
                    tenant_id=tenant_id,
                    source_id=accepted.source_id,
                    source_revision_id=accepted.revision_id,
                ),
            )
        )
        reader_acquired = await asyncio.wait_for(
            asyncio.to_thread(reader_after_begin.wait, 5),
            timeout=6,
        )
        assert reader_acquired, "reader did not acquire its transaction before timeout"
        replacement_task = asyncio.create_task(
            asyncio.to_thread(
                asyncio.run,
                contender.apply_cell_source_command(
                    command=replacement,
                    producer_source_type="manual",
                ),
            )
        )
        contender_reached_begin = await asyncio.wait_for(
            asyncio.to_thread(contender_before_begin.wait, 5),
            timeout=6,
        )
        assert contender_reached_begin, "contender did not reach its begin before timeout"
        assert not contender_after_begin.is_set()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(replacement_task), timeout=0.2)
        assert not replacement_task.done()

        release_reader.set()
        snapshot, replaced = await asyncio.wait_for(
            asyncio.shield(asyncio.gather(reader_task, replacement_task)),
            timeout=5,
        )
        assert snapshot.members[0].content == "snapshot lock A"
        assert snapshot.source_revision_id == accepted.revision_id
        assert replaced.revision_id != accepted.revision_id
        assert replaced.previous_revision_id == accepted.revision_id
        monkeypatch.undo()
        current = await asyncio.to_thread(
            asyncio.run,
            sqlite_store.query_cells(tenant_id=tenant_id, scope_path="snapshot.lock"),
        )
        assert [row["content"] for row in current] == ["snapshot lock B"]
    finally:
        release_reader.set()
        primary_error = sys.exc_info()[1]
        tasks = tuple(task for task in (reader_task, replacement_task) if task is not None)
        cleanup_errors: list[BaseException] = []
        pending_tasks = set(tasks)
        if tasks:
            _, pending_tasks = await asyncio.wait(tasks, timeout=5)
            if pending_tasks:
                cleanup_errors.append(
                    TimeoutError("SQLite lock worker cleanup did not finish before timeout")
                )
                _, pending_tasks = await asyncio.wait(tasks)
            for task in tasks:
                try:
                    task.result()
                except BaseException as error:
                    if error is not primary_error:
                        cleanup_errors.append(error)

        if not pending_tasks:
            if reader_connection is not None:
                try:
                    reader_connection.close()
                except BaseException as error:
                    cleanup_errors.append(error)
            if contender_connection is not None:
                try:
                    contender_connection.close()
                except BaseException as error:
                    cleanup_errors.append(error)
            try:
                await contender.close()
            except BaseException as error:
                cleanup_errors.append(error)

        if cleanup_errors:
            errors = [error for error in (primary_error, *cleanup_errors) if error is not None]
            if len(errors) == 1:
                raise errors[0]
            raise BaseExceptionGroup("SQLite lock regression cleanup failed", errors)
