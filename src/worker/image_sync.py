"""
Image sync worker - background task to upload supplier images to CDN.
Supports parallel execution for high performance.
"""

import logging
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict

from django.db import connection

from src.harvester.models import DealerProduct
from src.worker.image_uploader import ImageUploader

logger = logging.getLogger(__name__)


class ImageSyncWorker:
    """Background worker to sync product images to Cloudflare R2."""

    def __init__(
        self,
        batch_size: int = 100,
        rate_limit: float = 10.0,
        concurrency: int = 5,  # Number of parallel threads
        retry_attempts: int = 3,
    ):
        self.batch_size = batch_size
        self.rate_limit = rate_limit
        self.concurrency = concurrency
        self.retry_attempts = retry_attempts
        self.uploader = ImageUploader()

        self.stats = {"processed": 0, "uploaded": 0, "failed": 0, "skipped": 0}

    def sync_all(self, dealer_code: str = None, retry_errors: bool = False):
        """Sync all images that need uploading using parallel threads."""
        logger.info(f"Starting image sync worker (threads={self.concurrency})")

        products = self._find_products_to_sync(dealer_code, retry_errors)
        total = products.count()
        logger.info(f"Found {total} products with images to sync")

        # Process in batches
        # Note: We fetch IDs first to avoid keeping a huge QuerySet open
        product_ids = list(products.values_list("id", flat=True))

        # Chunk the IDs
        for i in range(0, len(product_ids), self.batch_size):
            batch_ids = product_ids[i : i + self.batch_size]
            batch_num = i // self.batch_size + 1
            logger.info(f"Processing batch {batch_num} ({len(batch_ids)} items)")

            self._process_batch_parallel(batch_ids)

        logger.info(f"Image sync completed: {self.stats}")
        return self.stats

    def _process_batch_parallel(self, product_ids: List[int]):
        """Process a batch of products in parallel."""
        with ThreadPoolExecutor(max_workers=self.concurrency) as executor:
            # Create a future for each product
            futures = {
                executor.submit(self._sync_product_safe, pid): pid
                for pid in product_ids
            }

            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as e:
                    pid = futures[future]
                    logger.error(f"Error processing product {pid}: {e}")

    def _sync_product_safe(self, product_id: int):
        """Thread-safe wrapper for syncing a single product."""
        try:
            # In threads, we must ensure DB connection is handled
            # Django closes old connections automatically in new threads usually,
            # but explicit hygiene is good practice in workers.
            product = DealerProduct.objects.get(id=product_id)
            self._sync_product_images(product)
        except Exception as e:
            logger.error(f"Worker thread error (product {product_id}): {e}")
        finally:
            # Close connection for this thread to return it to pool/close it
            connection.close()

    def sync_product(self, product_id: int):
        """Sync images for a single product (synchronous)."""
        self._sync_product_safe(product_id)

    def _find_products_to_sync(
        self, dealer_code: str = None, retry_errors: bool = False
    ):
        """Find products that need processing."""
        query = DealerProduct.objects.exclude(images=[])
        if dealer_code:
            query = query.filter(dealer__code=dealer_code)

        # We iterate to accurately check the JSON structure using _has_images_to_sync
        # Removing unreliable string search (icontains="orig") which matches hash_orig field

        products_to_sync = []
        for product in query.iterator(chunk_size=1000):
            if self._has_images_to_sync(product.images, retry_errors):
                products_to_sync.append(product.id)

        return DealerProduct.objects.filter(id__in=products_to_sync)

    def _has_images_to_sync(self, images: List[Dict], retry_errors: bool) -> bool:
        """Check if product has images that need syncing."""
        for img in images:
            status = img.get("status", "orig")
            if status == "orig":
                return True
            if retry_errors and status == "error":
                return True
        return False

    def _sync_product_images(self, product: DealerProduct):
        updated = False
        new_images = []

        for img_data in product.images:
            # Normalize format
            if isinstance(img_data, str):
                img_data = {
                    "url": img_data,
                    "hash_orig": hashlib.md5(img_data.encode("utf-8")).hexdigest(),
                    "status": "orig",
                    "cdn_url": None,
                    "error": None,
                }

            # Ensure hash exists even for dicts
            if not img_data.get("hash_orig") and img_data.get("url"):
                img_data["hash_orig"] = hashlib.md5(
                    img_data["url"].encode("utf-8")
                ).hexdigest()

            status = img_data.get("status", "orig")

            # Skip logic
            if status in ["cloudflare", "uploading"]:
                new_images.append(img_data)
                self.stats["skipped"] += 1
                continue

            if status == "error":
                # Skip errors here (filtering handled in batch selection),
                # unless we specifically wanted to process this one.
                # Given we are already here, we can try if it matches criteria,
                # but usually best to just respect current state unless forced.
                # Let's retry only if status is NOT cloudflare.
                pass

            original_url = img_data.get("url")
            if not original_url:
                new_images.append(img_data)
                continue

            logger.info(f"Uploading: {original_url}")
            img_data["status"] = "uploading"

            # Upload Attempt
            cdn_url = None
            try:
                cdn_url = self.uploader.upload_image(
                    original_url=original_url, dealer_id=product.dealer.pk
                )
            except Exception as e:
                logger.error(f"Uploader exception: {e}")

            if cdn_url:
                img_data["status"] = "cloudflare"
                img_data["cdn_url"] = cdn_url
                img_data["error"] = None

                # Hash calc
                if not img_data.get("hash_orig"):
                    img_data["hash_orig"] = hashlib.md5(
                        original_url.encode("utf-8")
                    ).hexdigest()

                self.stats["uploaded"] += 1
                updated = True
            else:
                img_data["status"] = "error"
                img_data["error"] = "Upload failed"
                self.stats["failed"] += 1
                updated = True  # Changed status to error, so need to save

            new_images.append(img_data)

        if updated:
            # Atomic update for this product
            product.images = new_images
            product.save(update_fields=["images"])


def sync_images_for_product(product: DealerProduct):
    worker = ImageSyncWorker(concurrency=1, rate_limit=5.0)
    worker.sync_product(product.id)
    return worker.get_stats()
