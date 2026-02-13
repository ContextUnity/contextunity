"""
Django management command for running harvester.

Usage:
    python manage.py harvest --supplier abris
    python manage.py harvest --all
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

from django.core.management.base import BaseCommand
from asgiref.sync import sync_to_async

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run harvester for suppliers"

    def add_arguments(self, parser):
        parser.add_argument(
            "--supplier", "-s",
            type=str,
            help="Supplier code to harvest (e.g., abris)",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Harvest all configured suppliers",
        )
        parser.add_argument(
            "--project",
            type=str,
            default=os.getenv("PROJECT_DIR", ""),
            help="Project directory (default: PROJECT_DIR env)",
        )

    def handle(self, *args, **options):
        supplier = options.get("supplier")
        harvest_all = options.get("all")
        project_dir = options.get("project")

        if not supplier and not harvest_all:
            self.stderr.write(self.style.ERROR(
                "Specify --supplier <name> or --all"
            ))
            return

        # Setup project path for configs
        if project_dir:
            project_path = Path(project_dir)
            harvester_path = project_path / "harvester"
            if harvester_path.exists():
                sys.path.insert(0, str(harvester_path))
                self.stdout.write(f"Added to path: {harvester_path}")

        if harvest_all:
            # Get all supplier configs
            if not project_dir:
                self.stderr.write(self.style.ERROR("Specify --project directory"))
                return
            
            suppliers_dir = Path(project_dir) / "harvester" / "config" / "suppliers"
            if not suppliers_dir.exists():
                self.stderr.write(self.style.ERROR(f"Suppliers dir not found: {suppliers_dir}"))
                return
            
            supplier_codes = [f.stem for f in suppliers_dir.glob("*.toml")]
            self.stdout.write(self.style.SUCCESS(f"Found {len(supplier_codes)} suppliers."))

            for supplier_code in supplier_codes:
                self.stdout.write(self.style.SUCCESS(f"--- Running harvest for: {supplier_code} ---"))
                asyncio.run(self._run_harvest(supplier_code))
        else:
            # Run for a single supplier
            if not supplier:
                self.stderr.write(self.style.ERROR("Specify --supplier <name>"))
                return
            asyncio.run(self._run_harvest(supplier))

    async def _run_harvest(self, supplier_code: str):
        """Run harvest using Commerce orchestrator."""
        from src.harvester.registry import Registry
        from src.harvester.config import load_supplier_config

        self.stdout.write(f"Starting harvest for: {supplier_code}")

        try:
            config = load_supplier_config(supplier_code)
            self.stdout.write(f"Loaded config: {config.name}")

            # Get or create dealer
            dealer = await self._get_or_create_dealer(supplier_code, config.name)

            # Get fetcher by source type (e.g., "http")
            source = config.sources[0]
            fetcher_cls = Registry.get_fetcher_class(source.type)
            if not fetcher_cls:
                self.stderr.write(self.style.ERROR(
                    f"No fetcher for source type: {source.type}"
                ))
                return

            fetcher = fetcher_cls(config.model_dump())
            
            # Fetch
            dest_path = Path(f"/tmp/harvest_{supplier_code}.{source.format}")
            self.stdout.write(f"Fetching from {source.url}...")
            result = fetcher.fetch(url=source.url, dest_path=dest_path)
            self.stdout.write(self.style.SUCCESS(f"Fetched: {result}"))

            # Get transformer (by supplier code or format)
            transformer_cls = Registry.get_transformer_class(supplier_code)
            if not transformer_cls:
                transformer_cls = Registry.get_transformer_class(source.format)

            if transformer_cls:
                transformer = transformer_cls(config.model_dump())
                self.stdout.write("Transforming data...")
                result = transformer.transform(dest_path)
                items = result.get("items", [])
                self.stdout.write(self.style.SUCCESS(
                    f"Transformed {len(items)} items"
                ))

                # Save to database
                await self._save_items(items, dealer)
            else:
                self.stderr.write(self.style.WARNING(
                    f"No transformer for: {supplier_code}"
                ))

        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Harvest failed: {e}"))
            logger.exception("Harvest error")

    @sync_to_async
    def _get_or_create_dealer(self, code: str, name: str):
        """Get or create Dealer record."""
        from src.harvester.models import Dealer
        dealer, _ = Dealer.objects.get_or_create(
            code=code,
            defaults={"name": name}
        )
        return dealer

    async def _save_items(self, items: list, dealer):
        """Save transformed items to DealerProduct."""
        from src.harvester.models import DealerProduct, Brand as HarvesterBrand

        # Build brand lookup caches
        @sync_to_async
        def build_brand_caches():
            h_brands = {b.name.lower(): b for b in HarvesterBrand.objects.all()}
            w_brands = {}
            try:
                from src.wiki.models import Brand as WikiBrand
                w_brands = {b.name.lower(): b for b in WikiBrand.objects.all()}
            except Exception:
                pass
            return h_brands, w_brands

        h_brand_cache, w_brand_cache = await build_brand_caches()

        saved = 0
        errors = 0

        @sync_to_async
        def save_item(item):
            sku = item.get("sku")
            if not sku:
                return False

            try:
                defaults = {
                    "name": item.get("name", "")[:500] if item.get("name") else "",
                    "category": item.get("category", "") or "",
                    "url": item.get("url", "") or "",
                    "quantity": item.get("quantity", 0) or 0,
                    "price_retail_uah": item.get("price_retail"),
                    "price_sale_uah": item.get("price_sale"),
                    "params": item.get("params", {}),
                    "metadata": item.get("metadata", {}),
                    "description": item.get("description", "") or "",
                    "images": item.get("images", []),
                    "status": "raw",
                }

                # Resolve brand
                brand_name = item.get("brand_name", "") or ""
                if brand_name:
                    brand_key = brand_name.strip().lower()
                    # Try harvester Brand
                    h_brand = h_brand_cache.get(brand_key)
                    if not h_brand:
                        h_brand, _ = HarvesterBrand.objects.get_or_create(
                            name=brand_name.strip(),
                        )
                        h_brand_cache[brand_key] = h_brand
                    defaults["brand"] = h_brand

                    # Try wiki Brand
                    w_brand = w_brand_cache.get(brand_key)
                    if w_brand:
                        defaults["wiki_brand"] = w_brand

                DealerProduct.objects.update_or_create(
                    dealer=dealer,
                    sku=sku,
                    defaults=defaults,
                )
                return True
            except Exception as e:
                logger.warning(f"Failed to save {sku}: {e}")
                return False

        self.stdout.write(f"Saving {len(items)} items to database...")

        for item in items:
            if await save_item(item):
                saved += 1
            else:
                errors += 1

        self.stdout.write(self.style.SUCCESS(
            f"Saved {saved} items, {errors} errors"
        ))
