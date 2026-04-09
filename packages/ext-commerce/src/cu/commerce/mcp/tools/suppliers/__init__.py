"""
MCP Tools — Supplier / Dealer Products (harvester).

Search, inspect, and manage DealerProducts (supplier inventory).

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from . import export, query


def register(mcp):
    """Register all supplier tools on the given FastMCP server."""
    query.register(mcp)
    export.register(mcp)
