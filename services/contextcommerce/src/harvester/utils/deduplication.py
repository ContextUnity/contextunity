"""
Payload deduplication utilities.

This module provides content-based deduplication for imported data.
Based on the mature implementation from traverse/harvester.
"""

import hashlib
import json
from typing import Any, Tuple, Optional


def compute_payload_hash(payload: Any) -> Tuple[str, int]:
    """Compute canonical SHA-256 hash and size for a payload.

    Excludes volatile fields like 'path' and 'filename_date' that change
    between imports of the same content.

    Args:
        payload: Any JSON-serializable payload

    Returns:
        Tuple of (content_hash, size_bytes)
    """
    # Create a copy without volatile fields for hashing
    if isinstance(payload, dict):
        hash_payload = {
            k: v
            for k, v in payload.items()
            if k not in ("path", "filename_date", "timestamp")
        }
    else:
        hash_payload = payload

    encoded_payload = json.dumps(hash_payload, sort_keys=True, ensure_ascii=False)
    payload_bytes = encoded_payload.encode("utf-8")
    content_hash = hashlib.sha256(payload_bytes).hexdigest()
    return content_hash, len(payload_bytes)


def find_duplicate_import(
    dealer_id: int, source: str, content_hash: str
) -> Optional[int]:
    """Check if an import with the same content hash already exists.

    Args:
        dealer_id: Dealer ID
        source: Source identifier (e.g., "abris:stock")
        content_hash: SHA256 hash of the payload

    Returns:
        ID of existing ImportRaw if duplicate found, None otherwise
    """
    from src.harvester.models import ImportRaw

    existing = (
        ImportRaw.objects.filter(
            dealer_id=dealer_id,
            source=source,
            content_hash=content_hash,
        )
        .exclude(status="error")
        .first()
    )

    if existing:
        return existing.id
    return None


def deduplicated_import_create(
    dealer_id: int,
    source: str,
    payload: Any,
    row_count: Optional[int] = None,
) -> Tuple[int, bool]:
    """Create an import record with automatic deduplication.

    If the same payload has been imported before (based on content hash),
    creates a reference to the existing import instead of storing duplicate data.

    Args:
        dealer_id: Dealer ID
        source: Source identifier (e.g., "abris:stock")
        payload: The raw payload data
        row_count: Optional count of rows in payload

    Returns:
        Tuple of (import_raw_id, is_duplicate)
    """
    from src.harvester.models import ImportRaw

    content_hash, size_bytes = compute_payload_hash(payload)

    # Check for existing import with same hash
    existing_id = find_duplicate_import(dealer_id, source, content_hash)

    if existing_id is not None:
        # Create duplicate reference record
        import_obj = ImportRaw.objects.create(
            dealer_id=dealer_id,
            source=source,
            payload={"duplicate_of": existing_id},
            content_hash=content_hash,
            size_bytes=0,  # No payload stored
            row_count=row_count,
            status="duplicate",
            last_comment=f"Duplicate of import_raw.id={existing_id} (content match)",
        )
        return import_obj.id, True

    # Create new import record
    import_obj = ImportRaw.objects.create(
        dealer_id=dealer_id,
        source=source,
        payload=payload,
        content_hash=content_hash,
        size_bytes=size_bytes,
        row_count=row_count,
        status="new",
        last_comment="First import of this content",
    )
    return import_obj.id, False


def get_latest_valid_import(dealer_id: int, source: str) -> Optional[Any]:
    """Get the latest non-duplicate, non-error import for a source.

    Useful for re-running transforms during development.

    Args:
        dealer_id: Dealer ID
        source: Source identifier

    Returns:
        ImportRaw object or None
    """
    from src.harvester.models import ImportRaw

    return (
        ImportRaw.objects.filter(
            dealer_id=dealer_id,
            source=source,
        )
        .exclude(status__in=["error", "duplicate"])
        .order_by("-received_at")
        .first()
    )


def get_pending_imports(dealer_id: int, source: str):
    """Get imports that are ready for transformation.

    Args:
        dealer_id: Dealer ID
        source: Source identifier

    Returns:
        QuerySet of ImportRaw objects with status 'new'
    """
    from src.harvester.models import ImportRaw

    return ImportRaw.objects.filter(
        dealer_id=dealer_id,
        source=source,
        status="new",
    ).order_by("received_at")
