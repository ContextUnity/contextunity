"""Harvester signals - sync dealer products to Brain via Temporal.

Similar to catalogue signals, but for raw DealerProduct data.
"""

from __future__ import annotations

import os

from django.db.models.signals import post_save
from django.dispatch import receiver

from contextcore import get_context_unit_logger

from .models import DealerProduct

logger = get_context_unit_logger(__name__)

# Temporal availability check (one-time)
_temporal_available: bool | None = None


async def _check_temporal_available() -> bool:
    """Check if Temporal server is available (cached)."""
    global _temporal_available
    if _temporal_available is None:
        try:
            from temporalio.client import Client

            temporal_url = os.getenv("TEMPORAL_URL", "localhost:7233")
            client = await Client.connect(temporal_url)
            _temporal_available = True
            await client.close()
        except Exception:
            _temporal_available = False
            logger.info("Temporal not available, brain sync disabled for this session")
    return _temporal_available


# Temporal client singleton
_temporal_client = None

# Feature flag
BRAIN_SYNC_ENABLED = os.getenv("COMMERCE_BRAIN_SYNC_ENABLED", "true").lower() == "true"


async def _get_temporal_client():
    """Get or create Temporal client singleton."""
    global _temporal_client
    if _temporal_client is None:
        from temporalio.client import Client

        temporal_url = os.getenv("TEMPORAL_URL", "localhost:7233")
        _temporal_client = await Client.connect(temporal_url)
    return _temporal_client


@receiver(post_save, sender=DealerProduct)
def sync_dealer_product_to_brain(sender, instance, created, **kwargs):
    """Queue dealer product sync to Brain via Temporal.

    For high-volume harvesting, the signal only enqueues;
    actual processing happens in Temporal workers with retry logic.
    Skips silently if Temporal is not available (one-time check).
    """
    # Skip if disabled
    if not BRAIN_SYNC_ENABLED:
        return

    # Skip if explicitly requested
    if getattr(instance, "_skip_brain_sync", False):
        return

    try:
        from asgiref.sync import async_to_sync

        async def _schedule_workflow():
            # Check Temporal availability once per session
            if not await _check_temporal_available():
                return None

            client = await _get_temporal_client()

            # Use SKU in workflow ID for deduplication
            workflow_id = f"sync-dealer-{instance.dealer_id}-{instance.sku}"

            await client.start_workflow(
                "SyncDealerProductToBrainWorkflow",
                args=[
                    {
                        "dealer_product_id": instance.id,
                        "tenant_id": getattr(instance.dealer, "tenant_id", "default")
                        if instance.dealer
                        else "default",
                    }
                ],
                id=workflow_id,
                task_queue="commerce-tasks",
            )
            return workflow_id

        workflow_id = async_to_sync(_schedule_workflow)()
        if workflow_id:
            logger.debug(f"Queued dealer product {instance.sku} sync: {workflow_id}")

    except Exception as e:
        # Log once and continue - don't block harvesting
        logger.debug(f"Brain sync skipped for {instance.sku}: {e}")
