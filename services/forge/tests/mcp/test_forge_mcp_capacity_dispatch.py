"""Middleware dispatch and event-loop capacity regressions for Forge MCP."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable
from pathlib import Path

import mcp.types as mt
import pytest
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools.base import ToolResult

from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware


def _settings(runtime_dir: Path) -> CapacitySettings:
    runtime_dir.mkdir(mode=0o700, exist_ok=True)
    return CapacitySettings(runtime_dir, global_limit=1, heavy_limit=1, long_poll_limit=1)


def _call_context(tool_name: str) -> MiddlewareContext[mt.CallToolRequestParams]:
    return MiddlewareContext(message=mt.CallToolRequestParams(name=tool_name))


def _tool_result() -> ToolResult:
    return ToolResult(
        content=[mt.TextContent(type="text", text="ok")],
        structured_content={},
    )


class AdmissionReadiness:
    """Public test signal for a completed workspace-admission enqueue."""

    def __init__(self) -> None:
        self._ready = asyncio.Event()
        self._result: str | None = None

    def signal(self, result: str | None) -> str | None:
        if result is not None:
            self._result = result
            self._ready.set()
        return result

    async def wait(self) -> str:
        async with asyncio.timeout(5):
            await self._ready.wait()
        assert self._result is not None
        return self._result


@pytest.mark.asyncio
async def test_middleware_finally_releases_slots_after_tool_error(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = _call_context("get_doc_job_status")

    async def fail(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        _ = context
        raise RuntimeError("tool failed")

    with pytest.raises(RuntimeError, match="tool failed"):
        await middleware.on_call_tool(context, fail)
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_capacity_error_is_typed_retryable_and_connection_safe(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    held = admission.acquire("get_doc_job_status")
    capacity = ForgeMcpCapacityMiddleware(admission)
    errors = ContextUnityMcpErrorMiddleware()
    context = _call_context("get_doc_job_status")

    async def succeed(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        _ = context
        return _tool_result()

    async def call_capacity(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        return await capacity.on_call_tool(context, succeed)

    with pytest.raises(ToolError) as captured:
        await errors.on_call_tool(context, call_capacity)
    payload = json.loads(str(captured.value))
    assert payload == {
        "error_code": "FORGE_MCP_CAPACITY",
        "message": "Forge MCP capacity is temporarily exhausted",
        "remedy": "Retry after 100-500 ms with randomized jitter.",
        "retryable": True,
    }
    held.release()
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_code_map_global_wait_cancellation_never_invokes_handler(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime"
    workspace_id = "a" * 24
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    middleware = ForgeMcpCapacityMiddleware(admission, lambda: workspace_id)
    context = _call_context("code_map_query")
    invoked = False
    readiness = AdmissionReadiness()
    from contextunity.forge.mcp import capacity

    enqueue_ticket = capacity.enqueue_workspace_ticket

    def enqueue_with_readiness(
        directory_fd: int,
        request_workspace_id: str,
        state_error: Callable[[], Exception],
    ) -> str | None:
        return readiness.signal(enqueue_ticket(directory_fd, request_workspace_id, state_error))

    monkeypatch.setattr(capacity, "enqueue_workspace_ticket", enqueue_with_readiness)

    async def handler(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        _ = context
        nonlocal invoked
        invoked = True
        return _tool_result()

    waiting = asyncio.create_task(middleware.on_call_tool(context, handler))
    try:
        assert await readiness.wait()
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert invoked is False
    finally:
        held.release()
        await asyncio.gather(waiting, return_exceptions=True)
    lease = await admission.acquire_for_request("code_map_query", workspace_id)
    lease.release()


@pytest.mark.asyncio
async def test_workspace_event_repository_reads_do_not_run_on_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.workspace import jobs_api
    from contextunity.forge.workspace.worktree_contracts import LocalWorkspace

    started = threading.Event()
    finish = threading.Event()
    event_loop_thread = threading.get_ident()

    class Repository:
        def read_events(self, **_kwargs: object) -> list[dict[str, object]]:
            assert threading.get_ident() != event_loop_thread
            started.set()
            assert finish.wait(timeout=5)
            return []

        def subscription_cursor(self, **_kwargs: object) -> int:
            assert threading.get_ident() != event_loop_thread
            return 0

    workspace = LocalWorkspace(
        root=Path("/workspace"),
        workspace_root=Path("/workspace"),
        cache_dir=Path("/workspace/.contextunity"),
        workspace_id="workspace",
    )
    monkeypatch.setattr(jobs_api, "_workspace", lambda: workspace)

    def open_repository(_workspace: object) -> Repository:
        return Repository()

    monkeypatch.setattr(jobs_api, "open_job_repository", open_repository)
    task = asyncio.create_task(jobs_api.read_workspace_job_events("subscription"))
    assert await asyncio.to_thread(started.wait, 5)
    ticked = False

    async def tick() -> None:
        nonlocal ticked
        await asyncio.sleep(0)
        ticked = True

    await tick()
    assert ticked
    finish.set()
    result = await task
    assert result.next_cursor == 0


@pytest.mark.asyncio
async def test_workspace_resolver_is_lazy_and_cached_for_workspace_fifo_tools(
    tmp_path: Path,
) -> None:
    """Fast and long-poll calls stay workspace-free; local evidence resolves once."""
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    resolutions = 0

    def workspace_id() -> str:
        nonlocal resolutions
        resolutions += 1
        return "a" * 24

    middleware = ForgeMcpCapacityMiddleware(admission, workspace_id)

    async def succeed(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        del context
        return _tool_result()

    await middleware.on_call_tool(_call_context("get_doc_job_status"), succeed)
    assert resolutions == 0
    await middleware.on_call_tool(_call_context("code_map_query"), succeed)
    await middleware.on_call_tool(_call_context("code_map_inspect"), succeed)

    assert resolutions == 1
