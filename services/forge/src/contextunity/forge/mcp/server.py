"""ContextForge MCP server for the Brain-backed ``_doc`` tenant.

The public MCP surface is deliberately narrow: semantic document reads plus
durable refresh, delete, rename enqueue/status metadata. Filesystem discovery, ingestion,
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
    - Document reads use the operator bearer and the fixed documentation tenant.

Port wiring (audit S6): ``ForgeConfig.mcp_port`` passed into ``mcp.run(port=...)``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core.logging import get_contextunit_logger
from fastmcp import FastMCP

from contextunity.forge.auth.mcp import HTTP_TOOL_PERMISSIONS
from contextunity.forge.config import get_config as _get_forge_config
from contextunity.forge.lab.mcp.tools import cell_edges, doc_job_tools, docs

logger = get_contextunit_logger(__name__)

_REMOTE_TOOL_DESCRIPTIONS = {
    "search_docs": "Semantic search; optional service is an exact component such as brain or forge",
    "get_doc": "Read indexed chunks by source path",
    "get_doc_job_status": "Poll bounded durable job metadata",
    "enqueue_doc_delete": "Queue exact documentation deletion metadata",
    "enqueue_doc_refresh": "Queue refresh/cleanup metadata and return a job id",
    "enqueue_doc_rename": "Queue exact documentation rename metadata",
    "traverse_cell_graph": "Read authorized CellEdge topology",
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


def _create_mcp(*, include_workspace_tools: bool) -> FastMCP:
    """Create one transport-specific Forge MCP registration set.

    HTTP/SSE receives Brain-backed documentation tools and read-only CellEdge
    traversal. The stdio-only instance additionally receives local checkout tools,
    so they are absent from remote discovery rather than merely denied after registration.
    """
    instructions = (
        "contextunity.forge — bounded `_doc` tenant tools.\n\n" + _render_remote_tool_instructions()
    )
    if include_workspace_tools:
        instructions += (
            "- `code_map_build` / `code_map_query` — Local source graph\n"
            "- `ast_grep_search` — Bounded structural source search\n"
            "- `session_checkpoint` — Enqueue graph/docs jobs with resumable subscriptions\n"
            "- `get_workspace_job_status` — Read bounded local maintenance status\n"
            "- `subscribe_workspace_job` / `read_workspace_job_events` — Pull redacted events\n"
            "- `acknowledge_workspace_job_events` — Advance a scoped local cursor\n"
        )
    server = FastMCP(
        "contextunity.forge",
        lifespan=_server_lifespan,
        instructions=instructions,
        mask_error_details=True,
    )
    from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware

    server.add_middleware(ContextUnityMcpErrorMiddleware())
    docs.register(server)
    doc_job_tools.register(server)
    cell_edges.register(server)
    if include_workspace_tools:
        from contextunity.forge.lab.mcp.tools.workspace import register as register_workspace_tools

        register_workspace_tools(server)
    return server


mcp = _create_mcp(include_workspace_tools=False)


def create_local_mcp() -> FastMCP:
    """Create the trusted stdio server from the resolved C0 local-evidence gate."""
    return _create_mcp(include_workspace_tools=_get_forge_config().workspace_tools_enabled)


# HTTP/SSE always uses ``mcp`` above, so no environment value can register
# checkout tools remotely.
local_mcp = create_local_mcp()

__all__ = ["create_local_mcp", "local_mcp", "mcp", "run"]


def run(transport: str = "stdio", *, port: int | None = None, host: str | None = None) -> None:
    """Run the unified Forge MCP server.

    Args:
        transport: ``"stdio"``, ``"http"``, or ``"sse"``.
        port: Override port for HTTP transport. Defaults to ``ForgeConfig.mcp_port``.

    Port wiring (audit S6): ``ForgeConfig.mcp_port`` is wired in here so the
    previously unused ``MCP_PORT`` env var / config field takes effect.
    """
    from contextunity.core.config import get_env

    from contextunity.forge.config import get_config

    if transport not in {"stdio", "http", "sse"}:
        raise ValueError(f"Unsupported MCP transport: {transport!r}")

    config = get_config()
    effective_port = port if port is not None else config.mcp_port

    server = local_mcp if transport == "stdio" else mcp
    if transport in ("http", "sse"):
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

        # Development mode may relax bind/startup configuration, never per-request
        # authorization. HTTP/SSE always installs the closed ContextToken gate;
        # stdio trust is owned by the separate local_mcp server above.
        from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware

        server.add_middleware(ForgeMcpAuthMiddleware())

        logger.info(
            "Starting Forge MCP server (%s) on %s:%d", transport, effective_host, effective_port
        )
        server.run(
            transport,
            host=effective_host,
            port=effective_port,
            show_banner=False,
        )
    else:
        logger.info("Starting Forge MCP server (stdio)")
        server.run("stdio", show_banner=False)
