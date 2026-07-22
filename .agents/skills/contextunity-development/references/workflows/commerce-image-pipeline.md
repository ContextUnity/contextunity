# Commerce Image Pipeline & Storage Workflow Guide

This guide describes how to configure, use, and troubleshoot unified image processing and storage via Django Storage Backend → R2/S3 for `DealerProduct`, `Oscar Product`, `Wiki Brand/Technology`, and Category images.

## Overview

ContextUnity uses a unified image processing and storage backend powered by Cloudflare R2 (S3-compatible). Images are automatically resized, optimized, and saved with deterministic paths to prevent collisions.

## Configuration

Settings are controlled by `BasePlatformSettings` in Django:

```python
# settings.py
AWS_ACCESS_KEY_ID = platform_settings.storage.r2_access_key_id
AWS_SECRET_ACCESS_KEY = platform_settings.storage.r2_secret_access_key
AWS_STORAGE_BUCKET_NAME = platform_settings.storage.bucket_name
AWS_S3_ENDPOINT_URL = platform_settings.storage.endpoint_url
AWS_S3_CUSTOM_DOMAIN = platform_settings.storage.custom_domain
```

## Storage Path Conventions

All assets are uploaded with the following prefixes to prevent collisions:

- **Dealer Products**: `media/dealers/{dealer_code}/products/{external_id}/{hash}.jpg`
- **Oscar Products**: `media/products/{oscar_sku}/{hash}.jpg`
- **Wiki Brands**: `media/wiki/brands/{brand_slug}.jpg`
- **Categories**: `media/categories/{category_slug}.jpg`

## Python / Django Usage

To process and save an image from a URL or stream:

```python
from contextunity.commerce.images import ImagePipeline

pipeline = ImagePipeline()

# Download, resize, optimize, and save to S3/R2
image_url = "https://example.com/original-image.png"
stored_path = await pipeline.process_and_store(
    url=image_url,
    prefix="media/products/nike-shoes",
    max_size=(1200, 1200),
    format="JPEG",
    quality=85,
)

print(stored_path)  # "media/products/nike-shoes/a8f9c2d1e.jpg"
```

## Image Optimizations Enforced

1. **Format**: Default is `JPEG` or `WEBP`. Animated GIFs are kept as GIFs but compressed.
2. **Resolution**: Max bounding box is `1200x1200px`. Larger images are scaled down while maintaining aspect ratio.
3. **Quality**: Compress to `85%` for JPEG/WEBP.
4. **Metadata**: Exif metadata (GPS, camera info) is stripped for privacy and token savings.

## Troubleshooting

### Access Denied (403)
- Verify `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`.
- Check bucket CORS policy. R2 requires correct CORS settings to allow web/dashboard previews.

### Missing Images / Dead Links
- Run the check CLI command:
  ```bash
  uv run manage.py check_missing_images
  ```
- If custom domain is set, ensure DNS points to the R2 bucket public endpoint.
