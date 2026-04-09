import json as json_mod

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from cu.commerce.harvester.models import DealerProduct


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
        dealer_products = [
            {
                "id": p["id"],
                "name": p["name"],
                "brand": p.get("brand__name", ""),
                "category_raw": p.get("category_raw", ""),
                "category_slug": p.get("category_slug", ""),
                "characteristics": p.get("characteristics", {}),
            }
            for p in products
        ]

    except json_mod.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    from cu.commerce.pim.router_dispatch import dispatch_graph_async, get_or_mint_token

    token, tenant_id = get_or_mint_token(request, token_id="commerce-enricher")

    model_key = getattr(settings, "CU_ROUTER_GARDENER_MODEL", "gpt-4o-mini")
    perplexity_model = getattr(settings, "CU_ROUTER_PERPLEXITY_MODEL", "sonar")
    reasoning = getattr(settings, "CU_ROUTER_GARDENER_MODEL_REASONING", "none")

    dispatch_graph_async(
        token=token,
        graph_name="commerce_product_enricher",
        payload={
            "dealer_products": dealer_products,
            "model_key": model_key,
            "perplexity_model": perplexity_model,
            "reasoning_effort": reasoning,
        },
        tenant_id=tenant_id,
    )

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
    Endpoint to generate product description via LLM (Product Writer graph).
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

        from cu.commerce.pim.router_dispatch import get_or_mint_token

        token, _tenant_id = get_or_mint_token(request, token_id="commerce-writer")

        import asyncio

        from cu.core.sdk import RouterClient

        def _execute_sync():
            async def _run():
                async with RouterClient(token=token) as client:
                    model_key = getattr(settings, "CU_ROUTER_GENERATION_MODEL", "openai/gpt-4o-mini")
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
