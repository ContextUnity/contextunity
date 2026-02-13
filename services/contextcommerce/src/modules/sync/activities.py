"""
Sync Activities - Individual units of work.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from temporalio import activity

logger = logging.getLogger(__name__)


@activity.defn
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
    logger.info(f"[Sync] Starting {sync_type} sync to {channel} for {tenant_id}")

    if channel == "horoshop":
        from .adapters.horoshop import HoroshopAdapter

        adapter = HoroshopAdapter(tenant_id)
        return await adapter.sync(sync_type)

    elif channel == "prom":
        # Future implementation
        return {
            "synced": 0,
            "errors": ["Prom sync not implemented"],
            "channel": channel,
        }

    elif channel == "rozetka":
        # Future implementation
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
