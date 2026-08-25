"""Start a fresh Forge HTTP MCP server for tool-catalog regression tests."""

from __future__ import annotations

import os

from contextunity.forge.mcp.server import run

if __name__ == "__main__":
    run("http", host="127.0.0.1", port=int(os.environ["CU_TEST_MCP_PORT"]))
