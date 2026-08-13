"""Deadline ownership regressions for Code Map verification receipt reuse."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from types import TracebackType

import pytest

from contextunity.forge.workspace.code_map_verification_database import DatabaseGeneration
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", "verification-deadline")


def _prepare(root: Path) -> LocalWorkspace:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace.code_map import index_builder

    source = root / "services/demo/worker.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None: pass\n", encoding="utf-8")
    workspace = _workspace(root)
    index_builder.build(root, code_map_currentness.index_database(workspace), force=True)
    return workspace


@pytest.mark.asyncio
async def test_cancelled_receipt_reuse_interrupts_its_owned_connection_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kill the mutation that lets receipt reuse outlive its cancelled QueryRequest."""
    from contextunity.forge.workspace import code_map_verification
    from contextunity.forge.workspace import code_map_verification_receipts as receipts
    from contextunity.forge.workspace.code_map_request import QueryRequest
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    workspace = _prepare(tmp_path)
    assert (await code_map_verification.verify(workspace)).source_current
    original_connection = receipts.database_connection
    entered = threading.Event()
    interrupted = threading.Event()
    release = threading.Event()
    block_once = True

    class BlockingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection

        def __enter__(self) -> BlockingConnection:
            self.connection.__enter__()
            return self

        def __exit__(
            self,
            exc_type: type[BaseException] | None,
            exc_value: BaseException | None,
            traceback: TracebackType | None,
        ) -> bool | None:
            return self.connection.__exit__(exc_type, exc_value, traceback)

        def __getattr__(self, name: str) -> object:
            return getattr(self.connection, name)

        def execute(self, sql: str, parameters: tuple[str, ...] = ()) -> sqlite3.Cursor:
            nonlocal block_once
            if block_once and sql.startswith("SELECT key, value FROM metadata"):
                block_once = False
                entered.set()
                assert release.wait(timeout=5)
                raise sqlite3.OperationalError("interrupted")
            return self.connection.execute(sql, parameters)

        def interrupt(self) -> None:
            interrupted.set()
            release.set()
            self.connection.interrupt()

    @contextmanager
    def blocking_connection(
        workspace: LocalWorkspace,
        *,
        expected: DatabaseGeneration | None = None,
    ) -> Generator[tuple[BlockingConnection, DatabaseGeneration], None, None]:
        with original_connection(workspace, expected=expected) as (connection, generation):
            yield BlockingConnection(connection), generation

    monkeypatch.setattr(receipts, "database_connection", blocking_connection)
    request = QueryRequest()
    task = asyncio.create_task(
        code_map_verification.verify(
            workspace,
            check=request.deadline.require_remaining,
            request=request,
        )
    )
    assert await asyncio.to_thread(entered.wait, 5)
    request.cancel()
    try:
        assert await asyncio.to_thread(interrupted.wait, 1)
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await task
    finally:
        release.set()
        with suppress(sqlite3.OperationalError, LocalEvidenceQueryTimeoutError):
            await task

    assert (await code_map_verification.verify(workspace)).source_current
