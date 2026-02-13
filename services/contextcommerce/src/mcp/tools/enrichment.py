"""
MCP Tools — Enrichment.

Trigger LLM enrichment, taxonomy classification, description generation.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info, safe_queryset


def register(mcp):
    """Register all enrichment tools on the given FastMCP server."""

    @mcp.tool(tags={"enrichment", "query"})
    async def get_enrichment_status(dealer_product_id: int) -> dict:
        """Get enrichment status for a supplier product.

        Shows which enrichment tasks have been run (taxonomy, NER, params, tech, KG)
        and their results.

        Args:
            dealer_product_id: DealerProduct ID.

        Returns:
            Enrichment status details per task.
        """

        def _get():
            from src.harvester.models import DealerProduct

            try:
                dp = DealerProduct.objects.get(pk=dealer_product_id)
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            return {
                "id": dp.id,
                "name": dp.name,
                "status": dp.status,
                "enrichment": dp.enrichment or {},
                "enrichment_trace_id": dp.enrichment_trace_id,
                "normalized_category": dp.normalized_category,
                "normalized_size": dp.normalized_size,
                "normalized_color": dp.normalized_color,
                "product_type": dp.product_type,
                "model_name": dp.model_name,
            }

        return await sync_to_async(_get)()

    @mcp.tool(tags={"enrichment", "query"})
    async def list_enrichment_queue(
        dealer: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """List supplier products that need enrichment (status=raw or enriching).

        Args:
            dealer: Filter by dealer code.
            limit: Max results.
            offset: Pagination offset.

        Returns:
            Products pending enrichment with basic info.
        """

        def _list():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.filter(
                status__in=["raw", "enriching"]
            ).select_related("dealer", "brand")

            if dealer:
                qs = qs.filter(dealer__code=dealer)

            total = qs.count()
            _limit = min(limit, 100)

            results = []
            for dp in qs.order_by("-updated_at")[offset : offset + _limit]:
                results.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "status": dp.status,
                        "enrichment": dp.enrichment or {},
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        return await sync_to_async(_list)()

    @mcp.tool(tags={"enrichment", "mutate"})
    async def enrich_product_description(
        product_id: int,
        language: str = "",
        style: str = "professional",
    ) -> dict:
        """Generate a product description using LLM via ContextRouter.

        Args:
            product_id: Oscar Product ID.
            language: Target language code (uk, en, etc.).
            style: Writing style: 'professional', 'casual', 'seo'.

        Returns:
            Generated description text and metadata.
        """
        if not language:
            from src.core.translations import get_primary_language

            language = get_primary_language()
        if style not in ("professional", "casual", "seo"):
            raise ToolError(
                f"Invalid style '{style}'. Must be 'professional', 'casual', or 'seo'."
            )

        def _get_product_context():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")

            try:
                p = safe_queryset(Product.objects).get(pk=product_id)
            except Product.DoesNotExist:
                raise ToolError(f"Product {product_id} not found")

            categories = list(p.categories.values_list("name", flat=True))
            attrs = {}
            for av in p.attribute_values.select_related("attribute").all():
                attrs[av.attribute.name] = str(av.value)

            return {
                "title": p.title,
                "categories": categories,
                "attributes": attrs,
                "existing_description": (p.description[:500] if p.description else ""),
            }

        product_context = await sync_to_async(_get_product_context)()
        await log_info(
            f"Generating {style} description for: {product_context['title']}"
        )

        # Try to call ContextRouter for description generation
        import requests
        from django.conf import settings

        router_url = getattr(settings, "CONTEXT_ROUTER_URL", "")
        if not router_url:
            return {
                "error": "CONTEXT_ROUTER_URL not configured",
                "product_context": product_context,
                "hint": (
                    "Set CONTEXT_ROUTER_URL in .env to enable LLM enrichment. "
                    "Meanwhile, you can generate the description yourself using "
                    "the product_context above."
                ),
            }

        try:
            response = requests.post(
                f"{router_url}/v1/generate",
                json={
                    "prompt": (
                        f"Generate a {style} product description "
                        f"in {language} for:\n"
                        f"Product: {product_context['title']}\n"
                        f"Categories: "
                        f"{', '.join(product_context['categories'])}\n"
                        f"Attributes: {product_context['attributes']}\n\n"
                        f"Requirements:\n"
                        f"- Language: {language}\n"
                        f"- Style: {style}\n"
                        f"- 2-3 paragraphs\n"
                        f"- Highlight key features and benefits\n"
                        f"- Include relevant technical specs"
                    ),
                    "model_key": getattr(settings, "CONTEXT_ROUTER_MODEL", None),
                },
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()

            return {
                "product_id": product_id,
                "title": product_context["title"],
                "language": language,
                "generated_description": result.get("text", result.get("content", "")),
                "hint": (
                    "Use update_product() to save this description to the product."
                ),
            }
        except requests.RequestException as e:
            return {
                "error": f"ContextRouter request failed: {e!s}",
                "product_context": product_context,
                "hint": (
                    "You can generate the description yourself using "
                    "the product_context above."
                ),
            }

    @mcp.tool(tags={"enrichment", "query"})
    async def get_taxonomy_tree(max_depth: int = 3) -> list[dict]:
        """Get the product taxonomy tree (categories hierarchy).

        Args:
            max_depth: Maximum nesting depth to return.

        Returns:
            Flat list of category nodes with path, depth, and product counts.
        """

        def _tree():
            from django.apps import apps
            from django.db.models import Count

            Category = apps.get_model("catalogue", "Category")

            cats = (
                Category.objects.filter(depth__lte=max_depth)
                .annotate(product_count=Count("product"))
                .order_by("path")
            )

            return [
                {
                    "id": c.id,
                    "name": c.name,
                    "full_name": getattr(c, "full_name", c.name),
                    "slug": c.slug,
                    "depth": c.depth,
                    "product_count": c.product_count,
                }
                for c in cats
            ]

        return await sync_to_async(_tree)()
