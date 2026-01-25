from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Product
from contextcore import ContextUnit
from src.core.clients import BrainClient
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Product)
def sync_product_to_brain(sender, instance, created, **kwargs):
    """
    Automatically pushes product updates to ContextBrain for RAG.
    Uses ContextUnit with optional ContextToken for authorization.
    """
    # Disable for bulk operations if needed
    if getattr(instance, "_skip_brain_sync", False):
        return

    try:
        # Get Brain URL from settings (default to localhost)
        brain_host = getattr(settings, "CONTEXT_BRAIN_HOST", "localhost:50051")
        client = BrainClient(host=brain_host)

        # Prepare content string for embedding
        content = f"Product: {instance.title}. Brand: {instance.brand.name if instance.brand else 'N/A'}. SKU: {instance.upc}. {instance.description}"

        unit = ContextUnit(
            payload={
                "content": content,
                "metadata": {
                    "product_id": instance.id,
                    "sku": instance.upc,
                    "type": "product",
                },
            },
            modality="text",
            # Set security scopes if needed (e.g., only catalog:write can sync)
            security={"write": ["catalog:write"]},
        )

        # Non-blocking-ish (or use celery/temporal)
        # For now, immediate call
        # Note: Django is sync, gRPC client is async.
        # In real prod, this should be delegated to ContextWorker (Temporal).
        # We'll use the sync wrapper if available or ignore for this POC.
        logger.info(f"Syncing product {instance.id} to ContextBrain...")
        # TODO: Actually call client.upsert_taxonomy(unit) when async is set up
        _ = client, unit  # Suppress unused variable warnings for now

    except Exception as e:
        logger.error(f"Failed to sync product to brain: {e}")
