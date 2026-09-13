"""HTTP MCP CellEdge traversal contract tests."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

import httpx
import pytest
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.permissions import Permissions
from contextunity.core.types import JsonDict
from fastmcp.client import Client, StreamableHttpTransport
from fastmcp.exceptions import ToolError

_TEST_PLATFORM_SECRET = "cell-edge-http-test-platform-secret"


def _signed_brain_read_bearer() -> str:
    bearer, token, _expires_at = mint_local_operator_token(platform_secret=_TEST_PLATFORM_SECRET)
    assert token.has_permission(Permissions.BRAIN_READ)
    return bearer


async def _wait_for_http_server(url: str, process: subprocess.Popen[str]) -> None:
    """Wait until the isolated production HTTP MCP server accepts discovery."""
    for _ in range(50):
        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr is not None else ""
            raise AssertionError(f"CellEdge HTTP MCP server exited: {stderr}")
        try:
            async with Client(url, timeout=1) as client:
                await client.list_tools()
        except (httpx.HTTPError, RuntimeError):
            await asyncio.sleep(0.1)
        else:
            return
    raise AssertionError("CellEdge HTTP MCP server did not become ready")


async def _wait_for_path(path: Path) -> None:
    for _ in range(50):
        if path.exists():
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"expected test boundary signal at {path}")


async def _call_traverse_cell_graph(
    url: str,
    bearer: str,
    request: JsonDict,
):
    async with Client(
        StreamableHttpTransport(url, headers={"Authorization": f"Bearer {bearer}"}),
        timeout=10,
    ) as client:
        return await client.call_tool("traverse_cell_graph", {"request": request})


@pytest.mark.asyncio
async def test_http_brain_read_traverses_exact_typed_cell_edge_topology(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    helper = Path(__file__).parents[1] / "support" / "mcp_tool_surface_http_server.py"
    receipt_path = tmp_path / "cell-edge-traversal.json"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"
    bearer = _signed_brain_read_bearer()
    request: JsonDict = {
        "tenant_id": "tenant-a",
        "entrypoint_ids": ["11111111-1111-1111-1111-111111111111"],
        "relations": ["SUPPORTS"],
        "scope": {"mode": "tenant"},
        "max_hops": 2,
        "limit": 8,
    }
    expected: JsonDict = {
        "nodes": [
            {
                "cell_id": "11111111-1111-1111-1111-111111111111",
                "cell_kind": "concept",
                "scope_path": "portable.test",
                "source_type": "test",
                "visibility": "tenant",
                "display_label": "entry",
            },
            {
                "cell_id": "22222222-2222-2222-2222-222222222222",
                "cell_kind": "concept",
                "scope_path": "portable.test",
                "source_type": "test",
                "visibility": "tenant",
                "display_label": "neighbor",
            },
        ],
        "edges": [
            {
                "edge_id": "33333333-3333-3333-3333-333333333333",
                "revision_id": "44444444-4444-4444-4444-444444444444",
                "content_hash": "a" * 64,
                "source_cell_id": "11111111-1111-1111-1111-111111111111",
                "target_cell_id": "22222222-2222-2222-2222-222222222222",
                "relation": "SUPPORTS",
                "weight": 0.75,
                "depth": 1,
                "evidence_refs": [],
                "review": {"review_state": "not_required", "review_ref": None},
                "origin": "api",
            }
        ],
        "truncated": False,
    }
    expected_typed_request: JsonDict = {
        **request,
        "scope": {"mode": "tenant", "path": None, "max_depth": None},
    }
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[4],
        env=os.environ
        | {
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_FORGE_MCP_BEARER": bearer,
            "CU_PLATFORM_SECRET": _TEST_PLATFORM_SECRET,
            "CU_TEST_MCP_CELL_EDGE_RECEIPT": str(receipt_path),
            "CU_TEST_MCP_PORT": str(unused_tcp_port),
            "HOME": str(tmp_path / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        },
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        await _wait_for_http_server(url, process)
        async with Client(
            StreamableHttpTransport(
                url,
                headers={"Authorization": f"Bearer {bearer}"},
            ),
            timeout=10,
        ) as client:
            accepted = await client.call_tool("traverse_cell_graph", {"request": request})

        assert accepted.structured_content == expected
        assert json.loads(receipt_path.read_text(encoding="utf-8")) == {
            "close_count": 1,
            "request": expected_typed_request,
        }
    finally:
        if process.poll() is None:
            process.terminate()
        with suppress(subprocess.TimeoutExpired):
            await asyncio.to_thread(process.wait, timeout=5)
        if process.poll() is None:
            process.kill()
            await asyncio.to_thread(process.wait)
        if process.stderr is not None:
            process.stderr.close()


@pytest.mark.asyncio
async def test_http_brain_traversal_capacity_rejects_contention_then_reuses_slot(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    helper = Path(__file__).parents[1] / "support" / "mcp_tool_surface_http_server.py"
    receipt_path = tmp_path / "cell-edge-traversal.json"
    started_path = tmp_path / "cell-edge-started"
    release_path = tmp_path / "cell-edge-release"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"
    bearer = _signed_brain_read_bearer()
    request: JsonDict = {
        "tenant_id": "tenant-a",
        "entrypoint_ids": ["11111111-1111-1111-1111-111111111111"],
        "scope": {"mode": "tenant"},
        "max_hops": 1,
        "limit": 1,
    }
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[4],
        env=os.environ
        | {
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_FORGE_MCP_BEARER": bearer,
            "CU_PLATFORM_SECRET": _TEST_PLATFORM_SECRET,
            "CU_TEST_MCP_CELL_EDGE_RECEIPT": str(receipt_path),
            "CU_TEST_MCP_CELL_EDGE_HOLD_STARTED": str(started_path),
            "CU_TEST_MCP_CELL_EDGE_HOLD_RELEASE": str(release_path),
            "CU_TEST_MCP_PORT": str(unused_tcp_port),
            "HOME": str(tmp_path / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        },
        stderr=subprocess.PIPE,
        text=True,
    )
    first: asyncio.Task[object] | None = None
    try:
        await _wait_for_http_server(url, process)
        first = asyncio.create_task(_call_traverse_cell_graph(url, bearer, request))
        await _wait_for_path(started_path)
        with pytest.raises(ToolError) as rejected:
            await _call_traverse_cell_graph(url, bearer, request)
        assert json.loads(str(rejected.value)) == {
            "error_code": "FORGE_MCP_CAPACITY",
            "message": "Forge MCP capacity is temporarily exhausted",
            "remedy": "Retry after 100-500 ms with randomized jitter.",
            "retryable": True,
        }

        release_path.touch()
        first_result = await first
        assert first_result.structured_content is not None
        reused = await _call_traverse_cell_graph(url, bearer, request)
        assert reused.structured_content is not None
    finally:
        release_path.touch()
        if first is not None:
            await asyncio.gather(first, return_exceptions=True)
        if process.poll() is None:
            process.terminate()
        with suppress(subprocess.TimeoutExpired):
            await asyncio.to_thread(process.wait, timeout=5)
        if process.poll() is None:
            process.kill()
            await asyncio.to_thread(process.wait)
        if process.stderr is not None:
            process.stderr.close()
