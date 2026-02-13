#!/usr/bin/env python
"""
Clean up duplicate product images from old import with incorrect naming.

Identifies and removes:
1. OLD format images (SKU_INDEX_12CHARHASH.ext) — from first Horoshop import
2. COPY prefix images (copy_*.ext) — duplicates created during re-import

Only deletes images from products that also have NEW format images (proper import).
Products with ONLY old images are left untouched.

Usage:
    python scripts/cleanup_duplicate_images.py --dry-run   # Preview only
    python scripts/cleanup_duplicate_images.py              # Actually delete
"""

import os
import re
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from oscar.apps.catalogue.models import ProductImage  # noqa: E402
from django.conf import settings  # noqa: E402


def classify_image(fname):
    """Classify image by naming convention."""
    if fname.startswith("copy_"):
        return "copy"
    m = re.search(r"_([a-f0-9]+)\.\w+$", fname)
    if m and len(m.group(1)) == 12:
        return "old_12hash"
    return "new"


def main():
    dry_run = "--dry-run" in sys.argv

    if dry_run:
        print("=" * 60)
        print("  DRY RUN — no changes will be made")
        print("=" * 60)
    else:
        print("=" * 60)
        print("  LIVE RUN — will DELETE images from DB and disk")
        print("=" * 60)

    # Classify all images
    product_images = {}
    all_images = {}  # id -> original path

    for img in (
        ProductImage.objects.all().only("id", "product_id", "original").iterator()
    ):
        fname = os.path.basename(str(img.original))
        pid = img.product_id
        if pid not in product_images:
            product_images[pid] = {"old_12hash": [], "copy": [], "new": []}
        cls = classify_image(fname)
        product_images[pid][cls].append(img.id)
        all_images[img.id] = str(img.original)

    # Determine what to delete
    to_delete_ids = []
    products_affected = set()

    for pid, groups in product_images.items():
        has_new = len(groups["new"]) > 0

        if has_new and groups["old_12hash"]:
            to_delete_ids.extend(groups["old_12hash"])
            products_affected.add(pid)

        if has_new and groups["copy"]:
            to_delete_ids.extend(groups["copy"])
            products_affected.add(pid)

    print(f"\nTotal ProductImage records: {ProductImage.objects.count()}")
    print(f"Images to delete: {len(to_delete_ids)}")
    print(f"Products affected: {len(products_affected)}")
    print(
        f"Images remaining after cleanup: {ProductImage.objects.count() - len(to_delete_ids)}"
    )

    if not to_delete_ids:
        print("\nNothing to delete!")
        return

    # Delete files from disk
    media_root = settings.MEDIA_ROOT
    files_deleted = 0
    files_missing = 0
    files_failed = 0

    for img_id in to_delete_ids:
        rel_path = all_images[img_id]
        full_path = os.path.join(media_root, rel_path)

        if dry_run:
            if os.path.exists(full_path):
                files_deleted += 1
            else:
                files_missing += 1
        else:
            if os.path.exists(full_path):
                try:
                    os.remove(full_path)
                    files_deleted += 1
                except OSError as e:
                    print(f"  Failed to delete {full_path}: {e}")
                    files_failed += 1
            else:
                files_missing += 1

    print(f"\nDisk files {'would be ' if dry_run else ''}deleted: {files_deleted}")
    print(f"Disk files already missing: {files_missing}")
    if files_failed:
        print(f"Disk files failed to delete: {files_failed}")

    # Delete from database
    if not dry_run:
        deleted_count, _ = ProductImage.objects.filter(id__in=to_delete_ids).delete()
        print(f"\nDatabase records deleted: {deleted_count}")

        # Fix display_order for affected products
        print("\nFixing display_order for affected products...")
        for pid in products_affected:
            imgs = ProductImage.objects.filter(product_id=pid).order_by(
                "display_order", "id"
            )
            for idx, img in enumerate(imgs):
                if img.display_order != idx:
                    img.display_order = idx
                    img.save(update_fields=["display_order"])
        print("Done!")

    # Clean up empty directories
    if not dry_run:
        print("\nCleaning up empty directories...")
        images_dir = os.path.join(media_root, "images", "products")
        if os.path.exists(images_dir):
            for dirpath, dirnames, filenames in os.walk(images_dir, topdown=False):
                if not filenames and not dirnames:
                    try:
                        os.rmdir(dirpath)
                    except OSError:
                        pass

    print(
        f"\n{'DRY RUN complete — no changes made.' if dry_run else 'Cleanup complete!'}"
    )


if __name__ == "__main__":
    main()
