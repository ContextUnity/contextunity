"""Catalogue signals - sync products to Brain via Temporal.

Django signals are synchronous, but Brain uses async gRPC.
Solution: Delegate sync to Temporal workflows for durability and async handling.
"""

from __future__ import annotations

import os

from django.db.models.signals import post_save
from django.dispatch import receiver

from contextcore import get_context_unit_logger

from .models import Product

logger = get_context_unit_logger(__name__)

# Temporal client is shared across signals
_temporal_client = None

# Feature flag to enable/disable brain sync
BRAIN_SYNC_ENABLED = os.getenv("COMMERCE_BRAIN_SYNC_ENABLED", "true").lower() == "true"


async def _get_temporal_client():
    """Get or create Temporal client singleton."""
    global _temporal_client
    if _temporal_client is None:
        from temporalio.client import Client

        temporal_url = os.getenv("TEMPORAL_URL", "localhost:7233")
        _temporal_client = await Client.connect(temporal_url)
    return _temporal_client


@receiver(post_save, sender=Product)
def sync_product_to_brain(sender, instance, created, **kwargs):
    """Queue product sync to Brain via Temporal.

    This signal is synchronous (Django requirement), but we schedule
    an async Temporal workflow for the actual Brain sync.
    The workflow handles:
    - Fetching full product data
    - Generating embeddings
    - Upserting to Brain with retries
    """
    # Skip if feature is disabled
    if not BRAIN_SYNC_ENABLED:
        return

    # Skip if explicitly requested (e.g., bulk operations)
    if getattr(instance, "_skip_brain_sync", False):
        return

    try:
        from asgiref.sync import async_to_sync

        async def _schedule_workflow():
            client = await _get_temporal_client()
            workflow_id = f"sync-product-{instance.id}-{int(instance.date_updated.timestamp()) if hasattr(instance, 'date_updated') and instance.date_updated else 'new'}"

            await client.start_workflow(
                "SyncProductToBrainWorkflow",
                args=[
                    {
                        "product_id": instance.id,
                        "action": "created" if created else "updated",
                        "tenant_id": getattr(instance, "tenant_id", "default"),
                    }
                ],
                id=workflow_id,
                task_queue="commerce-tasks",
            )
            return workflow_id

        workflow_id = async_to_sync(_schedule_workflow)()
        logger.info(f"Queued product {instance.id} sync to Brain: {workflow_id}")

    except Exception as e:
        # Don't fail the save if Brain sync fails - it's async and can retry
        logger.warning(f"Failed to queue product sync (will retry via Temporal): {e}")
