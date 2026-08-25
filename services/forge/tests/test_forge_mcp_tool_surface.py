"""Transport-level regression tests for the closed Forge MCP tool catalog."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastmcp.client import Client, PythonStdioTransport
from fastmcp.exceptions import ToolError

HTTP_TOOLS = frozenset(
    {
        "enqueue_doc_delete",
        "enqueue_doc_refresh",
        "enqueue_doc_rename",
        "get_doc_job_status",
        "traverse_cell_graph",
    }
)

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

EXPECTED_STDIO_TOOLS = HTTP_TOOLS | STDIO_ONLY_TOOLS


def _minimal_environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    """Return the fixed subprocess environment required by this transport seam."""
    environment = {
        "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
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
    """A newly spawned trusted stdio server exposes precisely the supported 22 tools."""
    helper = Path(__file__).parent / "support" / "mcp_tool_surface_stdio_server.py"
    environment = _minimal_environment(tmp_path, FORGE_WORKSPACE_TOOLS_ENABLED="true")

    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=environment,
            cwd=str(Path(__file__).parents[3]),
        ),
        timeout=10,
    ) as client:
        tools = await client.list_tools()

    assert {tool.name for tool in tools} == EXPECTED_STDIO_TOOLS
    assert len(EXPECTED_STDIO_TOOLS) == 22


@pytest.mark.asyncio
async def test_fresh_http_server_denies_every_stdio_only_tool(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    """A fresh authenticated HTTP process neither lists nor dispatches local tools."""
    helper = Path(__file__).parent / "support" / "mcp_tool_surface_http_server.py"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[3],
        env=_minimal_environment(
            tmp_path,
            CU_FORGE_MCP_BEARER="test-only-bearer",
            CU_TEST_MCP_PORT=str(unused_tcp_port),
        ),
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        await _wait_for_http_server(url, process)
        async with Client(url, timeout=10) as client:
            remote_tools = {tool.name for tool in await client.list_tools()}
            assert remote_tools == HTTP_TOOLS
            with pytest.raises(ToolError, match="Authentication required"):
                await client.call_tool(
                    "get_doc_job_status",
                    {"job_id": "00000000-0000-0000-0000-000000000001"},
                )
            for tool_name in STDIO_ONLY_TOOLS:
                with pytest.raises(ToolError, match="not authorized for HTTP transport"):
                    await client.call_tool(tool_name, {})
    finally:
        if process.poll() is None:
            process.terminate()
        await asyncio.to_thread(process.wait, timeout=5)


@pytest.mark.asyncio
async def test_local_worktree_metadata_matches_server_instructions() -> None:
    """Local worktree discovery text remains accurate in metadata and instructions."""
    from contextunity.forge.mcp.server import create_local_mcp

    server = create_local_mcp()
    tools = {tool.name: tool for tool in await server.list_tools()}
    worktree = tools["worktree"]

    description = (
        "List or initialize same-common-dir worktree manifests, compare two persisted "
        "Code Map snapshots, or purge one admitted orphan worktree cache. "
        "This stdio-only tool never mutates Git or refreshes a Code Map."
    )
    assert f"- `worktree` — {description}\n" in (server.instructions or "")
    assert worktree.description == description
    assert worktree.annotations is not None
    assert worktree.annotations.destructiveHint is True
