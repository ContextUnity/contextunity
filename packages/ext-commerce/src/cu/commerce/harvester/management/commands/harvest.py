"""
Django management command for running harvester.

Usage:
    python manage.py harvest --supplier abris
    python manage.py harvest --all
    python manage.py harvest --all --project /path/to/traverse
"""

import sys
import tempfile
from pathlib import Path

from cu.core import get_context_unit_logger
from django.core.management.base import BaseCommand

logger = get_context_unit_logger(__name__)


class Command(BaseCommand):
    help = "Run harvester for suppliers"

    def add_arguments(self, parser):
        parser.add_argument(
            "--supplier",
            "-s",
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
            default=None,
            help="Project directory (default: settings.PROJECT_DIR)",
        )

    def handle(self, *args, **options):
        supplier = options.get("supplier")
        harvest_all = options.get("all")
        project_dir = options.get("project")

        from django.conf import settings

        if not project_dir:
            project_dir = getattr(settings, "PROJECT_DIR", "")

        if not supplier and not harvest_all:
            self.stderr.write(self.style.ERROR("Specify --supplier <name> or --all"))
            return

        # Setup project path for configs
        if project_dir:
            project_path = Path(project_dir)

            # Add old-harvester/src to PYTHONPATH for legacy transformer imports
            legacy_src = project_path / "old-harvester" / "src"
            if legacy_src.exists() and str(legacy_src) not in sys.path:
                sys.path.insert(0, str(legacy_src))
                self.stdout.write(f"Added to path: {legacy_src}")

            # Also add harvester/ subdirectory (for projects that have it)
            harvester_path = project_path / "harvester"
            if harvester_path.exists() and str(harvester_path) not in sys.path:
                sys.path.insert(0, str(harvester_path))

        # Determine config directory
        config_dir = None
        harvester_config = getattr(settings, "HARVESTER_CONFIG_DIR", "")
        if harvester_config:
            config_dir = Path(harvester_config)
        elif project_dir:
            config_dir = Path(project_dir) / "harvester" / "config"

        # Ensure registry has all built-in fetchers/transformers
        from cu.commerce.harvester.registry import Registry

        Registry.autodiscover()

        if harvest_all:
            if not config_dir or not config_dir.exists():
                self.stderr.write(
                    self.style.ERROR(
                        f"Suppliers dir not found. Set --project or HARVESTER_CONFIG_DIR. Tried: {config_dir}"
                    )
                )
                return

            suppliers_dir = config_dir / "suppliers"
            if not suppliers_dir.exists():
                self.stderr.write(self.style.ERROR(f"Suppliers dir not found: {suppliers_dir}"))
                return

            supplier_codes = [f.stem for f in suppliers_dir.glob("*.toml")]
            self.stdout.write(self.style.SUCCESS(f"Found {len(supplier_codes)} suppliers."))

            for supplier_code in sorted(supplier_codes):
                self.stdout.write(self.style.SUCCESS(f"\n--- Running harvest for: {supplier_code} ---"))
                self._run_harvest(supplier_code, config_dir)
        else:
            if not supplier:
                self.stderr.write(self.style.ERROR("Specify --supplier <name>"))
                return
            self._run_harvest(supplier, config_dir)

    def _run_harvest(self, supplier_code: str, config_dir: Path | None = None):
        """Run harvest for a single supplier (synchronous)."""
        from cu.commerce.harvester.config import load_supplier_config

        self.stdout.write(f"Starting harvest for: {supplier_code}")

        try:
            config = load_supplier_config(supplier_code, config_dir)
            self.stdout.write(f"Loaded config: {config.name}")

            # Get or create dealer
            from cu.commerce.harvester.models import Dealer

            dealer, _ = Dealer.objects.get_or_create(code=supplier_code, defaults={"name": config.name})

            if not config.sources:
                self.stderr.write(self.style.WARNING(f"No sources configured for {supplier_code}"))
                return

            # Process all sources for this supplier
            for source in config.sources:
                self.stdout.write(f"  Source: {source.id} (type={source.type}, format={source.format})")
                self._run_source(supplier_code, source, config, dealer)

        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Harvest failed for {supplier_code}: {e}"))
            logger.exception("Harvest error for %s", supplier_code)

    def _run_source(self, supplier_code, source, config, dealer):
        """Process a single source for a supplier (synchronous)."""
        from cu.commerce.harvester.registry import Registry

        # Build fetcher config from source model (includes extra fields)
        fetcher_config = source.model_dump()
        fetcher_config["supplier_code"] = supplier_code
        fetcher_config["dealer_code"] = config.dealer_code

        # Get fetcher
        fetcher_cls = Registry.get_fetcher_class(source.type)
        if not fetcher_cls:
            self.stderr.write(self.style.WARNING(f"  No fetcher for type: {source.type}"))
            return

        fetcher = fetcher_cls(fetcher_config)

        # Fetch data
        url = source.url
        if not url:
            self.stderr.write(self.style.WARNING("  No URL configured"))
            return

        self.stdout.write(f"  Fetching from {url}...")
        dest_path = Path(tempfile.gettempdir()) / f"harvest_{supplier_code}_{source.id}.{source.format}"

        try:
            result_path = fetcher.fetch(url, dest_path)
            if not result_path:
                self.stderr.write(self.style.WARNING("  Fetch returned no file"))
                return
            dest_path = Path(result_path)
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"  Fetch failed: {e}"))
            logger.exception("Fetch error for %s", supplier_code)
            return

        if not dest_path.exists():
            self.stderr.write(self.style.WARNING(f"  File not found: {dest_path}"))
            return

        self.stdout.write(f"  Fetched: {dest_path}")
        self.stdout.write(f"  File size: {dest_path.stat().st_size:,} bytes")

        # Get transformer — Commerce Registry first, legacy fallback
        transformer_cls = None

        # 1. Try Commerce Registry (new transformer modules via HARVESTER_MODULES)
        transformer_cls = Registry.get_transformer_class(supplier_code)

        # 2. Fall back to legacy SupplierRegistry (for not-yet-migrated suppliers)
        if not transformer_cls:
            try:
                from harvester.registry import SupplierRegistry

                SupplierRegistry.autodiscover()
                source_key = source.id
                legacy_loader, _ = SupplierRegistry.get_loader(supplier_code, source_key) or (None, None)
                legacy_transformer = SupplierRegistry.get_transformer(supplier_code, source_key)

                if legacy_loader and legacy_transformer:
                    self.stdout.write(f"  Using legacy transformer for {supplier_code}/{source_key}")
                    transformer_cls = self._make_legacy_adapter(legacy_loader, legacy_transformer, config)
            except ImportError as e:
                self.stdout.write(f"  Legacy transformers not available: {e}")

        # 3. Fall back to generic format-based transformer (xlsx, yml, xml)
        if not transformer_cls:
            transformer_cls = Registry.get_transformer_class(source.format)

        if transformer_cls:
            transformer = transformer_cls(fetcher_config)
            self.stdout.write("  Transforming data...")
            try:
                result = transformer.transform(dest_path)
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"  Transform failed: {e}"))
                logger.exception("Transform error for %s", supplier_code)
                return

            items = result.get("items", [])
            meta = result.get("meta", {})
            self.stdout.write(
                self.style.SUCCESS(
                    f"  Transformed {len(items)} items "
                    f"(meta: {meta.get('currency', 'N/A')}, date: {meta.get('date', 'N/A')})"
                )
            )

            # Normalize items to DB format
            items = self._normalize_items(items)

            # Save to database
            self._save_items(items, dealer)
        else:
            self.stderr.write(self.style.WARNING(f"  No transformer for: {supplier_code}"))

    def _normalize_items(self, items):
        """Normalize transformer output items to DB-save format."""
        normalized = []
        for item in items:
            sku = item.get("sku") or item.get("original_sku")
            if not sku:
                extra = item.get("extra_attrs") or {}
                sku = extra.get("ean") or extra.get("barcode") or item.get("name")
            if not sku:
                continue

            mapped = {
                "sku": str(sku),
                "name": str(item.get("name") or item.get("product_name") or ""),
                "brand_name": str(item.get("brand_name") or item.get("brand") or ""),
                "quantity": item.get("quantity") or item.get("stock_qty") or 0,
                "category": item.get("category") or "",
                "metadata": item,
            }

            # Build params: merge extra_attrs + always include prices
            extra = item.get("extra_attrs") or {}
            params = dict(extra)
            prices = item.get("prices") or {}
            if prices:
                params["prices"] = prices
            mapped["params"] = params

            # Extract dedicated fields from extra_attrs
            color = extra.get("color") or extra.get("ua_color") or ""
            size = extra.get("size") or ""
            ean = extra.get("ean") or extra.get("barcode") or ""

            variant_parts = [v for v in [color.strip(), size.strip()] if v]
            variant = extra.get("variant") or (", ".join(variant_parts) if variant_parts else "")

            if ean:
                mapped["ean"] = str(ean).replace(".0", "")[:13]
            if variant:
                mapped["variant"] = str(variant)[:255]

            # Images from extra_attrs
            images = extra.get("images") or []
            img_url = extra.get("image_url")
            if img_url and img_url not in images:
                images.append(img_url)
            if images:
                mapped["images"] = images

            # Price resolution
            price_retail = item.get("price_retail_uah") or item.get("price_retail")
            price_sale = item.get("price_sale_uah") or item.get("price_sale")

            if not price_retail and prices:
                retail_keys = [
                    "РРЦ UAH",
                    "РРЦ",
                    "РРЦ (Аутдор)",
                    "Розница UAH",
                    "retail_price_uah",
                    "RRP UAH",
                    "Ціна",
                    "Retail UAH",
                    "Retail",
                ]
                price_retail = next((prices[k] for k in retail_keys if k in prices), None)
                sale_keys = [
                    "Дилер UAH",
                    "Дилер",
                    "price_dealer_uah",
                    "Ціна дилера",
                    "Акція UAH",
                    "Dealer",
                    "Discount Dealer",
                    "Price UAH",
                ]
                price_sale = next((prices[k] for k in sale_keys if k in prices), None)

                if not price_retail and prices:
                    vals = [v for v in prices.values() if isinstance(v, (int, float)) and v > 0]
                    if vals:
                        price_retail = max(vals)
                        price_sale = min(vals) if len(vals) > 1 else price_retail

            if price_retail:
                try:
                    mapped["price_retail_uah"] = float(price_retail)
                except (TypeError, ValueError):
                    pass
            if price_sale:
                try:
                    mapped["price_sale_uah"] = float(price_sale)
                except (TypeError, ValueError):
                    pass

            # Copy over explicit price fields
            for key in ["price_retail_uah", "price_sale_uah"]:
                if key in item and item[key] is not None:
                    try:
                        mapped[key] = float(item[key])
                    except (TypeError, ValueError):
                        pass

            normalized.append(mapped)
        return normalized

    def _make_legacy_adapter(self, legacy_loader, legacy_transformer, config):
        """Create a transformer adapter for the old SupplierRegistry format."""

        class LegacyTransformerAdapter:
            def __init__(self, config_dump):
                self.config = config_dump

            def transform(self, dest_path):
                payload = legacy_loader(dest_path)
                allowed_brands = self.config.get("brands", [])
                category_whitelist = self.config.get("category_whitelist", {})
                category_blacklist = self.config.get("category_blacklist", {})

                kw = {"allowed_brands": allowed_brands}
                if "currency" in self.config:
                    kw["currency"] = self.config["currency"]
                if "fx_rates" in self.config:
                    kw["fx_rates"] = self.config["fx_rates"]
                if category_whitelist:
                    kw["category_whitelist"] = category_whitelist
                if category_blacklist:
                    kw["category_blacklist"] = category_blacklist

                result = legacy_transformer(payload, **kw)
                return result

        return LegacyTransformerAdapter

    def _save_items(self, items: list, dealer):
        """Save items using raw SQL upsert (INSERT ... ON CONFLICT DO UPDATE)."""
        import json

        from django.db import connection
        from django.utils import timezone

        from cu.commerce.harvester.models import Brand as HarvesterBrand

        if not items:
            return

        now = timezone.now()

        # Build brand caches
        h_brand_cache = {b.name.lower(): b for b in HarvesterBrand.objects.all()}
        w_brand_cache = {}
        try:
            from cu.commerce.wiki.models import Brand as WikiBrand

            w_brand_cache = {b.name.lower(): b for b in WikiBrand.objects.all()}
        except Exception:
            pass

        # Pre-create missing brands
        new_brands = set()
        for item in items:
            bn = (item.get("brand_name") or "").strip()
            if bn and bn.lower() not in h_brand_cache:
                new_brands.add(bn)
        for bn in new_brands:
            obj, _ = HarvesterBrand.objects.get_or_create(name=bn)
            h_brand_cache[bn.lower()] = obj

        # Build rows for upsert
        rows = []
        for item in items:
            sku = item.get("sku")
            if not sku:
                continue

            brand_id = None
            wiki_brand_id = None
            bn = (item.get("brand_name") or "").strip()
            if bn:
                brand = h_brand_cache.get(bn.lower())
                if brand:
                    brand_id = brand.id
                wiki_brand = w_brand_cache.get(bn.lower())
                if wiki_brand:
                    wiki_brand_id = wiki_brand.id

            rows.append(
                (
                    dealer.id,
                    sku,
                    (item.get("name") or "")[:500],
                    item.get("category") or "",
                    item.get("url") or "",
                    item.get("quantity") or 0,
                    item.get("price_retail_uah"),
                    item.get("price_sale_uah"),
                    json.dumps(item.get("params") or {}, ensure_ascii=False),
                    json.dumps(item.get("metadata") or {}, ensure_ascii=False),
                    item.get("description") or "",
                    json.dumps(item.get("images") or [], ensure_ascii=False),
                    item.get("variant") or "",
                    item.get("ean") or None,
                    brand_id,
                    wiki_brand_id,
                    "raw",
                    # NOT NULL fields with defaults
                    "",  # normalized_category
                    "",  # normalized_size
                    "",  # normalized_color
                    "pending",  # matching_status
                    "",  # matching_notes
                    "",  # product_type
                    "",  # model_name
                    json.dumps({}),  # enrichment
                    "",  # enrichment_trace_id
                    now,  # created_at
                    now,  # updated_at
                )
            )

        self.stdout.write(f"  Saving {len(rows)} items...")

        from cu.commerce.harvester.models import DealerProduct

        table = DealerProduct._meta.db_table

        sql = f"""
            INSERT INTO {table}
                (dealer_id, sku, name, category, url, quantity,
                 price_retail_uah, price_sale_uah,
                 params, metadata, description, images,
                 variant, ean, brand_id, wiki_brand_id, status,
                 normalized_category, normalized_size, normalized_color,
                 matching_status, matching_notes,
                 product_type, model_name, enrichment, enrichment_trace_id,
                 created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (dealer_id, sku) WHERE sku IS NOT NULL
            DO UPDATE SET
                name = EXCLUDED.name,
                category = EXCLUDED.category,
                url = EXCLUDED.url,
                quantity = EXCLUDED.quantity,
                price_retail_uah = EXCLUDED.price_retail_uah,
                price_sale_uah = EXCLUDED.price_sale_uah,
                params = EXCLUDED.params,
                metadata = EXCLUDED.metadata,
                description = EXCLUDED.description,
                images = EXCLUDED.images,
                variant = EXCLUDED.variant,
                ean = EXCLUDED.ean,
                brand_id = EXCLUDED.brand_id,
                wiki_brand_id = EXCLUDED.wiki_brand_id,
                status = EXCLUDED.status,
                updated_at = EXCLUDED.updated_at,
                matching_status = CASE
                    WHEN {table}.name != EXCLUDED.name
                      OR {table}.brand_id IS DISTINCT FROM EXCLUDED.brand_id
                      OR {table}.ean IS DISTINCT FROM EXCLUDED.ean
                    THEN 'pending'
                    ELSE {table}.matching_status
                END
        """

        with connection.cursor() as cursor:  # nosec B608 — table name from Django Meta, not user input
            cursor.executemany(sql, rows)

        self.stdout.write(self.style.SUCCESS(f"  Saved {len(rows)} items"))
