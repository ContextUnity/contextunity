"""
MCP Tools — Shared utilities.

Helper for optional MCP context logging and safe field access.
"""

from __future__ import annotations

from contextcore import get_context_unit_logger

logger = get_context_unit_logger("mcp.tools")


async def log_info(message: str) -> None:
    """Log to MCP context if available, otherwise to Python logger."""
    try:
        from fastmcp.server.dependencies import CurrentContext

        ctx = CurrentContext.get()
        await ctx.info(message)
    except Exception:
        logger.info(message)


def log_info_sync(message: str) -> None:
    """Synchronous logging helper."""
    logger.info(message)


async def log_progress(current: int, total: int) -> None:
    """Report progress to MCP context if available."""
    try:
        from fastmcp.server.dependencies import CurrentContext

        ctx = CurrentContext.get()
        await ctx.report_progress(current, total)
    except Exception:
        pass


# Fields that may not yet exist in DB (pending migration).
# These are deferred from all queries to avoid ProgrammingError.
# Also defer parent__sale_price since select_related('parent') creates a JOIN.
_DEFERRED_FIELDS = ("sale_price", "parent__sale_price")


def safe_queryset(qs):
    """Defer fields that may not yet be in the DB schema.

    Call this on any Product queryset to avoid ProgrammingError
    when a field exists in the Django model but the migration
    hasn't been applied yet. Also defers the same field on the
    parent relation (used with select_related('parent')).
    """
    return qs.defer(*_DEFERRED_FIELDS)


def safe_sale_price(product) -> float | None:
    """Safely get sale_price from a Product instance.

    Uses a separate DB query (since the field is deferred) and
    catches any error if the column doesn't exist.
    """
    try:
        val = product.__class__.objects.filter(pk=product.pk).values_list("sale_price", flat=True).first()
        return float(val) if val else None
    except Exception:
        return None
