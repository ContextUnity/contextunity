"""Fail-closed Forge MCP HTTP transport configuration tests."""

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
from fastmcp.client import Client, StreamableHttpTransport
from fastmcp.exceptions import ToolError


def _run_server_probe(
    tmp_path: Path, host: str, insecure: bool
) -> subprocess.CompletedProcess[str]:
    command = (
        "from contextunity.forge.mcp import server; "
        "server.mcp.run = lambda *args, **kwargs: print(args, kwargs); "
        f"server.run('http', host={host!r}, port=9876)"
    )
    environment = {
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "5",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
    }
    if insecure:
        environment["FORGE_MCP_INSECURE"] = "1"
    return subprocess.run(
        [sys.executable, "-c", command], capture_output=True, env=environment, text=True
    )


def test_http_without_bearer_fails_closed(tmp_path: Path) -> None:
    result = _run_server_probe(tmp_path, "127.0.0.1", insecure=False)

    assert result.returncode != 0
    assert "CU_FORGE_MCP_BEARER" in result.stderr


def test_http_refuses_non_loopback_without_insecure(tmp_path: Path) -> None:
    result = _run_server_probe(tmp_path, "0.0.0.0", insecure=False)

    assert result.returncode != 0
    assert "non-loopback" in result.stderr


def test_http_insecure_flag_allows_non_loopback(tmp_path: Path) -> None:
    result = _run_server_probe(tmp_path, "0.0.0.0", insecure=True)

    assert result.returncode == 0
    assert "'http'" in result.stdout


def test_local_insecure_loopback_does_not_duplicate_client_auth_middleware(tmp_path: Path) -> None:
    command = (
        "from contextunity.forge.mcp.server import create_local_mcp; "
        "from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware; "
        "server = create_local_mcp(); "
        "print(sum(isinstance(item, ForgeMcpAuthMiddleware) for item in server.middleware))"
    )
    result = subprocess.run(
        [sys.executable, "-c", command],
        capture_output=True,
        env={
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "5",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
        },
        text=True,
    )

    assert result.returncode == 0
    assert result.stdout.strip() == "0"


def test_unknown_transport_is_rejected_before_server_run(tmp_path: Path) -> None:
    command = "from contextunity.forge.mcp.server import run; run('invalid')"
    result = subprocess.run(
        [sys.executable, "-c", command],
        capture_output=True,
        env={
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "5",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
        },
        text=True,
    )

    assert result.returncode != 0
    assert "Unsupported MCP transport" in result.stderr


def test_public_run_rejects_stdio_before_local_server_run() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "contextunity.forge", "mcp"],
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "Standalone Forge stdio is unsupported" in result.stderr


async def _wait_for_docs_enqueue_http_server(url: str, process: subprocess.Popen[str]) -> None:
    """Wait until the isolated production HTTP MCP server accepts discovery."""
    for _ in range(50):
        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr is not None else ""
            raise AssertionError(f"documentation HTTP MCP server exited: {stderr}")
        try:
            async with Client(url, timeout=1) as client:
                await client.list_tools()
        except (httpx.HTTPError, RuntimeError):
            await asyncio.sleep(0.1)
        else:
            return
    raise AssertionError("documentation HTTP MCP server did not become ready")


@pytest.mark.asyncio
async def test_http_admin_write_enqueues_docs_and_admin_read_cannot_enqueue(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    """HTTP authorization surrounds the real docs tool dispatch and durable producer boundary."""
    helper = Path(__file__).parents[1] / "support" / "mcp_tool_surface_http_server.py"
    queue_path = tmp_path / "durable-doc-queue.json"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[4],
        env=os.environ
        | {
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "1",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "1",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "1",
            "CU_FORGE_MCP_BEARER": "admin-write-token",
            "CU_TEST_MCP_DOC_QUEUE": str(queue_path),
            "CU_TEST_MCP_PORT": str(unused_tcp_port),
            "HOME": str(tmp_path / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        },
        stderr=subprocess.PIPE,
        text=True,
    )
    expected = {
        "job_id": "00000000-0000-0000-0000-000000000001",
        "status": "queued",
        "sequence": 1,
        "revision": "docs-test-revision",
    }
    try:
        await _wait_for_docs_enqueue_http_server(url, process)
        async with Client(
            StreamableHttpTransport(
                url,
                headers={"Authorization": "Bearer admin-write-token"},
            ),
            timeout=10,
        ) as client:
            accepted = await client.call_tool("enqueue_doc_refresh", {"paths": ["docs/DOC-1A.md"]})
        assert accepted.structured_content == expected
        assert json.loads(queue_path.read_text(encoding="utf-8")) == [
            {"paths": ["docs/DOC-1A.md"], "result": expected}
        ]

        async with Client(
            StreamableHttpTransport(
                url,
                headers={"Authorization": "Bearer admin-read-token"},
            ),
            timeout=10,
        ) as client:
            with pytest.raises(ToolError):
                await client.call_tool("enqueue_doc_refresh", {"paths": ["docs/DOC-1A.md"]})
        assert json.loads(queue_path.read_text(encoding="utf-8")) == [
            {"paths": ["docs/DOC-1A.md"], "result": expected}
        ]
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
