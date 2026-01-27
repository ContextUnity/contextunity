from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import DealerProduct
from contextcore import ContextUnit, get_context_unit_logger
from src.core.clients import BrainClient
from django.conf import settings

logger = get_context_unit_logger(__name__)


@receiver(post_save, sender=DealerProduct)
def sync_dealer_product_to_brain(sender, instance, created, **kwargs):
    """
    Pushes incoming raw product data to Brain.
    Uses ContextUnit with optional ContextToken for authorization.
    """
    try:
        brain_host = getattr(settings, "CONTEXT_BRAIN_HOST", "localhost:50051")
        try:
            client = BrainClient(host=brain_host)
        except Exception:
            return  # Brain client might not be init

        brand_name = instance.brand.name if instance.brand else "Unknown"
        content = f"Dealer Product: {instance.name}. Brand: {brand_name}. SKU: {instance.sku}."

        unit = ContextUnit(
            payload={
                "content": content,
                "metadata": {
                    "dealer_id": instance.dealer_id,
                    "sku": instance.sku,
                    "type": "dealer_product",
                },
            },
            modality="text",
            # Set security scopes if needed
            security={"write": ["harvester:write"]},
        )

        logger.debug(f"Syncing dealer product {instance.sku} to Brain...")
        # TODO: Actually call client.upsert_taxonomy(unit) when async is set up
        _ = client, unit  # Suppress unused variable warnings for now
    except Exception as e:
        logger.error(f"Failed to sync dealer product to brain: {e}")
