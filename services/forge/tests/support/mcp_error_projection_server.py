"""Run the Forge error/auth/capacity stack over a real test transport."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated, Never, override

import mcp.types as mt
from contextunity.core.exceptions import ContextUnityError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken
from fastmcp import FastMCP
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import Field

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware
from contextunity.forge.auth.operator_bearer import (
    reset_request_operator_bearer,
    resolve_operator_bearer_string,
    set_request_operator_bearer,
)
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
    async def acquire_for_request(
        self, tool_name: str, workspace_id: str | None = None
    ) -> AdmissionLease:
        observation = os.environ.get("CU_TEST_MCP_CAPACITY_OBSERVATION")
        if observation:
            Path(observation).write_text(tool_name, encoding="utf-8")
        return await super().acquire_for_request(tool_name, workspace_id=workspace_id)


class _BearerBoundaryObserver(Middleware):
    """Capture the bearer on one side of the real HTTP auth middleware."""

    def __init__(self, observation: Path, phase: str) -> None:
        self._observation = observation
        self._phase = phase

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        with self._observation.open("a", encoding="utf-8") as stream:
            stream.write(f"{self._phase}:{self._bearer()}\n")
        return await call_next(context)

    def _bearer(self) -> str:
        if self._phase == "inner":
            return resolve_operator_bearer_string()
        reset_token = set_request_operator_bearer(None)
        try:
            previous = reset_token.old_value
        finally:
            reset_request_operator_bearer(reset_token)
        return previous if isinstance(previous, str) else ""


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
    if error_name == "cancel":
        raise asyncio.CancelledError("handler cancellation")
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
    observation = os.environ.get("CU_TEST_MCP_BEARER_OBSERVATION")
    if observation:
        server.middleware.insert(1, _BearerBoundaryObserver(Path(observation), "outer"))
    if require_http_auth:
        mcp_auth.verify_mcp_bearer = _verify_test_bearer
        server.add_middleware(ForgeMcpAuthMiddleware())
    if observation and require_http_auth:
        server.add_middleware(_BearerBoundaryObserver(Path(observation), "inner"))
    server.add_middleware(ForgeMcpCapacityMiddleware(admission))

    @server.tool(name="get_doc_job_status")
    def get_doc_job_status(
        job_id: Annotated[str, Field(max_length=8)],
    ) -> dict[str, str]:
        if job_id == "followup":
            return {"status": "follow-up"}
        _raise_selected_error()
        return {}

    @server.tool(name="enqueue_doc_refresh")
    def enqueue_doc_refresh() -> None:
        _raise_selected_error()

    @server.tool(name="code_map_impact")
    def code_map_impact(
        limit: Annotated[int, Field(ge=1, le=100)],
    ) -> dict[str, int]:
        return {"limit": limit}

    _ = get_doc_job_status, enqueue_doc_refresh, code_map_impact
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
