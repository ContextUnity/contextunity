"""
MCP Tools — Supplier / Dealer Products (harvester).

Search, inspect, and manage DealerProducts (supplier inventory).

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info


def register(mcp):
    """Register all supplier tools on the given FastMCP server."""

    @mcp.tool(tags={"suppliers", "query"})
    async def search_dealer_products(
        query: str = "",
        dealer: str = "",
        sku: str = "",
        ean: str = "",
        status: str = "",
        matching_status: str = "",
        linked: bool | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """Search supplier (dealer) products with filters.

        Args:
            query: Free-text search in product name (case-insensitive).
            dealer: Filter by dealer code (e.g. 'vysota', 'abris').
            sku: Filter by SKU (exact or contains).
            ean: Filter by EAN barcode (exact).
            status: Filter by product status: raw, enriching, enriched, matched, etc.
            matching_status: Filter by matching status: pending, matched, manual, new_product, conflict, skipped.
            linked: If True, only linked to Oscar; if False, only unlinked.
            limit: Max results (default 25, max 100).
            offset: Pagination offset.

        Returns:
            dict with 'total', 'products' list, 'limit', 'offset'.
        """

        def _search():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.select_related("dealer", "brand")

            if query:
                qs = qs.filter(name__icontains=query)
            if dealer:
                qs = qs.filter(dealer__code=dealer)
            if sku:
                qs = qs.filter(sku__icontains=sku)
            if ean:
                qs = qs.filter(ean=ean)
            if status:
                qs = qs.filter(status=status)
            if matching_status:
                qs = qs.filter(matching_status=matching_status)

            if linked is True:
                qs = qs.filter(canonical_product__isnull=False)
            elif linked is False:
                qs = qs.filter(canonical_product__isnull=True)

            total = qs.count()
            _limit = min(limit, 100)
            products = list(qs.order_by("-updated_at")[offset : offset + _limit])

            results = []
            for dp in products:
                results.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "category": dp.category,
                        "brand": dp.brand.name if dp.brand else "",
                        "price_retail": (float(dp.price_retail_uah) if dp.price_retail_uah else None),
                        "price_sale": (float(dp.price_sale_uah) if dp.price_sale_uah else None),
                        "quantity": dp.quantity,
                        "status": dp.status,
                        "matching_status": dp.matching_status,
                        "canonical_product_id": dp.canonical_product_id,
                        "url": dp.url or "",
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        result = await sync_to_async(_search)()
        await log_info(f"Found {result['total']} dealer products (returning {len(result['products'])})")
        return result

    @mcp.tool(tags={"suppliers", "query"})
    async def get_dealer_product(dealer_product_id: int) -> dict:
        """Get full details of a supplier (dealer) product.

        Args:
            dealer_product_id: DealerProduct ID.

        Returns:
            Full dealer product detail including enrichment status, params, images,
            and linked Oscar product info.
        """

        def _get():
            from django.apps import apps

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")

            try:
                dp = DealerProduct.objects.select_related("dealer", "brand", "wiki_brand").get(pk=dealer_product_id)
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            linked_product = None
            if dp.canonical_product_id:
                try:
                    cp = Product.objects.only("id", "title", "upc", "structure").get(pk=dp.canonical_product_id)
                    linked_product = {
                        "id": cp.id,
                        "title": cp.title,
                        "upc": cp.upc or "",
                        "structure": cp.structure,
                    }
                except Product.DoesNotExist:
                    pass

            return {
                "id": dp.id,
                "dealer": dp.dealer.name,
                "dealer_code": dp.dealer.code,
                "sku": dp.sku or "",
                "ean": dp.ean or "",
                "name": dp.name,
                "category": dp.category,
                "normalized_category": dp.normalized_category,
                "brand": dp.brand.name if dp.brand else "",
                "wiki_brand": dp.wiki_brand.name if dp.wiki_brand else "",
                "product_type": dp.product_type,
                "model_name": dp.model_name,
                "variant": dp.variant,
                "description": dp.description[:500] if dp.description else "",
                "url": dp.url or "",
                "price_retail": (float(dp.price_retail_uah) if dp.price_retail_uah else None),
                "price_sale": (float(dp.price_sale_uah) if dp.price_sale_uah else None),
                "quantity": dp.quantity,
                "normalized_size": dp.normalized_size,
                "normalized_color": dp.normalized_color,
                "status": dp.status,
                "matching_status": dp.matching_status,
                "matching_confidence": dp.matching_confidence,
                "matching_notes": dp.matching_notes,
                "canonical_product": linked_product,
                "images": dp.images[:10] if dp.images else [],
                "params": dp.params if dp.params else {},
                "enrichment": dp.enrichment if dp.enrichment else {},
                "updated_at": (dp.updated_at.isoformat() if dp.updated_at else None),
            }

        return await sync_to_async(_get)()

    @mcp.tool(tags={"suppliers", "query"})
    async def list_dealers() -> list[dict]:
        """List all configured suppliers/dealers.

        Returns:
            List of dealers with product counts and matching stats.
        """

        def _list():
            from django.db.models import Count, Q

            from src.harvester.models import Dealer

            dealers = Dealer.objects.annotate(
                total_products=Count("products"),
                linked_products=Count(
                    "products",
                    filter=Q(products__canonical_product__isnull=False),
                ),
            ).order_by("name")

            return [
                {
                    "id": d.id,
                    "code": d.code,
                    "name": d.name,
                    "total_products": d.total_products,
                    "linked_products": d.linked_products,
                    "unlinked_products": d.total_products - d.linked_products,
                    "link_rate": (round(d.linked_products / d.total_products * 100, 1) if d.total_products > 0 else 0),
                }
                for d in dealers
            ]

        return await sync_to_async(_list)()

    @mcp.tool(tags={"suppliers", "query"})
    async def list_unmatched_products(
        dealer: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """List supplier products that are NOT linked to any Oscar product.

        Useful for finding products to match or create new Oscar products for.

        Args:
            dealer: Filter by dealer code (e.g. 'vysota').
            limit: Max results (default 25, max 100).
            offset: Pagination offset.

        Returns:
            dict with 'total' and 'products' list.
        """

        def _list():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.filter(canonical_product__isnull=True).select_related("dealer", "brand")

            if dealer:
                qs = qs.filter(dealer__code=dealer)

            qs = qs.order_by("-quantity", "-updated_at")
            total = qs.count()
            _limit = min(limit, 100)

            results = []
            for dp in qs[offset : offset + _limit]:
                results.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category,
                        "price_retail": (float(dp.price_retail_uah) if dp.price_retail_uah else None),
                        "quantity": dp.quantity,
                        "matching_status": dp.matching_status,
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        return await sync_to_async(_list)()

    @mcp.tool(tags={"suppliers", "export"})
    async def export_unmatched_products(
        dealer: str = "",
        brand: str = "",
        limit: int = 50000,
        force_not_matched: bool = False,
    ) -> dict:
        """Export a large batch of unmatched supplier products for RLM matching.

        Bypasses the 100-item limit of list_unmatched_products and includes
        full descriptions and params required for high-accuracy AI matching.

        Args:
            dealer: Filter by dealer code.
            brand: Filter by brand name.
            limit: Max results (default 50000).
            force_not_matched: If True, include not_matched products regardless of skip logic.

        Returns:
            dict with 'total_exported' and 'products' list.
        """

        def _export():
            from django.apps import apps
            from django.db.models import Max

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")

            qs = (
                DealerProduct.objects.filter(
                    canonical_product__isnull=True,
                )
                .exclude(
                    matching_status="pending_review",
                )
                .select_related("dealer", "brand")
            )

            if dealer:
                qs = qs.filter(dealer__code=dealer)
            if brand:
                qs = qs.filter(brand__name__iexact=brand)

            # Decide whether to skip not_matched products
            # Skip ONLY if BOTH sides unchanged AND force_not_matched is False
            skip_not_matched = False
            if brand and not force_not_matched:
                latest_oscar_date = Product.objects.filter(brand__name__iexact=brand).aggregate(
                    max_date=Max("date_updated")
                )["max_date"]

                has_pending_suppliers = qs.filter(matching_status="pending").exists()

                if latest_oscar_date and not has_pending_suppliers:
                    oldest_not_matched = qs.filter(matching_status="not_matched").aggregate(oldest=Max("updated_at"))[
                        "oldest"
                    ]
                    if oldest_not_matched and oldest_not_matched >= latest_oscar_date:
                        skip_not_matched = True

            qs = qs.order_by("-updated_at")[:limit]

            results = []
            for dp in qs:
                if skip_not_matched and dp.matching_status == "not_matched":
                    continue

                results.append(
                    {
                        "id": dp.id,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category,
                        "normalized_category": getattr(dp, "normalized_category", ""),
                        "description": dp.description or "",
                        "params": dp.params or {},
                        "price_retail_uah": float(dp.price_retail_uah) if dp.price_retail_uah else None,
                    }
                )

            return {"total_exported": len(results), "products": results}

        return await sync_to_async(_export)()

    @mcp.tool(tags={"suppliers", "export"})
    async def export_catalogs_as_parquet(
        dealer: str = "",
        brand: str = "",
        force_not_matched: bool = False,
    ) -> dict:
        """Export both the Canonical Catalog and Unmatched Dealer products to S3 as Parquet files.

        Generates highly compressed `.parquet` files for both unmatched supplier items
        and the canonical site catalog, returning Presigned URLs to bypass Temporal limits.

        Args:
            dealer: Optional dealer code to filter unmatched items.
            brand: Optional brand name to filter unmatched items.

        Returns:
            dict with 'unmatched_url', 'canonical_url', 'leftovers_put_url', 'leftovers_get_url', and row counts.
        """

        def _export_to_parquet():
            import io
            import uuid

            import boto3
            import pandas as pd
            from botocore.config import Config
            from django.apps import apps
            from django.conf import settings

            from src.harvester.models import DealerProduct
            from src.mcp.tools.utils import log_info_sync

            Product = apps.get_model("catalogue", "Product")

            log_info_sync(f"Exporting catalogs to Parquet to S3 (dealer={dealer}, brand={brand})")

            # Initialize S3 client for R2 / AWS
            endpoint = getattr(settings, "AWS_S3_ENDPOINT_URL", getattr(settings, "S3_API_URL", None))
            bucket_name = getattr(settings, "AWS_STORAGE_BUCKET_NAME", "contextunity")

            s3_client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=getattr(settings, "AWS_S3_ACCESS_KEY_ID", ""),
                aws_secret_access_key=getattr(settings, "AWS_S3_SECRET_ACCESS_KEY", ""),
                region_name=getattr(settings, "AWS_S3_REGION_NAME", "auto"),
                config=Config(signature_version="s3v4"),
            )

            # 1. Unmatched Dealer Products
            from django.db.models import Max

            qs_unmatched = (
                DealerProduct.objects.filter(
                    canonical_product__isnull=True,
                )
                .exclude(
                    matching_status="pending_review",
                )
                .select_related("dealer", "brand")
            )

            if dealer:
                qs_unmatched = qs_unmatched.filter(dealer__code=dealer)
            if brand:
                qs_unmatched = qs_unmatched.filter(brand__name__iexact=brand)

            # Same bidirectional skip logic as export_unmatched_products
            skip_not_matched = False
            if brand and not force_not_matched:
                latest_oscar_date = Product.objects.filter(brand__name__iexact=brand).aggregate(
                    max_date=Max("date_updated")
                )["max_date"]
                has_pending = qs_unmatched.filter(matching_status="pending").exists()
                if latest_oscar_date and not has_pending:
                    oldest_nm = qs_unmatched.filter(matching_status="not_matched").aggregate(oldest=Max("updated_at"))[
                        "oldest"
                    ]
                    if oldest_nm and oldest_nm >= latest_oscar_date:
                        skip_not_matched = True

            unmatched_data = []
            for dp in qs_unmatched:
                if skip_not_matched and dp.matching_status == "not_matched":
                    continue

                unmatched_data.append(
                    {
                        "id": dp.id,
                        "supplier_id": str(dp.id),
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category,
                    }
                )

            df_unmatched = pd.DataFrame(unmatched_data)
            b1 = io.BytesIO()
            if not df_unmatched.empty:
                df_unmatched.to_parquet(b1, index=False)
            else:
                pd.DataFrame(
                    columns=["id", "supplier_id", "dealer_code", "sku", "ean", "name", "brand", "category"]
                ).to_parquet(b1, index=False)
            b1.seek(0)

            # 2. Canonical Site Catalog (exclude parent products — only standalone + child)
            qs_canonical = Product.objects.exclude(structure="parent")
            canonical_data = []
            for p in qs_canonical:
                canonical_data.append(
                    {
                        "id": p.id,
                        "site_id": str(p.id),
                        "upc": p.upc or "",
                        "title": p.title or "",
                    }
                )

            df_canonical = pd.DataFrame(canonical_data)
            b2 = io.BytesIO()
            if not df_canonical.empty:
                df_canonical.to_parquet(b2, index=False)
            else:
                pd.DataFrame(columns=["id", "site_id", "upc", "title"]).to_parquet(b2, index=False)
            b2.seek(0)

            # 3. Generate Keys and Upload to S3
            run_uuid = str(uuid.uuid4())
            s3_key_unmatched = f"matcher/unmatched_{run_uuid}.parquet"
            s3_key_canonical = f"matcher/canonical_{run_uuid}.parquet"
            s3_key_leftovers = f"matcher/leftovers_{run_uuid}.json"

            s3_client.put_object(Bucket=bucket_name, Key=s3_key_unmatched, Body=b1)
            s3_client.put_object(Bucket=bucket_name, Key=s3_key_canonical, Body=b2)

            # 4. Generate Secure Presigned URLs
            url_unmatched = s3_client.generate_presigned_url(
                "get_object", Params={"Bucket": bucket_name, "Key": s3_key_unmatched}, ExpiresIn=3600
            )
            url_canonical = s3_client.generate_presigned_url(
                "get_object", Params={"Bucket": bucket_name, "Key": s3_key_canonical}, ExpiresIn=3600
            )
            url_leftovers_put = s3_client.generate_presigned_url(
                "put_object",
                Params={"Bucket": bucket_name, "Key": s3_key_leftovers, "ContentType": "application/json"},
                ExpiresIn=3600,
            )
            url_leftovers_get = s3_client.generate_presigned_url(
                "get_object", Params={"Bucket": bucket_name, "Key": s3_key_leftovers}, ExpiresIn=3600
            )

            return {
                "unmatched_url": url_unmatched,
                "canonical_url": url_canonical,
                "leftovers_put_url": url_leftovers_put,
                "leftovers_get_url": url_leftovers_get,
                "s3_key_leftovers": s3_key_leftovers,
                "bucket_name": bucket_name,
                "unmatched_count": len(df_unmatched),
                "canonical_count": len(df_canonical),
            }

        return await sync_to_async(_export_to_parquet)()
