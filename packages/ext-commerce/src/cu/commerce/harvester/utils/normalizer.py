"""
Taxonomy Normalization Service.

Provides fast taxonomy matching with hybrid approach:
1. Local cache (from Brain's catalog_taxonomy)
2. Brain client fallback for vector search
3. Queue to Gardener for unmatched items
"""

from dataclasses import dataclass
from typing import Any, Dict, Optional

from cu.core import get_context_unit_logger

logger = get_context_unit_logger(__name__)


@dataclass
class MatchResult:
    """Result of taxonomy normalization."""

    canonical: Optional[str]  # ltree path or slug
    confidence: float  # 0.0 to 1.0
    source: str  # 'cache', 'brain', 'none'


class TaxonomyService:
    """
    Taxonomy normalization service.

    Uses BrainTaxonomyClient for lookups.
    Caches results locally for performance.
    """

    _instance = None

    def __init__(self):
        # "domain|clean_value" -> {"path": "...", "confidence": 1.0}
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._brain_client = None
        self._loaded = False

    def load(self):
        """Load/initialize the taxonomy service.

        Currently just validates Brain client is available.
        In future may preload cache from Brain DB.
        """
        if self._loaded:
            return
        try:
            # Validate brain client is configured
            client = self._get_brain_client()
            if client:
                logger.info("TaxonomyService initialized with Brain client")
            self._loaded = True
        except Exception as e:
            logger.warning(f"TaxonomyService init warning: {e}")
            self._loaded = True  # Continue without brain

    @classmethod
    def get_service(cls):
        if not cls._instance:
            cls._instance = cls()
        return cls._instance

    def _get_brain_client(self):
        """Lazy init brain client."""
        if self._brain_client is None:
            from cu.commerce.harvester.services.brain_client import get_brain_client

            self._brain_client = get_brain_client()
        return self._brain_client

    def normalize(self, domain: str, raw_value: Any) -> MatchResult:
        """
        Normalize a raw value to canonical taxonomy path.

        Steps:
        1. Check local cache
        2. Query Brain (keyword match)
        3. Return None if not found (caller should queue to Gardener)
        """
        if not raw_value:
            return MatchResult(None, 0.0, "none")

        clean_val = str(raw_value).strip().lower()
        key = self._make_key(domain, clean_val)

        # 1. Cache lookup
        if key in self._cache:
            data = self._cache[key]
            return MatchResult(data["path"], data.get("confidence", 1.0), "cache")

        # 2. Brain lookup
        try:
            client = self._get_brain_client()
            match = client.search_taxonomy(domain, clean_val)

            if match and match.confidence >= 0.8:
                # Cache the result
                self._cache[key] = {"path": match.path, "confidence": match.confidence}
                return MatchResult(match.path, match.confidence, "brain")
        except Exception as e:
            logger.warning(f"Brain lookup failed: {e}")

        return MatchResult(None, 0.0, "none")

    def _make_key(self, domain: str, value: str) -> str:
        return f"{domain}|{value}"

    def add_to_cache(self, domain: str, raw_value: str, path: str, confidence: float = 1.0):
        """Add a mapping to local cache."""
        key = self._make_key(domain, raw_value.lower().strip())
        self._cache[key] = {"path": path, "confidence": confidence}

    def clear_cache(self):
        """Clear local cache."""
        self._cache.clear()

    def queue_for_gardener(self, item_type: str, raw_value: str, context: Dict[str, Any]) -> bool:
        """Queue an unmatched item for Gardener classification."""
        try:
            client = self._get_brain_client()
            return client.create_pending_item(item_type, raw_value, context)
        except Exception as e:
            logger.error(f"Failed to queue for Gardener: {e}")
            return False


def get_normalizer() -> TaxonomyService:
    """Get singleton TaxonomyService instance."""
    return TaxonomyService.get_service()
