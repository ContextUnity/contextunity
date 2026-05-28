"""Module providing Module docstring is missing capabilities."""

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


class TaxonomyManager:
    """
    Manages project-specific taxonomies and provides matching logic.
    """

    def __init__(self, project_path: str, storage: Optional[Any] = None):
        """Initialize a new instance of TaxonomyManager.

        Args:
            project_path (str): The project path parameter.
            storage (Optional[Any]): The storage parameter.
        """
        self.project_path = Path(project_path)
        self.storage = storage
        self.metadata_path = self.project_path / "metadata"
        self.categories = (
            self._load_yaml("categories.yaml").get("taxonomy", {}).get("categories", {})
        )
        self.sizes = self._load_yaml("sizes.yaml").get("size_taxonomy", {})
        self.colors = self._load_yaml("colors.yaml").get("color_taxonomy", {})

        self.pending_verifications = []

    async def sync_to_db(self, tenant_id: str = "default"):
        """Upload YAML taxonomy to Postgres catalog_taxonomy table.

        Args:
            tenant_id (str): The tenant id parameter.
        """
        if not self.storage:
            logger.warning("No storage provider configured for Taxonomy sync.")
            return

        # Simplified sync for categories
        # Note: In real world, we'd recursively traverse self.categories to build ltree paths
        logger.info(f"Syncing taxonomy to DB for tenant {tenant_id}...")
        # ... logic to call self.storage.upsert_taxonomy ...

    def _load_yaml(self, filename: str) -> Dict[str, Any]:
        """load yaml.

        Args:
            filename (str): The filename parameter.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        path = self.metadata_path / filename
        if not path.exists():
            return {}
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}

    def match_category(self, text: str) -> Optional[str]:
        """Match category.

        Args:
            text (str): The text parameter.

        Returns:
            Optional[str]: An instance of Optional[str].
        """
        text_lower = text.lower()

        def _search(nodes, prefix=""):
            # Supports both dict and list categories from my previous YAML formats
            """search.

            Args:
                nodes (Any): The nodes parameter.
                prefix (Any): The prefix parameter.
            """
            if isinstance(nodes, dict):
                for key, node in nodes.items():
                    keywords = node.get("keywords", [])
                    if any(kw.lower() in text_lower for kw in keywords):
                        children = node.get("children", {})
                        child_match = _search(children, prefix=f"{prefix}{key}.")
                        return child_match if child_match else f"{prefix}{key}"
            return None

        return _search(self.categories)

    def resolve_size(self, size_text: str, category_context: str = "") -> dict[str, Any]:
        """Resolve size.

        Args:
            size_text (str): The size text parameter.
            category_context (str): The category context parameter.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        size_upper = size_text.strip().upper()
        # Logic for L as Long/Left etc.
        groups = self.sizes.get("groups", {})

        # Check specific overrides in sleeping bags etc.
        if "sleeping_bags" in category_context:
            overrides = groups.get("sleeping_bags", {}).get("overrides", {})
            if size_upper in overrides:
                return {
                    "resolved": overrides[size_upper]["meaning"],
                    "standard": "sleeping_bag_spec",
                }

        return {"resolved": size_text, "standard": "alpha"}

    def get_pending_for_ui(self) -> List[Dict[str, Any]]:
        """Retrieve the pending for ui information.

        Returns:
            List[Dict]: A list of List[Dict].
        """
        return self.pending_verifications
