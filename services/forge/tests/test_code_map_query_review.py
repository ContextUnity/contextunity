"""Review regressions for Code Map public freshness and result bounds."""

from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast

import mcp.types as mt
import pytest
from contextunity.core.types import JsonDict
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import ValidationError
from support.canonical_git import CanonicalGit

from contextunity.forge.workspace import code_map_query as code_map_query_owner
from contextunity.forge.workspace import code_map_service, runtime, worktree_service
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError


def _workspace(root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        monorepo_path=lambda: root,
        workspace_path=lambda: root.parent,
        local_evidence_cache_root=str(root.parent / ".cache"),
        workspace_cache_root=str(root.parent / ".cache"),
    )


def _prepare_public_service(root: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from contextunity.forge.workspace import service

    CanonicalGit.bind(root, monkeypatch)
    config = _workspace(root)
    monkeypatch.setattr(service, "get_config", lambda: config)
    monkeypatch.setattr(runtime, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)
    return service


def _build(service: Any) -> Path:
    workspace = service.current_workspace()
    database = workspace.cache_dir / "code-map.sqlite"
    code_map_query_owner.index_builder.build(workspace.root, database, force=True)
    return database


def test_public_query_rejects_correlated_snapshot_deletion_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stale corpus hash cannot admit a coherent-but-deleted Code Map projection."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        original_corpus_hash = connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone()
        selected = connection.execute("SELECT path FROM files ORDER BY path LIMIT 1").fetchone()
        assert selected is not None
        path = str(selected[0])
        connection.execute("DELETE FROM edges")
        connection.execute("DELETE FROM nodes")
        connection.execute("DELETE FROM errors")
        connection.execute("DELETE FROM resolution_coverage")
        connection.execute("DELETE FROM file_extractions WHERE path=?", (path,))
        connection.execute("DELETE FROM files WHERE path=?", (path,))
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert connection.execute(
            "SELECT value FROM metadata WHERE key='corpus_hash'"
        ).fetchone() == original_corpus_hash

    assert code_map_query_owner.index_builder.is_current(root, database) is False
    result = service.code_map_query(operation="query", selector="target", refresh="never")

    assert result.status == "stale"
    assert result.index_state == "invalid"
    assert result.result_available is False
    assert result.result == {
        "status": "stale",
        "database_state": "invalid",
        "refresh_required": True,
    }


@pytest.mark.parametrize(
    ("refresh", "response_type"),
    [
        ("never", "ready"),
        ("force", "pending"),
        ("auto", "pending"),
        ("never", "stale"),
    ],
)
def test_public_discover_validates_available_stale_and_pending_results(
    monkeypatch: pytest.MonkeyPatch,
    refresh: Literal["auto", "force", "never"],
    response_type: str,
) -> None:
    """Reject malformed discovery data before any public response can serialize it."""
    from contextunity.forge.workspace import code_map_service, contracts

    malformed_result: JsonDict = {
        "candidates": [{}],
        "total": 1,
        "page_state": "results",
        "next_cursor": "x" * 2049,
        "truncated": False,
        "index_fingerprint": "f" * 64,
        "corpus_status": "incomplete",
        "incomplete_reasons": ["unexpected"],
    }
    if response_type == "ready":
        response = contracts.CodeMapQueryResult(
            workspace_id="workspace-red",
            index_fingerprint="f" * 64,
            refreshed=False,
            operation="discover",
            result=malformed_result,
        )
    elif response_type == "pending":
        response = contracts.CodeMapPendingResult(
            workspace_id="workspace-red",
            index_state="stale",
            index_fingerprint="f" * 64,
            result_available=True,
            operation="discover",
            result=malformed_result,
            job_id="job-red",
            revision="revision-red",
            state="queued",
        )
    else:
        response = contracts.CodeMapStaleResult(
            workspace_id="workspace-red",
            index_state="stale",
            index_fingerprint="f" * 64,
            result_available=True,
            operation="discover",
            result=malformed_result,
        )
    captured: list[dict[str, object]] = []

    def fake_query(*_args: object, **kwargs: object) -> object:
        captured.append(kwargs)
        return response

    monkeypatch.setattr(code_map_service, "_workspace", lambda: object())
    monkeypatch.setattr(code_map_service, "query_code_map", fake_query)

    with pytest.raises(ValidationError):
        code_map_service.code_map_query(
            operation="discover",
            query_text="closed response",
            refresh=refresh,
        )

    assert captured[0]["refresh"] == refresh


def test_public_inspect_caps_related_node_union(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that independently caps incoming and outgoing relationships."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text(
        """
def one() -> None: pass
def two() -> None: pass
def target() -> None:
    one()
    two()
def three() -> None: target()
def four() -> None: target()
""",
        encoding="utf-8",
    )
    _build(service)

    result = service.code_map_query(
        operation="inspect", selector="function:target", limit=2, refresh="never"
    )

    assert result.status == "ready"
    assert len(result.result["related_nodes"]) <= 2
    assert result.result["truncated"] is True


def test_public_inspect_allows_extended_source_context_without_expanding_traversal_depth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Allow bounded inspect source context without relaxing traversal depth validation."""
    from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)

    inspected = service.code_map_inspect(
        "function:target",
        context_lines=30,
        refresh="never",
    )

    assert inspected.status == "ready"
    assert inspected.result["symbol"]["name"] == "target"
    for kwargs in (
        {"operation": "impact", "selector": "function:target", "depth": 9},
        {
            "operation": "path",
            "selector": "function:target",
            "selector_to": "function:target",
            "depth": 9,
        },
        {"operation": "neighbors", "selector": "function:target", "depth": 9},
    ):
        with pytest.raises(
            LocalEvidenceInvalidArgumentError,
            match="depth must be between 1 and 8",
        ):
            service.code_map_query(refresh="never", **kwargs)


@pytest.mark.parametrize(
    ("refresh", "expected_status"),
    [("never", "stale"), ("auto", "pending")],
)
def test_public_query_becomes_stale_when_source_changes_during_backend_query(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: str,
    expected_status: str,
) -> None:
    """Kill the mutation that checks freshness only before a non-inspect query."""
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    execute_query = query_owner.execute_query

    def mutate_after_query(*args: Any, **kwargs: Any) -> JsonDict:
        result = execute_query(*args, **kwargs)
        source.write_text("def target() -> int:\n    return 2\n", encoding="utf-8")
        return result

    monkeypatch.setattr(query_owner, "execute_query", mutate_after_query)
    result = service.code_map_query(operation="query", selector="target", refresh=refresh)

    assert result.status == expected_status
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result["database_state"] == "source_changed"
    if refresh == "auto":
        assert result.job_id


def test_public_query_timeout_releases_connection_for_next_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that leaves a timed-out query connection usable by the next call."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    clock = [0.0]
    execute_query = query_owner.execute_query

    def expire_during_execution(*args: Any, **kwargs: Any) -> JsonDict:
        clock[0] = 2.0
        return execute_query(*args, **kwargs)

    monkeypatch.setattr(code_map_request, "_QUERY_DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(code_map_request.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(query_owner, "execute_query", expire_during_execution)

    with pytest.raises(LocalEvidenceQueryTimeoutError):
        service.code_map_query(
            operation="explain",
            selector="function:target",
            depth=1,
            profile="runtime",
            refresh="never",
        )

    result = service.code_map_query(
        operation="inspect",
        selector="function:target",
        refresh="never",
    )

    assert result.status == "ready"
    assert result.result["symbol"]["name"] == "target"


@pytest.mark.asyncio
async def test_cancelled_offloaded_query_interrupts_only_its_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that abandons a cancelled MCP worker before SQLite cleanup."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    execute_query = query_owner.execute_query
    started = threading.Event()

    def blocked_query(*args: Any, **kwargs: Any) -> JsonDict:
        if kwargs["operation"] != "explain":
            return execute_query(*args, **kwargs)
        connection = args[0]
        started.set()
        connection.execute(
            "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
            "SELECT value + 1 FROM spin WHERE value < 100000000) "
            "SELECT sum(value) FROM spin"
        ).fetchone()
        return execute_query(*args, **kwargs)

    monkeypatch.setattr(query_owner, "execute_query", blocked_query)
    task = asyncio.create_task(
        query_owner.run_code_map_request(
            service.code_map_query,
            operation="explain",
            selector="function:target",
            depth=1,
            profile="runtime",
            refresh="never",
        )
    )
    assert await asyncio.to_thread(started.wait, 5)
    unrelated = await asyncio.wait_for(
        asyncio.to_thread(
            service.code_map_query,
            operation="inspect",
            selector="function:target",
            refresh="never",
        ),
        timeout=5,
    )
    assert unrelated.status == "ready"
    task.cancel()
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task

    result = service.code_map_query(
        operation="inspect",
        selector="function:target",
        refresh="never",
    )

    assert result.status == "ready"
    assert result.result["symbol"]["name"] == "target"


@pytest.mark.asyncio
async def test_cancelled_enclosing_symbols_interrupts_its_owned_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that gives nested Code Map reads a detached cancellation owner."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    real_connect = cast(Any, query_owner.sqlite3.connect)
    started = threading.Event()
    interrupted = threading.Event()

    class InterruptibleConnection:
        def __init__(self, connection: Any) -> None:
            object.__setattr__(self, "connection", connection)

        def __getattr__(self, name: str) -> Any:
            return getattr(self.connection, name)

        def __setattr__(self, name: str, value: Any) -> None:
            if name == "connection":
                object.__setattr__(self, name, value)
            else:
                setattr(self.connection, name, value)

        def __enter__(self) -> InterruptibleConnection:
            self.connection.__enter__()
            return self

        def __exit__(self, *args: Any) -> Any:
            return self.connection.__exit__(*args)

        def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
            if (
                sql.startswith("SELECT * FROM nodes")
                and args == (("services/demo/graph.py", 1, 1),)
            ):
                started.set()
                return self.connection.execute(
                    "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
                    "SELECT value + 1 FROM spin WHERE value < 100000000) "
                    "SELECT sum(value) FROM spin"
                )
            return self.connection.execute(sql, *args, **kwargs)

        def interrupt(self) -> None:
            interrupted.set()
            self.connection.interrupt()

    def tracked_connect(*args: Any, **kwargs: Any) -> InterruptibleConnection:
        return InterruptibleConnection(real_connect(*args, **kwargs))

    monkeypatch.setattr(
        query_owner.sqlite3,
        "connect",
        tracked_connect,
    )
    task = asyncio.create_task(
        query_owner.run_workspace_request(
            query_owner.enclosing_symbols,
            service.current_workspace(),
            [("services/demo/graph.py", 1, 1)],
        )
    )
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task
    assert interrupted.is_set()
    monkeypatch.setattr(query_owner.sqlite3, "connect", real_connect)

    state, _fingerprint, symbols = query_owner.enclosing_symbols(
        service.current_workspace(),
        [("services/demo/graph.py", 1, 1)],
    )

    assert state == "current"
    assert symbols[0] is not None
    assert symbols[0]["name"] == "target"


def test_enclosing_symbols_suppresses_results_after_source_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    _build(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def change_source_on_final_capture(*args: Any, **kwargs: Any) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        if captures == 2:
            source.write_text("def changed() -> int:\n    return 2\n", encoding="utf-8")
        return revision(*args, **kwargs)

    monkeypatch.setattr(code_map_currentness, "source_revision", change_source_on_final_capture)

    state, _fingerprint, symbols = query_owner.enclosing_symbols(
        service.current_workspace(),
        [("services/demo/graph.py", 1, 1)],
    )

    assert captures == 2
    assert state == "stale"
    assert symbols == [None]


def test_enclosing_symbols_rejects_database_schema_tamper_after_source_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import code_map_currentness
    from contextunity.forge.workspace import code_map_query as query_owner

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> int:\n    return 1\n", encoding="utf-8")
    database = _build(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def tamper_after_initial_capture(*args: Any, **kwargs: Any) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        captured = revision(*args, **kwargs)
        if captures == 1:
            with sqlite3.connect(database) as connection:
                connection.execute("DROP VIEW edge_relations")
                connection.commit()
        return captured

    monkeypatch.setattr(code_map_currentness, "source_revision", tamper_after_initial_capture)

    state, fingerprint, symbols = query_owner.enclosing_symbols(
        service.current_workspace(),
        [("services/demo/graph.py", 1, 1)],
    )

    assert captures == 1
    assert state == "invalid"
    assert fingerprint == ""
    assert symbols == [None]


def test_ast_grep_empty_source_reports_stale_when_enrichment_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace import ast_search, code_map_currentness

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)

    def freshness_unavailable(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        raise LocalEvidenceUnavailableError()

    def empty_source_paths(*_args: object, **_kwargs: object) -> tuple[list[Path], list[str]]:
        return [], ["services"]

    monkeypatch.setattr(ast_search, "_workspace", service.current_workspace)
    monkeypatch.setattr(
        ast_search,
        "_ast_source_paths",
        empty_source_paths,
    )
    monkeypatch.setattr(code_map_currentness, "source_revision", freshness_unavailable)

    result = ast_search.ast_grep_search(pattern="$X")

    assert result.code_map_index_state == "stale"
    assert result.index_fingerprint == ""
    assert result.matches == []


@pytest.mark.asyncio
async def test_cancelled_workspace_git_child_reaps_before_capacity_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that lets a cancelled workspace Git child outlive admission."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        ForgeMcpCapacityMiddleware,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import workspace_git
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    admission = McpCapacityAdmission(CapacitySettings(runtime_dir, 1, 1, 1))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = cast(
        MiddlewareContext[mt.CallToolRequestParams],
        SimpleNamespace(message=SimpleNamespace(name="code_map_query")),
    )
    started = threading.Event()
    children: list[Any] = []
    real_popen = subprocess.Popen

    class ReapTrackedProcess:
        def __init__(self, process: Any) -> None:
            self.process = process
            self.reaped = threading.Event()

        def __getattr__(self, name: str) -> Any:
            return getattr(self.process, name)

        def wait(self, *args: Any, **kwargs: Any) -> Any:
            self.reaped.set()
            return self.process.wait(*args, **kwargs)

    def fake_popen(*_args: Any, **kwargs: Any) -> Any:
        if not children:
            process = real_popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                stdout=kwargs["stdout"],
                stderr=kwargs["stderr"],
                env=kwargs["env"],
            )
            tracked = ReapTrackedProcess(process)
            children.append(tracked)
            started.set()
            return tracked
        output = b"peer" if len(children) == 1 else b"follow-up"
        process = real_popen(
            [sys.executable, "-c", f"import sys; sys.stdout.buffer.write({output!r})"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            env=kwargs["env"],
        )
        tracked = ReapTrackedProcess(process)
        children.append(tracked)
        return tracked

    monkeypatch.setattr(workspace_git.subprocess, "Popen", fake_popen)
    workspace_git.configure_process_tracking(
        provider=lambda: (
            query_owner.register_workspace_subprocess,
            query_owner.unregister_workspace_subprocess,
        )
    )

    async def call_git(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        del context
        return cast(
            ToolResult,
            await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status"),
        )

    task = asyncio.create_task(middleware.on_call_tool(context, call_git))
    assert await asyncio.to_thread(started.wait, 5)
    peer = await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status")
    assert peer == b"peer"

    task.cancel()
    await asyncio.sleep(0)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("code_map_query")
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task

    assert children[0].reaped.is_set()
    assert children[0].poll() is not None
    lease = admission.acquire("code_map_query")
    lease.release()
    follow_up = await middleware.on_call_tool(context, call_git)
    assert follow_up == b"follow-up"


@pytest.mark.asyncio
async def test_cancelled_workspace_git_reaps_after_exited_child_rejects_kill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that skips reaping when a terminated child already exited."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        ForgeMcpCapacityMiddleware,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import workspace_git
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    admission = McpCapacityAdmission(CapacitySettings(runtime_dir, 1, 1, 1))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = cast(
        MiddlewareContext[mt.CallToolRequestParams],
        SimpleNamespace(message=SimpleNamespace(name="code_map_query")),
    )
    started = threading.Event()
    terminated = threading.Event()
    reaped = threading.Event()

    class ExitedChild:
        args = ["git"]
        stdout = object()
        stderr = None

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            terminated.set()

        def kill(self) -> None:
            assert terminated.is_set()
            raise ProcessLookupError()

        def wait(self) -> int:
            reaped.set()
            return 0

    class InterruptedSelector:
        def register(self, _stream: object, _events: int) -> None:
            return None

        def get_map(self) -> dict[int, object]:
            return {1: object()}

        def select(self, _timeout: float) -> list[object]:
            assert terminated.wait(timeout=5)
            raise RuntimeError("child exited after request cancellation")

        def close(self) -> None:
            return None

    child = ExitedChild()

    def fake_popen(*_args: Any, **_kwargs: Any) -> ExitedChild:
        started.set()
        return child

    monkeypatch.setattr(workspace_git.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(workspace_git.selectors, "DefaultSelector", InterruptedSelector)
    workspace_git.configure_process_tracking(
        provider=lambda: (
            query_owner.register_workspace_subprocess,
            query_owner.unregister_workspace_subprocess,
        )
    )

    async def call_git(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        del context
        return cast(
            ToolResult,
            await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status"),
        )

    task = asyncio.create_task(middleware.on_call_tool(context, call_git))
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()
    await asyncio.sleep(0)
    with pytest.raises(ForgeMcpCapacityError):
        admission.acquire("code_map_query")
    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task

    assert reaped.is_set()
    lease = admission.acquire("code_map_query")
    lease.release()


@pytest.mark.asyncio
@pytest.mark.parametrize("spawn_error", [BlockingIOError("busy"), OSError("unavailable")])
async def test_workspace_git_spawn_oserror_is_typed_and_releases_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spawn_error: OSError,
) -> None:
    """Kill the mutation that leaks raw spawn errors or request ownership callbacks."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityMiddleware,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import workspace_git
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    admission = McpCapacityAdmission(CapacitySettings(runtime_dir, 1, 1, 1))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = cast(
        MiddlewareContext[mt.CallToolRequestParams],
        SimpleNamespace(message=SimpleNamespace(name="code_map_query")),
    )
    callbacks: list[str] = []

    def fail_spawn(*_args: Any, **_kwargs: Any) -> Any:
        raise spawn_error

    def record_register(_process: object) -> None:
        callbacks.append("register")

    def record_unregister(_process: object) -> None:
        callbacks.append("unregister")

    monkeypatch.setattr(workspace_git.subprocess, "Popen", fail_spawn)
    monkeypatch.setattr(
        query_owner,
        "register_workspace_subprocess",
        record_register,
    )
    monkeypatch.setattr(
        query_owner,
        "unregister_workspace_subprocess",
        record_unregister,
    )
    workspace_git.configure_process_tracking(
        provider=lambda: (
            query_owner.register_workspace_subprocess,
            query_owner.unregister_workspace_subprocess,
        )
    )

    async def call_git(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        del context
        return cast(
            ToolResult,
            await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status"),
        )

    with pytest.raises(LocalEvidenceUnavailableError):
        await middleware.on_call_tool(context, call_git)

    assert callbacks == []
    lease = admission.acquire("code_map_query")
    lease.release()


def test_public_inspect_rejects_same_size_write_after_descriptor_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that compares pathname identity without timestamp fields."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    original = "def target() -> int:\n    return 1\n"
    replacement = "def target() -> int:\n    return 2\n"
    assert len(original) == len(replacement)
    source.write_text(original, encoding="utf-8")
    _build(service)
    real_open = Path.open

    class WriteAfterCapture:
        def __init__(self, handle: Any) -> None:
            self.handle = handle

        def __enter__(self) -> WriteAfterCapture:
            self.handle.__enter__()
            return self

        def __exit__(self, *args: Any) -> Any:
            result = self.handle.__exit__(*args)
            source.write_text(replacement, encoding="utf-8")
            return result

        def fileno(self) -> int:
            return self.handle.fileno()

        def read(self, size: int = -1) -> bytes:
            return self.handle.read(size)

    def racing_open(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        handle = real_open(path, mode, *args, **kwargs)
        return WriteAfterCapture(handle) if path == source and mode == "rb" else handle

    monkeypatch.setattr(Path, "open", racing_open)
    result = service.code_map_query(
        operation="inspect", selector="function:target", refresh="never"
    )

    assert result.status == "stale"
    assert result.result_available is False
    assert result.result["source"] is None
    assert result.result["source_status"] == "source_changed"
    assert result.result["refresh_required"] is True


@pytest.mark.parametrize("error_type", (OSError, LocalEvidenceUnavailableError))
def test_public_query_reports_initial_freshness_capture_unavailable_without_enqueuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """Kill the mutation that enqueues a refresh after a failed revision capture."""
    from contextunity.forge.workspace import code_map_currentness

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)

    def freshness_unavailable(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        raise error_type()

    def unexpected_enqueue(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("unversioned refresh must not enqueue")

    monkeypatch.setattr(
        code_map_currentness,
        "source_revision",
        freshness_unavailable,
    )
    monkeypatch.setattr(
        code_map_service,
        "_enqueue_code_map_refresh",
        unexpected_enqueue,
    )

    result = service.code_map_query(operation="query", selector="target", refresh="auto")

    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result["freshness_status"] == "unavailable"
    assert result.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"


@pytest.mark.parametrize("error_type", (OSError, LocalEvidenceUnavailableError))
def test_public_query_reports_post_query_freshness_capture_unavailable_without_enqueuing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    """The final source revision cannot leak a graph result or enqueue unversioned work."""
    from contextunity.forge.workspace import code_map_currentness

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    revision = code_map_currentness.source_revision
    captures = 0

    def fail_second_capture(*args: Any, **kwargs: Any) -> tuple[str, str]:
        nonlocal captures
        captures += 1
        if captures == 2:
            raise error_type()
        return revision(*args, **kwargs)

    def unexpected_enqueue(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("unversioned refresh must not enqueue")

    monkeypatch.setattr(code_map_currentness, "source_revision", fail_second_capture)
    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", unexpected_enqueue)

    result = service.code_map_query(operation="query", selector="target", refresh="auto")

    assert captures == 2
    assert result.status == "stale"
    assert result.index_state == "stale"
    assert result.result_available is False
    assert result.result == {
        "status": "stale",
        "database_state": "stale",
        "freshness_status": "unavailable",
        "refresh_required": True,
    }
    assert result.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"


def test_snapshot_store_rejects_active_instance_drift_but_keeps_orphan_snapshot_readable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that applies active-worktree fencing to admitted orphan evidence."""
    from contextunity.forge.workspace import snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    def replaced_workspace(_workspace: object) -> bool:
        return False

    monkeypatch.setattr(snapshot_diff, "workspace_instance_is_current", replaced_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="workspace was replaced"):
        snapshot_diff.snapshot_store(workspace, require_current=True)

    assert snapshot_diff.snapshot_store(workspace, require_current=False)[0] is True


def test_snapshot_store_rejects_active_instance_drift_after_descriptor_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that checks active workspace identity only before opening SQLite."""
    from contextunity.forge.workspace import snapshot_compare, snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    current = [True]
    required_metadata = snapshot_compare.required_metadata

    def drift_after_descriptor_read(*args: Any, **kwargs: Any) -> Any:
        result = required_metadata(*args, **kwargs)
        current[0] = False
        return result

    def workspace_is_current(_workspace: object) -> bool:
        return current[0]

    monkeypatch.setattr(
        snapshot_diff,
        "workspace_instance_is_current",
        workspace_is_current,
    )
    monkeypatch.setattr(snapshot_compare, "required_metadata", drift_after_descriptor_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="workspace was replaced"):
        snapshot_diff.snapshot_store(workspace, require_current=True)


def test_snapshot_store_rejects_atomic_database_replacement_after_descriptor_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that closes the cache directory before final inode validation."""
    from contextunity.forge.workspace import snapshot_compare, snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    replacement = database.with_name("replacement.sqlite")
    with sqlite3.connect(replacement) as connection:
        connection.execute("CREATE TABLE replacement(value TEXT)")
    required_metadata = snapshot_compare.required_metadata

    def replace_after_descriptor_read(*args: Any, **kwargs: Any) -> Any:
        result = required_metadata(*args, **kwargs)
        replacement.replace(database)
        return result

    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_after_descriptor_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="was replaced during read"):
        snapshot_diff.snapshot_store(service.current_workspace())


def test_public_worktree_diff_rejects_cache_directory_replacement_after_manifest_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that validates a manifest from a replacement cache directory."""
    from contextunity.forge.workspace import snapshot_compare

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    replacement = tmp_path / "replacement-cache"
    displaced = tmp_path / "displaced-cache"
    replacement.mkdir()
    replaced = [False]
    required_metadata = snapshot_compare.required_metadata

    def replace_cache_after_manifest(*args: Any, **kwargs: Any) -> Any:
        result = required_metadata(*args, **kwargs)
        workspace.cache_dir.replace(displaced)
        replacement.replace(workspace.cache_dir)
        replaced[0] = True
        return result

    base_id, other_id = "0" * 24, "1" * 24
    records = (
        SimpleNamespace(workspace_id=base_id, state="active"),
        SimpleNamespace(workspace_id=other_id, state="active"),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_compare, "required_metadata", replace_cache_after_manifest)

    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="cache directory was replaced"):
            service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)
    finally:
        if replaced[0]:
            workspace.cache_dir.replace(replacement)
            displaced.replace(workspace.cache_dir)


def test_public_worktree_diff_rejects_cache_directory_replacement_before_manifest_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that validates a cloned replacement cache after opening the old one."""
    from contextunity.forge.workspace import snapshot_reader

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    replacement = tmp_path / "replacement-cache"
    displaced = tmp_path / "displaced-cache"
    shutil.copytree(workspace.cache_dir, replacement)
    replaced = [False]
    manifest = snapshot_reader.workspace_manifest

    def replace_before_manifest(candidate: Any) -> Any:
        if not replaced[0]:
            workspace.cache_dir.replace(displaced)
            replacement.replace(workspace.cache_dir)
            replaced[0] = True
        return manifest(candidate)

    base_id, other_id = "0" * 24, "1" * 24
    records = (
        SimpleNamespace(workspace_id=base_id, state="active"),
        SimpleNamespace(workspace_id=other_id, state="active"),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_reader, "workspace_manifest", replace_before_manifest)

    try:
        with pytest.raises(
            LocalEvidenceUnavailableError,
            match="cache directory was replaced before database read",
        ):
            service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)
    finally:
        if replaced[0]:
            workspace.cache_dir.replace(replacement)
            displaced.replace(workspace.cache_dir)


def test_public_worktree_list_rejects_atomic_manifest_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that accepts a replacement manifest in the same cache directory."""
    from contextunity.forge.workspace import snapshot_reader

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    manifest_path = workspace.cache_dir / "workspace-manifest.json"
    replacement = tmp_path / "replacement-manifest"
    displaced = tmp_path / "displaced-manifest"
    shutil.copy2(manifest_path, replacement)
    replaced = [False]
    manifest = snapshot_reader.workspace_manifest

    def replace_after_manifest_capture(candidate: Any) -> Any:
        manifest_path.replace(displaced)
        replacement.replace(manifest_path)
        replaced[0] = True
        return manifest(candidate)

    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="active",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_reader, "workspace_manifest", replace_after_manifest_capture)

    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="manifest was replaced"):
            service.worktree(action="list")
    finally:
        if replaced[0]:
            manifest_path.replace(replacement)
            displaced.replace(manifest_path)


def test_public_worktree_list_rejects_valid_format_forged_corpus_hash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that treats corpus_hash as metadata outside the publication commitment."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value=? WHERE key='corpus_hash'", ("0" * 64,))
        connection.commit()
    workspace = service.current_workspace()
    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="active",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="list")


def test_public_worktree_diff_rejects_valid_format_forged_worktree_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that leaves worktree_fingerprint outside the publication commitment."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='worktree_fingerprint'", ("f" * 64,)
        )
        connection.commit()
    base = service.current_workspace()
    other = replace(base)
    base_id, other_id = "0" * 24, "1" * 24
    records = (
        SimpleNamespace(workspace_id=base_id, state="active"),
        SimpleNamespace(workspace_id=other_id, state="active"),
    )
    workspaces = {base_id: base, other_id: other}

    def load_workspace(_cache_root: object, workspace_id: str) -> Any:
        return workspaces[workspace_id]

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)


def test_public_worktree_list_rejects_orphan_database_replacement_before_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that skips final database identity validation for orphan snapshots."""
    from contextunity.forge.workspace import snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    replacement = tmp_path / "replacement.sqlite"
    shutil.copy2(database, replacement)
    workspace = service.current_workspace()
    read_snapshot = snapshot_diff.read_snapshot

    def replace_after_read(candidate: object, **kwargs: Any) -> Any:
        result = read_snapshot(candidate, **kwargs)
        replacement.replace(database)
        return result

    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="orphaned",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_diff, "read_snapshot", replace_after_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="storage identity changed"):
        service.worktree(action="list")


def test_public_worktree_diff_rechecks_base_database_after_other_snapshot_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that omits base database identity checks after the other snapshot."""
    from contextunity.forge.workspace import snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    base = service.current_workspace()
    other_cache = tmp_path / "other-cache"
    shutil.copytree(base.cache_dir, other_cache)
    other = replace(base, cache_dir=other_cache)
    replacement = tmp_path / "replacement.sqlite"
    shutil.copy2(database, replacement)
    read_snapshot = snapshot_diff.read_snapshot

    def replace_base_after_other_read(candidate: object, **kwargs: Any) -> Any:
        result = read_snapshot(candidate, **kwargs)
        if candidate is other:
            replacement.replace(database)
        return result

    base_id, other_id = "0" * 24, "1" * 24
    records = (
        SimpleNamespace(workspace_id=base_id, state="active"),
        SimpleNamespace(workspace_id=other_id, state="active"),
    )
    workspaces = {base_id: base, other_id: other}

    def load_workspace(_cache_root: object, workspace_id: str) -> Any:
        return workspaces[workspace_id]

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_diff, "read_snapshot", replace_base_after_other_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="storage identity changed"):
        service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)


def test_public_worktree_list_rejects_node_search_projection_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that omits node_search from immutable publication validation."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO node_search(node_search) VALUES('delete-all')")
        connection.commit()
    workspace = service.current_workspace()
    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="active",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="list")


@pytest.mark.parametrize("action", ("list", "diff"))
def test_public_worktree_rejects_payload_blob_mutation(
    action: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject a descriptor-read snapshot when only persisted payload bytes drift."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM metadata"))
        payload_row = connection.execute(
            "SELECT rowid, payload FROM file_extractions ORDER BY path LIMIT 1"
        ).fetchone()
        assert payload_row is not None
        rowid, payload = payload_row
        assert isinstance(rowid, int) and isinstance(payload, bytes) and payload
        connection.execute(
            "UPDATE file_extractions SET payload = ? WHERE rowid = ?",
            (bytes([payload[0] ^ 1]) + payload[1:], rowid),
        )
        connection.commit()
        assert dict(connection.execute("SELECT key, value FROM metadata")) == metadata
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)
    workspace = service.current_workspace()
    base_id, other_id = "0" * 24, "1" * 24

    def load_workspace(_cache_root: object, _workspace_id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id=base_id,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
            SimpleNamespace(
                workspace_id=other_id,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        if action == "list":
            service.worktree(action="list")
        else:
            service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)


@pytest.mark.parametrize("mutation", ("payload_identity", "classification", "payload_version"))
def test_public_worktree_rejects_correlated_malformed_payload_metadata(
    mutation: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Commitment recomputation cannot admit a malformed extraction row."""
    from contextunity.forge.workspace.code_map import index_inventory

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM metadata"))
        row = connection.execute(
            "SELECT path, payload FROM file_extractions ORDER BY path LIMIT 1"
        ).fetchone()
        assert row is not None
        path, payload = str(row[0]), bytes(row[1])
        parsed = json.loads(payload)
        if mutation == "payload_identity":
            parsed["path"] = "services/demo/forged.py"
        elif mutation == "classification":
            parsed["is_test"] = True
            for node in parsed["nodes"]:
                node["is_test"] = True
        else:
            connection.execute(
                "UPDATE file_extractions SET payload_version = 'forged' WHERE path = ?", (path,)
            )
        mutated = json.dumps(
            parsed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
        digest = hashlib.sha256(mutated).hexdigest()
        connection.execute(
            "UPDATE file_extractions SET payload = ?, payload_bytes = ?, payload_digest = ?, "
            "canonical_bytes = ?, canonical_digest = ? WHERE path = ?",
            (mutated, len(mutated), digest, len(mutated), digest, path),
        )

        forged = hashlib.sha256()
        counts: dict[str, int] = {}
        for name, statement in (
            ("files", "SELECT path, digest, language, is_test, generated FROM files ORDER BY path"),
            (
                "file_extractions",
                "SELECT path, source_digest, language, extraction_version, schema_version, "
                "tool_version, payload_format, payload_version, payload_digest, payload_bytes, "
                "canonical_digest, canonical_bytes FROM file_extractions ORDER BY path",
            ),
        ):
            count = 0
            forged.update(name.encode() + b"\0")
            for item in connection.execute(statement):
                count += 1
                forged.update(json.dumps(tuple(item), separators=(",", ":")).encode() + b"\0")
            counts[name] = count
        forged_inventory = cast(Any, {"counts": counts, "digest": forged.hexdigest()})
        semantic = index_inventory.persisted_semantic_inventory(connection)
        search = index_inventory.search_projection_inventory(connection)
        commitment = index_inventory.publication_commitment(
            str(metadata["corpus_hash"]),
            str(metadata["worktree_fingerprint"]),
            semantic,
            forged_inventory,
            search,
        )
        connection.executemany(
            "UPDATE metadata SET value = ? WHERE key = ?",
            (
                (
                    str(forged_inventory["digest"]),
                    index_inventory.FILE_EXTRACTION_INVENTORY_DIGEST_METADATA_KEY,
                ),
                (
                    json.dumps(counts, sort_keys=True, separators=(",", ":")),
                    index_inventory.FILE_EXTRACTION_INVENTORY_COUNTS_METADATA_KEY,
                ),
                (commitment, index_inventory.PUBLICATION_COMMITMENT_METADATA_KEY),
            ),
        )
        connection.commit()
        assert connection.execute("PRAGMA quick_check").fetchone() == ("ok",)

    workspace = service.current_workspace()
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id="0" * 24,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", lambda *_args: workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="list")


def test_public_worktree_projects_jobs_store_without_a_code_map_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    workspace = service.current_workspace()
    jobs = workspace.cache_dir / "forge-jobs.sqlite3"
    jobs.write_bytes(b"jobs")
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id="0" * 24,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", lambda *_args: workspace)

    entry = service.worktree(action="list").worktrees[0]

    assert entry.jobs_store_present is True
    assert entry.code_map.present is False


def test_public_worktree_list_reads_reforged_fts_commitment_without_reconstruction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read the committed persisted FTS projection without reconstructing semantic state."""
    from contextunity.forge.workspace.code_map import index_builder

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO node_search(node_search) VALUES('delete-all')")
        values = dict(connection.execute("SELECT key, value FROM metadata"))
        search_inventory = index_builder.search_projection_inventory(connection)
        semantic_inventory = index_builder.persisted_semantic_inventory(connection)
        file_inventory = index_builder.file_extraction_inventory(connection)
        publication = index_builder.publication_commitment(
            str(values["corpus_hash"]),
            str(values["worktree_fingerprint"]),
            semantic_inventory,
            file_inventory,
            search_inventory,
        )
        connection.execute(
            "UPDATE metadata SET value=? WHERE key=?",
            (
                str(search_inventory["digest"]),
                index_builder.SEARCH_PROJECTION_DIGEST_METADATA_KEY,
            ),
        )
        connection.execute(
            "UPDATE metadata SET value=? WHERE key=?",
            (
                str(search_inventory["count"]),
                index_builder.SEARCH_PROJECTION_COUNT_METADATA_KEY,
            ),
        )
        connection.execute(
            "UPDATE metadata SET value=? WHERE key=?",
            (publication, index_builder.PUBLICATION_COMMITMENT_METADATA_KEY),
        )
        connection.commit()
        assert index_builder.persisted_inventory_metadata_valid(connection)
    workspace = service.current_workspace()
    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="active",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    assert service.worktree(action="list").worktrees[0].code_map.present is True


@pytest.mark.parametrize(
    "statement",
    (
        "DELETE FROM node_search_data",
        "DELETE FROM node_search_idx",
        "UPDATE node_search_config SET v='4' WHERE k='version'",
    ),
)
def test_public_worktree_list_rejects_fts_shadow_projection_mutation(
    statement: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover the FTS shadow data, index, and configuration projection boundaries."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute(statement)
        connection.commit()
    workspace = service.current_workspace()
    workspace_id = "0" * 24
    records = (
        SimpleNamespace(
            workspace_id=workspace_id,
            state="active",
            cache_dir=workspace.cache_dir,
            root=workspace.root,
        ),
    )

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="list")


def test_public_worktree_diff_rechecks_base_after_other_snapshot_read(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that returns a composed diff after its base identity drifted."""
    from contextunity.forge.workspace import snapshot_diff

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    base = service.current_workspace()
    other = replace(base)
    base_current = [True]
    read_snapshot = snapshot_diff.read_snapshot

    def workspace_is_current(candidate: object) -> bool:
        return candidate is not base or base_current[0]

    def drift_base_after_other_read(candidate: object, **kwargs: Any) -> Any:
        result = read_snapshot(candidate, **kwargs)
        if candidate is other:
            base_current[0] = False
        return result

    base_id, other_id = "0" * 24, "1" * 24
    records = (
        SimpleNamespace(workspace_id=base_id, state="active"),
        SimpleNamespace(workspace_id=other_id, state="active"),
    )
    workspaces = {base_id: base, other_id: other}

    def load_workspace(_cache_root: object, workspace_id: str) -> Any:
        return workspaces[workspace_id]

    monkeypatch.setattr(worktree_service, "_discovered_worktrees", lambda: records)
    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(snapshot_diff, "workspace_instance_is_current", workspace_is_current)
    monkeypatch.setattr(snapshot_diff, "read_snapshot", drift_base_after_other_read)

    with pytest.raises(LocalEvidenceUnavailableError, match="workspace was replaced"):
        service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)


def test_public_worktree_list_uses_persisted_snapshot_without_git_or_source_reads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Active and orphan list projections remain persisted-snapshot reads after source drift."""
    from contextunity.forge.workspace import snapshot_diff
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    source.write_text("def target() -> None:\n    return None\n", encoding="utf-8")
    workspace = service.current_workspace()
    workspace_id = "0" * 24

    def load_workspace(_cache_root: object, _id: str) -> Any:
        return workspace

    def forbid_live_fingerprint(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("snapshot list must not invoke Git or source freshness")

    def forbid_live_source_read(_path: Path) -> bytes:
        raise AssertionError("snapshot list must not read live source files")

    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(
        snapshot_diff,
        "worktree_fingerprint",
        forbid_live_fingerprint,
        raising=False,
    )
    monkeypatch.setattr(Path, "read_bytes", forbid_live_source_read)
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id=workspace_id,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )

    assert service.worktree(action="list").worktrees[0].code_map.present is True

    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id=workspace_id,
                state="orphaned",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )
    assert service.worktree(action="list").worktrees[0].code_map.present is True


def test_public_worktree_diff_uses_persisted_snapshots_without_git_or_source_reads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A stale active source does not alter descriptor-bound persisted diff admission."""
    from contextunity.forge.workspace import snapshot_diff
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    base = service.current_workspace()
    other = replace(base)
    source.write_text("def target() -> None:\n    return None\n", encoding="utf-8")
    base_id, other_id = "0" * 24, "1" * 24
    workspaces = {base_id: base, other_id: other}

    def load_workspace(_cache_root: object, workspace_id: str) -> Any:
        return workspaces[workspace_id]

    def forbid_live_fingerprint(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("snapshot diff must not invoke Git or source freshness")

    def forbid_live_source_read(_path: Path) -> bytes:
        raise AssertionError("snapshot diff must not read live source files")

    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)
    monkeypatch.setattr(
        snapshot_diff,
        "worktree_fingerprint",
        forbid_live_fingerprint,
        raising=False,
    )
    monkeypatch.setattr(Path, "read_bytes", forbid_live_source_read)
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(workspace_id=base_id, state="active"),
            SimpleNamespace(workspace_id=other_id, state="active"),
        ),
    )

    response = service.worktree(action="diff", workspace_id=base_id, other_workspace_id=other_id)
    assert response.files.changed_count == 0


def test_public_worktree_list_uses_persisted_inventory_without_reconstruction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill snapshot validation that relinks or rebuilds an in-memory Code Map."""
    from contextunity.forge.workspace import snapshot_compare

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()

    def fail_reconstruction(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("snapshot validation must not reconstruct semantic state")

    monkeypatch.setattr(snapshot_compare, "link", fail_reconstruction, raising=False)
    monkeypatch.setattr(snapshot_compare, "insert_facts", fail_reconstruction, raising=False)
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id="0" * 24,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )
    def load_workspace(_cache_root: object, _workspace_id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    assert service.worktree(action="list").worktrees[0].code_map.present is True


@pytest.mark.parametrize(
    "statement",
    (
        "CREATE TABLE unexpected_snapshot_object(value TEXT)",
        "DROP TABLE node_search",
    ),
)
def test_public_worktree_list_rejects_unknown_or_missing_snapshot_schema_object(
    statement: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill schema inventory checks that accept extra or missing FTS SQLite objects."""
    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    database = _build(service)
    with sqlite3.connect(database) as connection:
        connection.execute(statement)
        connection.commit()
    workspace = service.current_workspace()
    monkeypatch.setattr(
        worktree_service,
        "_discovered_worktrees",
        lambda: (
            SimpleNamespace(
                workspace_id="0" * 24,
                state="active",
                cache_dir=workspace.cache_dir,
                root=workspace.root,
            ),
        ),
    )
    def load_workspace(_cache_root: object, _workspace_id: str) -> Any:
        return workspace

    monkeypatch.setattr(worktree_service, "workspace_from_manifest", load_workspace)

    with pytest.raises(LocalEvidenceUnavailableError, match="snapshot is invalid"):
        service.worktree(action="list")


def test_snapshot_diff_identity_and_response_bounds_are_deterministic() -> None:
    """Kill count-only diff limits that emit oversized identities or serialized payloads."""
    from contextunity.forge.workspace.code_map.index_inventory import INDEX_VERSION
    from contextunity.forge.workspace.snapshot_compare import (
        MAX_SNAPSHOT_DIFF_RESPONSE_BYTES,
        MAX_SNAPSHOT_IDENTITY_BYTES,
        compare_snapshot_contents,
    )
    from contextunity.forge.workspace.snapshot_reader import ManifestBinding, Snapshot
    from contextunity.forge.workspace.worktree_contracts import SnapshotFingerprint

    fingerprint = SnapshotFingerprint(
        workspace_id="0" * 24,
        corpus_hash="a" * 64,
        index_version=INDEX_VERSION,
    )

    def snapshot(nodes: frozenset[str]) -> Snapshot:
        return Snapshot(
            workspace=cast(Any, None),
            cache_identity=(1, 1),
            manifest=ManifestBinding(identity=(1, 1), encoded=b""),
            database_identity=(1, 1),
            fingerprint=fingerprint,
            files={},
            nodes=nodes,
            edges=frozenset(),
        )

    base = snapshot(frozenset())
    identities = frozenset(f"node-{index:03d}-{'x' * 1_000}" for index in range(100))
    response = compare_snapshot_contents(base, snapshot(identities), limit=100)

    assert response.nodes.added_count == 100
    assert len(response.nodes.added) < response.nodes.added_count
    assert response.truncated is True
    assert len(response.model_dump_json().encode("utf-8")) <= MAX_SNAPSHOT_DIFF_RESPONSE_BYTES
    with pytest.raises(LocalEvidenceUnavailableError, match="identity exceeds"):
        compare_snapshot_contents(
            base,
            snapshot(frozenset({"x" * (MAX_SNAPSHOT_IDENTITY_BYTES + 1)})),
            limit=1,
        )


def test_code_map_modules_do_not_import_snapshot_owners() -> None:
    """Kill reverse Code Map-to-snapshot imports that would reintroduce an owner cycle."""
    from contextunity.forge.workspace.code_map import index_inventory

    for path in Path(index_inventory.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                names = {alias.name for alias in node.names}
                assert not (
                    (node.module or "").startswith("contextunity.forge.workspace.snapshot")
                    or (
                        (node.module or "") == "contextunity.forge.workspace"
                        and {"snapshot_reader", "snapshot_compare", "snapshot_diff"} & names
                    )
                ), path


@pytest.mark.asyncio
async def test_cancelled_snapshot_diff_releases_descriptor_resources_for_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill the mutation that omits the request deadline from snapshot identity reads."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import snapshot_compare, snapshot_diff
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    root = tmp_path / "workspace"
    root.mkdir()
    service = _prepare_public_service(root, monkeypatch)
    source = root / "services/demo/graph.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    _build(service)
    workspace = service.current_workspace()
    started = threading.Event()
    read_items = cast(Callable[..., object], getattr(snapshot_compare, "_read_snapshot_items"))

    def blocked_snapshot_items(
        connection: sqlite3.Connection, *, check: Any = None
    ) -> Any:
        started.set()
        while not query_owner.workspace_request_cancelled():
            threading.Event().wait(0.01)
        assert check is not None
        check()
        return read_items(connection, check=check)

    monkeypatch.setattr(
        snapshot_compare,
        "_read_snapshot_items",
        blocked_snapshot_items,
    )
    task = asyncio.create_task(
        query_owner.run_workspace_request(
            snapshot_diff.compare_snapshots,
            workspace,
            workspace,
            limit=20,
            base_require_current=True,
            other_require_current=True,
            check=query_owner.require_workspace_request_remaining,
        )
    )
    assert await asyncio.to_thread(started.wait, 5)
    task.cancel()

    with pytest.raises(LocalEvidenceQueryTimeoutError):
        await task

    monkeypatch.setattr(
        snapshot_compare,
        "_read_snapshot_items",
        read_items,
    )
    assert snapshot_diff.snapshot_store(workspace, require_current=True)[0] is True
