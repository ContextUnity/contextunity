"""ContextForge MCP server for bounded Brain memory and documentation tools.

The public MCP surface includes canonical memory reads, consolidation, and durable documentation
refresh, delete, rename enqueue/status metadata. Filesystem discovery, ingestion,
subprocess devtools, full-corpus diagnostics, and observability remain CLI
operations so an MCP request never owns a long-running task.

Transport:
    stdio:            Default, for Cursor / Claude Desktop (trust OS user).
    streamable-http:  On ``ForgeConfig.mcp_port`` (default 8301). Requires
                      ``CU_FORGE_MCP_BEARER`` resolving to a verified ContextToken
                      with the tool-specific ``HTTP_TOOL_PERMISSIONS`` capability.
                      Bind 127.0.0.1 by default.

Security:
    - Refresh enqueue requires the write bearer over HTTP.
    - Job status uses the operator bearer without exposing source content.

Port wiring (audit S6): ``ForgeConfig.mcp_port`` passed into ``mcp.run(port=...)``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

from contextunity.core.logging import get_contextunit_logger
from fastmcp import FastMCP

from contextunity.forge.auth.mcp import HTTP_TOOL_PERMISSIONS
from contextunity.forge.config import get_config as _get_forge_config
from contextunity.forge.lab.mcp.tools import (
    cell_edges,
    consolidation,
    doc_job_tools,
    engrams,
    memory,
)
from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)

logger = get_contextunit_logger(__name__)

_REMOTE_TOOL_DESCRIPTIONS = {
    "get_doc_job_status": "Poll bounded durable job metadata",
    "enqueue_doc_delete": "Queue exact documentation deletion metadata",
    "enqueue_doc_refresh": "Queue refresh/cleanup metadata and return a job id",
    "enqueue_doc_rename": "Queue exact documentation rename metadata",
    "search_cells": "Search scoped Cells with one canonical terminal summary",
    "retrieve_context_explanation": "Read a redacted graph-first retrieval explanation",
    "start_consolidation": "Trigger Brain policy; Brain also requires admin:write",
    "get_consolidation_run": "Read canonical redacted consolidation status",
    "explain_consolidation_run": "Read canonical redacted consolidation explanation",
    "traverse_cell_graph": "Read authorized CellEdge topology",
    "get_engram_view": "Read an exact parent-pinned Engram View",
    "focus_engram_view": "Read one addressable Engram View line",
    "expand_engram_view": "Expand one closed Engram View evidence reference",
}


def _render_remote_tool_instructions() -> str:
    """Render the remote registry and its canonical permissions from one owner."""
    if set(_REMOTE_TOOL_DESCRIPTIONS) != set(HTTP_TOOL_PERMISSIONS):
        raise RuntimeError("Forge MCP tool descriptions do not match the HTTP permission registry")
    return "".join(
        f"- `{tool_name}` — {_REMOTE_TOOL_DESCRIPTIONS[tool_name]}; requires `{permission}`\n"
        for tool_name, permission in HTTP_TOOL_PERMISSIONS.items()
    )


async def _monitor_brain_loop() -> None:
    """Periodically check Brain connectivity via gRPC channel state."""
    import grpc
    from contextunity.core import BrainClient

    from contextunity.forge.config import get_config
    from contextunity.forge.lab.core.exceptions import ForgeLabConnectorError

    # Silence noisy fastmcp internals (docket task runner)
    get_contextunit_logger("docket").setLevel(logging.WARNING)

    config = get_config()
    brain_url = config.brain_url
    logger.info("Brain monitor started (target: %s)", brain_url)

    client = BrainClient(host=brain_url, token=None)
    last_state = None  # Track state to log only transitions

    while True:
        try:
            state = client.channel.get_state(try_to_connect=True)

            if state != last_state:
                if state == grpc.ChannelConnectivity.READY:
                    logger.info("Brain is ONLINE (gRPC ready)")
                elif state == grpc.ChannelConnectivity.TRANSIENT_FAILURE:
                    raise ForgeLabConnectorError(
                        f"Brain is unreachable at {brain_url}",
                        connector="grpc",
                        target=brain_url,
                    )
                elif state == grpc.ChannelConnectivity.CONNECTING:
                    logger.info("Connecting to Brain at %s ...", brain_url)
                elif state == grpc.ChannelConnectivity.IDLE:
                    logger.debug("Brain channel IDLE, will retry")

                last_state = state

        except ForgeLabConnectorError as e:
            logger.warning("%s", e.message)
            last_state = grpc.ChannelConnectivity.TRANSIENT_FAILURE

        except Exception as e:
            logger.warning("Monitor unexpected error: %s", e)

        await asyncio.sleep(10)


@asynccontextmanager
async def _server_lifespan(_server: FastMCP) -> AsyncGenerator[None, None]:
    """Run bounded Brain monitoring without owning documentation writes."""
    monitor_task = asyncio.create_task(_monitor_brain_loop())
    try:
        yield
    finally:
        _ = monitor_task.cancel()
        await asyncio.gather(monitor_task, return_exceptions=True)


def _create_mcp(
    *,
    include_workspace_tools: bool,
    require_http_auth: bool,
    capacity_middleware: ForgeMcpCapacityMiddleware,
) -> FastMCP:
    """Create one transport-specific Forge MCP registration set.

    HTTP/SSE receives documentation jobs, memory reads, and the consolidation trigger.
    The stdio-only instance additionally receives local checkout tools,
    so they are absent from remote discovery rather than merely denied after registration.
    """
    instructions = (
        "contextunity.forge — bounded Brain memory and documentation tools.\n\n"
        + _render_remote_tool_instructions()
    )
    if include_workspace_tools:
        instructions += (
            "- `search_docs` / `get_doc` — Current canonical `_doc` records\n"
            "- `code_map_build` / `code_map_query` — Local source graph\n"
            "- `code_map_prove_removal` — Bounded static negative proof\n"
            "- `ast_grep_search` — Bounded structural source search\n"
            "- `session_checkpoint` — Enqueue graph/docs jobs with resumable subscriptions\n"
            "- `get_workspace_job_status` — Read bounded local maintenance status\n"
            "- `subscribe_workspace_job` / `read_workspace_job_events` — Pull redacted events\n"
            "- `acknowledge_workspace_job_events` — Advance a scoped local cursor\n"
            "- `worktree` — List or initialize same-common-dir worktree manifests, compare two "
            "persisted Code Map snapshots, or purge one admitted orphan worktree cache. This "
            "stdio-only tool never mutates Git or refreshes a Code Map.\n"
        )
    server = FastMCP(
        "contextunity.forge",
        lifespan=_server_lifespan,
        instructions=instructions,
        mask_error_details=True,
    )
    from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware

    # FastMCP installs its own dereference middleware during construction. Insert
    # typed error adaptation ahead of it so every downstream failure is bounded.
    server.middleware.insert(0, ContextUnityMcpErrorMiddleware())
    if require_http_auth:
        from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware

        server.add_middleware(ForgeMcpAuthMiddleware())
    server.add_middleware(capacity_middleware)
    doc_job_tools.register(server)
    memory.register(server)
    consolidation.register(server)
    cell_edges.register(server)
    engrams.register(server)
    if include_workspace_tools:
        from contextunity.forge.lab.mcp.tools import docs
        from contextunity.forge.lab.mcp.tools.workspace import register as register_workspace_tools

        docs.register(server)
        register_workspace_tools(server)
    return server


_capacity_admission = McpCapacityAdmission(CapacitySettings.from_config(_get_forge_config()))
_capacity_admission.initialize()
_remote_capacity_middleware = ForgeMcpCapacityMiddleware(_capacity_admission)
mcp = _create_mcp(
    include_workspace_tools=False,
    require_http_auth=True,
    capacity_middleware=_remote_capacity_middleware,
)


def _local_workspace_id() -> str:
    """Resolve the launcher-owned local workspace only when its queue is needed."""
    from contextunity.forge.workspace.service import current_workspace

    return current_workspace().workspace_id


def create_local_mcp() -> FastMCP:
    """Create the trusted stdio server from the resolved C0 local-evidence gate."""
    return _create_mcp(
        include_workspace_tools=_get_forge_config().workspace_tools_enabled,
        require_http_auth=False,
        capacity_middleware=ForgeMcpCapacityMiddleware(_capacity_admission, _local_workspace_id),
    )


# HTTP/SSE always uses ``mcp`` above, so no environment value can register
# checkout tools remotely.
local_mcp = create_local_mcp()

__all__ = ["create_local_mcp", "local_mcp", "mcp", "run"]


def run(
    transport: Literal["stdio", "http", "sse"] = "stdio",
    *,
    port: int | None = None,
    host: str | None = None,
) -> None:
    """Run the network Forge MCP server.

    Args:
        transport: ``"http"`` or ``"sse"``. Stdio is CLI-supervised only.
        port: Override port for HTTP transport. Defaults to ``ForgeConfig.mcp_port``.

    Port wiring (audit S6): ``ForgeConfig.mcp_port`` is wired in here so the
    previously unused ``MCP_PORT`` env var / config field takes effect.
    """
    from contextunity.core.config import get_env

    from contextunity.forge.config import get_config

    if transport == "stdio":
        raise RuntimeError(
            "Standalone Forge stdio is unsupported; use `contextunity local mcp` "
            "for the supervised writer lifecycle"
        )
    if transport not in {"http", "sse"}:
        raise ValueError(f"Unsupported MCP transport: {transport!r}")

    config = get_config()
    effective_port = port if port is not None else config.mcp_port

    insecure = (get_env("FORGE_MCP_INSECURE") or "").strip().lower() in ("1", "true", "yes")
    effective_host = host or get_env("FASTMCP_HOST") or "127.0.0.1"

    # Refuse a non-loopback bind unless the operator explicitly opts in. The
    # MCP surface includes Brain-backed `_doc` reads and refresh enqueue,
    # so it must not be network-exposed by default.
    if effective_host not in ("127.0.0.1", "localhost", "::1") and not insecure:
        raise RuntimeError(
            f"Refusing to bind Forge MCP HTTP to non-loopback host {effective_host!r} "
            "without FORGE_MCP_INSECURE=1. Bind 127.0.0.1 or set the insecure flag."
        )

        # Fail closed: HTTP/SSE transport must have an auth mechanism configured.
        # Today that is a shared bearer (CU_FORGE_MCP_BEARER) verified by
        # forge.auth.mcp.check_mcp_tool_access. Without it the tools would be
        # callable unauthenticated over the network.
    bearer = (get_env("CU_FORGE_MCP_BEARER") or "").strip()
    if not bearer and not insecure:
        raise RuntimeError(
            "Forge MCP HTTP transport started without CU_FORGE_MCP_BEARER. "
            "Run `contextunity local up` or set CU_FORGE_MCP_BEARER."
        )

    logger.info(
        "Starting Forge MCP server (%s) on %s:%d", transport, effective_host, effective_port
    )
    mcp.run(
        transport,
        host=effective_host,
        port=effective_port,
        show_banner=False,
    )
