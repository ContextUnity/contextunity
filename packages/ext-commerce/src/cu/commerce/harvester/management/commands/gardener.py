"""
Trigger Gardener v2 Agent from CLI.
"""

from __future__ import annotations

import asyncio

from cu.core import get_context_unit_logger
from django.core.management.base import BaseCommand

logger = get_context_unit_logger(__name__)


class Command(BaseCommand):
    help = "Trigger Gardener v2 Normalization (via Router gRPC)"

    def add_arguments(self, parser):
        parser.add_argument("--brand", type=str, required=True)
        parser.add_argument("--source", choices=["dealer", "oscar"], default="dealer")
        parser.add_argument("--batch", type=int, default=50)
        parser.add_argument(
            "--clear", action="store_true", help="Clear previous normalization marks to force a clean re-run"
        )

    def handle(self, *args, **options):
        brand = options["brand"]
        source = options["source"]
        batch = options["batch"]
        clear = options["clear"]

        if clear:
            self.stdout.write(self.style.WARNING(f"Clearing old gardener marks for {brand}..."))

            if source == "dealer":
                from cu.commerce.harvester.models import DealerProduct

                dps = DealerProduct.objects.filter(brand__name__iexact=brand, enrichment__gardener__version="2.0")
                updated = []
                for dp in dps:
                    if "gardener" in dp.enrichment and "version" in dp.enrichment["gardener"]:
                        del dp.enrichment["gardener"]["version"]
                    updated.append(dp)
                if updated:
                    DealerProduct.objects.bulk_update(updated, ["enrichment"])
                    self.stdout.write(self.style.SUCCESS(f"Cleared {len(updated)} dealer products."))
            else:
                from django.apps import apps

                Product = apps.get_model("catalogue", "Product")
                ops = Product.objects.filter(brand__name__iexact=brand, normalized_data__gardener_version="2.0")
                updated = []
                for op in ops:
                    nd = op.normalized_data or {}
                    if "gardener_version" in nd:
                        del nd["gardener_version"]
                    op.normalized_data = nd
                    updated.append(op)
                if updated:
                    Product.objects.bulk_update(updated, ["normalized_data"])
                    self.stdout.write(self.style.SUCCESS(f"Cleared {len(updated)} oscar products."))

        from cu.core.sdk import RouterClient

        from cu.commerce.pim.router_dispatch import get_or_mint_token

        async def _run():
            token, tenant_id = get_or_mint_token(token_id="commerce-gardener-cli")
            self.stdout.write(f"Connecting to Router (Brand: {brand}, Source: {source}, Tenant: {tenant_id})...")

            async with RouterClient(token=token) as client:
                res = await client.execute_agent(
                    graph_name="gardener",
                    payload={
                        "brand": brand,
                        "source": source,
                        "only_new": True,  # automatically true since we cleared the badge
                        "force": clear,  # or pass clear if graph cares, but only_new is what prevents skipping
                        "batch_size": batch,
                    },
                    tenant_id=tenant_id,
                )
                self.stdout.write(self.style.SUCCESS(f"Complete! Results: {res}"))

        asyncio.run(_run())
