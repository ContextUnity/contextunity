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
        rlm_api_key: str = "",
        rlm_model: str = "",
    ):
        """Initialize RLM Bulk Matcher.

        Args:
            config: ContextRouter configuration.
            environment: RLM sandbox environment (local, docker, modal, prime).
            verbose: Enable rich console logging.
            log_dir: Directory for RLM trajectory logs.
            rlm_api_key: Project-scoped API key for the RLM model.
            rlm_model: Model name (e.g. "gemini-2.5-flash", "gpt-5-mini").
        """
        self._config = config or get_core_config()
        self._environment = environment
        self._verbose = verbose
        self._log_dir = log_dir
        self._rlm_api_key = rlm_api_key
        self._rlm_model = rlm_model or "gemini-2.5-flash"

    def _resolve_rlm_env(self) -> tuple[str, str]:
        """Resolve RLM model ID and API key.

        Returns:
            Tuple of (model_id, api_key).
        """
        model_id = f"rlm/{self._rlm_model}"

        if self._rlm_api_key:
            logger.info("RLM model: %s (project-scoped key)", model_id)
            return model_id, self._rlm_api_key

        # No project key — fall back to router's global OpenAI key
        if self._config.openai.api_key:
            logger.info("RLM: no project key, using router global OPENAI_API_KEY → rlm/gpt-5-mini")
            return "rlm/gpt-5-mini", self._config.openai.api_key

        logger.warning("No RLM API key configured. Matcher will likely fail.")
        return model_id, ""

    async def match_all(
        self,
        supplier_products: list[dict[str, Any]],
        site_products: list[dict[str, Any]],
        *,
        confidence_threshold: float = 0.7,
        max_output_tokens: int = 50000,
        taxonomies: dict[str, Any] | None = None,
        manual_matches: list[dict[str, Any]] | None = None,
        wrong_pairs: list[dict[str, Any]] | None = None,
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

        # Resolve model and API key
        rlm_model, api_key = self._resolve_rlm_env()

        # Create RLM model — pass api_key directly (not via env var,
        # because rlm caches os.getenv at import time)
        create_kwargs = {
            "config": self._config,
            "environment": self._environment,
            "verbose": self._verbose,
            "log_dir": self._log_dir,
        }
        if api_key:
            create_kwargs["api_key"] = api_key
            logger.info("RLM: passing api_key=%s... to create_llm", api_key[:8])

        try:
            model = model_registry.create_llm(rlm_model, **create_kwargs)
        except ImportError:
            # Fallback: RLM not installed, use chunked standard approach
            logger.warning("RLM not installed (pip install rlm). Falling back to chunked matching.")
            return await self._fallback_chunked_match(
                supplier_products, site_products, confidence_threshold
            )

        # Prepare data as REPL variables (no file I/O needed)
        import uuid as _uuid

        out_path = f"/tmp/rlm_matches_{_uuid.uuid4().hex[:8]}.json"
        repl_data = {
            "supplier_products": supplier_products,
            "site_products": site_products,
            "taxonomies": taxonomies or {},
            "manual_matches": manual_matches or [],
            "wrong_pairs": wrong_pairs or [],
            "out_path": out_path,
            "matches": [],
        }

        prompt = self._build_prompt(
            supplier_products, site_products, taxonomies, manual_matches, wrong_pairs, out_path
        )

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
            ),
            custom_tools=repl_data,
        )

        with open("/tmp/rlm_last_response.txt", "w") as f:
            f.write(response.text)

        # Parse results
        matches = self._parse_response(response.text, out_path=out_path)

        # Deduplicate: enforce strict 1:1 matching
        # Pass 1: each supplier → at most ONE site (keep highest confidence)
        best_by_supplier: dict[str, ProductMatch] = {}
        unmatched_list: list[ProductMatch] = []
        for m in matches:
            if not m.site_id:
                unmatched_list.append(m)
                continue
            sup_key = str(m.supplier_id)
            if (
                sup_key not in best_by_supplier
                or m.confidence > best_by_supplier[sup_key].confidence
            ):
                if sup_key in best_by_supplier:
                    unmatched_list.append(
                        ProductMatch(
                            supplier_id=best_by_supplier[sup_key].supplier_id,
                            supplier_name=best_by_supplier[sup_key].supplier_name,
                            site_id=None,
                            site_name=None,
                            confidence=0.0,
                            match_type="duplicate_demoted",
                        )
                    )
                best_by_supplier[sup_key] = m
            else:
                unmatched_list.append(
                    ProductMatch(
                        supplier_id=m.supplier_id,
                        supplier_name=m.supplier_name,
                        site_id=None,
                        site_name=None,
                        confidence=0.0,
                        match_type="duplicate_demoted",
                    )
                )

        # Pass 2: each site → at most ONE supplier (keep highest confidence)
        best_by_site: dict[str, ProductMatch] = {}
        for m in best_by_supplier.values():
            site_key = str(m.site_id)
            if site_key not in best_by_site or m.confidence > best_by_site[site_key].confidence:
                if site_key in best_by_site:
                    unmatched_list.append(
                        ProductMatch(
                            supplier_id=best_by_site[site_key].supplier_id,
                            supplier_name=best_by_site[site_key].supplier_name,
                            site_id=None,
                            site_name=None,
                            confidence=0.0,
                            match_type="duplicate_demoted",
                        )
                    )
                best_by_site[site_key] = m
            else:
                unmatched_list.append(
                    ProductMatch(
                        supplier_id=m.supplier_id,
                        supplier_name=m.supplier_name,
                        site_id=None,
                        site_name=None,
                        confidence=0.0,
                        match_type="duplicate_demoted",
                    )
                )

        final_matched = list(best_by_site.values())
        raw_matched = len([m for m in matches if m.site_id])
        if len(final_matched) < raw_matched:
            logger.info(
                "Dedup: %d raw → %d unique 1:1 matches (removed %d duplicates)",
                raw_matched,
                len(final_matched),
                raw_matched - len(final_matched),
            )
        matches = final_matched + unmatched_list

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

        # Extract token usage from ModelResponse
        usage = response.usage
        input_tokens = usage.input_tokens if usage else 0
        output_tokens = usage.output_tokens if usage else 0
        total_tokens = (usage.total_tokens if usage else 0) or (input_tokens + output_tokens)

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
                "total_tokens": total_tokens,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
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
        wrong_pairs: list[dict[str, Any]] | None = None,
        out_path: str = "",
    ) -> str:
        """Build RLM prompt referencing pre-loaded REPL variables."""
        import json

        brand_name = ""
        if supplier_products:
            brand_name = supplier_products[0].get("brand", "")

        # Compact samples — just 2 items, truncated
        sup_sample = json.dumps(supplier_products[:2], ensure_ascii=False)[:400]
        site_sample = json.dumps(site_products[:2], ensure_ascii=False)[:400]

        # Wrong pairs info for negative examples
        wrong_info = ""
        if wrong_pairs:
            wrong_sample = json.dumps(wrong_pairs[:5], ensure_ascii=False)[:600]
            wrong_info = f"""
## WRONG MATCHES (NEGATIVE EXAMPLES — DO NOT REPEAT):
- {len(wrong_pairs)} pairs marked as wrong by human operator
- Variable `wrong_pairs` has: supplier_name, wrong_oscar_title, reason
- Before confirming a match, check if this supplier+site pair exists in wrong_pairs
- Sample: {wrong_sample}
"""

        return f"""
{DEEP_MATCHING_INSTRUCTIONS}

## THIS BATCH: brand "{brand_name}"
- {len(supplier_products)} supplier products
- {len(site_products)} site products
- out_path = "{out_path}"
{wrong_info}
Sample supplier: {sup_sample}
Sample site: {site_sample}

Execute your matching code NOW. Save results to out_path. Print "DONE".
"""

    def _parse_response(self, response_text: str, out_path: str = "") -> list[ProductMatch]:
        """Parse RLM response into ProductMatch objects.

        RLM executes code in its REPL and writes results to out_path.
        We read from there first, then fall back to extracting JSON from the response.
        """
        matches = []
        import ast
        import os
        import re

        try:
            data = None

            # Primary: read from the file RLM wrote via json.dump(out_path)
            if out_path and os.path.exists(out_path):
                try:
                    with open(out_path, "r") as f:
                        data = json.load(f)
                    logger.info(
                        "Parsed %d items from RLM output file",
                        len(data) if isinstance(data, list) else 0,
                    )
                except Exception as e:
                    logger.warning("Failed to read RLM out_path JSON: %s", e)

            if not data:
                # Fallback: extract JSON array from response text
                json_match = re.search(r"\[[\s\S]*\]", response_text)
                if not json_match:
                    return matches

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
                    if not isinstance(item, dict):
                        logger.warning("Skipping non-dict item in parsed data: %s", item)
                        continue
                    # Robust confidence parsing
                    raw_conf = item.get("confidence", 0)
                    try:
                        conf = (
                            float(raw_conf)
                            if raw_conf is not None and str(raw_conf).lower() != "none"
                            else 0.0
                        )
                    except (ValueError, TypeError):
                        conf = 0.0
                    # Notes may be dict or string
                    raw_notes = item.get("notes", "")
                    notes_str = (
                        json.dumps(raw_notes, ensure_ascii=False)
                        if isinstance(raw_notes, dict)
                        else str(raw_notes or "")
                    )
                    matches.append(
                        ProductMatch(
                            supplier_id=str(item.get("supplier_id", "")),
                            supplier_name=item.get("supplier_name", ""),
                            site_id=item.get("site_id"),
                            site_name=item.get("site_name"),
                            confidence=conf,
                            match_type=item.get("match_type", "unknown"),
                            factors_matched=item.get("factors_matched", []),
                            factors_mismatched=item.get("factors_mismatched", []),
                            notes=notes_str,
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
