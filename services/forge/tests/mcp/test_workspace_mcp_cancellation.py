"""Behavioral tests for stdio workspace request cancellation and reuse."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import TypeVar

import pytest
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from support.canonical_git import CanonicalGit
from support.workspace_mcp_fixtures import (
    build_code_map_for_test,
    create_linked_worktree,
    workspace_config,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)

_TaskResult = TypeVar("_TaskResult")


async def _cancel_and_await(tasks: list[asyncio.Task[_TaskResult]]) -> None:
    """Cancel retained sibling tasks and wait for every cleanup path."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_stdio_code_map_timeout_releases_admission_without_reconnect(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One timed-out read returns typed MCP data and leaves its stdio channel usable."""
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    runtime_dir = workspace.parent / "runtime"
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_CODE_MAP_TIMEOUT_SECONDS": "0.5",
        }
    )
    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=5,
    ) as client:
        initial = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        session = client.session
        assert initial.data["result"]["symbol"]["name"] == "example"

        with pytest.raises(ToolError) as raised:
            await client.call_tool(
                "code_map_explain",
                {
                    "selector": "function:example",
                    "depth": 1,
                    "profile": "runtime",
                    "refresh": "never",
                },
            )
        assert str(raised.value) == (
            '{"error_code":"FORGE_LOCAL_EVIDENCE_QUERY_TIMEOUT",'
            '"message":"Forge could not complete this search within its execution budget",'
            '"remedy":"Repeat the search. Concurrent workspace searches are queued and the next '
            'attempt receives a fresh execution budget.",'
            '"retryable":true}'
        )

        follow_up = await client.call_tool(
            "code_map_inspect", {"selector": "function:example", "refresh": "never"}
        )
        assert client.session is session
        assert follow_up.data["result"]["symbol"]["name"] == "example"


@pytest.mark.asyncio
async def test_stdio_long_poll_self_cancellation_releases_slot_for_same_session_reuse(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A public stdio long-poll cancellation releases its slot for same-session reuse."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    queued = tools.code_map_build(force=True)
    subscription = tools.subscribe_workspace_job(queued.job_id, "cancellation-peer")
    initial_events = await tools.read_workspace_job_events(subscription.subscription_id)
    assert initial_events.events
    tools.acknowledge_workspace_job_events(subscription.subscription_id, initial_events.next_cursor)
    runtime_dir = workspace.parent / "runtime"
    ready_path = workspace.parent / "long-poll-cancel-ready"
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "2",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_LONG_POLL_CANCEL_READY_PATH": str(ready_path),
        }
    )

    async def wait_for(path: Path) -> None:
        deadline = time.monotonic() + 5
        while not path.exists():
            if time.monotonic() >= deadline:
                pytest.fail(f"stdio harness did not create {path.name}")
            await asyncio.sleep(0.01)

    async def wait_for_long_poll_slot() -> None:
        deadline = time.monotonic() + 5
        while True:
            try:
                lease = McpCapacityAdmission(
                    CapacitySettings(runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1)
                ).acquire("read_workspace_job_events")
            except ForgeMcpCapacityError:
                if time.monotonic() >= deadline:
                    raise
                await asyncio.sleep(0.01)
            else:
                lease.release()
                return

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        long_poll = asyncio.create_task(
            client.call_tool(
                "read_workspace_job_events",
                {
                    "subscription_id": subscription.subscription_id,
                    "wait_ms": 30_000,
                },
                timeout=5,
            )
        )
        try:
            await wait_for(ready_path)
            request_id = int(ready_path.read_text(encoding="utf-8"))
            session_id = client.transport.get_session_id()
            with pytest.raises(ForgeMcpCapacityError):
                McpCapacityAdmission(
                    CapacitySettings(runtime_dir, global_limit=2, heavy_limit=1, long_poll_limit=1)
                ).acquire("read_workspace_job_events")
            await client.cancel(request_id, "protocol-cancellation-regression")
            with pytest.raises(MCPError, match=r"Request 'tools/call' timed out"):
                await long_poll
            await wait_for_long_poll_slot()
            follow_up = await client.call_tool(
                "read_workspace_job_events",
                {"subscription_id": subscription.subscription_id, "wait_ms": 0},
            )
            assert client.transport.get_session_id() == session_id
            assert follow_up.data.subscription_id == subscription.subscription_id
            assert follow_up.data.events == []
        finally:
            await _cancel_and_await([long_poll])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        (
            "ast_grep_search",
            {
                "pattern": "def $NAME($$$ARGS): $$$BODY",
                "language": "python",
                "paths": ["packages"],
            },
        ),
        (
            "code_map_prove_removal",
            {
                "baseline_revision": "0" * 40,
                "corpus_paths": ["services"],
                "forbidden": [
                    {
                        "kind": "symbol",
                        "value": "example.module.example",
                        "replacement": "replacement.module.example",
                    }
                ],
            },
        ),
        pytest.param(
            "worktree",
            {
                "action": "diff",
                "workspace_id": "0" * 24,
                "other_workspace_id": "1" * 24,
            },
            id="worktree-diff",
        ),
    ],
)
async def test_stdio_heavy_workspace_cancellation_holds_capacity_until_cleanup(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
    arguments: dict[str, object],
) -> None:
    """Each heavy synchronous workspace tool keeps its class lease through cancellation cleanup."""
    from contextunity.forge.mcp.capacity import (
        CapacitySettings,
        ForgeMcpCapacityError,
        McpCapacityAdmission,
    )
    from contextunity.forge.workspace import service as tools

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'ok'\n", encoding="utf-8")
    CanonicalGit.at(workspace).seed_isolated_cli()
    CanonicalGit.at(workspace).restore_real_run_git(monkeypatch)
    monkeypatch.setattr(tools, "get_config", lambda: workspace_config(workspace))
    database = build_code_map_for_test(tools)
    if tool_name == "worktree":
        from contextunity.forge.workspace import identity
        from contextunity.forge.workspace.code_map import index_builder

        base = tools.current_workspace()
        linked = workspace.parent / "linked"
        create_linked_worktree(workspace, linked)
        linked_source = linked / "packages" / "core" / "example.py"
        linked_source.write_text("def example() -> str:\n    return 'linked'\n", encoding="utf-8")
        other = identity.resolve_workspace_root(linked, cache_root=workspace.parent / ".cache")
        index_builder.build(other.root, other.cache_dir / "code-map.sqlite", force=False)
        arguments = {
            "action": "diff",
            "workspace_id": base.workspace_id,
            "other_workspace_id": other.workspace_id,
        }
    runtime_dir = workspace.parent / "runtime"
    ready_path = workspace.parent / f"{tool_name}-ready"
    interrupted_path = workspace.parent / f"{tool_name}-interrupted"
    release_path = workspace.parent / f"{tool_name}-release"
    completed_path = workspace.parent / f"{tool_name}-completed"
    helper = Path(__file__).parents[1] / "support" / "workspace_stdio_server.py"
    environment = dict(os.environ)
    environment.update(
        {
            "MONOREPO_ROOT": str(workspace),
            "FORGE_WORKSPACE_ROOT": str(workspace.parent),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace.parent / ".cache"),
            "CU_FORGE_MCP_RUNTIME_DIR": str(runtime_dir),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "2",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_TEST_CODE_MAP_DATABASE": str(database),
            "CU_TEST_HEAVY_CANCEL_TOOL": tool_name,
            "CU_TEST_HEAVY_CANCEL_READY_PATH": str(ready_path),
            "CU_TEST_HEAVY_CANCEL_INTERRUPTED_PATH": str(interrupted_path),
            "CU_TEST_HEAVY_CANCEL_RELEASE_PATH": str(release_path),
            "CU_TEST_HEAVY_CANCEL_COMPLETED_PATH": str(completed_path),
        }
    )

    async def wait_for(path: Path) -> None:
        deadline = time.monotonic() + 5
        while not path.exists():
            if time.monotonic() >= deadline:
                pytest.fail(f"stdio harness did not create {path.name}")
            await asyncio.sleep(0.01)

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        running = asyncio.create_task(client.call_tool(tool_name, arguments, timeout=2))
        try:
            deadline = time.monotonic() + 5
            while True:
                try:
                    request_id = int(ready_path.read_text(encoding="utf-8").strip())
                except (FileNotFoundError, ValueError):
                    pass
                else:
                    break
                if time.monotonic() >= deadline:
                    pytest.fail("stdio harness did not write a valid request id")
                await asyncio.sleep(0.01)
            session_id = client.transport.get_session_id()
            await client.cancel(request_id + 1, "nonmatching-workspace-cancellation")
            assert any(tool.name == tool_name for tool in await client.list_tools())
            assert not interrupted_path.exists()
            await client.cancel(request_id, "heavy-workspace-cancellation-regression")
            await wait_for(interrupted_path)
            with pytest.raises(ForgeMcpCapacityError):
                McpCapacityAdmission(
                    CapacitySettings(
                        runtime_dir,
                        global_limit=2,
                        heavy_limit=1,
                        long_poll_limit=1,
                    )
                ).acquire(tool_name)

            release_path.write_text("release", encoding="utf-8")
            await wait_for(completed_path)
            deadline = time.monotonic() + 5
            while True:
                try:
                    lease = McpCapacityAdmission(
                        CapacitySettings(
                            runtime_dir,
                            global_limit=2,
                            heavy_limit=1,
                            long_poll_limit=1,
                        )
                    ).acquire(tool_name)
                except ForgeMcpCapacityError:
                    if time.monotonic() >= deadline:
                        raise
                    await asyncio.sleep(0.01)
                else:
                    lease.release()
                    break
            assert client.transport.get_session_id() == session_id
            if tool_name == "worktree":
                follow_up = await client.call_tool("worktree", arguments)
                assert follow_up.data.action == "diff"
                assert follow_up.data.files.changed_count == 1
            else:
                follow_up = await client.call_tool(
                    "code_map_inspect", {"selector": "function:example", "refresh": "never"}
                )
                assert follow_up.data["result"]["symbol"]["name"] == "example"
            with pytest.raises(MCPError, match=r"Request 'tools/call' timed out"):
                await running
        finally:
            try:
                release_path.write_text("release", encoding="utf-8")
            finally:
                await _cancel_and_await([running])
