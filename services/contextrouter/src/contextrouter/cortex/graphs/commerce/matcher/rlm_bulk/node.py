"""LangGraph node for RLM Bulk Matcher — brand-by-brand BiDi iteration."""

import logging
import time
import uuid
from typing import Any

from .matcher import RLMBulkMatcher

logger = logging.getLogger(__name__)

# Fields to keep for matching — everything else is noise (images, urls, description...)
# Supplier products use: name, sku, brand
# Site (Oscar) products use: title, upc, parent_title, manufacturer_sku
_KEEP_FIELDS = {
    "id",
    "name",
    "title",
    "parent_title",
    "brand",
    "sku",
    "upc",
    "ean",
    "manufacturer_sku",
    "category",
    "normalized_category",
    "price_retail_uah",
    "product_type",
    "structure",
}
_KEEP_PARAMS = {"color", "size"}


def _slim_products(products: list[dict]) -> list[dict]:
    """Strip heavy fields (images, urls, description) to reduce token usage."""
    slim = []
    for p in products:
        item = {k: v for k, v in p.items() if k in _KEEP_FIELDS or k == "params"}
        if "params" in item and isinstance(item["params"], dict):
            item["params"] = {k: v for k, v in item["params"].items() if k in _KEEP_PARAMS and v}
            if not item["params"]:
                del item["params"]
        slim.append(item)
    return slim


async def _report(manager, run_id: str, **kwargs) -> None:
    """Fire-and-forget progress report via BiDi."""
    try:
        await manager.execute(
            "traverse",
            "report_matcher_progress",
            {"run_id": run_id, **kwargs},
            timeout=5,
        )
    except Exception:
        pass  # non-critical


async def rlm_bulk_match_node(state: dict[str, Any]) -> dict[str, Any]:
    """LangGraph node for RLM bulk matching.

    Strategy: brand-by-brand BiDi iteration.
    1. Fetch list of matchable brands via BiDi (brands with products on both sides).
    2. For each brand:
       a) Fetch supplier products for that brand via BiDi (small payload).
       b) Fetch site products for that brand via BiDi (small payload).
       c) Run RLM matching.
       d) Upload results via BiDi.
    3. Aggregate stats.
    """
    confidence_threshold = state.get("confidence_threshold", 0.7)
    dealer_code = state.get("dealer_code", "")
    target_brand = state.get("target_brand", "")
    force_not_matched = state.get("force_not_matched", False)

    from contextrouter.service.stream_executors import get_stream_executor_manager

    manager = get_stream_executor_manager()
    run_id = uuid.uuid4().hex[:12]

    # ── Step 1: Fetch taxonomies and manual matches ──
    await _report(
        manager,
        run_id,
        event="stage",
        stage="init",
        status="running",
        message="Завантаження таксономій та шаблонів…",
    )
    try:
        logger.info("Fetching taxonomies via BiDi")
        tax_res = await manager.execute("traverse", "export_taxonomies", {}, timeout=30)
        taxonomies_raw = tax_res if isinstance(tax_res, dict) else {}
        # Flatten taxonomy dicts → plain string lists for LLM code simplicity
        # e.g. [{"slug": "blue", "name": "Blue"}] → ["Blue"]
        taxonomies = {}
        for key, items in taxonomies_raw.items():
            if isinstance(items, list):
                taxonomies[key] = [
                    item.get("name", "") if isinstance(item, dict) else str(item)
                    for item in items
                    if (item.get("name") if isinstance(item, dict) else item)
                ]

        logger.info("Fetching manual matches via BiDi")
        man_res = await manager.execute(
            "traverse", "export_manual_matches", {"limit": 1000}, timeout=30
        )
        manual_matches = man_res.get("pairs", [])
        wrong_pairs = man_res.get("wrong_pairs", [])

        await _report(
            manager,
            run_id,
            event="stage",
            stage="init",
            status="done",
            message="Таксономії: %d, шаблони: %d, wrong: %d"
            % (
                sum(len(v) for v in taxonomies.values() if isinstance(v, list)),
                len(manual_matches),
                len(wrong_pairs),
            ),
        )
    except Exception as e:
        logger.error("Failed to fetch taxonomies/manual_matches: %s", e)
        await _report(
            manager,
            run_id,
            event="stage",
            stage="init",
            status="error",
            message="Помилка: %s" % str(e),
        )
        return {
            "matches": [],
            "match_stats": {"error": "bidi_fetch_failed: %s" % str(e)},
            "unmatched": [],
        }

    # ── Step 2: Fetch Oscar brands ──
    await _report(
        manager,
        run_id,
        event="stage",
        stage="brands",
        status="running",
        message="Завантаження брендів Oscar…",
    )
    try:
        if target_brand:
            brands_data = [{"brand": target_brand, "site_count": 0}]
            logger.info("Single-brand mode: '%s'", target_brand)
        else:
            logger.info("Fetching Oscar brands via BiDi")
            brands_res = await manager.execute(
                "traverse",
                "export_matcher_brands",
                {"dealer": dealer_code},
                timeout=30,
            )
            brands_data = brands_res.get("brands", [])
            logger.info("Found %d Oscar brands to match against", len(brands_data))

        await _report(
            manager,
            run_id,
            event="stage",
            stage="brands",
            status="done",
            message="Знайдено %d брендів" % len(brands_data),
            brands_total=len(brands_data),
        )
    except Exception as e:
        logger.error("Failed to fetch brands: %s", e)
        await _report(
            manager,
            run_id,
            event="stage",
            stage="brands",
            status="error",
            message="Помилка: %s" % str(e),
        )
        return {
            "matches": [],
            "match_stats": {"error": "bidi_brands_fetch_failed: %s" % str(e)},
            "unmatched": [],
        }

    if not brands_data:
        logger.warning("No common brands found between supplier and site products")
        await _report(
            manager,
            run_id,
            event="stage",
            stage="brands",
            status="done",
            message="Немає спільних брендів для матчингу",
        )
        return {
            "matches": [],
            "match_stats": {"error": "no_common_brands"},
            "unmatched": [],
        }

    # ── Step 3: Iterate brand-by-brand ──
    await _report(
        manager,
        run_id,
        event="stage",
        stage="rlm",
        status="running",
        message="Початок RLM матчингу по брендах…",
        brands_total=len(brands_data),
    )

    all_matches = []
    brand_stats = {}
    total_supplier = 0
    total_site = 0
    matcher = RLMBulkMatcher(
        environment="local",
        verbose=True,
        rlm_api_key=state.get("rlm_api_key", ""),
        rlm_model=state.get("rlm_model", ""),
    )

    custom_prompt = state.get("custom_prompt", "") or ""
    resume_brand_lower = None
    if custom_prompt.upper().startswith("RESUME:"):
        resume_brand_lower = custom_prompt.split(":", 1)[1].strip().lower()

    skipping_for_resume = bool(resume_brand_lower)

    for idx, brand_info in enumerate(brands_data):
        try:
            # Safely check via BiDi if the run was aborted from the PIM UI
            abort_res = await manager.execute(
                "traverse", "check_matcher_abort", {"run_id": run_id}, timeout=3
            )
            if abort_res and isinstance(abort_res, dict) and abort_res.get("aborted"):
                logger.info("RLM Bulk Matcher aborted via BiDi check_matcher_abort.")
                await _report(
                    manager,
                    run_id,
                    event="stage",
                    stage="rlm",
                    status="error",
                    message="Скасовано користувачем.",
                )
                break
        except Exception:
            pass  # ignoring BiDi timeout, just continue
        brand_name = brand_info["brand"]
        brand_start = time.time()

        if skipping_for_resume:
            if brand_name.lower() == resume_brand_lower:
                skipping_for_resume = False
            else:
                logger.info("Resuming: skipping brand '%s'", brand_name)
                continue

        await _report(
            manager,
            run_id,
            event="brand",
            brand=brand_name,
            status="fetching",
            message="Завантаження продуктів…",
            brands_done=idx,
            brands_total=len(brands_data),
        )

        try:
            # Fetch supplier products for this brand
            sup_res = await manager.execute(
                "traverse",
                "export_unmatched_products",
                {
                    "dealer": dealer_code,
                    "brand": brand_name,
                    "limit": 50000,
                    "force_not_matched": force_not_matched,
                },
                timeout=60,
            )
            brand_suppliers = sup_res.get("products", [])

            # Fetch site products for this brand
            site_res = await manager.execute(
                "traverse",
                "export_site_products",
                {"brand": brand_name, "limit": 50000},
                timeout=60,
            )
            brand_site = site_res.get("products", [])

            total_supplier += len(brand_suppliers)
            total_site += len(brand_site)

            if not brand_suppliers or not brand_site:
                logger.info(
                    "Brand '%s': skipping (suppliers=%d, site=%d)",
                    brand_name,
                    len(brand_suppliers),
                    len(brand_site),
                )
                brand_stats[brand_name] = {
                    "supplier": len(brand_suppliers),
                    "site": len(brand_site),
                    "matched": 0,
                    "skipped": True,
                }
                elapsed = int((time.time() - brand_start) * 1000)
                await _report(
                    manager,
                    run_id,
                    event="brand",
                    brand=brand_name,
                    status="skipped",
                    message="Пропущено (supplier=%d, site=%d)"
                    % (len(brand_suppliers), len(brand_site)),
                    suppliers=len(brand_suppliers),
                    site=len(brand_site),
                    elapsed_ms=elapsed,
                    brands_done=idx + 1,
                    brands_total=len(brands_data),
                )
                continue

            await _report(
                manager,
                run_id,
                event="brand",
                brand=brand_name,
                status="matching",
                message="Аналіз: %d постач. → %d сайт" % (len(brand_suppliers), len(brand_site)),
                suppliers=len(brand_suppliers),
                site=len(brand_site),
                brands_done=idx,
                brands_total=len(brands_data),
            )

            logger.info(
                "RLM matching brand '%s': %d supplier → %d site",
                brand_name,
                len(brand_suppliers),
                len(brand_site),
            )

            # Strip heavy fields (images, urls) to reduce token usage
            slim_suppliers = _slim_products(brand_suppliers)
            slim_site = _slim_products(brand_site)

            # Run RLM matching for this brand
            result = await matcher.match_all(
                slim_suppliers,
                slim_site,
                confidence_threshold=confidence_threshold,
                taxonomies=taxonomies,
                manual_matches=manual_matches,
                wrong_pairs=wrong_pairs,
            )
            all_matches.extend(result.matches)

            matched_count = len({m.supplier_id for m in result.matches if m.site_id})
            elapsed = int((time.time() - brand_start) * 1000)
            brand_stats[brand_name] = {
                "supplier": len(brand_suppliers),
                "site": len(brand_site),
                "matched": matched_count,
                "match_rate": result.stats.get("match_rate", 0),
            }

            logger.info(
                "Brand '%s' done: %d matched / %d suppliers (%.1f%%)",
                brand_name,
                matched_count,
                len(brand_suppliers),
                (matched_count / len(brand_suppliers) * 100) if brand_suppliers else 0,
            )

            # Upload this brand's matches via BiDi immediately
            brand_matches_payload = [
                {
                    "dealer_product_id": int(float(m.supplier_id)) if m.supplier_id else None,
                    "oscar_product_id": int(float(m.site_id)) if m.site_id else None,
                    "confidence": m.confidence,
                    "notes": "RLM %s: %s" % (m.match_type, getattr(m, "notes", "")),
                }
                for m in result.matches
                if m.supplier_id
            ]

            # Append the explicitly unmatched products so their status updates to 'not_matched'
            for p in result.unmatched:
                if p.get("id"):
                    brand_matches_payload.append(
                        {
                            "dealer_product_id": int(float(p["id"])),
                            "oscar_product_id": None,
                            "confidence": 0.0,
                            "notes": "RLM unmatched: AI found no match",
                        }
                    )

            saved = 0
            if brand_matches_payload:
                try:
                    save_res = await manager.execute(
                        "traverse",
                        "bulk_link_products",
                        {"matches": brand_matches_payload, "mode": "candidate"},
                        timeout=60,
                    )
                    saved = save_res.get("linked", 0)
                    brand_stats[brand_name]["saved"] = saved
                except Exception as save_err:
                    logger.error("Failed to save matches for brand '%s': %s", brand_name, save_err)
                    brand_stats[brand_name]["save_error"] = str(save_err)

            # Extract token usage from result stats
            tokens_used = result.stats.get("total_tokens", 0)

            await _report(
                manager,
                run_id,
                event="brand",
                brand=brand_name,
                status="done",
                message="%d/%d матчів" % (matched_count, len(brand_suppliers)),
                suppliers=len(brand_suppliers),
                site=len(brand_site),
                matched=matched_count,
                elapsed_ms=elapsed,
                tokens=tokens_used,
                brands_done=idx + 1,
                brands_total=len(brands_data),
            )

        except Exception as e:
            logger.error("RLM matching failed for brand '%s': %s", brand_name, e)
            brand_stats[brand_name] = {"error": str(e)}
            elapsed = int((time.time() - brand_start) * 1000)
            await _report(
                manager,
                run_id,
                event="brand",
                brand=brand_name,
                status="error",
                message="Помилка: %s" % str(e),
                elapsed_ms=elapsed,
                brands_done=idx + 1,
                brands_total=len(brands_data),
            )

    # ── Step 4: Aggregate stats ──
    total_matched = sum(s.get("matched", 0) for s in brand_stats.values())
    overall_rate = total_matched / total_supplier if total_supplier else 0

    aggregate_stats = {
        "brands_processed": len(brands_data),
        "total_matched": total_matched,
        "total_supplier": total_supplier,
        "total_site": total_site,
        "match_rate": overall_rate,
        "brand_stats": brand_stats,
    }

    logger.info(
        "Brand-by-brand matching complete: %d/%d matched (%.1f%%), %d brands processed",
        total_matched,
        total_supplier,
        overall_rate * 100,
        len(brands_data),
    )

    await _report(
        manager,
        run_id,
        event="stage",
        stage="rlm",
        status="done",
        message="Завершено: %d/%d матчів (%.1f%%), %d брендів"
        % (total_matched, total_supplier, overall_rate * 100, len(brands_data)),
        matched=total_matched,
        brands_done=len(brands_data),
        brands_total=len(brands_data),
    )

    return {
        "matches": [],
        "match_stats": aggregate_stats,
        "unmatched": [],
    }
