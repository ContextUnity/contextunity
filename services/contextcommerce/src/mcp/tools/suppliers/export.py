from __future__ import annotations

from asgiref.sync import sync_to_async


def register(mcp):
    """Register supplier export tools."""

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
                        "product_type": getattr(dp, "product_type", ""),
                        "model_name": getattr(dp, "model_name", ""),
                        "normalized_category": getattr(dp, "normalized_category", ""),
                        "normalized_color": getattr(dp, "normalized_color", ""),
                        "normalized_size": getattr(dp, "normalized_size", ""),
                        "gender": dp.enrichment.get("gardener", {}).get("gender", "") if dp.enrichment else "",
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
        and the canonical site catalog, returning Presigned URLs for downstream matching.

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
            from django.db.models import Max

            from src.harvester.models import DealerProduct
            from src.mcp.tools.utils import log_info_sync

            Product = apps.get_model("catalogue", "Product")

            log_info_sync(f"Exporting catalogs to Parquet to S3 (dealer={dealer}, brand={brand})")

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
                        "product_type": getattr(dp, "product_type", ""),
                        "model_name": getattr(dp, "model_name", ""),
                        "normalized_category": getattr(dp, "normalized_category", ""),
                        "normalized_color": getattr(dp, "normalized_color", ""),
                        "normalized_size": getattr(dp, "normalized_size", ""),
                        "gender": dp.enrichment.get("gardener", {}).get("gender", "") if dp.enrichment else "",
                    }
                )

            df_unmatched = pd.DataFrame(unmatched_data)
            b1 = io.BytesIO()
            if not df_unmatched.empty:
                df_unmatched.to_parquet(b1, index=False)
            else:
                pd.DataFrame(
                    columns=[
                        "id",
                        "supplier_id",
                        "dealer_code",
                        "sku",
                        "ean",
                        "name",
                        "brand",
                        "category",
                        "product_type",
                        "model_name",
                        "normalized_category",
                        "normalized_color",
                        "normalized_size",
                        "gender",
                    ]
                ).to_parquet(b1, index=False)
            b1.seek(0)

            # 2. Canonical Site Catalog
            qs_canonical = Product.objects.exclude(structure="parent")
            canonical_data = []
            for p in qs_canonical:
                nd = p.normalized_data or {}
                canonical_data.append(
                    {
                        "id": p.id,
                        "site_id": str(p.id),
                        "upc": p.upc or "",
                        "title": p.title or "",
                        "brand": p.brand.name if getattr(p, "brand", None) else "",
                        "product_type": nd.get("product_type", ""),
                        "model_name": nd.get("model_name", ""),
                        "normalized_category": nd.get("normalized_category", ""),
                        "normalized_color": nd.get("normalized_color", ""),
                        "normalized_size": nd.get("normalized_size", ""),
                        "gender": nd.get("gender", ""),
                    }
                )

            df_canonical = pd.DataFrame(canonical_data)
            b2 = io.BytesIO()
            if not df_canonical.empty:
                df_canonical.to_parquet(b2, index=False)
            else:
                pd.DataFrame(
                    columns=[
                        "id",
                        "site_id",
                        "upc",
                        "title",
                        "brand",
                        "product_type",
                        "model_name",
                        "normalized_category",
                        "normalized_color",
                        "normalized_size",
                        "gender",
                    ]
                ).to_parquet(b2, index=False)
            b2.seek(0)

            # 3. Upload to S3
            run_uuid = str(uuid.uuid4())
            s3_key_unmatched = f"matcher/unmatched_{run_uuid}.parquet"
            s3_key_canonical = f"matcher/canonical_{run_uuid}.parquet"
            s3_key_leftovers = f"matcher/leftovers_{run_uuid}.json"

            s3_client.put_object(Bucket=bucket_name, Key=s3_key_unmatched, Body=b1)
            s3_client.put_object(Bucket=bucket_name, Key=s3_key_canonical, Body=b2)

            # 4. Generate Presigned URLs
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
