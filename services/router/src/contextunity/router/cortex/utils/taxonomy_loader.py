"""Runtime taxonomy loader utilities using an explicit Router-owned asset path."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict

logger = get_contextunit_logger(__name__)


def _default_taxonomy_path() -> Path | None:
    """Return no implicit taxonomy path: Router never imports Brain ingestion config."""
    return None


@lru_cache(maxsize=2)
def load_taxonomy(taxonomy_path: str | None = None) -> JsonDict | None:
    """Load and parse the taxonomy JSON file, caching the result.

    Args:
        taxonomy_path: Optional explicit file path to load. If omitted, the default
            taxonomy asset path is resolved.

    Returns:
        The parsed taxonomy dictionary, or None if loading/parsing fails.
    """
    path: Path | None
    if taxonomy_path:
        path = Path(taxonomy_path)
    else:
        path = _default_taxonomy_path()

    if path is None or not path.exists():
        return None

    try:
        data = json_loads(path.read_text(encoding="utf-8"))
        return data if is_json_dict(data) else None
    except Exception as e:
        logger.warning("Failed to load taxonomy from %s: %s", path, e)
        return None


def get_taxonomy_top_level_categories(*, taxonomy_path: str | None = None, limit: int = 20) -> str:
    """Retrieve and format a list of top-level taxonomy categories for prompt injection.

    Args:
        taxonomy_path: Optional explicit file path to load the taxonomy from.
        limit: The maximum number of category names to include. Defaults to 20.

    Returns:
        A formatted, human-readable string listing the top-level categories, or an empty
        string if the taxonomy is empty or missing.
    """
    taxonomy = load_taxonomy(taxonomy_path)
    if not taxonomy:
        return ""

    cats = taxonomy.get("categories")
    if not is_object_dict(cats) or not cats:
        return ""

    names: list[str] = list(cats)
    # Keep stable order but cap size
    names = names[: max(0, int(limit))]
    pretty = [n.replace("_", " ").title() for n in names]
    return "Taxonomy Categories: " + ", ".join(pretty)


def get_taxonomy_canonical_map(*, taxonomy_path: str | None = None) -> dict[str, str]:
    """Build a mapping from lowercased synonyms to their canonical category names.

    Args:
        taxonomy_path: Optional explicit file path to load the taxonomy from.

    Returns:
        A dictionary mapping lowercased synonym strings to canonical string values.
    """
    taxonomy = load_taxonomy(taxonomy_path)
    if not taxonomy:
        return {}
    cmap = taxonomy.get("canonical_map")
    if not is_object_dict(cmap):
        return {}
    out: dict[str, str] = {}
    for k, v in cmap.items():
        if not isinstance(v, str):
            continue
        kk = k.strip().lower()
        vv = v.strip()
        if kk and vv:
            out[kk] = vv
    return out
