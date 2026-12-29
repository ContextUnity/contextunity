"""Typed ContextUnity client, lifecycle adapters, and federated tools runtime for Django."""

from __future__ import annotations

from contextunity.core.sdk.client import ContextUnityClient

from .client import contextunity_client
from .tools import RegisteredTool, ToolDispatcher, ToolRegistry, ToolSpec, bind_input
from .tools.auth import (
    extract_cookie_value,
    is_mcp_request_authorized,
    is_mcp_request_authorized_sync,
    is_staff_session_authorized,
    is_staff_session_authorized_sync,
    is_valid_bearer_token,
    session_cookie_name,
)
from .tools.cli import (
    STANDARD_TOOL_SUBCOMMANDS,
    format_envelope_table,
    load_json_arguments,
    render_ascii_table,
    run_django_tools_cli,
)
from .tools.mcp_server import MCP_PROTOCOL_VERSION, McpJsonRpcServer

__all__ = [
    "MCP_PROTOCOL_VERSION",
    "STANDARD_TOOL_SUBCOMMANDS",
    "ContextUnityClient",
    "McpJsonRpcServer",
    "RegisteredTool",
    "ToolDispatcher",
    "ToolRegistry",
    "ToolSpec",
    "bind_input",
    "contextunity_client",
    "extract_cookie_value",
    "format_envelope_table",
    "is_mcp_request_authorized",
    "is_mcp_request_authorized_sync",
    "is_staff_session_authorized",
    "is_staff_session_authorized_sync",
    "is_valid_bearer_token",
    "load_json_arguments",
    "render_ascii_table",
    "run_django_tools_cli",
    "session_cookie_name",
]
