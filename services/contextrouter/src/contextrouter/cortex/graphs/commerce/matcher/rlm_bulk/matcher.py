"""Core bulk matcher class for Deep product matching."""

from __future__ import annotations

import json
import logging
from typing import Any

from contextrouter.core import Config, get_core_config
from contextrouter.modules.models import model_registry
from contextrouter.modules.models.types import ModelRequest, TextPart

from .prompts import DEEP_MATCHING_INSTRUCTIONS
from .types import BulkMatchResult, ProductMatch

logger = logging.getLogger(__name__)


class RLMBulkMatcher:
    """
    Deep product matcher using Recursive Language Models.

    Processes 50k+ supplier products against 10k site products
    in a single recursive pass with multi-factor comparison.
    """

    def __init__(
        self,
        config: Config | None = None,
        *,
        environment: str = "docker",
        verbose: bool = False,
        log_dir: str | None = None,
    ):
        """Initialize RLM Bulk Matcher.

        Args:
            config: ContextRouter configuration.
            environment: RLM sandbox environment (local, docker, modal, prime).
            verbose: Enable rich console logging.
            log_dir: Directory for RLM trajectory logs.
        """
        self._config = config or get_core_config()
        self._environment = environment
        self._verbose = verbose
        self._log_dir = log_dir

    async def match_all(
        self,
        supplier_products: list[dict[str, Any]],
        site_products: list[dict[str, Any]],
        *,
        confidence_threshold: float = 0.7,
        max_output_tokens: int = 50000,
    ) -> BulkMatchResult:
        """
        Match all supplier products to site products using RLM.

        This is a SINGLE deep pass that handles all matching in one execution.

        Args:
            supplier_products: List of supplier product dicts (can be 50k+).
            site_products: List of site catalog product dicts (typically 10k).
            confidence_threshold: Minimum confidence for auto-match (default 0.7).
            max_output_tokens: Max output tokens for RLM response.

        Returns:
            BulkMatchResult with all matches and statistics.
        """
        logger.info(
            "RLM Bulk Matcher: Starting match of %s supplier → %s site products",
            len(supplier_products),
            len(site_products),
        )

        # Create RLM model
        try:
            model = model_registry.create_llm(
                "rlm/gpt-5-mini",
                config=self._config,
                environment=self._environment,
                verbose=self._verbose,
                log_dir=self._log_dir,
            )
        except ImportError:
            # Fallback: RLM not installed, use chunked standard approach
            logger.warning("RLM not installed (pip install rlm). Falling back to chunked matching.")
            return await self._fallback_chunked_match(
                supplier_products, site_products, confidence_threshold
            )

        # Prepare RLM prompt with data
        prompt = self._build_prompt(supplier_products, site_products)

        # Execute RLM matching
        logger.info("Executing RLM deep matching...")
        response = await model.generate(
            ModelRequest(
                system=(
                    "You are a product matching expert. Your task is to match supplier "
                    "products to site catalog products with high precision. Write Python "
                    "code in the REPL to analyze and match products efficiently."
                ),
                parts=[TextPart(text=prompt)],
                temperature=0.3,
                max_output_tokens=max_output_tokens,
            )
        )

        # Parse results
        matches = self._parse_response(response.text)

        # Build result
        matched_supplier_ids = {m.supplier_id for m in matches if m.site_id}
        unmatched = [
            p
            for p in supplier_products
            if str(p.get("id", p.get("sku", ""))) not in matched_supplier_ids
        ]

        # Calculate stats
        match_types = {}
        for m in matches:
            match_types[m.match_type] = match_types.get(m.match_type, 0) + 1

        result = BulkMatchResult(
            total_supplier=len(supplier_products),
            total_site=len(site_products),
            matches=matches,
            unmatched=unmatched,
            stats={
                "match_types": match_types,
                "match_rate": len([m for m in matches if m.site_id]) / len(supplier_products)
                if supplier_products
                else 0,
                "high_confidence": len([m for m in matches if m.confidence >= 0.9]),
                "medium_confidence": len([m for m in matches if 0.7 <= m.confidence < 0.9]),
                "low_confidence": len([m for m in matches if m.confidence < 0.7 and m.site_id]),
            },
        )

        match_rate_pct = format(result.stats["match_rate"], ".1%")
        logger.info(
            "RLM Bulk Matcher complete: %s matched, %s unmatched",
            match_rate_pct,
            len(result.unmatched),
        )

        return result

    def _build_prompt(
        self,
        supplier_products: list[dict[str, Any]],
        site_products: list[dict[str, Any]],
    ) -> str:
        """Build RLM prompt with embedded data."""
        # For RLM, we embed a sample and tell it the full data is available
        supplier_sample = supplier_products[:5]
        site_sample = site_products[:5]

        return f"""
{DEEP_MATCHING_INSTRUCTIONS}

## DATA AVAILABLE

The following variables are preloaded and available in your REPL environment:

`supplier_products` = {json.dumps(supplier_sample, ensure_ascii=False, indent=2)}
... # Total: {len(supplier_products)} items (access full list via the variable)

`site_products` = {json.dumps(site_sample, ensure_ascii=False, indent=2)}
... # Total: {len(site_products)} items (access full list via the variable)

## YOUR TASK

1. Build indexes on site_products
2. Extract factors for all products
3. Match each supplier_product to best site_product (or mark unmatched)
4. Return final matches as JSON

Begin writing code to perform the matching.
"""

    def _parse_response(self, response_text: str) -> list[ProductMatch]:
        """Parse RLM response into ProductMatch objects."""
        matches = []

        try:
            # Try to extract JSON from response
            # RLM typically returns FINAL_VAR(matches) = [...]
            import re

            # Find JSON array in response
            json_match = re.search(r"\[[\s\S]*\]", response_text)
            if json_match:
                data = json.loads(json_match.group())
                for item in data:
                    matches.append(
                        ProductMatch(
                            supplier_id=str(item.get("supplier_id", "")),
                            supplier_name=item.get("supplier_name", ""),
                            site_id=item.get("site_id"),
                            site_name=item.get("site_name"),
                            confidence=float(item.get("confidence", 0)),
                            match_type=item.get("match_type", "unknown"),
                            factors_matched=item.get("factors_matched", []),
                            factors_mismatched=item.get("factors_mismatched", []),
                            notes=item.get("notes", ""),
                        )
                    )
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.error("Failed to parse RLM response: %s", e)
            logger.debug("Response was: %s", response_text[:500])

        return matches

    async def _fallback_chunked_match(
        self,
        supplier_products: list[dict[str, Any]],
        site_products: list[dict[str, Any]],
        confidence_threshold: float,
    ) -> BulkMatchResult:
        """Fallback matching when RLM is not available.

        Uses traditional chunked LLM calls instead of RLM recursion.
        """
        logger.info("Using fallback chunked matching (RLM not available)")

        # Simple SKU-based matching as fallback
        sku_index = {}
        for site in site_products:
            sku = site.get("sku", "").lower().strip()
            if sku:
                sku_index[sku] = site

        matches = []
        for supplier in supplier_products:
            supplier_sku = supplier.get("sku", "").lower().strip()
            supplier_id = str(supplier.get("id", supplier_sku))
            supplier_name = supplier.get("name", "")

            if supplier_sku in sku_index:
                site = sku_index[supplier_sku]
                matches.append(
                    ProductMatch(
                        supplier_id=supplier_id,
                        supplier_name=supplier_name,
                        site_id=str(site.get("id", site.get("sku", ""))),
                        site_name=site.get("name", ""),
                        confidence=1.0,
                        match_type="sku_exact",
                        factors_matched=["sku"],
                        notes="Fallback SKU match",
                    )
                )
            else:
                matches.append(
                    ProductMatch(
                        supplier_id=supplier_id,
                        supplier_name=supplier_name,
                        site_id=None,
                        site_name=None,
                        confidence=0.0,
                        match_type="unmatched",
                        notes="No SKU match (RLM fallback mode)",
                    )
                )

        return BulkMatchResult(
            total_supplier=len(supplier_products),
            total_site=len(site_products),
            matches=matches,
            unmatched=[
                p
                for p in supplier_products
                if not any(
                    m.supplier_id == str(p.get("id", p.get("sku", ""))) and m.site_id
                    for m in matches
                )
            ],
            stats={
                "mode": "fallback_sku_only",
                "match_rate": len([m for m in matches if m.site_id]) / len(supplier_products)
                if supplier_products
                else 0,
            },
        )
