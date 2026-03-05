"""
Trigger Gardener v2 Agent for all brands and both sources concurrently.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Trigger Gardener v2 Normalization for ALL brands (dealer & oscar) concurrently"

    def add_arguments(self, parser) -> None:
        parser.add_argument("--batch", type=int, default=50, help="Batch size per LLM call")
        parser.add_argument("--concurrency", type=int, default=10, help="Brands to process per burst")
        parser.add_argument("--limit", type=int, help="Limit number of brands processed (for testing)")

    def handle(self, *args: Any, **options: Any) -> None:
        batch = options["batch"]
        concurrency = options["concurrency"]
        limit = options["limit"]

        from django.apps import apps
        from src.harvester.models import DealerProduct

        from contextcore.sdk import RouterClient
        from contextcore.tokens import mint_service_token

        def log_msg(msg: str, is_error: bool = False) -> None:
            formatted = self.style.ERROR(msg) if is_error else msg
            self.stdout.write(formatted)
            with open("gardener_all.log", "a", encoding="utf-8") as f:
                f.write(f"{msg}\n")

        async def _run() -> None:
            tenant_id = getattr(settings, "CU_TENANT_ID", "traverse")
            token = mint_service_token(
                token_id="commerce-gardener-all",
                permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                allowed_tenants=(tenant_id,),
                ttl_s=3600,
            )

            Product = apps.get_model("catalogue", "Product")

            def get_brands() -> tuple[list[str], list[str]]:
                # Fetch all distinct brands from DealerProduct
                db = list(
                    DealerProduct.objects.filter(brand__isnull=False)
                    .exclude(enrichment__contains={"gardener": {"version": "2.0"}})
                    .order_by("brand__name")
                    .values_list("brand__name", flat=True)
                    .distinct()
                )
                # Fetch all distinct brands from Oscar Product
                ob = list(
                    Product.objects.filter(brand__isnull=False)
                    .exclude(normalized_data__contains={"gardener_version": "2.0"})
                    .order_by("brand__name")
                    .values_list("brand__name", flat=True)
                    .distinct()
                )
                return db, ob

            dealer_brands, oscar_brands = await sync_to_async(get_brands)()

            if limit:
                dealer_brands = dealer_brands[:limit]
                oscar_brands = oscar_brands[:limit]

            log_msg(f"Found {len(dealer_brands)} dealer brands and {len(oscar_brands)} oscar brands requiring normalization.")

            async def _run_one(brand: str, source: str) -> None:
                log_msg(f"[{source}] Starting {brand}...")
                try:
                    async with RouterClient(token=token) as client:
                        res = await client.execute_agent(
                            graph_name="gardener",
                            payload={
                                "brand": brand,
                                "source": source,
                                "only_new": True,
                                "batch_size": batch,
                            },
                            tenant_id=tenant_id,
                        )
                    stats = res.get("stats", {})
                    total = stats.get("total", 0)
                    written = stats.get("normalized", 0)
                    log_msg(f"[{source}] Complete {brand}! Found: {total}, Normalized: {written}")
                except Exception as e:
                    log_msg(f"[{source}] Failed {brand}: {e}", is_error=True)
                    logger.exception("Gardener failed for %s (%s)", brand, source)

            async def _process_in_chunks(brands: list[str], source: str):
                valid_brands = [b for b in brands if b]
                log_msg(f"Executing {len(valid_brands)} {source.upper()} tasks in bursts of {concurrency}...")
                
                for i in range(0, len(valid_brands), concurrency):
                    chunk = valid_brands[i:i + concurrency]
                    log_msg(f"[{source.upper()}] Executing chunk {i // concurrency + 1} ({len(chunk)} brands)...")
                    tasks = [_run_one(b, source) for b in chunk]
                    await asyncio.gather(*tasks)
                    
                    if i + concurrency < len(valid_brands):
                        log_msg(f"Sleeping 10 seconds before next burst...")
                        await asyncio.sleep(10)
                        
                log_msg(f"{source.upper()} loop complete.")

            # Run sequentially: Oscar first (examples), then Dealer
            await _process_in_chunks(oscar_brands, "oscar")
            await _process_in_chunks(dealer_brands, "dealer")
            
            log_msg("All tasks complete!")

        asyncio.run(_run())
