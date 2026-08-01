"""Taxonomy-only enrichment for shadow records.

The former graph context is deliberately not retained. This
component provides the explicit remaining behavior: taxonomy keyword and
category projection.  Missing or malformed taxonomy is a configuration error,
not an empty graph fallback.
"""

from __future__ import annotations

from pathlib import Path

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict, as_json_dict_map, as_str, as_str_list
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_json_dict

from contextunity.brain.core.exceptions import BrainValidationError

from .core.types import TaxonomyEnrichmentResult


class TaxonomyEnricher:
    """Project configured taxonomy terms into private shadow-record enrichment."""

    def __init__(self, taxonomy_path: Path) -> None:
        if not taxonomy_path.is_file():
            raise ConfigurationError(
                "taxonomy enrichment requires a configured taxonomy document",
                taxonomy_path=str(taxonomy_path),
            )
        try:
            decoded = json_loads(taxonomy_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise BrainValidationError(
                "taxonomy enrichment could not parse its taxonomy document",
                taxonomy_path=str(taxonomy_path),
            ) from error
        if not is_json_dict(decoded):
            raise BrainValidationError(
                "taxonomy enrichment requires a JSON object",
                taxonomy_path=str(taxonomy_path),
            )
        self._keyword_to_category: dict[str, str] = {}
        taxonomy = as_json_dict(decoded)
        for category, category_data in as_json_dict_map(taxonomy.get("categories")).items():
            for keyword in as_str_list(category_data.get("keywords")):
                self._keyword_to_category[keyword.casefold()] = category
        canonical_map = as_json_dict(taxonomy.get("canonical_map"))
        for raw, canonical in canonical_map.items():
            resolved = as_str(canonical).casefold()
            category = self._keyword_to_category.get(resolved)
            if category:
                self._keyword_to_category[str(raw).casefold()] = category

    def get_context(self, text_chunk: str) -> TaxonomyEnrichmentResult:
        """Return deterministic taxonomy matches without graph neighbors or facts."""
        text = text_chunk.casefold()
        matched = sorted(keyword for keyword in self._keyword_to_category if keyword in text)
        categories = sorted({self._keyword_to_category[keyword] for keyword in matched})
        return {
            "keywords": matched,
            "summary": "",
            "parent_categories": categories,
        }


__all__ = ["TaxonomyEnricher"]
