"""Harvester signals — sync dealer products to Brain via Huey background task.

When a DealerProduct is saved, queue a brain sync as a background task.
If Huey worker is not running, the task is silently skipped.
"""

from __future__ import annotations

from cu.core import get_context_unit_logger
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DealerProduct

logger = get_context_unit_logger(__name__)


@receiver(post_save, sender=DealerProduct)
def sync_dealer_product_to_brain(sender, instance, created, **kwargs):
    """Queue dealer product sync to Brain via Huey.

    Skips silently if brain sync is disabled or Huey is not available.
    Controlled by COMMERCE_BRAIN_SYNC_ENABLED in settings.py.
    """
    if not getattr(settings, "COMMERCE_BRAIN_SYNC_ENABLED", False):
        return

    if getattr(instance, "_skip_brain_sync", False):
        return

    try:
        from cu.commerce.tasks.brain_sync import sync_dealer_product_task

        sync_dealer_product_task(instance.id)
    except Exception as e:
        logger.debug("Brain sync skipped for %s: %s", instance.sku, e)
