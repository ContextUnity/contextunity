"""Transport-level regression tests for the closed Forge MCP tool catalog."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastmcp.client import Client, PythonStdioTransport, StreamableHttpTransport
from fastmcp.exceptions import ToolError

from contextunity.forge.auth.mcp import HTTP_TOOL_PERMISSIONS
from contextunity.forge.mcp.capacity import (
    TOOL_RESOURCE_CLASSES,
    WORKSPACE_FIFO_TOOLS,
    ToolResourceClass,
)

HTTP_TOOL_NAMES = frozenset(HTTP_TOOL_PERMISSIONS)

STDIO_ONLY_TOOLS = frozenset(
    {
        "acknowledge_workspace_job_events",
        "ast_grep_search",
        "code_map_analyze",
        "code_map_build",
        "code_map_explain",
        "code_map_impact",
        "code_map_inspect",
        "code_map_overview",
        "code_map_prove_removal",
        "code_map_query",
        "get_doc",
        "get_workspace_job_status",
        "read_workspace_job_events",
        "search_docs",
        "session_checkpoint",
        "subscribe_workspace_job",
        "worktree",
    }
)

EXPECTED_STDIO_TOOLS = HTTP_TOOL_NAMES | STDIO_ONLY_TOOLS

FAST_TOOLS = frozenset(
    {
        "code_map_build",
        "get_workspace_job_status",
        "subscribe_workspace_job",
        "acknowledge_workspace_job_events",
        "enqueue_doc_refresh",
        "enqueue_doc_delete",
        "enqueue_doc_rename",
        "get_doc_job_status",
    }
)
BRAIN_TOOLS = frozenset(
    {
        "search_docs",
        "get_doc",
        "traverse_cell_graph",
        "get_engram_view",
        "focus_engram_view",
        "expand_engram_view",
    }
)
LONG_POLL_TOOLS = frozenset({"read_workspace_job_events"})


def test_registered_tools_have_one_closed_admission_classification() -> None:
    """The 25-tool transport catalog has no unclassified or dual-admission tool."""
    workspace_heavy = frozenset({"code_map_prove_removal", "ast_grep_search", "worktree"})
    workspace_standard = WORKSPACE_FIFO_TOOLS - workspace_heavy
    classes = {
        "workspace_fifo": WORKSPACE_FIFO_TOOLS,
        "fast": FAST_TOOLS,
        "brain": BRAIN_TOOLS,
        "long_poll": LONG_POLL_TOOLS,
    }

    assert EXPECTED_STDIO_TOOLS == frozenset().union(*classes.values())
    assert (
        sum(len(tool_names) for tool_names in classes.values()) == len(EXPECTED_STDIO_TOOLS) == 25
    )
    assert set(TOOL_RESOURCE_CLASSES) == EXPECTED_STDIO_TOOLS
    assert {TOOL_RESOURCE_CLASSES[name] for name in FAST_TOOLS | BRAIN_TOOLS} == {
        ToolResourceClass.STANDARD
    }
    assert {TOOL_RESOURCE_CLASSES[name] for name in workspace_standard} == {
        ToolResourceClass.STANDARD
    }
    assert {TOOL_RESOURCE_CLASSES[name] for name in workspace_heavy} == {ToolResourceClass.HEAVY}
    assert TOOL_RESOURCE_CLASSES["read_workspace_job_events"] is ToolResourceClass.LONG_POLL


def test_kilo_forge_mcp_wait_budget_covers_five_queued_execution_budgets() -> None:
    """The launcher leaves transport margin beyond five serial 30-second workspace executions."""
    configuration = json.loads((Path(__file__).parents[4] / ".kilo" / "kilo.json").read_text())

    assert configuration["mcp"]["contextunity-forge"]["timeout"] == 180_000


def _minimal_environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """Return the fixed subprocess environment required by this transport seam."""
    environment = {
        "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
        "FORGE_WORKSPACE_TOOLS_ENABLED": "false",
        "HOME": str(tmp_path / "home"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
    }
    environment.update(overrides)
    return environment


async def _wait_for_http_server(url: str, process: subprocess.Popen[str]) -> None:
    """Wait for the isolated HTTP process to complete MCP initialization."""
    for _ in range(50):
        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr is not None else ""
            raise AssertionError(f"isolated Forge HTTP MCP server exited: {stderr}")
        try:
            async with Client(url, timeout=1) as client:
                await client.list_tools()
        except (httpx.HTTPError, RuntimeError):
            await asyncio.sleep(0.1)
        else:
            return
    raise AssertionError("isolated Forge HTTP MCP server did not become ready")


@pytest.mark.asyncio
async def test_fresh_stdio_tools_list_is_the_closed_catalog(tmp_path: Path) -> None:
    """A newly spawned trusted stdio server exposes precisely the supported 25 tools."""
    helper = Path(__file__).parents[1] / "support" / "mcp_tool_surface_stdio_server.py"
    environment = _minimal_environment(tmp_path, FORGE_WORKSPACE_TOOLS_ENABLED="true")

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        tools = await client.list_tools()
        worktree = next(tool for tool in tools if tool.name == "worktree")

        description = (
            "List or initialize same-common-dir worktree manifests, compare two persisted "
            "Code Map snapshots, or purge one admitted orphan worktree cache. "
            "This stdio-only tool never mutates Git or refreshes a Code Map."
        )
        assert worktree.description == description
        assert worktree.annotations is not None
        assert worktree.annotations.destructive_hint is True

    assert {tool.name for tool in tools} == EXPECTED_STDIO_TOOLS
    assert len(EXPECTED_STDIO_TOOLS) == 25


@pytest.mark.asyncio
async def test_fresh_http_server_denies_every_stdio_only_tool(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    """An isolated HTTP catalog requires its declared scope and excludes local tools."""
    helper = Path(__file__).parents[1] / "support" / "mcp_tool_surface_http_server.py"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"
    bearer = "test-only-bearer"
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[4],
        env=_minimal_environment(
            tmp_path,
            CU_FORGE_MCP_BEARER=bearer,
            CU_TEST_MCP_PORT=str(unused_tcp_port),
        ),
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        await _wait_for_http_server(url, process)
        transport = StreamableHttpTransport(
            url,
            headers={"Authorization": f"Bearer {bearer}"},
        )
        async with Client(transport, timeout=10) as client:
            remote_tools = {tool.name for tool in await client.list_tools()}
            assert remote_tools == HTTP_TOOL_NAMES
            for tool_name in STDIO_ONLY_TOOLS:
                with pytest.raises(ToolError, match="not authorized for HTTP transport"):
                    await client.call_tool(tool_name, {})
    finally:
        try:
            if process.poll() is None:
                process.terminate()
            try:
                await asyncio.to_thread(process.wait, timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait)
        finally:
            if process.stderr is not None:
                process.stderr.close()
