import json
import os
import tempfile

from asgiref.sync import async_to_sync
from django.http import JsonResponse
from rest_framework.decorators import api_view


@api_view(["POST"])
def run_stage_api(request):
    """
    Run specific stages of the matcher pipeline manually for debugging.
    State is persisted in the system temp directory (matcher_state.json).
    """
    try:
        body = request.data
        stage = body.get("stage")
        tenant_id = body.get("tenant_id", "traverse")
        dealer_code = body.get("dealer_code", "")
        target_brand = body.get("target_brand", "")
        search_query = body.get("search_query", "")
        force_not_matched = body.get("force_not_matched", False)

        state_file = os.path.join(tempfile.gettempdir(), "matcher_state.json")

        def _load_state():
            if os.path.exists(state_file):
                try:
                    with open(state_file, "r") as f:
                        return json.load(f)
                except Exception:
                    pass
            return {}

        def _save_state(state):
            with open(state_file, "w") as f:
                json.dump(state, f)

        state = _load_state()

        async def _run_stage():
            # Bypass StreamExecutor/Router requirement for local debugging
            from src.mcp.tools import registry
            from src.modules.matcher.activities import execute_duckdb_match

            tools = registry.tools

            heuristic_semantic_match = tools.get("heuristic_semantic_match")
            export_catalogs_as_parquet = tools.get("export_catalogs_as_parquet")
            bulk_link_products = tools.get("bulk_link_products")

            if stage == "heuristic":
                if not heuristic_semantic_match:
                    return {"error": "heuristic_semantic_match tool not found in registry"}
                res = await heuristic_semantic_match(
                    tenant_id=tenant_id, dealer=dealer_code, brand=target_brand, search_query=search_query
                )
                return res

            elif stage == "export":
                if not export_catalogs_as_parquet:
                    return {"error": "export_catalogs_as_parquet tool not found in registry"}
                res = await export_catalogs_as_parquet(
                    dealer=dealer_code, brand=target_brand, force_not_matched=force_not_matched
                )
                state.update(res)
                _save_state(state)
                return res

            elif stage == "duckdb":
                if "unmatched_url" not in state:
                    return {"error": "No unmatched_url in state. Run 'export' stage first."}
                res = await execute_duckdb_match(
                    tenant_id, state["unmatched_url"], state["canonical_url"], state["leftovers_put_url"]
                )
                filtered_res = {k: v for k, v in res.items() if k != "duckdb_matches"}
                state["duckdb_matches"] = res.get("duckdb_matches", [])
                _save_state(state)
                return filtered_res

            elif stage == "save":
                if "duckdb_matches" not in state:
                    return {"error": "No duckdb_matches in state. Run 'duckdb' stage first."}

                matches = state["duckdb_matches"]
                if not matches:
                    return {"saved": 0}

                matches_payload = [
                    {
                        "dealer_product_id": m.get("supplier_id"),
                        "oscar_product_id": m.get("site_id"),
                        "confidence": 1.0,
                        "notes": "DuckDB exact match (EAN/barcode)",
                    }
                    for m in matches
                ]
                if not bulk_link_products:
                    return {"error": "bulk_link_products tool not found in registry"}
                result = await bulk_link_products(matches=matches_payload, mode="exact")
                return result

            elif stage == "normalize":
                # Trigger Gardener normalization via RouterClient (per-brand)
                from contextcore.sdk import RouterClient
                from contextcore.tokens import mint_service_token

                token = mint_service_token(
                    token_id="commerce-matcher-normalize",
                    permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                    allowed_tenants=(tenant_id,),
                    ttl_s=600,
                )

                async def _normalize_brand(brand_name):
                    async with RouterClient(token=token) as client:
                        resp = await client.execute_agent(
                            graph_name="gardener",
                            payload={
                                "brand": brand_name,
                                "source": "dealer",
                                "only_new": True,
                                "force": False,
                                "batch_size": 50,
                            },
                        )
                    return resp if isinstance(resp, dict) else {"result": str(resp)}

                if target_brand:
                    # Single brand selected
                    return await _normalize_brand(target_brand)
                else:
                    # All brands — iterate per-brand
                    export_matcher_brands = tools.get("export_matcher_brands")
                    if not export_matcher_brands:
                        return {"error": "export_matcher_brands tool not found in registry"}
                    brands_data = await export_matcher_brands(dealer=dealer_code)
                    brands = [b["brand"] for b in brands_data.get("brands", [])]

                    total = len(brands)
                    done = 0
                    errors = []
                    for brand_name in brands:
                        try:
                            await _normalize_brand(brand_name)
                            done += 1
                        except Exception as exc:
                            errors.append(f"{brand_name}: {exc}")

                    result = {
                        "total_brands": total,
                        "normalized": done,
                        "errors": errors[:10] if errors else [],
                    }
                    return result

            elif stage == "rlm":
                # RLM runs via dispatch_workflow_api (fire-and-forget), not here
                return {"error": "Use /pim/matcher/api/dispatch/ for RLM matching"}

            else:
                return {"error": f"Unknown stage: {stage}"}

        result = async_to_sync(_run_stage)()

        if "error" in result:
            return JsonResponse({"status": "error", "message": result["error"]}, status=400)

        return JsonResponse(
            {
                "status": "ok",
                "message": f"Stage '{stage}' executed successfully.",
                "result": result,
            }
        )
    except Exception as e:
        import traceback

        traceback.print_exc()
        return JsonResponse({"status": "error", "message": f"Stage {stage} failed: {str(e)}"}, status=500)
