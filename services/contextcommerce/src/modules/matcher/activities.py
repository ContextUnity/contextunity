"""
Matcher Activities - Product matching orchestration.

ALL communication via gRPC only:
- Commerce tools: RouterClient.execute_tool() → Router → BiDi → Commerce
- Brain DuckDB: BrainClient.match_duckdb() → Brain gRPC
- Router graphs: RouterClient.execute_agent() → Router LangGraph

ZERO imports from contextcommerce or contextrouter.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from contextcore.sdk import BrainClient, RouterClient
from contextcore.tokens import get_brain_service_token

logger = logging.getLogger(__name__)


def _get_router_client(tenant_id: str) -> RouterClient:
    """Create a RouterClient with a tenant-restricted service token."""
    from contextcore.tokens import mint_service_token

    token = mint_service_token(
        token_id="commerce-matcher-activities",
        permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600,
    )
    return RouterClient(token=token)


async def export_catalogs(tenant_id: str, dealer_code: str = "", target_brand: str = "") -> Dict[str, Any]:
    """Export catalog data to Parquet via Commerce BiDi tools.

    Requests Commerce (via Router BiDi) to export DB data to S3/R2,
    returning Presigned URLs for downstream matching steps.
    """
    logger.info("[Matcher] export_catalogs | tenant=%s dealer=%s brand=%s", tenant_id, dealer_code, target_brand)

    async with _get_router_client(tenant_id) as client:
        result = await client.execute_tool(
            "export_catalogs_as_parquet",
            {"dealer": dealer_code, "brand": target_brand},
            target_project="traverse",
        )

    return result


async def execute_heuristic_match(tenant_id: str, dealer: str = "", brand: str = "") -> Dict[str, Any]:
    """Execute fast Python memory matching of exact/fuzzy factors before RLM."""
    logger.info("[Matcher] execute_heuristic_match | tenant=%s dealer=%s brand=%s", tenant_id, dealer, brand)

    async with _get_router_client(tenant_id) as client:
        result = await client.execute_tool(
            "heuristic_semantic_match",
            {"dealer": dealer, "brand": brand},
            target_project="traverse",
        )

    return result


async def execute_duckdb_match(
    tenant_id: str, unmatched_url: str, canonical_url: str, leftovers_put_url: str
) -> Dict[str, Any]:
    """Call Brain to execute DuckDB matching over S3 Presigned Parquet URLs."""
    logger.info("[Matcher] execute_duckdb_match | tenant=%s", tenant_id)

    token = get_brain_service_token("commerce")
    async with BrainClient(token=token) as client:
        response = await client.match_duckdb(
            tenant_id=tenant_id,
            unmatched_url=unmatched_url,
            canonical_url=canonical_url,
            leftovers_put_url=leftovers_put_url,
        )
        return {
            "duckdb_matches": response.get("duckdb_matches", []),
            "duckdb_leftovers_count": response.get("duckdb_leftovers_count", 0),
        }


async def save_exact_matches(tenant_id: str, matches: list) -> Dict[str, Any]:
    """Link exact DuckDB matches via Commerce BiDi (bulk_link_products)."""
    logger.info("[Matcher] save_exact_matches | count=%d", len(matches))
    if not matches:
        return {"saved": 0}

    matches_payload = [
        {
            "dealer_product_id": m.get("supplier_id"),
            "oscar_product_id": m.get("site_id"),
            "confidence": 1.0,  # DuckDB exact = 100% confidence
            "notes": "DuckDB exact match (EAN/barcode)",
        }
        for m in matches
    ]

    async with _get_router_client(tenant_id) as client:
        result = await client.execute_tool(
            "bulk_link_products",
            {"matches": matches_payload, "mode": "exact"},  # exact → auto-linked, no review
            target_project="traverse",
        )

    return {"saved": result.get("linked", 0), "errors": result.get("errors", 0)}


async def execute_router_rlm_match(
    tenant_id: str,
    url_leftovers_get: str,
    s3_key_leftovers: str,
    bucket_name: str,
    custom_prompt: str,
    dealer_code: str = "",
    target_brand: str = "",
) -> Dict[str, Any]:
    """Execute AI Deep Matching via Router's RLM LangGraph agent.

    1. Fetch leftovers from S3 presigned URL
    2. Call Router.execute_agent("matcher") — Router runs LangGraph internally
    3. Router's graph calls Commerce tools via BiDi for saving results
    """
    import httpx

    logger.info("[Matcher] execute_router_rlm_match | tenant=%s", tenant_id)

    # 1. Fetch leftovers from S3
    leftovers = []
    if url_leftovers_get:
        try:
            async with httpx.AsyncClient() as http:
                resp = await http.get(url_leftovers_get, timeout=60.0)
                resp.raise_for_status()
                leftovers = resp.json()
        except Exception as e:
            logger.warning(
                "Failed to fetch leftovers from S3 (URL might be expired). Will use BiDi fallback. Error: %s", e
            )
            leftovers = []

    if not leftovers:
        logger.info("No leftovers fetched from S3. Router will try to load data via BiDi fallback.")

    logger.info("[Matcher] RLM deep match for %d items", len(leftovers))

    # 2. Call Router to run the commerce graph with matcher intent
    try:
        async with _get_router_client(tenant_id) as client:
            result = await client.execute_agent(
                "rlm_bulk_matcher",
                {
                    "tenant_id": tenant_id,
                    "supplier_products": leftovers,
                    "custom_prompt": custom_prompt,
                    "dealer_code": dealer_code,
                    "target_brand": target_brand,
                },
                tenant_id=tenant_id,
            )
        return {
            "rlm_processed": len(leftovers),
            "rlm_stats": result.get("match_stats", {}),
        }
    except Exception as e:
        logger.exception("Router RLM graph failed")
        return {"error": str(e)}
