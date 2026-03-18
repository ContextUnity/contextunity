"""Harvester background task — import vendor data via Huey."""

import asyncio

from contextcore import get_context_unit_logger
from huey.contrib.djhuey import task

logger = get_context_unit_logger(__name__)


@task()
def run_harvest_task(supplier_code: str, tenant_id: str = "default"):
    """Run vendor data import pipeline in background.

    Steps: Fetch → Transform → Save to Catalog (all via gRPC).
    """
    from src.modules.harvester.workflow import run_harvest

    logger.info("Harvest task started: supplier=%s tenant=%s", supplier_code, tenant_id)

    result = asyncio.run(run_harvest(supplier_code=supplier_code, tenant_id=tenant_id))

    logger.info("Harvest task completed: %s", result)
    return result
