"""
Matcher Workflow — orchestrates DuckDB + RLM Deep Matching.

This is a plain async function, not a Temporal workflow.
Called by:
- Management command: `python manage.py run_matcher`
- Huey task: `run_matcher_task()`
- PIM admin API: dispatch_workflow_api
"""

from __future__ import annotations

from typing import Any, Dict

from contextcore import get_context_unit_logger

from .activities import (
    execute_duckdb_match,
    execute_heuristic_match,
    execute_router_rlm_match,
    export_catalogs,
    save_exact_matches,
)

logger = get_context_unit_logger(__name__)


async def run_product_matching(
    tenant_id: str,
    custom_prompt: str = "",
    dealer_code: str = "",
    target_brand: str = "",
) -> Dict[str, Any]:
    """Execute the product matcher pipeline.

    Steps:
    1. Heuristic matching (fast, in-memory)
    2. Export catalogs as Parquet → S3
    3. DuckDB exact/fuzzy matching via Brain
    4. Save exact matches to Commerce
    5. RLM deep matching for leftovers via Router
    """
    logger.info("Starting product matching for tenant=%s dealer=%s brand=%s", tenant_id, dealer_code, target_brand)

    # 0. Fast heuristic matching
    heuristic_results = await execute_heuristic_match(tenant_id, dealer_code, target_brand)
    logger.info(
        "Heuristic: %d matched out of %d",
        heuristic_results.get("matched", 0),
        heuristic_results.get("total", 0),
    )

    # 1. Export Parquet to S3
    catalogs = await export_catalogs(tenant_id, dealer_code, target_brand)

    unmatched_url = catalogs.get("unmatched_url")
    canonical_url = catalogs.get("canonical_url")
    leftovers_put_url = catalogs.get("leftovers_put_url")
    leftovers_get_url = catalogs.get("leftovers_get_url")
    s3_key_leftovers = catalogs.get("s3_key_leftovers")
    bucket_name = catalogs.get("bucket_name")

    if catalogs.get("unmatched_count", 0) == 0:
        logger.info("No unmatched products to process.")
        return {"status": "success", "message": "No unmatched products."}

    # 2. DuckDB exact/fuzzy match via Brain gRPC
    duckdb_results = await execute_duckdb_match(tenant_id, unmatched_url, canonical_url, leftovers_put_url)

    exact_matches = duckdb_results.get("duckdb_matches", [])
    duckdb_leftovers_count = duckdb_results.get("duckdb_leftovers_count", 0)

    # 3. Save exact matches to Commerce
    if exact_matches:
        await save_exact_matches(tenant_id, exact_matches)

    logger.info("DuckDB: %d exact, %d leftovers", len(exact_matches), duckdb_leftovers_count)

    # 4. RLM deep match for leftovers
    rlm_results = {}
    if duckdb_leftovers_count > 0 and leftovers_get_url:
        rlm_results = await execute_router_rlm_match(
            tenant_id,
            leftovers_get_url,
            s3_key_leftovers,
            bucket_name,
            custom_prompt,
            dealer_code=dealer_code,
            target_brand=target_brand,
        )

    return {
        "status": "success",
        "duckdb_exact": len(exact_matches),
        "rlm_dispatched": duckdb_leftovers_count,
        "rlm_results": rlm_results,
    }


# Keep backward compat — old code references ProductMatchingWorkflow
class ProductMatchingWorkflow:
    """Compat shim. Use run_product_matching() directly."""

    @staticmethod
    async def run(tenant_id: str, **kwargs):
        return await run_product_matching(tenant_id, **kwargs)
