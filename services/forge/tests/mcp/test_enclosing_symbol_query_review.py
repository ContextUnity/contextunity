"""Code Map review regressions by bounded behavioral seam."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from support.code_map_review import build_code_map, prepare_public_service


@pytest.mark.asyncio
async def test_cancelled_enclosing_symbols_interrupts_its_owned_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that gives nested Code Map reads a detached cancellation owner."""
    from contextunity.forge.workspace import code_map_query, code_map_request
    from contextunity.forge.workspace import service as workspace_service
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    build_code_map(service)
    real_connect = code_map_query.sqlite3.connect
    started = threading.Event()
    interrupted = threading.Event()

    class InterruptibleConnection(sqlite3.Connection):
        def set_progress_handler(
            self,
            progress_handler: Callable[[], int | None] | None,
            n: int,
        ) -> None:
            if progress_handler is not None:
                started.set()
                assert interrupted.wait(timeout=5)
            super().set_progress_handler(progress_handler, n)

        def interrupt(self) -> None:
            interrupted.set()
            super().interrupt()

    def tracked_connect(
        database: str,
        /,
        *,
        uri: bool = False,
        check_same_thread: bool = True,
    ) -> sqlite3.Connection:
        return real_connect(
            database,
            uri=uri,
            check_same_thread=check_same_thread,
            factory=InterruptibleConnection,
        )

    monkeypatch.setattr(
        code_map_query.sqlite3,
        "connect",
        tracked_connect,
    )
    task = asyncio.create_task(
        code_map_request.run_workspace_request(
            workspace_service.ast_grep_search,
            construct="function",
            name="target",
            paths=["services/demo"],
        )
    )
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task
    assert interrupted.is_set()
    monkeypatch.setattr(code_map_query.sqlite3, "connect", real_connect)

    result = workspace_service.ast_grep_search(
        construct="function",
        name="target",
        paths=["services/demo"],
    )

    assert result.code_map_index_state == "current"
    assert result.matches[0].symbol is not None
    assert result.matches[0].symbol.name == "target"


def test_enclosing_symbols_suppresses_results_after_source_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as workspace_service

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    build_code_map(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def change_source_on_final_capture(
        source_root: Path,
        database: Path,
        *,
        check: Callable[[], None] | None = None,
    ) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        if captures == 2:
            source.write_text("def changed() -> int:\n    return 2\n", encoding="utf-8")
        return revision(source_root, database, check=check)

    monkeypatch.setattr(code_map_currentness, "source_revision", change_source_on_final_capture)

    result = workspace_service.ast_grep_search(
        construct="function",
        name="target",
        paths=["services/demo"],
    )

    assert captures == 2
    assert result.code_map_index_state == "stale"
    assert result.matches[0].symbol is None


def test_enclosing_symbols_rejects_database_schema_tamper_after_source_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import service as workspace_service

    root = tmp_path / "workspace"
    root.mkdir()
    service = prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    database = build_code_map(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def tamper_after_initial_capture(
        source_root: Path,
        source_database: Path,
        *,
        check: Callable[[], None] | None = None,
    ) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        captured = revision(source_root, source_database, check=check)
        if captures == 1:
            with sqlite3.connect(database) as connection:
                connection.execute("DROP VIEW edge_relations")
                connection.commit()
        return captured

    monkeypatch.setattr(code_map_currentness, "source_revision", tamper_after_initial_capture)

    result = workspace_service.ast_grep_search(
        construct="function",
        name="target",
        paths=["services/demo"],
    )

    assert captures == 1
    assert result.code_map_index_state == "invalid"
    assert result.index_fingerprint == ""
    assert result.matches[0].symbol is None
