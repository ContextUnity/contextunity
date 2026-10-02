"""Taxonomy mapping component for QA plugin."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str_list
from contextunity.core.types import is_object_list

from contextunity.brain.core.types import StructData

logger = get_contextunit_logger(__name__)


class TaxonomyMapper:
    """Match taxonomy category words against content text."""

    def __init__(self, taxonomy: StructData | None = None) -> None:
        """Store the initial taxonomy, using an empty mapping when absent.

        Args:
            taxonomy (StructData | None): Default category, topic, and subject lists.
        """
        self.taxonomy: StructData = taxonomy or {}

    def _get_taxonomy_categories(self, taxonomy: StructData) -> list[str]:
        """Collect string values from categories, topics, and subjects lists.

        Args:
            taxonomy (StructData): Taxonomy mapping to inspect.

        Returns:
            list[str]: String names in key and input order.
        """
        categories: list[str] = []

        for key in ("categories", "topics", "subjects"):
            val = taxonomy.get(key)
            if is_object_list(val):
                categories.extend(as_str_list(val))

        return categories

    def map_to_taxonomy(self, content: str, taxonomy: StructData | None = None) -> list[str]:
        """Match when any word of a category name occurs in the content.

        Args:
            content (str): Text to search, case insensitively.
            taxonomy (StructData | None): Optional override of the stored taxonomy.

        Returns:
            list[str]: Matching category names in taxonomy order.
        """
        if not taxonomy and not self.taxonomy:
            return []

        taxonomy_data = taxonomy or self.taxonomy
        categories = self._get_taxonomy_categories(taxonomy_data)

        if not categories:
            return []

        # Simple keyword matching - can be enhanced with ML
        content_lower = content.lower()
        matched_categories: list[str] = []

        for category in categories:
            category_lower = category.lower()
            # Check if category keywords appear in content
            if any(word in content_lower for word in category_lower.split()):
                matched_categories.append(category)

        return matched_categories

    def update_taxonomy(self, new_taxonomy: StructData) -> None:
        """Replace the stored taxonomy for later mappings.

        Args:
            new_taxonomy (StructData): New default taxonomy mapping.
        """
        self.taxonomy = new_taxonomy
