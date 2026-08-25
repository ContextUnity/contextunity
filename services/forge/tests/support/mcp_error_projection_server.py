"""Run the Forge error/auth/capacity stack over a real test transport."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Never, override

from contextunity.core.exceptions import ContextUnityError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken
from fastmcp import FastMCP

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware
from contextunity.forge.mcp.capacity import (
    AdmissionLease,
    CapacitySettings,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware


class _RecordingAdmission(McpCapacityAdmission):
    """Expose real capacity entry to the parent transport test."""

    @override
    async def acquire_for_request(self, tool_name: str) -> AdmissionLease:
        observation = os.environ.get("CU_TEST_MCP_CAPACITY_OBSERVATION")
        if observation:
            Path(observation).write_text(tool_name, encoding="utf-8")
        return await super().acquire_for_request(tool_name)


def _verify_test_bearer(bearer: str | None) -> ContextToken | None:
    if bearer == "read-token":
        return ContextToken(token_id="read", permissions=(Permissions.ADMIN_READ,))
    if bearer == "write-token":
        return ContextToken(
            token_id="write",
            permissions=(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
        )
    return None


def _raise_selected_error() -> Never:
    error_name = os.environ["CU_TEST_MCP_ERROR"]
    if error_name == "domain":
        raise ContextUnityError("canonical domain message", code="CANONICAL_DOMAIN_ERROR")
    if error_name == "runtime":
        raise RuntimeError("runtime secret detail")
    if error_name == "type":
        raise TypeError("type secret detail")
    if error_name == "value":
        raise ValueError("value secret detail")
    raise RuntimeError(f"unknown error selector: {error_name}")


def _server(*, require_http_auth: bool) -> FastMCP:
    admission = _RecordingAdmission(
        CapacitySettings(
            runtime_dir=Path(os.environ["CU_FORGE_MCP_RUNTIME_DIR"]),
            global_limit=1,
            heavy_limit=1,
            long_poll_limit=1,
        )
    )
    server = FastMCP("error-projection", mask_error_details=True)
    server.middleware.insert(0, ContextUnityMcpErrorMiddleware())
    if require_http_auth:
        mcp_auth.verify_mcp_bearer = _verify_test_bearer
        server.add_middleware(ForgeMcpAuthMiddleware())
    server.add_middleware(ForgeMcpCapacityMiddleware(admission))

    @server.tool(name="get_doc_job_status")
    def get_doc_job_status(job_id: str) -> dict[str, str]:
        _ = job_id
        _raise_selected_error()
        return {}

    @server.tool(name="enqueue_doc_refresh")
    def enqueue_doc_refresh() -> None:
        _raise_selected_error()

    _ = get_doc_job_status, enqueue_doc_refresh
    return server


if __name__ == "__main__":
    transport = os.environ["CU_TEST_MCP_TRANSPORT"]
    if transport == "http":
        _server(require_http_auth=True).run(
            "http",
            host="127.0.0.1",
            port=int(os.environ["CU_TEST_MCP_PORT"]),
            show_banner=False,
        )
    elif transport == "stdio":
        _server(require_http_auth=False).run("stdio", show_banner=False)
    else:
        raise RuntimeError(f"unsupported transport: {transport}")
