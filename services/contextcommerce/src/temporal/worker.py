"""Temporal worker for ContextCommerce Brain sync.

Runs workflows and activities for syncing Commerce data to Brain.
This worker should be started alongside Django for full integration.

Usage:
    uv run python -m temporal.worker
    # OR with mise:
    mise run commerce_worker
"""

from __future__ import annotations

import asyncio
import os
import sys

# Ensure Django is configured before importing models
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from contextcore import get_context_unit_logger  # noqa: E402
from modules.matcher.activities import (  # noqa: E402
    execute_duckdb_match,
    execute_router_rlm_match,
    export_catalogs,
    save_exact_matches,
)
from modules.matcher.workflow import ProductMatchingWorkflow  # noqa: E402
from temporalio.client import Client  # noqa: E402
from temporalio.worker import Worker  # noqa: E402

from .activities.brain_sync import (  # noqa: E402
    fetch_dealer_product,
    fetch_product,
    generate_embedding,
    upsert_to_brain,
)
from .workflows.brain_sync import (  # noqa: E402
    SyncDealerProductToBrainWorkflow,
    SyncProductToBrainWorkflow,
)

logger = get_context_unit_logger(__name__)

TASK_QUEUE = "commerce-tasks"


async def main():
    """Start the Commerce Temporal worker."""
    from core.endpoints import get_temporal_url

    temporal_url = get_temporal_url()

    logger.info("Connecting to Temporal at %s...", temporal_url)
    client = await Client.connect(temporal_url)

    # Register Commerce activities
    commerce_activities = [
        fetch_product,
        fetch_dealer_product,
        generate_embedding,
        upsert_to_brain,
    ]

    # Run commerce worker
    commerce_worker = Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[
            SyncProductToBrainWorkflow,
            SyncDealerProductToBrainWorkflow,
        ],
        activities=commerce_activities,
    )

    # Register Matcher activities
    matcher_activities = [
        export_catalogs,
        execute_duckdb_match,
        save_exact_matches,
        execute_router_rlm_match,
    ]

    # Run matcher worker
    matcher_worker = Worker(
        client,
        task_queue="matcher-tasks",
        workflows=[
            ProductMatchingWorkflow,
        ],
        activities=matcher_activities,
    )

    logger.info(f"Commerce worker starting on queues: '{TASK_QUEUE}', 'matcher-tasks'...")
    logger.info("  Workflows: SyncProductToBrainWorkflow, SyncDealerProductToBrainWorkflow, ProductMatchingWorkflow")

    await asyncio.gather(
        commerce_worker.run(),
        matcher_worker.run(),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker shutdown requested")
        sys.exit(0)
