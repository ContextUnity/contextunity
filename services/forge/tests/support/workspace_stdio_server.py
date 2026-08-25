"""Disposable production stdio server for Code Map publication tests."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from functools import wraps
from pathlib import Path

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace.code_map.index_types import JsonObject

_selector_barrier_local = threading.local()


def _install_selector_barrier() -> None:
    """Hold each test request at real selector resolution until every read overlaps."""
    ready_dir = os.environ.get("CU_TEST_SELECTOR_READY_DIR")
    if ready_dir is None:
        return
    expected = int(os.environ["CU_TEST_SELECTOR_CALLS"])
    deadline = time.monotonic() + float(os.environ.get("CU_TEST_SELECTOR_TIMEOUT", "10"))
    from contextunity.forge.workspace.code_map import index_query_selectors

    original = index_query_selectors.resolve_one

    def barrier(
        connection: sqlite3.Connection, selector: str, *, candidate_limit: int = 16
    ) -> tuple[JsonObject, set[str]]:
        if not getattr(_selector_barrier_local, "entered", False):
            _selector_barrier_local.entered = True
            marker = Path(ready_dir) / f"{os.getpid()}-{threading.get_ident()}"
            Path(ready_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                marker.touch(exist_ok=False)
            except FileExistsError as error:
                raise RuntimeError("selector barrier marker was reused") from error
            while True:
                markers = list(Path(ready_dir).iterdir())
                if len(markers) == expected:
                    break
                if len(markers) > expected:
                    raise RuntimeError("selector barrier observed duplicate request resolution")
                if time.monotonic() >= deadline:
                    raise TimeoutError("selector barrier did not observe all MCP calls")
                time.sleep(0.01)
        return original(connection, selector, candidate_limit=candidate_limit)

    index_query_selectors.resolve_one = barrier


def _install_query_timeout() -> None:
    """Force one real SQLite explain traversal to exceed the public request budget."""
    timeout = os.environ.get("CU_TEST_CODE_MAP_TIMEOUT_SECONDS")
    if timeout is None:
        return
    from contextunity.forge.workspace import code_map_request
    from contextunity.forge.workspace.code_map import index_query_impact

    setattr(code_map_request, "_QUERY_DEADLINE_SECONDS", float(timeout))
    original = index_query_impact.explain

    def slow_explain(
        connection: sqlite3.Connection,
        selector: str,
        *,
        depth: int = 2,
        limit: int = 80,
        profile: str = "runtime",
    ) -> JsonObject:
        connection.execute(
            "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
            "SELECT value + 1 FROM spin WHERE value < 100000000) "
            "SELECT sum(value) FROM spin"
        ).fetchone()
        return original(connection, selector, depth=depth, limit=limit, profile=profile)

    index_query_impact.explain = slow_explain


def _install_protocol_cancellation_barrier() -> None:
    """Expose real protocol cancellation only after the owned SQLite query has started."""
    ready_path = os.environ.get("CU_TEST_CODE_MAP_CANCEL_READY_PATH")
    if ready_path is None:
        return
    interrupted_path = Path(os.environ["CU_TEST_CODE_MAP_CANCEL_INTERRUPTED_PATH"])
    release_path = Path(os.environ["CU_TEST_CODE_MAP_CANCEL_RELEASE_PATH"])
    completed_path = Path(os.environ["CU_TEST_CODE_MAP_CANCEL_COMPLETED_PATH"])
    from mcp.server.lowlevel.server import request_ctx

    from contextunity.forge.workspace.code_map import index_query_impact

    original = index_query_impact.explain

    def cancelled_explain(
        connection: sqlite3.Connection,
        selector: str,
        *,
        depth: int = 2,
        limit: int = 80,
        profile: str = "runtime",
    ) -> JsonObject:
        request_id = request_ctx.get().request_id
        Path(ready_path).write_text(str(request_id), encoding="utf-8")
        try:
            connection.execute(
                "WITH RECURSIVE spin(value) AS (SELECT 1 UNION ALL "
                "SELECT value + 1 FROM spin WHERE value < 100000000) "
                "SELECT sum(value) FROM spin"
            ).fetchone()
        except sqlite3.OperationalError:
            interrupted_path.write_text("interrupted", encoding="utf-8")
            deadline = time.monotonic() + 5
            while not release_path.exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError("test did not release cancelled Code Map worker")
                time.sleep(0.01)
            completed_path.write_text("completed", encoding="utf-8")
            raise
        return original(connection, selector, depth=depth, limit=limit, profile=profile)

    index_query_impact.explain = cancelled_explain


def _install_heavy_workspace_cancellation_barrier() -> None:
    """Block one real heavy tool until its request owner observes protocol cancellation."""
    tool_name = os.environ.get("CU_TEST_HEAVY_CANCEL_TOOL")
    if tool_name is None:
        return
    ready_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_READY_PATH"])
    interrupted_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_INTERRUPTED_PATH"])
    release_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_RELEASE_PATH"])
    completed_path = Path(os.environ["CU_TEST_HEAVY_CANCEL_COMPLETED_PATH"])
    from mcp.server.lowlevel.server import request_ctx

    from contextunity.forge.workspace import service
    from contextunity.forge.workspace.code_map_query import (
        register_workspace_subprocess,
        unregister_workspace_subprocess,
        workspace_request_cancelled,
    )

    if os.environ.get("CU_TEST_PREFLIGHT_GIT_CANCEL") == "1":
        from contextunity.forge.workspace import code_map_verification
        from contextunity.forge.workspace.code_map_request import QueryRequest
        from contextunity.forge.workspace.identity import LocalWorkspace

        original_verify = code_map_verification.verify
        original_popen = subprocess.Popen
        preflight_blocked = False

        def blocked_git_child() -> None:
            process = original_popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            register_workspace_subprocess(process)
            ready_path.write_text(str(request_ctx.get().request_id), encoding="utf-8")
            try:
                process.wait()
                interrupted_path.write_text("reaped", encoding="utf-8")
            finally:
                unregister_workspace_subprocess(process)

        async def blocked_verify(
            workspace: LocalWorkspace,
            *,
            check: Callable[[], None] | None = None,
            request: QueryRequest | None = None,
        ) -> object:
            nonlocal preflight_blocked
            if not preflight_blocked:
                preflight_blocked = True
                await asyncio.to_thread(blocked_git_child)
            return await original_verify(workspace, check=check, request=request)

        code_map_verification.verify = blocked_verify
        return

    if tool_name == "ast_grep_search":
        from contextunity.forge.workspace import ast_search

        def blocked_ast_grep(
            _command: list[str],
            *,
            cwd: Path,
            timeout_seconds: int,
            check: Callable[[], None] | None = None,
        ) -> tuple[bytes, bytes]:
            assert check is not None
            check()
            del timeout_seconds
            process = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(60)"],
                cwd=str(cwd),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            register_workspace_subprocess(process)
            ready_path.write_text(str(request_ctx.get().request_id), encoding="utf-8")
            try:
                process.wait()
                interrupted_path.write_text("interrupted", encoding="utf-8")
                deadline = time.monotonic() + 5
                while not release_path.exists():
                    if time.monotonic() >= deadline:
                        raise TimeoutError("test did not release cancelled ast-grep worker")
                    time.sleep(0.01)
                completed_path.write_text("completed", encoding="utf-8")
                return b"", b""
            finally:
                unregister_workspace_subprocess(process)

        setattr(ast_search, "_run_ast_grep", blocked_ast_grep)
        return

    original = getattr(service, tool_name)

    @wraps(original)
    def blocked(*args: object, **kwargs: object) -> None:
        del args, kwargs
        ready_path.write_text(str(request_ctx.get().request_id), encoding="utf-8")
        deadline = time.monotonic() + 5
        while not workspace_request_cancelled():
            if time.monotonic() >= deadline:
                raise TimeoutError("test did not cancel heavy workspace request")
            time.sleep(0.01)
        interrupted_path.write_text("interrupted", encoding="utf-8")
        while not release_path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("test did not release cancelled heavy workspace worker")
            time.sleep(0.01)
        completed_path.write_text("completed", encoding="utf-8")

    setattr(service, tool_name, blocked)


def _configure() -> None:
    config = ForgeConfig(
        monorepo_root=os.environ["MONOREPO_ROOT"],
        workspace_root=os.environ["FORGE_WORKSPACE_ROOT"],
        local_evidence_cache_root=os.environ["FORGE_WORKSPACE_CACHE_ROOT"],
        mcp_runtime_dir=os.environ["CU_FORGE_MCP_RUNTIME_DIR"],
        mcp_capacity_global=int(os.environ["CU_FORGE_MCP_CAPACITY_GLOBAL"]),
        mcp_capacity_heavy=int(os.environ["CU_FORGE_MCP_CAPACITY_HEAVY"]),
        mcp_capacity_long_poll=int(os.environ["CU_FORGE_MCP_CAPACITY_LONG_POLL"]),
    )
    import contextunity.forge.workspace.identity as workspace_identity
    import contextunity.forge.workspace.runtime as workspace_runtime

    workspace_identity.get_env = os.environ.get
    workspace_runtime.get_config = lambda: config
    workspace_runtime._cache_root = lambda: Path(config.workspace_cache_root)
    from contextunity.forge.workspace.identity import resolve_workspace

    expected_database = os.environ["CU_TEST_CODE_MAP_DATABASE"]
    workspace = resolve_workspace(config, cache_root=Path(config.workspace_cache_root))
    actual_database = workspace.cache_dir / "code-map.sqlite"
    if str(actual_database) != expected_database or not actual_database.is_file():
        raise RuntimeError(f"test Code Map cache mismatch: {actual_database}")


if __name__ == "__main__":
    _configure()
    _install_selector_barrier()
    _install_query_timeout()
    _install_protocol_cancellation_barrier()
    _install_heavy_workspace_cancellation_barrier()
    from contextunity.forge.mcp.server import create_local_mcp

    create_local_mcp().run("stdio", show_banner=False)
