"""contextunity.workshop MCP Server — Documentation & DevTools.

Provides semantic doc search (via Brain vectors), devtools (ruff, pytest),
and documentation ingestion/maintenance for the ContextUnity ecosystem.

Transports:
    stdio:            Default, for Cursor / Claude Desktop
    streamable-http:  For web clients, on MCP_PORT (default 8302)
    sse:              Legacy, on configurable port
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from contextunity.core.logging import get_contextunit_logger
from fastmcp import FastMCP

logger = get_contextunit_logger(__name__)


async def monitor_brain_loop() -> None:
    """Periodically check Brain connectivity via gRPC channel state."""
    import grpc
    from contextunity.core import BrainClient

    from contextunity.workshop.config import config
    from contextunity.workshop.core.exceptions import WorkshopConnectorError

    # Silence noisy fastmcp internals (docket task runner)
    get_contextunit_logger("docket").setLevel(logging.WARNING)

    brain_url = config.brain_url
    logger.info("Brain monitor started (target: %s)", brain_url)

    client = BrainClient(host=brain_url, token=config.get_system_token())
    last_state = None  # Track state to log only transitions

    while True:
        try:
            state = client.channel.get_state(try_to_connect=True)

            if state != last_state:
                # State changed — log transition
                if state == grpc.ChannelConnectivity.READY:
                    logger.info("✅ Brain is ONLINE (gRPC ready)")
                elif state == grpc.ChannelConnectivity.TRANSIENT_FAILURE:
                    raise WorkshopConnectorError(
                        f"Brain is unreachable at {brain_url}",
                        connector="grpc",
                        target=brain_url,
                    )
                elif state == grpc.ChannelConnectivity.CONNECTING:
                    logger.info("⏳ Connecting to Brain at %s ...", brain_url)
                elif state == grpc.ChannelConnectivity.IDLE:
                    logger.debug("Brain channel IDLE, will retry")

                last_state = state

        except WorkshopConnectorError as e:
            logger.warning("⚠️ %s", e.message)
            last_state = grpc.ChannelConnectivity.TRANSIENT_FAILURE

        except Exception as e:
            logger.warning("Monitor unexpected error: %s", e)

        await asyncio.sleep(10)


@asynccontextmanager
async def server_lifespan(_server: FastMCP) -> AsyncGenerator[None]:
    """Manage background tasks for the MCP server."""
    monitor_task = asyncio.create_task(monitor_brain_loop())
    yield
    _ = monitor_task.cancel()
    try:
        await monitor_task
    except asyncio.CancelledError:
        pass


mcp = FastMCP(
    "contextunity.workshop",
    lifespan=server_lifespan,
    instructions=(
        "contextunity.workshop — Documentation & DevTools for ContextUnity.\n\n"
        "## Available Tools\n\n"
        "### DevTools (tag: devtools)\n"
        "- `run_ruff` — Run ruff linter on a service\n"
        "- `run_tests` — Run pytest on a service\n"
        "- `list_services` — List all ContextUnity services\n"
        "- `get_service_structure` — Directory tree of a service\n"
        "- `get_service_fulldoc` — Read the fulldoc for a service\n\n"
        "### Documentation (tag: docs) — requires Brain\n"
        "- `search_docs` — Semantic search across indexed documentation\n"
        "- `get_doc` — Get a document by source path\n"
        "- `list_docs` — List indexed documents\n"
        "- `doc_stats` — Documentation index statistics\n\n"
        "### Ingestion (tag: ingestion) — requires Brain\n"
        "- `refresh_docs` — Smart scan & re-index changed docs\n"
        "- `check_staleness` — Detect stale documentation\n"
        "- `cleanup_stale` — Remove vectors for deleted files\n"
    ),
)

# Register tool modules
from contextunity.workshop.mcp.tools import devtools, docs, ingestion  # noqa: E402

devtools.register(mcp)
docs.register(mcp)
ingestion.register(mcp)

__all__ = ["mcp"]
