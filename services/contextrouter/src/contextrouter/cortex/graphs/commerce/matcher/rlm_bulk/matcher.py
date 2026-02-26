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
        taxonomies: dict[str, Any] | None = None,
        manual_matches: list[dict[str, Any]] | None = None,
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
        prompt = self._build_prompt(supplier_products, site_products, taxonomies, manual_matches)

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

        with open("/tmp/rlm_last_response.txt", "w") as f:
            f.write(response.text)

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
        taxonomies: dict[str, Any] | None = None,
        manual_matches: list[dict[str, Any]] | None = None,
    ) -> str:
        """Build RLM prompt with embedded data."""
        import json
        import uuid

        # Save full data to disk so REPL can load it
        run_id = uuid.uuid4().hex[:8]
        sup_path = f"/tmp/supplier_products_{run_id}.json"
        site_path = f"/tmp/site_products_{run_id}.json"
        tax_path = f"/tmp/taxonomies_{run_id}.json"
        man_path = f"/tmp/manual_matches_{run_id}.json"

        with open(sup_path, "w") as f:
            json.dump(supplier_products, f, ensure_ascii=False)
        with open(site_path, "w") as f:
            json.dump(site_products, f, ensure_ascii=False)
        with open(tax_path, "w") as f:
            json.dump(taxonomies or {}, f, ensure_ascii=False)
        with open(man_path, "w") as f:
            json.dump(manual_matches or [], f, ensure_ascii=False)

        supplier_sample = supplier_products[:5]
        site_sample = site_products[:5]

        return f"""
{DEEP_MATCHING_INSTRUCTIONS}

## DATA AVAILABLE

The full datasets have been saved to disk as JSON files for your REPL environment:
- `{sup_path}` ({len(supplier_products)} supplier products)
- `{site_path}` ({len(site_products)} site products)
- `{tax_path}` (Taxonomies: sizes, colors)
- `{man_path}` ({len(manual_matches or [])} manual human matches for few-shot learning)

Here is how you MUST load them at the beginning of your script:
```python
import json
with open('{sup_path}') as f: supplier_products = json.load(f)
with open('{site_path}') as f: site_products = json.load(f)
with open('{tax_path}') as f: taxonomies = json.load(f)
with open('{man_path}') as f: manual_matches = json.load(f)
```

Samples of what the data looks like:
Supplier sample:
{json.dumps(supplier_sample, ensure_ascii=False, indent=2)}

Site catalog sample:
{json.dumps(site_sample, ensure_ascii=False, indent=2)}


## YOUR TASK

1. Build indexes on site_products
2. Extract factors for all products
3. Match each supplier_product to best site_product (or mark unmatched)
4. Return final matches as JSON array

Begin writing code to perform the matching. Do not try to answer without running the code.
"""

    def _parse_response(self, response_text: str) -> list[ProductMatch]:
        """Parse RLM response into ProductMatch objects."""
        matches = []
        import ast
        import re

        try:
            # Try to extract JSON array from response
            # LLMs sometimes output Python lists instead of valid JSON
            json_match = re.search(r"\[[\s\S]*\]", response_text)
            if json_match:
                extracted = json_match.group()
                try:
                    # literal_eval elegantly handles trailing commas and single quotes
                    data = ast.literal_eval(extracted)
                except (ValueError, SyntaxError):
                    # Fallback to JSON loads just in case
                    try:
                        data = json.loads(extracted)
                    except json.JSONDecodeError:
                        # Sometimes single quotes are used
                        extracted = extracted.replace("'", '"')
                        data = json.loads(extracted)

                if isinstance(data, list):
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
        except Exception as e:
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
