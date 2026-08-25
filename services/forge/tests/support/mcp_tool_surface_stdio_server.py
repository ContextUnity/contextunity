"""Start a fresh trusted Forge stdio server for tool-catalog regression tests."""

from __future__ import annotations

from contextunity.forge.mcp.server import create_local_mcp

if __name__ == "__main__":
    create_local_mcp().run("stdio", show_banner=False)
