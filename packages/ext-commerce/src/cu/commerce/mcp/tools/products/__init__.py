"""
MCP Tools — Oscar Products (catalogue).

Query, search, and edit Oscar Products with variants, categories, brands.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from . import export, mutate, progress, query


def register(mcp):
    """Register all product tools on the given FastMCP server."""
    query.register(mcp)
    mutate.register(mcp)
    export.register(mcp)
    progress.register(mcp)
