import json as json_mod
import threading

from contextcore.token_utils import extract_token_from_http_request
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from src.harvester.models import DealerProduct


@csrf_exempt
def products_enrich_api(request):
    """
    Trigger the Enricher graph to process selected DealerProduct IDs.
    Runs in background via ExecuteAgent and updates products asynchronously.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        data = json_mod.loads(request.body)
        ids = data.get("ids", [])
        if not ids:
            return JsonResponse({"error": "No product IDs provided"}, status=400)

        products = list(
            DealerProduct.objects.filter(id__in=ids).values(
                "id", "name", "brand__name", "category_raw", "category_slug", "characteristics"
            )
        )
        if not products:
            return JsonResponse({"error": "No matching products found"}, status=404)

        # Format the dealer products for the graph state
        dealer_products = []
        for p in products:
            dealer_products.append(
                {
                    "id": p["id"],
                    "name": p["name"],
                    "brand": p.get("brand__name", ""),
                    "category_raw": p.get("category_raw", ""),
                    "category_slug": p.get("category_slug", ""),
                    "characteristics": p.get("characteristics", {}),
                }
            )

    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Auth
    token = extract_token_from_http_request(request)
    if not token:
        from contextcore.tokens import mint_service_token

        tenant_id = getattr(settings, "CU_TENANT_ID", "traverse")
        token = mint_service_token(
            token_id="commerce-enricher-view",
            permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
            allowed_tenants=(tenant_id,),
            ttl_s=3600,
        )
    else:
        tenant_id = token.allowed_tenants[0] if token.allowed_tenants else "traverse"

    def _run_in_background():
        import asyncio

        from contextcore.sdk import RouterClient

        async def _execute_graph():
            async with RouterClient(token=token) as client:
                model_key = getattr(settings, "CONTEXTROUTER_GARDENER_MODEL", "gpt-4o-mini")
                perplexity_model = getattr(settings, "CONTEXTROUTER_PERPLEXITY_MODEL", "sonar")
                reasoning = getattr(settings, "CONTEXTROUTER_GARDENER_MODEL_REASONING", "none")

                resp = await client.execute_agent(
                    graph_name="commerce_product_enricher",
                    payload={
                        "dealer_products": dealer_products,
                        "model_key": model_key,
                        "perplexity_model": perplexity_model,
                        "reasoning_effort": reasoning,
                    },
                    tenant_id=tenant_id,
                )
                return resp

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_execute_graph())
        except Exception as exc:
            import logging

            logger = logging.getLogger(__name__)
            logger.error(f"Enricher background execution failed: {exc}")
        finally:
            loop.close()

    thread = threading.Thread(target=_run_in_background, daemon=True)
    thread.start()

    return JsonResponse(
        {
            "status": "accepted",
            "message": f"Enrichment started for {len(dealer_products)} products.",
            "count": len(dealer_products),
        }
    )


@csrf_exempt
def generate_descriptions_api(request):
    """
    Mock endpoint to generate product description from scratch via LLM.
    Expects JSON body { title, type, brand, model, extra }.
    Returns { uk: str, en: str }.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        data = json_mod.loads(request.body)
        title = data.get("title", "")
        ptype = data.get("type", "")
        brand = data.get("brand", "")
        model = data.get("model", "")
        extra = data.get("extra", "")

        token = extract_token_from_http_request(request)
        if not token:
            from contextcore.tokens import mint_service_token

            tenant_id = getattr(settings, "CU_TENANT_ID", "traverse")
            token = mint_service_token(
                token_id="commerce-enricher-view",
                permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                allowed_tenants=(tenant_id,),
                ttl_s=3600,
            )
        else:
            tenant_id = token.allowed_tenants[0] if token.allowed_tenants else "traverse"

        def _execute_sync():
            import asyncio

            from contextcore.sdk import RouterClient

            async def _run():
                async with RouterClient(token=token) as client:
                    model_key = getattr(settings, "CONTEXTROUTER_GENERATION_MODEL", "openai/gpt-4o-mini")
                    resp = await client.execute_agent(
                        graph_name="commerce_product_writer",
                        payload={
                            "title": title,
                            "product_type": ptype,
                            "brand": brand,
                            "model": model,
                            "extra": extra,
                            "model_key": model_key,
                        },
                    )
                    return resp

            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(_run())
            finally:
                loop.close()

        resp = _execute_sync()
        descriptions = resp.get("descriptions", {})

        return JsonResponse(
            {"ok": True, "descriptions": {"uk": descriptions.get("uk", ""), "en": descriptions.get("en", "")}}
        )
    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
