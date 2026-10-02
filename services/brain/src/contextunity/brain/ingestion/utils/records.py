"""Record identifiers and text-formatting helpers."""

from __future__ import annotations

import hashlib
import re


def generate_id(*parts: str) -> str:
    """Hash underscore-joined parts into a stable SHA-256 identifier.

    Args:
        *parts: Identifier components, converted to strings before joining.

    Returns:
        Lowercase hexadecimal digest.
    """
    combined = "_".join(str(p) for p in parts)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def slugify(value: str, max_length: int = 50) -> str:
    """Reduce text to lowercase ASCII letters, digits, and underscores.

    Args:
        value: Source text for the slug.
        max_length: Truncation length; zero disables truncation.

    Returns:
        Normalized slug, or ``item`` when no characters remain.
    """
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    value = value.strip("_")
    if max_length and len(value) > max_length:
        value = value[:max_length].rstrip("_")
    return value or "item"


def format_timestamp(seconds: float) -> str:
    """Format a duration as zero-padded minutes and seconds.

    Args:
        seconds: Duration to truncate into integer minutes and seconds.

    Returns:
        ``MM:SS``-style string; minutes can exceed two digits.
    """
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{minutes:02d}:{secs:02d}"
