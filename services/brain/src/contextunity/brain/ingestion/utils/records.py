"""Record identifiers and text-formatting helpers."""

from __future__ import annotations

import hashlib
import re


def generate_id(*parts: str) -> str:
    """Generate a stable SHA-256 identifier from string parts.

    Returns:
        str: The resulting string value.
    """
    combined = "_".join(str(p) for p in parts)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def slugify(value: str, max_length: int = 50) -> str:
    """Convert string to URL-safe slug.

    Args:
        value (str): The value to store or update.
        max_length (int): The max length parameter.

    Returns:
        str: The resulting string value.
    """
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    value = value.strip("_")
    if max_length and len(value) > max_length:
        value = value[:max_length].rstrip("_")
    return value or "item"


def format_timestamp(seconds: float) -> str:
    """Format timestamp.

    Args:
        seconds (float): The seconds parameter.

    Returns:
        str: The resulting string value.
    """
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{minutes:02d}:{secs:02d}"
