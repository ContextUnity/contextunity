"""Workspace FIFO admission behavior and cancellation regressions."""

from __future__ import annotations

import asyncio
import multiprocessing
import sys
from collections.abc import Callable
from multiprocessing.synchronize import Event as ProcessEvent
from pathlib import Path

import pytest
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools.base import ToolResult
from mcp.types import CallToolRequestParams, TextContent
from support.mcp_capacity_readiness import AdmissionReadiness

from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)

_WORKSPACE_A = "a" * 24
_WORKSPACE_B = "b" * 24


def _settings(runtime_dir: Path, *, global_limit: int = 1) -> CapacitySettings:
    runtime_dir.mkdir(mode=0o700, exist_ok=True)
    return CapacitySettings(
        runtime_dir,
        global_limit=global_limit,
        heavy_limit=1,
        long_poll_limit=1,
    )


def _context() -> MiddlewareContext[CallToolRequestParams]:
    return MiddlewareContext(message=CallToolRequestParams(name="code_map_query"))


def _tool_result() -> ToolResult:
    return ToolResult(
        content=[TextContent(type="text", text="ok")],
        structured_content={},
    )


def _install_admission_readiness(
    monkeypatch: pytest.MonkeyPatch, readiness: AdmissionReadiness
) -> None:
    """Signal the public enqueue result without inspecting admission files."""
    from contextunity.forge.mcp import capacity

    enqueue_ticket = capacity.enqueue_workspace_ticket

    def enqueue_with_readiness(
        directory_fd: int,
        workspace_id: str,
        state_error: Callable[[], Exception],
    ) -> str | None:
        return readiness.signal(enqueue_ticket(directory_fd, workspace_id, state_error))

    monkeypatch.setattr(capacity, "enqueue_workspace_ticket", enqueue_with_readiness)


async def _assert_workspace_admission_reusable(admission: McpCapacityAdmission) -> None:
    """Prove completed and cancelled calls leave their workspace admission reusable."""
    async with asyncio.timeout(5):
        lease = await admission.acquire_for_request("code_map_query", _WORKSPACE_A)
    lease.release()


def _wait_for_workspace_ticket(
    runtime_dir: str, workspace_id: str, readiness: ProcessEvent
) -> None:
    """Create one ticket and remain blocked behind the held global slot."""
    from contextunity.forge.mcp import capacity

    enqueue_ticket = capacity.enqueue_workspace_ticket

    def enqueue_with_readiness(
        directory_fd: int,
        request_workspace_id: str,
        state_error: Callable[[], Exception],
    ) -> str | None:
        ticket = enqueue_ticket(directory_fd, request_workspace_id, state_error)
        if ticket is not None:
            readiness.set()
        return ticket

    capacity.enqueue_workspace_ticket = enqueue_with_readiness
    admission = McpCapacityAdmission(_settings(Path(runtime_dir)))
    asyncio.run(admission.acquire_for_request("code_map_query", workspace_id))


def _configure_spawn_targets() -> None:
    module_name = Path(__file__).stem
    test_directory = str(Path(__file__).parent)
    if test_directory not in sys.path:
        sys.path.insert(0, test_directory)
    sys.modules[module_name] = sys.modules[__name__]
    _wait_for_workspace_ticket.__module__ = module_name


_configure_spawn_targets()


@pytest.mark.asyncio
async def test_five_same_workspace_calls_execute_fifo_without_overlap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Five independently admitted requests enter their handlers in ticket order, one at a time."""
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime", global_limit=5))
    middleware = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_A)
    order = [f"call-{index}" for index in range(5)]
    releases = {call_id: asyncio.Event() for call_id in order}
    entered = {call_id: asyncio.Event() for call_id in order}
    observed: list[str] = []
    active = 0
    maximum_overlap = 0
    readiness = AdmissionReadiness()
    _install_admission_readiness(monkeypatch, readiness)

    async def handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        nonlocal active, maximum_overlap
        call_id = identities[id(context)]
        active += 1
        maximum_overlap = max(maximum_overlap, active)
        observed.append(call_id)
        entered[call_id].set()
        try:
            await releases[call_id].wait()
        finally:
            active -= 1
        return _tool_result()

    identities: dict[int, str] = {}
    tasks: list[asyncio.Task[ToolResult]] = []
    try:
        for index, call_id in enumerate(order):
            context = _context()
            identities[id(context)] = call_id
            tasks.append(asyncio.create_task(middleware.on_call_tool(context, handler)))
            assert await readiness.wait()
            if index == 0:
                await entered[call_id].wait()

        for call_id in order:
            releases[call_id].set()
            await entered[call_id].wait()
        await asyncio.gather(*tasks)
    finally:
        for release in releases.values():
            release.set()
        await asyncio.gather(*tasks, return_exceptions=True)

    assert observed == order
    assert maximum_overlap == 1
    await _assert_workspace_admission_reusable(admission)


@pytest.mark.asyncio
async def test_independent_workspaces_execute_concurrently_when_global_capacity_exists(
    tmp_path: Path,
) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime", global_limit=2))
    entered = asyncio.Event()
    both_entered = asyncio.Event()
    release = asyncio.Event()
    active = 0
    maximum_overlap = 0

    async def handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        del context
        nonlocal active, maximum_overlap
        active += 1
        maximum_overlap = max(maximum_overlap, active)
        if active == 2:
            both_entered.set()
        entered.set()
        try:
            await release.wait()
        finally:
            active -= 1
        return _tool_result()

    first = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_A)
    second = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_B)
    calls = [
        asyncio.create_task(first.on_call_tool(_context(), handler)),
        asyncio.create_task(second.on_call_tool(_context(), handler)),
    ]
    try:
        await entered.wait()
        await both_entered.wait()
    finally:
        release.set()
        await asyncio.gather(*calls, return_exceptions=True)

    assert maximum_overlap == 2


@pytest.mark.asyncio
async def test_workspace_head_keeps_ticket_while_waiting_for_global_capacity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    middleware = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_A)
    invoked = asyncio.Event()
    readiness = AdmissionReadiness()
    _install_admission_readiness(monkeypatch, readiness)

    async def handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        del context
        invoked.set()
        return _tool_result()

    waiting = asyncio.create_task(middleware.on_call_tool(_context(), handler))
    try:
        assert await readiness.wait()
        assert not invoked.is_set()
        held.release()
        await invoked.wait()
        await waiting
    finally:
        held.release()
        if not waiting.done():
            waiting.cancel()
        await asyncio.gather(waiting, return_exceptions=True)

    await _assert_workspace_admission_reusable(admission)


@pytest.mark.asyncio
async def test_queued_cancellation_removes_ticket_without_invoking_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    middleware = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_A)
    invoked = False
    readiness = AdmissionReadiness()
    _install_admission_readiness(monkeypatch, readiness)

    async def handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        del context
        nonlocal invoked
        invoked = True
        return _tool_result()

    waiting = asyncio.create_task(middleware.on_call_tool(_context(), handler))
    try:
        assert await readiness.wait()
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
    finally:
        held.release()
        await asyncio.gather(waiting, return_exceptions=True)

    assert invoked is False
    await _assert_workspace_admission_reusable(admission)


@pytest.mark.asyncio
async def test_active_cleanup_completes_before_next_workspace_handler_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    admission = McpCapacityAdmission(_settings(tmp_path / "runtime"))
    middleware = ForgeMcpCapacityMiddleware(admission, lambda: _WORKSPACE_A)
    first_entered = asyncio.Event()
    cleanup_started = asyncio.Event()
    cleanup_finished = asyncio.Event()
    allow_cleanup = asyncio.Event()
    second_entered = asyncio.Event()
    order: list[str] = []
    readiness = AdmissionReadiness()
    _install_admission_readiness(monkeypatch, readiness)

    async def first_handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        del context
        first_entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cleanup_started.set()
            await allow_cleanup.wait()
            cleanup_finished.set()
            order.append("cleanup")
        return _tool_result()

    async def second_handler(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        del context
        assert cleanup_finished.is_set()
        order.append("second")
        second_entered.set()
        return _tool_result()

    first = asyncio.create_task(middleware.on_call_tool(_context(), first_handler))
    assert await readiness.wait()
    await first_entered.wait()
    second = asyncio.create_task(middleware.on_call_tool(_context(), second_handler))
    try:
        assert await readiness.wait()
        first.cancel()
        await cleanup_started.wait()
        assert not second_entered.is_set()
        allow_cleanup.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        await second_entered.wait()
        await second
    finally:
        allow_cleanup.set()
        for task in (first, second):
            if not task.done():
                task.cancel()
        await asyncio.gather(first, second, return_exceptions=True)

    assert order == ["cleanup", "second"]


@pytest.mark.asyncio
async def test_dead_owner_ticket_is_reaped_before_the_next_workspace_admission(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime"
    admission = McpCapacityAdmission(_settings(runtime_dir))
    held = admission.acquire("get_doc_job_status")
    context = multiprocessing.get_context("spawn")
    readiness = context.Event()
    owner = context.Process(
        target=_wait_for_workspace_ticket,
        args=(str(runtime_dir), _WORKSPACE_A, readiness),
    )
    try:
        owner.start()
        assert await asyncio.to_thread(readiness.wait, 5)
        owner.terminate()
        owner.join(timeout=5)
        assert owner.exitcode is not None and not owner.is_alive()
        successor = asyncio.create_task(
            admission.acquire_for_request("code_map_query", _WORKSPACE_A)
        )
        held.release()
        lease = await successor
        lease.release()
    finally:
        held.release()
        if owner.is_alive():
            owner.terminate()
            owner.join(timeout=5)
