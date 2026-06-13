"""ContextForge unified MCP server — Documentation, DevTools, and Forge read tools.

Registers tools from two surfaces:
- **Lab tools** (from forge/lab/): docs, devtools, ingestion — folded from workshop.
- **Forge observability tools** (WS-3): traces, tenants, analytics, memory, episodes —
  admin:read via operator bearer.

Transport:
    stdio:            Default, for Cursor / Claude Desktop (trust OS user).
    streamable-http:  On ``ForgeConfig.mcp_port`` (default 8301). Requires
                      ``CU_FORGE_MCP_BEARER`` or verified ContextToken with
                      ``admin:read``. Bind 127.0.0.1 by default.

Security:
    - Devtools (``run_ruff``, ``run_tests``) tagged ``action`` — subprocess only, no Brain token.
    - Ingestion tools require write bearer via ``CU_FORGE_MCP_BEARER``.
    - Brain read tools use the same operator bearer (``BrainAdminClient`` / ``BrainClient``).
    - NO ``mint_service_token`` / ``get_brain_service_token`` calls anywhere in this file.

Port wiring (audit S6): ``ForgeConfig.mcp_port`` passed into ``mcp.run(port=...)``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core.logging import get_contextunit_logger
from fastmcp import FastMCP

logger = get_contextunit_logger(__name__)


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
    """Manage background tasks for the MCP server."""
    monitor_task = asyncio.create_task(_monitor_brain_loop())
    yield
    _ = monitor_task.cancel()
    try:
        await monitor_task
    except asyncio.CancelledError:
        pass


mcp = FastMCP(
    "contextunity.forge",
    lifespan=_server_lifespan,
    instructions=(
        "contextunity.forge — Unified MCP server for ContextForge.\n\n"
        "## Lab Tools (folded from workshop)\n\n"
        "### DevTools (tag: devtools, action)\n"
        "- `run_ruff` — Run ruff linter on a service (local subprocess, no Brain token)\n"
        "- `run_tests` — Run pytest on a service (local subprocess, no Brain token)\n"
        "- `list_services` — List all ContextUnity services\n"
        "- `get_service_structure` — Directory tree of a service\n"
        "- `get_service_fulldoc` — Read the fulldoc for a service\n\n"
        "### Documentation (tag: docs) — requires Brain\n"
        "- `search_docs` — Semantic search across indexed documentation\n"
        "- `get_doc` — Get a document by source path\n"
        "- `list_docs` — List indexed documents\n"
        "- `doc_stats` — Documentation index statistics\n\n"
        "### Ingestion (tag: ingestion) — requires Brain write token\n"
        "- `refresh_docs` — Smart scan & re-index changed docs\n"
        "- `check_staleness` — Detect stale documentation\n"
        "- `cleanup_stale` — Remove vectors for deleted files\n\n"
        "## Forge Observability Tools (tag: observability, admin:read)\n"
        "- `search_traces` — Cross-tenant trace search (AdminSearchTraces)\n"
        "- `get_trace_details` — Full trace by ID (AdminGetTraceDetails)\n"
        "- `list_tenants` — Tenants visible to admin token (ListTenants)\n"
        "- `get_filter_options` — Distinct filter values (AdminGetFilterOptions)\n"
        "- `get_analytics_summary` — Rich analytics summary (AdminGetAnalyticsSummary)\n"
        "- `get_system_analytics` — Cheap aggregates (AdminGetSystemAnalytics)\n"
        "- `get_knowledge_nodes` — Knowledge node listing (AdminGetKnowledgeNodes)\n"
        "- `get_memory_layer_stats` — Memory layer stats (AdminGetMemoryLayerStats)\n"
        "- `search_episodes` — Episodic event search (AdminSearchEpisodes)\n"
    ),
)

# ── Lab tools ──────────────────────────────────────────────────────────────────
from contextunity.forge.lab.mcp.tools import devtools, docs, ingestion  # noqa: E402

devtools.register(mcp)
docs.register(mcp)
ingestion.register(mcp)

# ── Forge observability tools (WS-3) ───────────────────────────────────────────
from contextunity.forge.mcp.tools import observability  # noqa: E402

observability.register(mcp)

__all__ = ["mcp"]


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

    config = get_config()
    effective_port = port if port is not None else config.mcp_port

    if transport in ("http", "sse"):
        insecure = (get_env("FORGE_MCP_INSECURE") or "").strip().lower() in ("1", "true", "yes")
        effective_host = host or get_env("FASTMCP_HOST") or "127.0.0.1"

        # Refuse a non-loopback bind unless the operator explicitly opts in. The
        # MCP surface includes Brain-backed read tools and subprocess action
        # tools, so it must not be network-exposed by default (§7.3).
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

        # Wire the per-request auth gate (WS-7): every HTTP tool call must carry
        # a valid ContextToken bearer with admin:read (admin:write for action
        # tools). stdio carries no HTTP request, so the middleware no-ops there.
        from contextunity.forge.auth.mcp import ForgeMcpAuthMiddleware

        mcp.add_middleware(ForgeMcpAuthMiddleware())

        logger.info(
            "Starting Forge MCP server (%s) on %s:%d", transport, effective_host, effective_port
        )
        mcp.run(
            transport,
            host=effective_host,
            port=effective_port,
            show_banner=False,
        )
    else:
        logger.info("Starting Forge MCP server (stdio)")
        mcp.run("stdio", show_banner=False)
