"""Sync images to storage (R2/S3/local).

Unified command for ALL image sources:
- DealerProduct images (from supplier URLs)
- Oscar Product images (from Horoshop sync)

Uses Django's native STORAGES backend — when USE_S3=True, files go to R2.
Skips already-processed images (idempotent).
Generates SEO-friendly filenames for Oscar products.

Usage::

    # All sources:
    python manage.py sync_images

    # DealerProduct only:
    python manage.py sync_images --source dealer
    python manage.py sync_images --source dealer --dealer abris

    # Oscar Product (Horoshop) only:
    python manage.py sync_images --source horoshop
    python manage.py sync_images --source horoshop --upc 3440019

    # Retry failed:
    python manage.py sync_images --retry-errors

    # Dry run:
    python manage.py sync_images --dry-run
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed

from cu.core import get_context_unit_logger
from django.core.management.base import BaseCommand
from django.db import connection

from cu.commerce.core.images import (
    ImageProcessor,
    dealer_image_path,
    seo_filename,
    storage_path_exists,
    storage_url,
)

logger = get_context_unit_logger(__name__)


class Command(BaseCommand):
    help = "Sync images to storage (R2/S3/local) for DealerProduct and Oscar Product."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            choices=["dealer", "horoshop", "all"],
            default="all",
            help="Image source to sync (default: all).",
        )
        parser.add_argument("--dealer", type=str, help="Filter DealerProducts by dealer code.")
        parser.add_argument("--upc", type=str, help="Filter Oscar Products by UPC.")
        parser.add_argument("--limit", type=int, help="Max products to process.")
        parser.add_argument("--retry-errors", action="store_true", help="Retry previously failed images.")
        parser.add_argument("--dry-run", action="store_true", help="Report without changes.")
        parser.add_argument("--concurrency", type=int, default=5, help="Parallel threads (default: 5).")
        parser.add_argument("--batch-size", type=int, default=100, help="Products per batch (default: 100).")

    def handle(self, *args, **options):
        source = options["source"]
        dry_run = options["dry_run"]
        concurrency = options["concurrency"]

        stats = {"uploaded": 0, "skipped": 0, "failed": 0, "total": 0}

        if source in ("dealer", "all"):
            self.stdout.write(self.style.HTTP_INFO("--- DealerProduct images ---"))
            dealer_stats = _sync_dealer_images(
                dealer_code=options.get("dealer"),
                retry_errors=options["retry_errors"],
                dry_run=dry_run,
                concurrency=concurrency,
                batch_size=options["batch_size"],
                limit=options.get("limit"),
            )
            for k in stats:
                stats[k] += dealer_stats.get(k, 0)

        if source in ("horoshop", "all"):
            self.stdout.write(self.style.HTTP_INFO("--- Oscar Product images (Horoshop) ---"))
            horoshop_stats = _sync_horoshop_images(
                upc=options.get("upc"),
                retry_errors=options["retry_errors"],
                dry_run=dry_run,
                limit=options.get("limit"),
            )
            for k in stats:
                stats[k] += horoshop_stats.get(k, 0)

        self.stdout.write(
            self.style.SUCCESS(
                f"Done: {stats['uploaded']} uploaded, "
                f"{stats['skipped']} skipped, "
                f"{stats['failed']} failed "
                f"(of {stats['total']} total)"
            )
        )


# ============================================================================
# DealerProduct pipeline
# ============================================================================


def _sync_dealer_images(
    *,
    dealer_code: str | None,
    retry_errors: bool,
    dry_run: bool,
    concurrency: int,
    batch_size: int,
    limit: int | None,
) -> dict:
    from cu.commerce.harvester.models import DealerProduct

    stats = {"uploaded": 0, "skipped": 0, "failed": 0, "total": 0}

    qs = DealerProduct.objects.exclude(images=[]).select_related("dealer")
    if dealer_code:
        qs = qs.filter(dealer__code=dealer_code)

    # Filter to only products that have actionable images
    product_ids = []
    for dp in qs.only("id", "images").iterator(chunk_size=1000):
        if _dealer_has_actionable(dp.images, retry_errors):
            product_ids.append(dp.id)
        if limit and len(product_ids) >= limit:
            break

    stats["total"] = len(product_ids)
    logger.info("DealerProduct: %d products to process", stats["total"])

    if dry_run:
        logger.info("[DRY RUN] Would process %d products", stats["total"])
        return stats

    for i in range(0, len(product_ids), batch_size):
        batch = product_ids[i : i + batch_size]
        batch_num = i // batch_size + 1
        logger.info("Batch %d (%d products)", batch_num, len(batch))

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {pool.submit(_sync_one_dealer_product, pid): pid for pid in batch}
            for future in as_completed(futures):
                try:
                    s = future.result()
                    for k in ("uploaded", "skipped", "failed"):
                        stats[k] += s.get(k, 0)
                except Exception as e:
                    logger.error("Error for product %d: %s", futures[future], e)
                    stats["failed"] += 1

    return stats


def _dealer_has_actionable(images: list, retry_errors: bool) -> bool:
    for img in images:
        if isinstance(img, str):
            return True  # raw URL, needs normalising
        status = img.get("status", "orig") if isinstance(img, dict) else "orig"
        if status == "orig":
            return True
        if retry_errors and status == "error":
            return True
    return False


def _sync_one_dealer_product(product_id: int) -> dict:
    """Thread-safe: process a single DealerProduct."""
    from cu.commerce.harvester.models import DealerProduct

    stats = {"uploaded": 0, "skipped": 0, "failed": 0}
    try:
        dp = DealerProduct.objects.select_related("dealer").get(id=product_id)
        updated = False
        normalised: list[dict] = []

        for img_data in dp.images:
            # Normalise raw URL strings into dicts
            if isinstance(img_data, str):
                img_data = {"url": img_data, "status": "orig"}

            status = img_data.get("status", "orig")

            # Already done
            if status in ("stored", "cloudflare"):
                normalised.append(img_data)
                stats["skipped"] += 1
                continue

            url = img_data.get("url")
            if not url:
                normalised.append(img_data)
                continue

            # Deterministic path
            path = dealer_image_path(dp.dealer.pk, url)

            # Idempotency: file already on storage?
            if storage_path_exists(path):
                img_data["status"] = "stored"
                img_data["storage_path"] = path
                img_data["cdn_url"] = storage_url(path)
                normalised.append(img_data)
                stats["skipped"] += 1
                updated = True
                continue

            # Download + process
            result = ImageProcessor.from_url(url)
            if not result:
                img_data["status"] = "error"
                img_data["error"] = "download_or_process_failed"
                normalised.append(img_data)
                stats["failed"] += 1
                updated = True
                continue

            # Save via Django storage
            from django.core.files.storage import default_storage

            saved_path = default_storage.save(path, result.as_content_file(path))

            img_data["status"] = "stored"
            img_data["storage_path"] = saved_path
            img_data["cdn_url"] = storage_url(saved_path)
            img_data["hash_orig"] = hashlib.sha256(url.encode()).hexdigest()[:16]
            img_data["error"] = None
            normalised.append(img_data)
            stats["uploaded"] += 1
            updated = True

        if updated:
            dp.images = normalised
            dp.save(update_fields=["images"])

    except Exception as e:
        logger.error("DealerProduct %d: %s", product_id, e)
        stats["failed"] += 1
    finally:
        connection.close()

    return stats


# ============================================================================
# Oscar Product (Horoshop) pipeline
# ============================================================================


def _sync_horoshop_images(
    *,
    upc: str | None,
    retry_errors: bool,
    dry_run: bool,
    limit: int | None,
) -> dict:
    from django.db.models import Q
    from oscar.apps.catalogue.models import ProductImage

    from cu.commerce.catalogue.models import Product

    stats = {"uploaded": 0, "skipped": 0, "failed": 0, "total": 0}

    qs = Product.objects.exclude(extra_attrs__isnull=True).exclude(extra_attrs={})
    qs = qs.filter(Q(extra_attrs__has_key="images") | Q(extra_attrs__has_key="gallery_common"))
    if upc:
        qs = qs.filter(upc=upc)
    if limit:
        qs = qs[:limit]

    stats["total"] = qs.count()
    logger.info("Oscar Products: %d to process", stats["total"])

    if dry_run:
        logger.info("[DRY RUN] Would process %d products", stats["total"])
        return stats

    for product in qs.select_related("brand").iterator(chunk_size=200):
        extra_attrs = product.extra_attrs or {}
        images = extra_attrs.get("images", [])
        gallery = extra_attrs.get("gallery_common", [])
        all_images = images + gallery

        if not all_images:
            continue

        updated = False
        brand_name = product.brand.name if product.brand else ""

        for idx, img_data in enumerate(all_images):
            if not isinstance(img_data, dict):
                continue

            status = img_data.get("status", "pending")
            if status == "synced":
                stats["skipped"] += 1
                continue
            if status == "failed" and not retry_errors:
                stats["skipped"] += 1
                continue

            url = img_data.get("horoshop_url") or img_data.get("url")
            if not url:
                continue

            # --- SEO filename ---
            path = seo_filename(
                brand=brand_name,
                title=product.title or "",
                identifier=product.upc or str(product.pk),
                index=idx,
            )

            # Unique code for Oscar ProductImage dedup
            code_source = f"{product.pk}:{url}"
            unique_code = hashlib.md5(code_source.encode()).hexdigest()[:16]

            # Already have ProductImage?
            if ProductImage.objects.filter(code=unique_code).exists():
                img_data["status"] = "synced"
                updated = True
                stats["skipped"] += 1
                continue

            # Already on storage?
            if storage_path_exists(path):
                # File exists but ProductImage record missing — create it
                pi = ProductImage(
                    product=product,
                    code=unique_code,
                    display_order=idx,
                    caption=url[:200],
                )
                pi.original.name = path
                pi.save()
                img_data["status"] = "synced"
                img_data["cdn_url"] = storage_url(path)
                updated = True
                stats["skipped"] += 1
                continue

            # Download + process
            result = ImageProcessor.from_url(url)
            if not result:
                img_data["status"] = "failed"
                stats["failed"] += 1
                updated = True
                continue

            # Save to Oscar ProductImage (→ Django storage → R2)
            try:
                pi = ProductImage(
                    product=product,
                    code=unique_code,
                    display_order=idx,
                    caption=url[:200],
                )
                filename = path.rsplit("/", 1)[-1]  # just the filename part
                pi.original.save(filename, result.as_content_file(filename), save=True)

                img_data["status"] = "synced"
                img_data["cdn_url"] = pi.original.url
                updated = True
                stats["uploaded"] += 1
                logger.info("  ✓ %s", path)

            except Exception as e:
                if "duplicate key" in str(e).lower():
                    img_data["status"] = "synced"
                    stats["skipped"] += 1
                else:
                    logger.error("  ✗ %s: %s", path, e)
                    img_data["status"] = "failed"
                    stats["failed"] += 1
                updated = True

        if updated:
            product.extra_attrs = extra_attrs
            product.save(update_fields=["extra_attrs"])

    return stats
