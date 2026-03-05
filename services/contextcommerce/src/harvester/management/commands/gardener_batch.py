"""
Trigger Gardener v2 Agent via Batch API from CLI.
"""

from __future__ import annotations

import asyncio
import logging

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Trigger Gardener v2 Batch Normalization (via Router gRPC and OpenAI Batch API)"

    def add_arguments(self, parser):
        parser.add_argument("--brand", type=str, help="Brand name for export")
        parser.add_argument("--source", choices=["dealer", "oscar"], default="dealer")
        parser.add_argument("--export", action="store_true", help="Export products to Batch API (returns Batch Job ID)")
        parser.add_argument("--status", type=str, help="Check status of a given Batch Job ID")
        parser.add_argument(
            "--import", dest="import_batch", type=str, help="Import results of a completed Batch Job ID"
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Clear previous normalization marks to force a clean re-run before export",
        )

    def handle(self, *args, **options):
        brand = options["brand"]
        source = options["source"]
        do_export = options["export"]
        status_id = options["status"]
        import_id = options["import_batch"]
        clear = options["clear"]

        if clear and not do_export:
            self.stdout.write(self.style.ERROR("--clear can only be used with --export"))
            return

        if sum([bool(do_export), bool(status_id), bool(import_id)]) != 1:
            self.stdout.write(self.style.ERROR("Must provide exactly one of --export, --status, or --import"))
            return

        from contextcore.sdk import RouterClient
        from contextcore.tokens import mint_service_token
        from django.conf import settings

        async def _run():
            tenant_id = getattr(settings, "CU_TENANT_ID", "traverse")
            token = mint_service_token(
                token_id="commerce-gardener-batch-cli",
                permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                allowed_tenants=(tenant_id,),
                ttl_s=3600,
            )

            payload = {
                "source": source,
                "only_new": True,
            }

            if do_export:
                if not brand:
                    self.stdout.write(self.style.ERROR("Must provide --brand for --export"))
                    return

                if clear:

                    def _do_clear():
                        self.stdout.write(self.style.WARNING(f"Clearing old gardener marks for {brand} ({source})..."))
                        if source == "dealer":
                            from src.harvester.models import DealerProduct

                            dps = DealerProduct.objects.filter(
                                brand__name__iexact=brand, enrichment__gardener__version="2.0"
                            )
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
                            ops = Product.objects.filter(
                                brand__name__iexact=brand, normalized_data__gardener_version="2.0"
                            )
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

                    from asgiref.sync import sync_to_async

                    await sync_to_async(_do_clear)()

                self.stdout.write(self.style.WARNING(f"Submitting batch job for {brand} ({source})..."))
                payload["brand"] = brand
                payload["execution_mode"] = "batch_submit"
                payload["batch_size"] = 50000  # huge batch to get everything

            elif status_id:
                self.stdout.write(f"Checking status for Job ID: {status_id}...")
                payload["execution_mode"] = "batch_status"
                payload["batch_job_id"] = status_id

            elif import_id:
                self.stdout.write(self.style.WARNING(f"Importing batch results for Job ID: {import_id} ({source})..."))
                payload["execution_mode"] = "batch_import"
                payload["batch_job_id"] = import_id

            async with RouterClient(token=token) as client:
                res = await client.execute_agent(
                    graph_name="gardener",
                    payload=payload,
                    tenant_id=tenant_id,
                )

                # Format output nicely for console
                stats = res.get("stats", {})
                batch_info = res.get("batch_info", {})
                errors = res.get("errors", [])

                if errors:
                    for err in errors:
                        self.stdout.write(self.style.ERROR(f"Error: {err}"))

                if do_export:
                    job_id = batch_info.get("job_id")
                    if job_id:
                        self.stdout.write(
                            self.style.SUCCESS(f"\nBatch Job Successfully Created!\n[BATCH_JOB_ID: {job_id}]\n")
                        )
                        self.stdout.write(f"Check status with: python manage.py gardener_batch --status {job_id}")
                        self.stdout.write(
                            f"Import later with: python manage.py gardener_batch --source {source} --import {job_id}"
                        )
                    else:
                        self.stdout.write(self.style.WARNING(f"No Batch ID generated. Response: {res}"))

                elif status_id:
                    self.stdout.write(self.style.SUCCESS("\nBatch Job Information:"))
                    self.stdout.write(f"  ID: {batch_info.get('id')}")
                    self.stdout.write(f"  Status: {batch_info.get('status')}")
                    counts = batch_info.get("request_counts", {})
                    if counts:
                        self.stdout.write(
                            f"  Progress: Completed={counts.get('completed', 0)}, Failed={counts.get('failed', 0)}, Total={counts.get('total', 0)}"
                        )

                elif import_id:
                    self.stdout.write(self.style.SUCCESS("\nImport Complete!"))
                    self.stdout.write(f"Stats: {stats}")
                    if batch_info.get("imported"):
                        self.stdout.write(
                            self.style.SUCCESS(
                                f"Successfully processed {batch_info.get('imported')} products from the batch results."
                            )
                        )

        asyncio.run(_run())
