"""
Deterministic product normalizer.

Two-pass normalization:
  Pass 1 (this module): Synonym matching from YAML taxonomy files — no LLM.
  Pass 2 (Gardener graph): LLM extraction for unresolved products.

Usage:
    from cu.commerce.harvester.normalizer import DeterministicNormalizer

    normalizer = DeterministicNormalizer("/path/to/metadata")
    resolved, unresolved = normalizer.normalize(products)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from cu.core import get_context_unit_logger
from harvester.schemas import HarvesterTaxonomySummary, RawProduct

logger = get_context_unit_logger(__name__)


@dataclass
class NormalizedProduct:
    """Result of normalization for a single product."""

    id: int
    source: str  # "dealer" or "oscar"
    original_name: str

    # Normalized fields (None = not resolved)
    product_type: str | None = None
    model_name: str | None = None
    manufacturer_sku: str | None = None
    normalized_category: str | None = None
    normalized_color: str | None = None
    original_color: str | None = None
    normalized_size: str | None = None
    gender: str | None = None

    # Metadata
    method: str = "deterministic"  # deterministic | llm | manual | llm_with_hint
    confidence: float = 0.0
    taxonomy_candidates: list[dict] = field(default_factory=list)

    @property
    def is_fully_resolved(self) -> bool:
        """Check if all key fields are resolved."""
        return all(
            [
                self.product_type,
                self.normalized_category,
            ]
        )

    @property
    def needs_llm(self) -> bool:
        """Check if this product needs LLM processing."""
        # Always needs LLM for product_type and model_name extraction
        # Color/size might be resolved deterministically
        return not self.product_type or not self.model_name


class DeterministicNormalizer:
    """
    Normalizes product data using YAML taxonomy synonym matching.

    Resolves colors and sizes deterministically, identifies what needs LLM.
    """

    def __init__(self, metadata_dir: str | Path) -> None:
        self._metadata_dir = Path(metadata_dir)
        self._colors: dict[str, dict] = {}
        self._color_synonyms: dict[str, str] = {}  # synonym_lower -> canonical_key
        self._color_patterns: list[tuple[re.Pattern, str]] = []  # (pattern, canonical_key)
        self._sizes: dict[str, dict] = {}
        self._size_synonyms: dict[str, str] = {}  # synonym_lower -> canonical_size
        self._categories: dict[str, dict] = {}
        self._strip_prefix_patterns: list[re.Pattern] = []
        self._strip_suffix_patterns: list[re.Pattern] = []
        self._strip_infix_patterns: list[re.Pattern] = []
        self._combined_separators: list[re.Pattern] = []

        self._load_taxonomies()

    def _load_taxonomies(self) -> None:
        """Load and index all taxonomy YAML files."""
        self._load_colors()
        self._load_sizes()
        self._load_categories()

    def _load_colors(self) -> None:
        """Load colors.yaml and build synonym index."""
        path = self._metadata_dir / "colors.yaml"
        if not path.exists():
            logger.warning("colors.yaml not found at %s", path)
            return

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        taxonomy = data.get("color_taxonomy", {})

        # Load composition rules
        composition = taxonomy.get("composition", {})
        normalize_rules = composition.get("normalize", {})
        for pattern_str in normalize_rules.get("strip_prefix_tokens", []):
            try:
                self._strip_prefix_patterns.append(re.compile(pattern_str))
            except re.error:
                pass
        for pattern_str in normalize_rules.get("strip_suffix_tokens", []):
            try:
                self._strip_suffix_patterns.append(re.compile(pattern_str))
            except re.error:
                pass
        for pattern_str in normalize_rules.get("strip_infix_tokens", []):
            try:
                self._strip_infix_patterns.append(re.compile(pattern_str))
            except re.error:
                pass

        combined = composition.get("combined", {})
        for sep_str in combined.get("separators", []):
            try:
                self._combined_separators.append(re.compile(sep_str))
            except re.error:
                pass

        # Build color synonym index
        colors = taxonomy.get("colors", {})
        self._colors = colors

        for key, color_data in colors.items():
            # The key itself is a synonym
            self._color_synonyms[key.lower()] = key

            # name_en, name_uk are synonyms
            for name_field in ("name_en", "name_uk"):
                name = color_data.get(name_field, "")
                if name:
                    self._color_synonyms[name.lower()] = key

            # Explicit synonyms list
            for synonym in color_data.get("synonyms", []):
                self._color_synonyms[synonym.lower()] = key

            # Regex patterns
            for pattern_str in color_data.get("patterns", []):
                try:
                    self._color_patterns.append((re.compile(pattern_str), key))
                except re.error:
                    pass

        logger.info(
            "Loaded %d colors with %d synonyms and %d patterns",
            len(colors),
            len(self._color_synonyms),
            len(self._color_patterns),
        )

    def _load_sizes(self) -> None:
        """Load sizes.yaml and build synonym index."""
        path = self._metadata_dir / "sizes.yaml"
        if not path.exists():
            logger.warning("sizes.yaml not found at %s", path)
            return

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        taxonomy = data.get("size_taxonomy", {})
        groups = taxonomy.get("groups", {})
        self._sizes = groups

        for _group_name, group_data in groups.items():
            # Alpha mappings (clothing)
            mappings = group_data.get("mappings", {})
            for _standard_name, standard_data in mappings.items():
                if isinstance(standard_data, dict) and "synonyms" not in standard_data:
                    # It's a mapping of sizes
                    for size_key, size_data in standard_data.items():
                        if size_key == "patterns":
                            continue
                        canonical = size_key.upper() if len(size_key) <= 4 else size_key
                        self._size_synonyms[size_key.lower()] = canonical
                        if isinstance(size_data, dict):
                            for syn in size_data.get("synonyms", []):
                                self._size_synonyms[syn.lower()] = canonical

            # Footwear conversions
            conversions = group_data.get("conversions", {})
            for size_key, conv_data in conversions.items():
                self._size_synonyms[str(size_key).lower()] = str(size_key)
                if isinstance(conv_data, dict):
                    for syn in conv_data.get("synonyms", []):
                        self._size_synonyms[syn.lower()] = str(size_key)
                    # UK and CM as synonyms too
                    uk = conv_data.get("uk")
                    if uk:
                        self._size_synonyms[f"uk{uk}".lower()] = str(size_key)

        logger.info("Loaded %d size synonyms", len(self._size_synonyms))

    def _load_categories(self) -> None:
        """Load categories.yaml."""
        path = self._metadata_dir / "categories.yaml"
        if not path.exists():
            logger.warning("categories.yaml not found at %s", path)
            return

        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            self._categories = data
        elif isinstance(data, list):
            # Flat list format
            for item in data:
                if isinstance(item, dict) and "slug" in item:
                    self._categories[item["slug"]] = item

        logger.info("Loaded categories taxonomy")

    def _normalize_color_text(self, text: str) -> str:
        """Apply color normalization rules (strip prefixes, suffixes, etc.)."""
        result = text.strip()

        for pattern in self._strip_prefix_patterns:
            result = pattern.sub("", result).strip()
        for pattern in self._strip_suffix_patterns:
            result = pattern.sub("", result).strip()
        for pattern in self._strip_infix_patterns:
            result = pattern.sub("", result).strip()

        return result

    def resolve_color(self, raw_color: str) -> tuple[str | None, str]:
        """
        Resolve a raw color string to a canonical color key.

        Returns:
            (canonical_key, original_color) or (None, original_color) if not resolved.
        """
        if not raw_color or not raw_color.strip():
            return None, ""

        original = raw_color.strip()
        normalized = self._normalize_color_text(original)
        lookup = normalized.lower()

        # Direct synonym match
        if lookup in self._color_synonyms:
            return self._color_synonyms[lookup], original

        # Pattern match
        for pattern, key in self._color_patterns:
            if pattern.match(normalized):
                return key, original

        # Try splitting combined colors and matching first component
        for sep_pattern in self._combined_separators:
            parts = sep_pattern.split(normalized)
            if len(parts) > 1:
                first_part = parts[0].strip().lower()
                if first_part in self._color_synonyms:
                    return self._color_synonyms[first_part], original

        return None, original

    def resolve_size(self, raw_size: str) -> str | None:
        """
        Resolve a raw size string to a canonical size.

        Returns:
            canonical_size or None if not resolved.
        """
        if not raw_size or not raw_size.strip():
            return None

        lookup = raw_size.strip().lower()

        # Direct synonym match
        if lookup in self._size_synonyms:
            return self._size_synonyms[lookup]

        # Try uppercase (common for alpha sizes like S, M, L)
        upper = raw_size.strip().upper()
        if upper.lower() in self._size_synonyms:
            return self._size_synonyms[upper.lower()]

        # If it looks like a valid numeric size (e.g., "42", "38.5"), keep as-is
        if re.match(r"^\d{2}(?:[.,]\d)?$", raw_size.strip()):
            return raw_size.strip().replace(",", ".")

        return None

    def normalize(
        self,
        products: list[RawProduct],
    ) -> tuple[list[NormalizedProduct], list[NormalizedProduct]]:
        """
        Normalize a batch of products using deterministic rules.

        Args:
            products: List of product dicts with keys:
                - id: product ID
                - source: "dealer" or "oscar"
                - name: product name
                - variant: variant string (optional)
                - brand: brand name (optional)
                - category: raw category (optional)
                - params_color: explicit color (optional)
                - params_size: explicit size (optional)
                - sku: SKU (optional)

        Returns:
            (resolved, needs_llm): Products split by whether they need LLM.
            "resolved" still might need LLM for product_type/model_name extraction.
            All products go into needs_llm list since deterministic normalization
            only resolves color and size — product_type/model_name always need LLM.
        """
        resolved: list[NormalizedProduct] = []
        needs_llm: list[NormalizedProduct] = []

        for product in products:
            result = self._normalize_single(product)
            if result.needs_llm:
                needs_llm.append(result)
            else:
                resolved.append(result)

        logger.info(
            "Deterministic: %d resolved, %d need LLM (of %d total)",
            len(resolved),
            len(needs_llm),
            len(products),
        )
        return resolved, needs_llm

    def _normalize_single(self, product: RawProduct) -> NormalizedProduct:
        """Normalize a single product."""
        result = NormalizedProduct(
            id=product.get("id", 0),
            source=product.get("source", "dealer"),
            original_name=product.get("name", ""),
        )

        # --- Color resolution ---
        # Priority: explicit params_color > variant color > name extraction
        raw_color = product.get("params_color") or ""

        if not raw_color:
            # Try extracting from variant
            variant = product.get("variant", "")
            if variant:
                # Variant format: "ColorName, Size" or just "ColorName"
                parts = variant.split(",")
                if parts:
                    raw_color = parts[0].strip()

        if raw_color:
            canonical, original = self.resolve_color(raw_color)
            result.normalized_color = canonical
            result.original_color = original
            if canonical:
                result.confidence += 0.2

        # --- Size resolution ---
        raw_size = product.get("params_size") or ""

        if not raw_size:
            # Try extracting from variant
            variant = product.get("variant", "")
            if variant and "," in variant:
                parts = variant.split(",")
                if len(parts) >= 2:
                    raw_size = parts[-1].strip()

        if raw_size:
            canonical_size = self.resolve_size(raw_size)
            result.normalized_size = canonical_size or raw_size
            if canonical_size:
                result.confidence += 0.2

        # --- Taxonomy candidates (unresolved values) ---
        if result.original_color and not result.normalized_color:
            result.taxonomy_candidates.append(
                {
                    "field": "color",
                    "raw_value": result.original_color,
                    "suggested_parent": None,
                    "confidence": 0.0,
                }
            )

        return result

    @property
    def color_keys(self) -> list[str]:
        """Return list of canonical color keys."""
        return list(self._colors.keys())

    @property
    def size_groups(self) -> dict:
        """Return size groups."""
        return self._sizes

    @property
    def categories(self) -> dict:
        """Return categories taxonomy."""
        return self._categories

    def get_taxonomy_summary(self) -> HarvesterTaxonomySummary:
        """Return a summary of loaded taxonomies for LLM prompt context."""
        return {
            "colors": self.color_keys,
            "size_groups": {
                group: list(
                    (data.get("mappings", {}).get("alpha", {}).keys())
                    if "mappings" in data
                    else data.get("conversions", {}).keys()
                )
                for group, data in self._sizes.items()
            },
            "total_color_synonyms": len(self._color_synonyms),
            "total_size_synonyms": len(self._size_synonyms),
        }
