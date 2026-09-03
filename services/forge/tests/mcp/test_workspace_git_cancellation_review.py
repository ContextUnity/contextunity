"""Code Map review regressions by bounded behavioral seam."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence
from io import BytesIO
from os import PathLike
from pathlib import Path
from typing import Protocol

import mcp.types as mt
import pytest
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools.base import ToolResult

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

type _GitArguments = (
    str
    | bytes
    | PathLike[str]
    | PathLike[bytes]
    | Sequence[str | bytes | PathLike[str] | PathLike[bytes]]
)


class _GitStream(Protocol):
    """The only stream operation consumed by the bounded Git reader."""

    def close(self) -> None: ...


class _GitProcess(Protocol):
    """Exact process surface consumed by the bounded Git reader."""

    @property
    def args(self) -> _GitArguments: ...

    @property
    def stdout(self) -> _GitStream | None: ...

    @property
    def stderr(self) -> _GitStream | None: ...

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


class _GitPopen(Protocol):
    """Exact fixed-argument Popen call emitted by the Git boundary."""

    def __call__(
        self,
        command: list[str],
        *,
        stdout: int,
        stderr: int,
        env: dict[str, str],
    ) -> _GitProcess: ...


def _middleware_context() -> MiddlewareContext[mt.CallToolRequestParams]:
    """Create the public FastMCP context required by capacity middleware."""
    return MiddlewareContext(message=mt.CallToolRequestParams(name="code_map_query"))


def _tool_result(output: object) -> ToolResult:
    """Validate the erased workspace-result boundary before returning a public tool value."""
    if not isinstance(output, bytes):
        raise AssertionError("workspace Git request must return bytes")
    return ToolResult(content=[mt.TextContent(type="text", text=output.decode("utf-8"))])


@pytest.fixture
def restore_workspace_git_process_tracking() -> Iterator[None]:
    """Restore the module-global request child tracker after each regression test."""
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import workspace_git

    register = query_owner.register_workspace_subprocess
    unregister = query_owner.unregister_workspace_subprocess
    yield

    workspace_git.configure_process_tracking(
        provider=lambda: (
            register,
            unregister,
        )
    )


@pytest.mark.asyncio
async def test_cancelled_workspace_git_child_reaps_before_capacity_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    restore_workspace_git_process_tracking: None,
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
    context = _middleware_context()
    started = threading.Event()
    reap_waiting = threading.Event()
    allow_reap = threading.Event()
    children: list[ReapTrackedProcess] = []
    real_popen = subprocess.Popen
    release_reader, release_writer = os.pipe()
    release_reader_handed_off = False
    task: asyncio.Task[ToolResult] | None = None
    try:

        class ReapTrackedProcess:
            def __init__(self, process: subprocess.Popen[bytes], *, block_reap: bool) -> None:
                self._process = process
                self._block_reap = block_reap
                self.reaped = threading.Event()

            @property
            def args(self) -> _GitArguments:
                return self._process.args

            @property
            def stdout(self) -> _GitStream | None:
                return self._process.stdout

            @property
            def stderr(self) -> _GitStream | None:
                return self._process.stderr

            def poll(self) -> int | None:
                return self._process.poll()

            def terminate(self) -> None:
                self._process.terminate()

            def kill(self) -> None:
                self._process.kill()

            def wait(self, timeout: float | None = None) -> int:
                if self._block_reap and not self.reaped.is_set():
                    reap_waiting.set()
                    assert allow_reap.wait(timeout=5)
                self.reaped.set()
                return self._process.wait(timeout=timeout)

        def fake_popen(
            command: list[str],
            *,
            stdout: int,
            stderr: int,
            env: dict[str, str],
        ) -> ReapTrackedProcess:
            nonlocal release_reader_handed_off

            assert command[:1] == ["git"]
            assert stdout == subprocess.PIPE
            assert stderr == subprocess.PIPE
            assert env["GIT_CONFIG_NOSYSTEM"] == "1"
            if not children:
                process = real_popen(
                    [
                        sys.executable,
                        "-c",
                        "import os, sys; os.read(int(sys.argv[1]), 1)",
                        str(release_reader),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    pass_fds=(release_reader,),
                )
                release_reader_handed_off = True
                os.close(release_reader)
                tracked = ReapTrackedProcess(process, block_reap=True)
                children.append(tracked)
                started.set()
                return tracked
            output = b"peer" if len(children) == 1 else b"follow-up"
            process = real_popen(
                [sys.executable, "-c", f"import sys; sys.stdout.buffer.write({output!r})"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            tracked = ReapTrackedProcess(process, block_reap=False)
            children.append(tracked)
            return tracked

        typed_popen: _GitPopen = fake_popen
        monkeypatch.setattr(workspace_git.subprocess, "Popen", typed_popen)
        workspace_git.configure_process_tracking(
            provider=lambda: (
                query_owner.register_workspace_subprocess,
                query_owner.unregister_workspace_subprocess,
            )
        )

        async def call_git(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
            del context
            return _tool_result(
                await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status")
            )

        task = asyncio.create_task(middleware.on_call_tool(context, call_git))
        assert await asyncio.to_thread(started.wait, 5)
        peer = await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status")
        assert peer == b"peer"

        task.cancel()
        assert await asyncio.to_thread(reap_waiting.wait, 5)
        with pytest.raises(ForgeMcpCapacityError):
            admission.acquire("code_map_query")
        allow_reap.set()
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await task

        assert children[0].reaped.is_set()
        assert children[0].poll() is not None
        lease = admission.acquire("code_map_query")
        lease.release()
        follow_up = await middleware.on_call_tool(context, call_git)
        assert follow_up.content == [mt.TextContent(type="text", text="follow-up")]
    finally:
        allow_reap.set()
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        os.close(release_writer)
        if not release_reader_handed_off:
            os.close(release_reader)
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)


@pytest.mark.asyncio
async def test_cancelled_workspace_git_reaps_after_exited_child_rejects_kill(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    restore_workspace_git_process_tracking: None,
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
    context = _middleware_context()
    started = threading.Event()
    terminated = threading.Event()
    reap_waiting = threading.Event()
    allow_reap = threading.Event()
    reaped = threading.Event()

    class ExitedChild:
        args = ["git"]
        stdout = BytesIO()
        stderr = BytesIO()

        def poll(self) -> int | None:
            return None

        def terminate(self) -> None:
            terminated.set()

        def kill(self) -> None:
            assert terminated.is_set()
            raise ProcessLookupError()

        def wait(self, timeout: float | None = None) -> int:
            del timeout
            reap_waiting.set()
            assert allow_reap.wait(timeout=5)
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

    def fake_popen(
        command: list[str],
        *,
        stdout: int,
        stderr: int,
        env: dict[str, str],
    ) -> ExitedChild:
        assert command[:1] == ["git"]
        assert stdout == subprocess.PIPE
        assert stderr == subprocess.PIPE
        assert env["GIT_CONFIG_NOSYSTEM"] == "1"
        started.set()
        return child

    typed_popen: _GitPopen = fake_popen
    monkeypatch.setattr(workspace_git.subprocess, "Popen", typed_popen)
    monkeypatch.setattr(workspace_git.selectors, "DefaultSelector", InterruptedSelector)
    workspace_git.configure_process_tracking(
        provider=lambda: (
            query_owner.register_workspace_subprocess,
            query_owner.unregister_workspace_subprocess,
        )
    )

    async def call_git(context: MiddlewareContext[mt.CallToolRequestParams]) -> ToolResult:
        del context
        return _tool_result(
            await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status")
        )

    task = asyncio.create_task(middleware.on_call_tool(context, call_git))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        task.cancel()
        assert await asyncio.to_thread(reap_waiting.wait, 5)
        with pytest.raises(ForgeMcpCapacityError):
            admission.acquire("code_map_query")
        allow_reap.set()
        with pytest.raises(LocalEvidenceQueryTimeoutError):
            await task

        assert reaped.is_set()
        lease = admission.acquire("code_map_query")
        lease.release()
    finally:
        allow_reap.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("spawn_error", [BlockingIOError("busy"), OSError("unavailable")])
async def test_workspace_git_spawn_oserror_is_typed_and_releases_admission(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spawn_error: OSError,
    restore_workspace_git_process_tracking: None,
) -> None:
    """Kill the mutation that leaks raw spawn errors or request ownership callbacks."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityMiddleware,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import code_map_query as query_owner
    from contextunity.forge.workspace import workspace_git

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    admission = McpCapacityAdmission(CapacitySettings(runtime_dir, 1, 1, 1))
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = _middleware_context()
    callbacks: list[str] = []

    def fail_spawn(
        command: list[str],
        *,
        stdout: int,
        stderr: int,
        env: dict[str, str],
    ) -> _GitProcess:
        assert command[:1] == ["git"]
        assert stdout == subprocess.PIPE
        assert stderr == subprocess.PIPE
        assert env["GIT_CONFIG_NOSYSTEM"] == "1"
        raise spawn_error

    def record_register(_process: object) -> None:
        callbacks.append("register")

    def record_unregister(_process: object) -> None:
        callbacks.append("unregister")

    typed_popen: _GitPopen = fail_spawn
    monkeypatch.setattr(workspace_git.subprocess, "Popen", typed_popen)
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
        return _tool_result(
            await query_owner.run_workspace_request(workspace_git.run_git, tmp_path, "status")
        )

    with pytest.raises(LocalEvidenceUnavailableError):
        await middleware.on_call_tool(context, call_git)

    assert callbacks == []
    lease = admission.acquire("code_map_query")
    lease.release()
