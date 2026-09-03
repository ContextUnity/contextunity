"""Fresh HTTP and stdio error-projection mutation matrix."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol, runtime_checkable

import httpx
import pytest
from fastmcp.client import Client, PythonStdioTransport, StreamableHttpTransport
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError


@runtime_checkable
class _ToolClient(Protocol):
    async def call_tool(self, name: str, arguments: dict[str, object]) -> object: ...


def _tool_client(value: object) -> _ToolClient:
    if not isinstance(value, _ToolClient):
        raise AssertionError("FastMCP client does not provide call_tool")
    return value


def _environment(tmp_path: Path, **overrides: str) -> dict[str, str]:
    environment = dict(os.environ)
    environment.update(
        {
            "CU_FORGE_MCP_RUNTIME_DIR": str(tmp_path / "runtime"),
            "CU_TEST_MCP_ERROR": "domain",
            "HOME": str(tmp_path / "home"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        }
    )
    environment.update(overrides)
    return environment


async def _wait_for_http_server(url: str, process: subprocess.Popen[str]) -> None:
    for _ in range(50):
        if process.poll() is not None:
            stderr = process.stderr.read() if process.stderr is not None else ""
            raise AssertionError(f"error projection server exited: {stderr}")
        try:
            async with Client(url, timeout=1) as client:
                await client.list_tools()
        except (httpx.HTTPError, RuntimeError):
            await asyncio.sleep(0.1)
        else:
            return
    raise AssertionError("error projection HTTP server did not become ready")


@asynccontextmanager
async def _http_client(
    tmp_path: Path,
    port: int,
    *,
    error_name: str,
    bearer: str | None = None,
    malformed: bool = False,
    bearer_observation: Path | None = None,
) -> AsyncGenerator[tuple[_ToolClient, Path], None]:
    helper = Path(__file__).parents[1] / "support" / "mcp_error_projection_server.py"
    observation = tmp_path / "capacity-observation"
    url = f"http://127.0.0.1:{port}/mcp"
    process = subprocess.Popen(
        [sys.executable, str(helper)],
        cwd=Path(__file__).parents[4],
        env=_environment(
            tmp_path,
            CU_TEST_MCP_TRANSPORT="http",
            CU_TEST_MCP_PORT=str(port),
            CU_TEST_MCP_ERROR=error_name,
            CU_TEST_MCP_CAPACITY_OBSERVATION=str(observation),
            CU_TEST_MCP_BEARER_OBSERVATION=(
                str(bearer_observation) if bearer_observation is not None else ""
            ),
        ),
        stderr=subprocess.PIPE,
        text=True,
    )
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    if malformed:
        headers = {"Authorization": "Basic malformed"}
    try:
        await _wait_for_http_server(url, process)
        async with Client(StreamableHttpTransport(url, headers=headers), timeout=10) as client:
            yield _tool_client(client), observation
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


@asynccontextmanager
async def _stdio_client(
    tmp_path: Path, *, error_name: str
) -> AsyncGenerator[tuple[_ToolClient, Path], None]:
    helper = Path(__file__).parents[1] / "support" / "mcp_error_projection_server.py"
    observation = tmp_path / "capacity-observation"
    async with Client(
        PythonStdioTransport(
            helper,
            python_cmd=sys.executable,
            env=_environment(
                tmp_path,
                CU_TEST_MCP_TRANSPORT="stdio",
                CU_TEST_MCP_ERROR=error_name,
                CU_TEST_MCP_CAPACITY_OBSERVATION=str(observation),
            ),
            cwd=str(Path(__file__).parents[4]),
        ),
        timeout=10,
    ) as client:
        yield _tool_client(client), observation


@pytest.mark.asyncio
@pytest.mark.parametrize("bearer,malformed", [(None, False), (None, True)])
async def test_http_auth_failures_remain_canonical_and_skip_capacity(
    tmp_path: Path,
    unused_tcp_port: int,
    bearer: str | None,
    malformed: bool,
) -> None:
    async with _http_client(
        tmp_path,
        unused_tcp_port,
        error_name="domain",
        bearer=bearer,
        malformed=malformed,
    ) as (client, observation):
        with pytest.raises(ToolError) as captured:
            await client.call_tool("get_doc_job_status", {"job_id": "job"})
    assert str(captured.value) == "Authentication required — provide a ContextToken with admin:read"
    assert not observation.exists()


@pytest.mark.asyncio
async def test_http_scope_denial_remains_canonical_and_skips_capacity(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    async with _http_client(
        tmp_path, unused_tcp_port, error_name="domain", bearer="read-token"
    ) as (client, observation):
        with pytest.raises(ToolError) as captured:
            await client.call_tool("enqueue_doc_refresh", {})
    assert str(captured.value) == (
        "Tool 'enqueue_doc_refresh' requires admin:write over HTTP transport."
    )
    assert not observation.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["http", "stdio"])
async def test_typed_domain_error_retains_canonical_payload_over_fresh_transport(
    tmp_path: Path,
    unused_tcp_port: int,
    transport: str,
) -> None:
    manager = (
        _http_client(tmp_path, unused_tcp_port, error_name="domain", bearer="read-token")
        if transport == "http"
        else _stdio_client(tmp_path, error_name="domain")
    )
    async with manager as (client, observation):
        with pytest.raises(ToolError) as captured:
            await client.call_tool("get_doc_job_status", {"job_id": "job"})
    assert str(captured.value) == (
        '{"error_code":"CANONICAL_DOMAIN_ERROR",'
        '"message":"canonical domain message","retryable":false}'
    )
    assert observation.read_text(encoding="utf-8") == "get_doc_job_status"


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["http", "stdio"])
@pytest.mark.parametrize("error_name", ["runtime", "type", "value"])
async def test_unexpected_errors_are_generic_and_secret_free_over_fresh_transport(
    tmp_path: Path,
    unused_tcp_port: int,
    transport: str,
    error_name: str,
) -> None:
    manager = (
        _http_client(tmp_path, unused_tcp_port, error_name=error_name, bearer="read-token")
        if transport == "http"
        else _stdio_client(tmp_path, error_name=error_name)
    )
    async with manager as (client, _observation):
        with pytest.raises(ToolError) as captured:
            await client.call_tool("get_doc_job_status", {"job_id": "job"})
    assert str(captured.value) == "Error calling tool 'get_doc_job_status'"
    assert "secret detail" not in str(captured.value)


@pytest.mark.asyncio
async def test_http_domain_failure_clears_bearer_before_differently_authenticated_success(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    """A canonical failure cannot leak its bearer into the next authenticated call."""
    bearer_observation = tmp_path / "bearer-observation"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"

    async with _http_client(
        tmp_path,
        unused_tcp_port,
        error_name="domain",
        bearer="read-token",
        bearer_observation=bearer_observation,
    ) as (client, _capacity_observation):
        with pytest.raises(ToolError) as captured:
            await client.call_tool("get_doc_job_status", {"job_id": "job"})
        assert str(captured.value) == (
            '{"error_code":"CANONICAL_DOMAIN_ERROR",'
            '"message":"canonical domain message","retryable":false}'
        )

        async with Client(
            StreamableHttpTransport(url, headers={"Authorization": "Bearer write-token"}),
            timeout=10,
        ) as next_client:
            follow_up = await next_client.call_tool("get_doc_job_status", {"job_id": "followup"})
        assert follow_up.structured_content == {"status": "follow-up"}

    assert bearer_observation.read_text(encoding="utf-8").splitlines() == [
        "outer:",
        "inner:read-token",
        "outer:",
        "inner:write-token",
    ]


@pytest.mark.asyncio
async def test_http_handler_cancellation_clears_bearer_before_differently_authenticated_success(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    """A cancelled handler cannot leak its bearer into the next authenticated call."""
    bearer_observation = tmp_path / "bearer-observation"
    url = f"http://127.0.0.1:{unused_tcp_port}/mcp"

    async with _http_client(
        tmp_path,
        unused_tcp_port,
        error_name="cancel",
        bearer="read-token",
        bearer_observation=bearer_observation,
    ) as (client, _capacity_observation):
        with pytest.raises(MCPError) as cancelled:
            await client.call_tool("get_doc_job_status", {"job_id": "job"})
        assert str(cancelled.value) == "Server returned an error response"

        async with Client(
            StreamableHttpTransport(url, headers={"Authorization": "Bearer write-token"}),
            timeout=10,
        ) as next_client:
            follow_up = await next_client.call_tool("get_doc_job_status", {"job_id": "followup"})
        assert follow_up.structured_content == {"status": "follow-up"}

    assert bearer_observation.read_text(encoding="utf-8").splitlines() == [
        "outer:",
        "inner:read-token",
        "outer:",
        "inner:write-token",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", ["http", "stdio"])
async def test_schema_validation_error_is_canonical_and_omits_rejected_input(
    tmp_path: Path,
    unused_tcp_port: int,
    transport: str,
) -> None:
    manager = (
        _http_client(tmp_path, unused_tcp_port, error_name="domain", bearer="read-token")
        if transport == "http"
        else _stdio_client(tmp_path, error_name="domain")
    )
    async with manager as (client, _observation):
        with pytest.raises(ToolError) as captured:
            if transport == "http":
                await client.call_tool("get_doc_job_status", {"job_id": "sensitive-120"})
            else:
                await client.call_tool("code_map_impact", {"limit": 120})
    expected_message = "job_id is invalid" if transport == "http" else "limit must be at most 100"
    assert str(captured.value) == (
        '{"error_code":"FORGE_LOCAL_EVIDENCE_INVALID_ARGUMENT",'
        f'"message":"{expected_message}","retryable":false}}'
    )
    assert "120" not in str(captured.value)
