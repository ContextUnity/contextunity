---
name: commerce_image_pipeline
description: Unified image processing and storage via Django Storage Backend → R2/S3. Covers DealerProduct, Oscar Product, Wiki Brand/Technology, and Category images.
---

# Image Pipeline

## Architecture

All images in ContextCommerce flow through **one mechanism**:

```
Source URL → ImageProcessor.from_url() → ProcessedImage (WebP, ≤2048px)
                                              ↓
                              model.field.save(filename, content_file)
                                              ↓
                              Django STORAGES → S3Boto3Storage → R2
                                              ↓
                              model.field.url → CDN URL (automatic)
```

**No custom S3 clients.** Django's `STORAGES` backend is the single upload path.
When `USE_S3=True` in settings, all Django `ImageField`/`FileField` saves go to R2 automatically.

## Key Module

**`src/core/images.py`** — the only image processing module:

| Function / Class | Purpose |
|---|---|
| `ImageProcessor.from_url(url)` | Download + WebP conversion + resize |
| `ImageProcessor.from_bytes(data)` | Process raw bytes to WebP |
| `seo_filename(brand, title, identifier, index)` | SEO path: `arcteryx/arcteryx-beta-lt-jacket-3440019.webp` |
| `dealer_image_path(dealer_id, source_url)` | Dealer path: `dealers/3/a1b2c3d4e5f67890.webp` |
| `brand_logo_path(brand_slug)` | Brand path: `brands/arcteryx.webp` |
| `category_image_path(category_slug)` | Category path: `categories/outdoor-clothing.webp` |
| `storage_path_exists(path)` | Check if file exists on storage (idempotency) |
| `storage_url(path)` | Get public CDN URL for a stored file |
| `ProcessedImage` | Dataclass with `.as_content_file()` for Django saves |

## Idempotency Rules

**Never re-download or re-convert an existing image.**

- **DealerProduct**: `storage_path_exists(dealer_image_path(id, url))` — if file on R2, skip
- **Oscar Product**: `ProductImage.objects.filter(code=hash).exists()` — if record exists, skip
- **Status fields**: `"stored"` / `"synced"` in JSON → next run skips automatically

## Storage Path Convention

```
arcteryx/arcteryx-beta-lt-jacket-3440019.webp      ← product main image
arcteryx/arcteryx-beta-lt-jacket-3440019-2.webp    ← product gallery
dealers/3/a1b2c3d4e5f67890.webp                    ← dealer (DB id, not name)
brands/arcteryx.webp                                ← brand logo
categories/outdoor-clothing.webp                    ← category
```

Product SEO filenames use brand + title + UPC with Ukrainian transliteration.
Dealer filenames use sha256(url)[:16] hash for deduplication.

## Management Command

```bash
# Unified command:
python manage.py sync_images                              # all sources
python manage.py sync_images --source dealer              # DealerProduct only
python manage.py sync_images --source horoshop            # Oscar Product only
python manage.py sync_images --source horoshop --upc X    # specific product
python manage.py sync_images --retry-errors               # retry failed
python manage.py sync_images --dry-run                    # preview
python manage.py sync_images --concurrency 10             # parallel threads
```

## Mise Tasks (Traverse)

```bash
mise run images                    # all sources (sync, blocking)
mise run images:dealer abris       # specific dealer
mise run images:products           # Oscar products (Horoshop)
mise run images:product 3440019    # specific UPC
mise run images:retry              # retry failed
mise run images:rebuild            # rebuild CDN URLs from R2
mise run images:dry-run            # preview
mise run images:bg                 # → dispatch to Huey background worker
mise run huey_worker               # start Huey worker process
```

## Background Worker (Huey + Redis)

For async execution, use Huey background tasks. Worker must be running:

```bash
# Terminal 1 — start worker (persistent process)
mise run huey_worker

# Terminal 2 — dispatch image sync
mise run images:bg
```

After Horoshop import (`mise run sync:products`), images are auto-dispatched to Huey.

**Key files:**
- `src/tasks/images.py` — `sync_images_task`, `get_image_sync_status()`
- `src/tasks/__init__.py` — Huey instance (djhuey + Redis)

**PIM Admin API:**
- `GET /pim/images/api/status/` → `{dealer: {pending, stored, failed}, oscar: {pending, synced, failed}, total_pending}`
- `POST /pim/images/api/dispatch/` → dispatch sync to Huey worker

## Configuration (settings.py)

```python
# R2 credentials
CLOUDFLARE_R2_ACCOUNT_ID = env("CLOUDFLARE_R2_ACCOUNT_ID")
CLOUDFLARE_R2_ACCESS_KEY_ID = env("CLOUDFLARE_R2_ACCESS_KEY_ID")
CLOUDFLARE_R2_SECRET_ACCESS_KEY = env("CLOUDFLARE_R2_SECRET_ACCESS_KEY")
CLOUDFLARE_R2_BUCKET_NAME = env("CLOUDFLARE_R2_BUCKET_NAME", default="product-images")
CLOUDFLARE_R2_PUBLIC_URL = env("CLOUDFLARE_R2_PUBLIC_URL")

# Enable S3 storage backend (→ R2)
USE_S3 = env.bool("USE_S3", default=False)

# When USE_S3=True, STORAGES is automatically configured for R2
# with custom_domain for CDN URLs
```

## Adding Images to a New Model

```python
from src.core.images import ImageProcessor, seo_filename, storage_path_exists

# 1. Check if already stored
path = seo_filename("Brand", "Title", "identifier")
if storage_path_exists(path):
    return storage_url(path)  # already on CDN

# 2. Download + process
result = ImageProcessor.from_url(source_url)
if not result:
    return None  # download or processing failed

# 3. Save via Django storage (→ R2 automatically)
model_instance.image_field.save(
    path.rsplit("/", 1)[-1],   # just filename
    result.as_content_file(),
    save=True,
)

# 4. CDN URL is now model_instance.image_field.url
```

## What Was Removed

| Deleted | Reason |
|---------|--------|
| `harvester/utils/image_uploader.py` | Custom boto3 client duplicating Django Storage |
| `harvester/utils/image_sync.py` | Used ImageUploader instead of Django Storage |
| `IMAGE_SYNC_BATCH_SIZE` setting | No longer needed |
| `IMAGE_SYNC_RATE_LIMIT` setting | No longer needed |
| `sync-images` / `sync:images` split tasks | Replaced by unified `images` group |
