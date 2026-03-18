"""Background image sync tasks via Huey.

Dispatched from:
- sync_products.py (after Horoshop import)
- PIM admin UI (manual trigger)
- Management command (mise run images:bg)
"""

from contextcore import get_context_unit_logger
from huey.contrib.djhuey import db_task

logger = get_context_unit_logger(__name__)


@db_task()
def sync_images_task(source: str = "all", dealer_code: str = None, retry_errors: bool = False):
    """Background image sync: download → WebP → R2.

    Args:
        source: "dealer", "horoshop", or "all"
        dealer_code: Filter to specific dealer (dealer source only)
        retry_errors: Re-attempt previously failed images
    """
    from django.core.management import call_command

    logger.info("Image sync task started: source=%s, dealer=%s", source, dealer_code or "all")

    args = ["sync_images", "--source", source]
    if dealer_code:
        args += ["--dealer", dealer_code]
    if retry_errors:
        args.append("--retry-errors")

    try:
        call_command(*args)
        logger.info("Image sync task completed: source=%s", source)
    except Exception as e:
        logger.error("Image sync task failed: %s", e, exc_info=True)
        raise


def get_image_sync_status() -> dict:
    """Get current image sync statistics for PIM UI.

    Returns counts of pending/synced/failed images.
    """
    from src.harvester.models import DealerProduct

    dealer_stats = {"pending": 0, "stored": 0, "failed": 0, "total": 0}
    for dp in DealerProduct.objects.exclude(images=[]).only("images").iterator(chunk_size=1000):
        for img in dp.images:
            dealer_stats["total"] += 1
            if isinstance(img, str):
                dealer_stats["pending"] += 1
            elif isinstance(img, dict):
                status = img.get("status", "orig")
                if status in ("stored", "cloudflare"):
                    dealer_stats["stored"] += 1
                elif status == "error":
                    dealer_stats["failed"] += 1
                else:
                    dealer_stats["pending"] += 1

    oscar_stats = {"pending": 0, "synced": 0, "failed": 0, "total": 0}
    from src.catalogue.models import Product

    for product in (
        Product.objects.exclude(extra_attrs__isnull=True)
        .exclude(extra_attrs={})
        .only("extra_attrs")
        .iterator(chunk_size=1000)
    ):
        extra = product.extra_attrs or {}
        images = extra.get("images", []) + extra.get("gallery_common", [])
        for img in images:
            if not isinstance(img, dict):
                continue
            oscar_stats["total"] += 1
            status = img.get("status", "pending")
            if status == "synced":
                oscar_stats["synced"] += 1
            elif status == "failed":
                oscar_stats["failed"] += 1
            else:
                oscar_stats["pending"] += 1

    return {
        "dealer": dealer_stats,
        "oscar": oscar_stats,
        "total_pending": dealer_stats["pending"] + oscar_stats["pending"],
    }
