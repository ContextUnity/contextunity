"""
Sync Activities — channel synchronization steps.
"""

from __future__ import annotations

from typing import Any, Dict

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


async def sync_to_channel(
    channel: str,
    tenant_id: str,
    sync_type: str = "full",
) -> Dict[str, Any]:
    """Sync enriched products to external channel.

    Supported channels:
    - horoshop: built-in adapter
    - prom: future adapter
    - rozetka: future adapter

    Returns:
        {"synced": N, "errors": [...], "channel": "..."}
    """
    logger.info("[Sync] Starting %s sync to %s for %s", sync_type, channel, tenant_id)

    if channel == "horoshop":
        from .adapters.horoshop import HoroshopAdapter

        adapter = HoroshopAdapter(tenant_id)
        return await adapter.sync(sync_type)

    elif channel == "prom":
        return {
            "synced": 0,
            "errors": ["Prom sync not implemented"],
            "channel": channel,
        }

    elif channel == "rozetka":
        return {
            "synced": 0,
            "errors": ["Rozetka sync not implemented"],
            "channel": channel,
        }

    else:
        return {
            "synced": 0,
            "errors": [f"Unknown channel: {channel}"],
            "channel": channel,
        }
