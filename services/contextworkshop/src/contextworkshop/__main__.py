"""ContextWorkshop MCP Server — entry point.

Usage:
    # stdio mode (Cursor / Claude Desktop)
    python -m contextworkshop

    # streamable-http mode (web clients)
    python -m contextworkshop --http

    # SSE mode (legacy)
    python -m contextworkshop --sse --port 8302
"""

from __future__ import annotations

import sys


def main() -> None:
    """Run MCP server with the requested transport."""
    from contextcore.logging import setup_logging

    from contextworkshop.config import config
    from contextworkshop.mcp.server import mcp

    # Initialize structured logging
    setup_logging(service_name="contextworkshop")

    if "--http" in sys.argv:
        mcp.run(transport="streamable-http", port=config.mcp_port)
    elif "--sse" in sys.argv:
        port = config.mcp_port
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        mcp.run(transport="sse", port=port)
    else:
        # Default: stdio for AI assistants
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
