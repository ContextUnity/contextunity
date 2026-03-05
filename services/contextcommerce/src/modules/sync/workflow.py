"""
Sync Workflow — channel synchronization orchestration.

Plain async function, called by Huey task or management command.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from .activities import sync_to_channel

logger = logging.getLogger(__name__)


async def run_sync(
    channel: str,
    tenant_id: str,
    sync_type: str = "full",
) -> Dict[str, Any]:
    """Execute channel sync pipeline.

    Args:
        channel: Target channel (horoshop, prom, rozetka)
        tenant_id: Tenant identifier
        sync_type: "full" or "incremental"
    """
    return await sync_to_channel(channel, tenant_id, sync_type)
