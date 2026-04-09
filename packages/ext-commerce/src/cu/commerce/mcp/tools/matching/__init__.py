"""
MCP Tools — Product Matching.

Link/unlink supplier products to Oscar products. Find match candidates.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from . import mutate, query


def register(mcp):
    """Register all matching tools on the given FastMCP server."""
    query.register(mcp)
    mutate.register(mcp)
