import hashlib
from typing import Any, Dict, List


def get_url_hash(url: str) -> str:
    """Generate MD5 hash for URL to track changes effectively."""
    if not url:
        return ""
    return hashlib.md5(url.strip().encode("utf-8"), usedforsecurity=False).hexdigest()


def smart_sync_images(current_images: List[Any], new_urls: List[str]) -> List[Dict]:
    """
    Syncs images based on URL hashes.

    Logic:
    1. Calculate hash for incoming URL.
    2. Look for existing image with this hash.
    3. If found and status is 'cloudflare' or 'error' -> Keep as is (skip re-upload).
    4. If not found -> Create new 'orig' record.
    """
    # 1. Index existing images by 'hash_orig'
    # If legacy image (no hash), calculate it on the fly to match potential duplicates
    existing_map = {}

    for img in current_images:
        entry = None

        if isinstance(img, dict):
            # Normal dict case
            entry = img.copy()  # Copy to avoid mutation issues

            # Ensure hash exists
            if not entry.get("hash_orig") and entry.get("url"):
                entry["hash_orig"] = get_url_hash(entry["url"])

        elif isinstance(img, str):
            # Legacy string case
            entry = {
                "url": img,
                "hash_orig": get_url_hash(img),
                "status": "orig",
                "cdn_url": None,
                "error": None,
            }

        if entry and entry.get("hash_orig"):
            existing_map[entry["hash_orig"]] = entry

    # 2. Build new list maintaining order of new_urls
    final_images = []

    for url in new_urls:
        if not url:
            continue

        url = url.strip()
        u_hash = get_url_hash(url)

        existing = existing_map.get(u_hash)

        if existing:
            # Found match!
            status = existing.get("status")

            # User rule: Skip if cloudflare (done) or error (don't retry endlessly)
            if status in ["cloudflare", "error"]:
                final_images.append(existing)
            else:
                # If 'orig' or 'uploading', keep it waiting
                final_images.append(existing)
        else:
            # No match -> New image
            final_images.append(
                {
                    "url": url,
                    "hash_orig": u_hash,
                    "status": "orig",
                    "cdn_url": None,
                    "error": None,
                }
            )

    return final_images
