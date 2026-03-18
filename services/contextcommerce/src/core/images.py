"""Unified image processing for ContextCommerce.

All image ingest flows use this single processor:
- DealerProduct images (supplier URLs)
- Oscar Product images (Horoshop sync, PIM creation, Gardener enrichment)
- Wiki Brand logos, Technology images
- Category images

Output: ProcessedImage with Django ContentFile ready for any
ImageField/FileField.save(). Django's STORAGES backend handles
the actual upload to R2/S3/local disk.

Idempotency: use ``storage_path_exists()`` to skip already-processed images
so they are never re-downloaded or re-converted.

SEO filenames: use ``seo_filename()`` to build URL-friendly names
from product title and brand for optimal search engine indexing.

Usage::

    from src.core.images import ImageProcessor

    # Download + WebP from URL
    result = ImageProcessor.from_url("https://example.com/image.jpg")
    if result:
        product_image.original.save(
            seo_filename("Arc'teryx", "Beta LT Jacket", "3440019", index=0),
            result.as_content_file(),
        )

    # Check before processing (skip already stored)
    path = seo_filename("Arcteryx", "Beta LT Jacket", "3440019")
    if not storage_path_exists(path):
        result = ImageProcessor.from_url(url)
        ...
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO

from contextcore import get_context_unit_logger
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.text import slugify

logger = get_context_unit_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_DIMENSION = 2048
WEBP_QUALITY = 92
DOWNLOAD_TIMEOUT = 30.0
MAX_DOWNLOAD_MB = 50

# ---------------------------------------------------------------------------
# SEO filename generation
# ---------------------------------------------------------------------------

# Transliteration map for Ukrainian → Latin (lightweight, no external deps)
_UK_TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "h",
    "ґ": "g",
    "д": "d",
    "е": "e",
    "є": "ye",
    "ж": "zh",
    "з": "z",
    "и": "y",
    "і": "i",
    "ї": "yi",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ь": "",
    "ю": "yu",
    "я": "ya",
}


def _fast_translit(text: str) -> str:
    """Quick Ukrainian transliteration without heavy dependencies."""
    out: list[str] = []
    for ch in text:
        lower = ch.lower()
        if lower in _UK_TRANSLIT:
            mapped = _UK_TRANSLIT[lower]
            out.append(mapped.upper() if ch.isupper() else mapped)
        else:
            out.append(ch)
    return "".join(out)


def seo_filename(
    brand: str,
    title: str,
    identifier: str,
    *,
    index: int = 0,
    prefix: str = "",
) -> str:
    """Generate an SEO-friendly storage path for a product image.

    Examples::

        seo_filename("Arc'teryx", "Beta LT Jacket", "3440019")
        → "arcteryx/arcteryx-beta-lt-jacket-3440019.webp"

        seo_filename("Arc'teryx", "Beta LT Jacket", "3440019", index=2)
        → "arcteryx/arcteryx-beta-lt-jacket-3440019-2.webp"

    Args:
        brand: Brand name (may contain Unicode).
        title: Product title / model name.
        identifier: UPC, SKU, or other unique ID.
        index: Gallery position (0 = main image, >0 appended as suffix).
        prefix: Optional storage directory prefix (default: none).

    Returns:
        Full storage path with ``.webp`` extension.
    """
    # Transliterate + slugify
    brand_slug = slugify(_fast_translit(brand))[:40] or "unknown"
    combined = f"{brand} {title}"
    name_slug = slugify(_fast_translit(combined))[:80]
    if not name_slug:
        name_slug = slugify(identifier)

    base = f"{name_slug}-{identifier}"
    if index > 0:
        base = f"{base}-{index}"

    if prefix:
        return f"{prefix}/{brand_slug}/{base}.webp"
    return f"{brand_slug}/{base}.webp"


def dealer_image_path(dealer_id: int, source_url: str) -> str:
    """Deterministic storage path for a dealer's supplier image.

    Uses dealer DB primary key and URL hash for filename.

    Example::

        dealer_image_path(3, "https://supplier.com/img/123.jpg")
        → "dealers/3/a1b2c3d4e5f67890.webp"
    """
    url_hash = hashlib.sha256(source_url.encode()).hexdigest()[:16]
    return f"dealers/{dealer_id}/{url_hash}.webp"


def brand_logo_path(brand_slug: str) -> str:
    """Storage path for a brand logo image."""
    return f"brands/{brand_slug}.webp"


def category_image_path(category_slug: str) -> str:
    """Storage path for a category image."""
    return f"categories/{category_slug}.webp"


# ---------------------------------------------------------------------------
# Storage helpers (idempotency)
# ---------------------------------------------------------------------------


def storage_path_exists(path: str) -> bool:
    """Check if a file already exists in Django's default storage.

    Works for local filesystem, S3, R2 — any configured backend.
    """
    try:
        return default_storage.exists(path)
    except Exception:
        return False


def storage_url(path: str) -> str:
    """Get the public URL for a stored file.

    When ``USE_S3=True`` with a ``custom_domain``, this returns the CDN URL.
    """
    return default_storage.url(path)


# ---------------------------------------------------------------------------
# ProcessedImage result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProcessedImage:
    """Result of image processing, ready for Django storage."""

    content: bytes
    content_type: str  # always "image/webp" after processing
    original_size: int
    source_url: str

    @property
    def processed_size(self) -> int:
        return len(self.content)

    @property
    def savings_pct(self) -> float:
        if self.original_size == 0:
            return 0.0
        return (1 - self.processed_size / self.original_size) * 100

    def as_content_file(self, name: str = "image.webp") -> ContentFile:
        """Create a Django ContentFile for ``model.field.save()``."""
        return ContentFile(self.content, name=name)


# ---------------------------------------------------------------------------
# ImageProcessor
# ---------------------------------------------------------------------------


class ImageProcessor:
    """Download, validate, resize, and convert images to WebP.

    This class handles **only** image processing — no storage logic.
    Storage is delegated to Django's default storage backend via the
    model field's ``.save()`` method.
    """

    @classmethod
    def from_url(
        cls,
        url: str,
        *,
        timeout: float = DOWNLOAD_TIMEOUT,
        max_size_mb: int = MAX_DOWNLOAD_MB,
    ) -> ProcessedImage | None:
        """Download an image from *url* and process it to WebP.

        Returns ``None`` if download fails or content is not an image.
        """
        raw = cls._download(url, timeout=timeout, max_size_mb=max_size_mb)
        if raw is None:
            return None
        return cls._to_webp(raw, source_url=url)

    @classmethod
    def from_bytes(cls, data: bytes, *, source_url: str = "") -> ProcessedImage | None:
        """Process raw image bytes to WebP."""
        if not data:
            return None
        return cls._to_webp(data, source_url=source_url)

    # -- internals ----------------------------------------------------------

    @staticmethod
    def _download(url: str, *, timeout: float, max_size_mb: int) -> bytes | None:
        import httpx

        try:
            with httpx.Client(
                timeout=timeout,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (compatible; ContextCommerceBot/1.0)"},
            ) as client:
                resp = client.get(url)
                resp.raise_for_status()

                ct = resp.headers.get("content-type", "")
                if not ct.startswith("image/"):
                    logger.warning("Not an image (%s): %s", ct, url)
                    return None

                if len(resp.content) > max_size_mb * 1024 * 1024:
                    logger.warning("Image too large (%d bytes): %s", len(resp.content), url)
                    return None

                return resp.content
        except Exception as e:
            logger.warning("Download failed for %s: %s", url, e)
            return None

    @staticmethod
    def _to_webp(raw: bytes, *, source_url: str) -> ProcessedImage | None:
        from PIL import Image

        try:
            with Image.open(BytesIO(raw)) as img:
                # Normalise colour mode
                if img.mode in ("CMYK", "P", "LA", "PA"):
                    img = img.convert("RGBA" if img.mode in ("LA", "PA") else "RGB")

                # Resize if needed
                if img.width > MAX_DIMENSION or img.height > MAX_DIMENSION:
                    img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)

                buf = BytesIO()
                img.save(buf, format="WEBP", quality=WEBP_QUALITY, method=6)
                webp_bytes = buf.getvalue()

            result = ProcessedImage(
                content=webp_bytes,
                content_type="image/webp",
                original_size=len(raw),
                source_url=source_url,
            )

            if result.savings_pct > 0:
                logger.info(
                    "Optimized %dKB → %dKB (−%.0f%%): %s",
                    result.original_size // 1024,
                    result.processed_size // 1024,
                    result.savings_pct,
                    source_url[:80],
                )

            return result

        except Exception as e:
            logger.warning("Image processing failed for %s: %s", source_url[:80], e)
            return None
