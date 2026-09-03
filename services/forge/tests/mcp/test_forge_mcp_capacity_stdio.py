"""Real stdio-process Forge MCP capacity regressions."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections.abc import AsyncGenerator, Iterable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Protocol, TypeVar

import pytest
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError

_TaskResult = TypeVar("_TaskResult")


class _ToolCallResult(Protocol):
    """Public result property consumed by the capacity transport assertions."""

    is_error: bool


async def _close_stdio_stacks(stacks: list[AsyncExitStack]) -> None:
    """Close every independently-owned client stack, even after a failed entry."""
    results = await asyncio.gather(*(stack.aclose() for stack in stacks), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


async def _cancel_pending_tasks(tasks: Iterable[asyncio.Task[_TaskResult]]) -> None:
    """Cancel and await every unfinished task from one capacity test phase."""
    pending_tasks = [task for task in tasks if not task.done()]
    for task in pending_tasks:
        task.cancel()
    if pending_tasks:
        await asyncio.gather(*pending_tasks, return_exceptions=True)


async def _wait_for_paths(directory: Path, expected: set[str]) -> None:
    """Wait only to the bounded public tool-entry deadline."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if expected <= {path.name for path in directory.glob("*")}:
            return
        await asyncio.sleep(0.01)
    pytest.fail(f"calls did not enter admission: {sorted(expected)}")


async def _call_until_admitted(
    client: Client[PythonStdioTransport],
    tool_name: str,
    call_id: str,
    ready_dir: Path,
    release_path: Path,
    *,
    rejected_path: Path | None = None,
) -> _ToolCallResult:
    """Retry only the public typed capacity rejection until its bounded deadline."""
    deadline = time.monotonic() + 5
    while True:
        try:
            return await client.call_tool(
                tool_name,
                {
                    "call_id": call_id,
                    "ready_dir": str(ready_dir),
                    "release_path": str(release_path),
                },
            )
        except ToolError as error:
            if "FORGE_MCP_CAPACITY" not in str(error) or time.monotonic() >= deadline:
                raise
            if rejected_path is not None:
                rejected_path.write_text("rejected", encoding="utf-8")
            await asyncio.sleep(0.01)


def _server_environment(
    runtime_dir: Path,
    *,
    global_limit: int,
    heavy_limit: int,
    long_poll_limit: int,
    death_path: Path | None = None,
) -> dict[str, str]:
    """Build the typed environment passed to one independent server process."""
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": str(global_limit),
            "CU_FORGE_MCP_CAPACITY_HEAVY": str(heavy_limit),
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": str(long_poll_limit),
        }
    )
    if death_path is not None:
        environment["CU_FORGE_MCP_CAPACITY_TEST_DEATH_PATH"] = str(death_path)
    return environment


@asynccontextmanager
async def _stdio_clients(
    runtime_dir: Path,
    *,
    global_limit: int,
    heavy_limit: int,
    long_poll_limit: int,
    count: int,
    death_path: Path | None = None,
) -> AsyncGenerator[list[Client[PythonStdioTransport]], None]:
    """Start independent public stdio servers with one declared capacity profile."""
    helper = Path(__file__).parents[1] / "support" / "mcp_capacity_stdio_server.py"
    environment = _server_environment(
        runtime_dir,
        global_limit=global_limit,
        heavy_limit=heavy_limit,
        long_poll_limit=long_poll_limit,
        death_path=death_path,
    )
    stacks = [AsyncExitStack() for _ in range(count)]
    startup_tasks = [
        asyncio.create_task(
            stack.enter_async_context(
                Client(
                    PythonStdioTransport(
                        helper,
                        python_cmd=sys.executable,
                        env=environment,
                        cwd=str(Path(__file__).parents[4]),
                    ),
                    timeout=5,
                )
            )
        )
        for stack in stacks
    ]
    try:
        clients = await asyncio.gather(*startup_tasks)
        yield clients
    finally:
        await _cancel_pending_tasks(startup_tasks)
        await _close_stdio_stacks(stacks)


@pytest.mark.asyncio
async def test_concurrent_stdio_first_admission_succeeds(
    tmp_path: Path,
) -> None:
    """Independent servers concurrently complete their first public admission."""
    runtime_dir = tmp_path / "previously-missing" / "runtime"
    ready_dir = tmp_path / "ready"
    release_path = tmp_path / "release"
    call_ids = {"first", "second"}
    async with _stdio_clients(
        runtime_dir,
        global_limit=2,
        heavy_limit=2,
        long_poll_limit=1,
        count=2,
    ) as clients:
        calls = [
            asyncio.create_task(
                _call_until_admitted(client, "ast_grep_search", call_id, ready_dir, release_path)
            )
            for client, call_id in zip(clients, sorted(call_ids), strict=True)
        ]
        try:
            await _wait_for_paths(ready_dir, call_ids)
            assert runtime_dir.stat().st_mode & 0o777 == 0o700
            release_path.write_text("release", encoding="utf-8")
            results = await asyncio.gather(*calls)
            assert all(result.is_error is False for result in results)
        finally:
            await _cancel_pending_tasks(calls)


@pytest.mark.asyncio
async def test_first_admission_rejects_incompatible_profile_and_accepts_matching_profile(
    tmp_path: Path,
) -> None:
    """A second server fails on first admission unless it matches the first profile."""
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    released = tmp_path / "released"
    released.write_text("release", encoding="utf-8")
    async with _stdio_clients(
        runtime_dir,
        global_limit=2,
        heavy_limit=1,
        long_poll_limit=1,
        count=1,
    ) as first:
        established = await _call_until_admitted(
            first[0], "get_doc_job_status", "first", ready_dir, released
        )
        assert established.is_error is False
        async with _stdio_clients(
            runtime_dir,
            global_limit=2,
            heavy_limit=1,
            long_poll_limit=1,
            count=1,
        ) as matching:
            result = await _call_until_admitted(
                matching[0], "get_doc_job_status", "matching", ready_dir, released
            )
            assert result.is_error is False
        async with _stdio_clients(
            runtime_dir,
            global_limit=1,
            heavy_limit=1,
            long_poll_limit=1,
            count=1,
        ) as incompatible:
            with pytest.raises(ToolError, match="profile"):
                await incompatible[0].call_tool(
                    "get_doc_job_status",
                    {
                        "call_id": "incompatible",
                        "ready_dir": str(ready_dir),
                        "release_path": str(released),
                    },
                )


@pytest.mark.asyncio
async def test_public_stdio_contender_acquires_after_owner_process_dies(tmp_path: Path) -> None:
    """A waiting public client acquires the released global slot after owner death."""
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    owner_release = tmp_path / "owner-release"
    contender_release = tmp_path / "contender-release"
    contender_release.write_text("release", encoding="utf-8")
    rejected_path = tmp_path / "contender-rejected"
    death_path = tmp_path / "owner-death"
    async with _stdio_clients(
        runtime_dir,
        global_limit=1,
        heavy_limit=1,
        long_poll_limit=1,
        count=1,
        death_path=death_path,
    ) as owner:
        owner_call = asyncio.create_task(
            _call_until_admitted(owner[0], "get_doc_job_status", "owner", ready_dir, owner_release)
        )
        try:
            await _wait_for_paths(ready_dir, {"owner"})
            async with _stdio_clients(
                runtime_dir,
                global_limit=1,
                heavy_limit=1,
                long_poll_limit=1,
                count=1,
            ) as contender:
                contender_call = asyncio.create_task(
                    _call_until_admitted(
                        contender[0],
                        "get_doc_job_status",
                        "contender",
                        ready_dir,
                        contender_release,
                        rejected_path=rejected_path,
                    )
                )
                try:
                    await _wait_for_paths(tmp_path, {"contender-rejected"})
                    death_path.write_text("die", encoding="utf-8")
                    result = await contender_call
                    assert result.is_error is False
                finally:
                    await _cancel_pending_tasks([contender_call])
        finally:
            await _cancel_pending_tasks([owner_call])


@pytest.mark.asyncio
async def test_heavy_rejection_rolls_back_global_slot_for_public_standard_call(
    tmp_path: Path,
) -> None:
    """A heavy-class rejection cannot leak the global slot it acquired first."""
    runtime_dir = tmp_path / "runtime"
    ready_dir = tmp_path / "ready"
    heavy_release = tmp_path / "heavy-release"
    standard_release = tmp_path / "standard-release"
    standard_release.write_text("release", encoding="utf-8")
    async with _stdio_clients(
        runtime_dir,
        global_limit=2,
        heavy_limit=1,
        long_poll_limit=1,
        count=1,
    ) as clients:
        heavy_call = asyncio.create_task(
            _call_until_admitted(clients[0], "ast_grep_search", "heavy", ready_dir, heavy_release)
        )
        try:
            await _wait_for_paths(ready_dir, {"heavy"})
            with pytest.raises(ToolError, match="FORGE_MCP_CAPACITY"):
                await clients[0].call_tool(
                    "ast_grep_search",
                    {
                        "call_id": "heavy-rejected",
                        "ready_dir": str(ready_dir),
                        "release_path": str(heavy_release),
                    },
                )
            standard = await _call_until_admitted(
                clients[0],
                "get_doc_job_status",
                "standard",
                ready_dir,
                standard_release,
            )
            assert standard.is_error is False
            heavy_release.write_text("release", encoding="utf-8")
            result = await heavy_call
            assert result.is_error is False
        finally:
            await _cancel_pending_tasks([heavy_call])
