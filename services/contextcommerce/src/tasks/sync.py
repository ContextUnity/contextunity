"""Channel sync background task via Huey."""

import asyncio

from contextcore import get_context_unit_logger
from huey.contrib.djhuey import task

logger = get_context_unit_logger(__name__)


@task()
def run_sync_task(
    channel: str = "horoshop",
    tenant_id: str = "default",
    sync_type: str = "full",
):
    """Sync products to external channel in background.

    Channels: horoshop, prom, rozetka.
    """
    from src.modules.sync.workflow import run_sync

    logger.info("Sync task started: channel=%s tenant=%s type=%s", channel, tenant_id, sync_type)

    result = asyncio.run(run_sync(channel=channel, tenant_id=tenant_id, sync_type=sync_type))

    logger.info("Sync task completed: %s", result)
    return result
