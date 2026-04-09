"""
Django management command for product normalization.

Usage:
    python manage.py normalize --brand "Marmot" --source dealer --batch 50
    python manage.py normalize --brand "Marmot" --source oscar --batch 50
    python manage.py normalize --all --source dealer --batch 50
    python manage.py normalize --dealer gorgany --batch 50
    python manage.py normalize --project /path/to/traverse
"""

from __future__ import annotations

from pathlib import Path

from cu.core import get_context_unit_logger
from django.core.management.base import BaseCommand

logger = get_context_unit_logger(__name__)


class Command(BaseCommand):
    help = "Normalize product data using deterministic taxonomy matching (Phase 1, no LLM)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--brand",
            type=str,
            help="Normalize products for a specific brand",
        )
        parser.add_argument(
            "--dealer",
            type=str,
            help="Normalize products from a specific dealer code",
        )
        parser.add_argument(
            "--source",
            type=str,
            choices=["dealer", "oscar"],
            default="dealer",
            help="Source: dealer (DealerProduct) or oscar (Oscar Product)",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Normalize all unprocessed products",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-normalize already processed products",
        )
        parser.add_argument(
            "--batch",
            type=int,
            default=100,
            help="Batch size (default: 100)",
        )
        parser.add_argument(
            "--project",
            type=str,
            default=None,
            help="Project directory (default: settings.PROJECT_DIR)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would be normalized without saving",
        )

    def handle(self, *args, **options):
        brand = options.get("brand")
        dealer = options.get("dealer")
        source = options["source"]
        normalize_all = options.get("all")
        force = options.get("force")
        batch_size = options["batch"]
        project_dir = options.get("project")
        dry_run = options.get("dry_run")

        from django.conf import settings

        if not project_dir:
            project_dir = getattr(settings, "PROJECT_DIR", "")

        if not brand and not dealer and not normalize_all:
            self.stderr.write(self.style.ERROR("Specify --brand <name>, --dealer <code>, or --all"))
            return

        # Resolve metadata directory
        metadata_dir = self._resolve_metadata_dir(project_dir)
        if not metadata_dir:
            self.stderr.write(
                self.style.ERROR("Cannot find metadata directory. Set --project or PROJECT_DIR env variable.")
            )
            return

        self.stdout.write(f"Using metadata: {metadata_dir}")

        # Initialize normalizer
        from cu.commerce.harvester.normalizer import DeterministicNormalizer

        normalizer = DeterministicNormalizer(metadata_dir)
        summary = normalizer.get_taxonomy_summary()
        self.stdout.write(
            f"Loaded taxonomy: {len(summary['colors'])} colors, "
            f"{summary['total_color_synonyms']} color synonyms, "
            f"{summary['total_size_synonyms']} size synonyms"
        )

        if source == "dealer":
            self._normalize_dealer_products(normalizer, brand, dealer, normalize_all, force, batch_size, dry_run)
        else:
            self._normalize_oscar_products(normalizer, brand, normalize_all, force, batch_size, dry_run)

    def _resolve_metadata_dir(self, project_dir: str) -> Path | None:
        """Find the metadata directory with taxonomy YAML files."""
        if project_dir:
            # Try standard locations
            candidates = [
                Path(project_dir) / "pim" / "harvester" / "metadata",
                Path(project_dir) / "harvester" / "metadata",
            ]
            for path in candidates:
                if path.exists() and (path / "colors.yaml").exists():
                    return path

        # Try HARVESTER_CONFIG_DIR env
        from django.conf import settings

        config_dir = getattr(settings, "HARVESTER_CONFIG_DIR", "")
        if config_dir:
            metadata = Path(config_dir).parent / "metadata"
            if metadata.exists():
                return metadata

        return None

    def _normalize_dealer_products(
        self,
        normalizer,
        brand: str | None,
        dealer: str | None,
        normalize_all: bool,
        force: bool,
        batch_size: int,
        dry_run: bool,
    ):
        """Normalize DealerProduct records."""
        from cu.commerce.harvester.models import DealerProduct

        qs = DealerProduct.objects.all()

        # Apply filters
        if brand:
            qs = qs.filter(brand__name__iexact=brand)
        if dealer:
            qs = qs.filter(dealer__code=dealer)
        if not force:
            # Skip already normalized (gardener v2.0)
            qs = qs.exclude(enrichment__gardener__version="2.0")

        total = qs.count()
        self.stdout.write(f"Found {total} dealer products to normalize")

        if total == 0:
            self.stdout.write(self.style.SUCCESS("Nothing to normalize"))
            return

        # Process in batches
        processed = 0
        colors_resolved = 0
        sizes_resolved = 0
        candidates_found = 0

        for batch_start in range(0, total, batch_size):
            batch_qs = qs.select_related("dealer", "brand")[batch_start : batch_start + batch_size]

            products = []
            for dp in batch_qs:
                params = dp.params or {}
                products.append(
                    {
                        "id": dp.id,
                        "source": "dealer",
                        "name": dp.name,
                        "variant": dp.variant or "",
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category if hasattr(dp, "category") else "",
                        "params_color": params.get("color") or params.get("ua_color") or "",
                        "params_size": params.get("size") or "",
                        "sku": dp.sku,
                    }
                )

            resolved, needs_llm = normalizer.normalize(products)
            all_results = resolved + needs_llm

            for result in all_results:
                if dry_run:
                    color_str = (
                        f"{result.normalized_color} (was: {result.original_color})"
                        if result.normalized_color
                        else f"? ({result.original_color or 'none'})"
                    )
                    size_str = result.normalized_size or "?"
                    self.stdout.write(f"  [{result.id}] color={color_str} size={size_str}")
                    continue

                # Update DealerProduct
                update_fields = []
                dp_obj = DealerProduct.objects.get(pk=result.id)

                if result.normalized_color and not dp_obj.normalized_color:
                    dp_obj.normalized_color = result.normalized_color
                    update_fields.append("normalized_color")
                    colors_resolved += 1

                if result.normalized_size and not dp_obj.normalized_size:
                    dp_obj.normalized_size = result.normalized_size
                    update_fields.append("normalized_size")
                    sizes_resolved += 1

                # Update enrichment metadata
                enrichment = dp_obj.enrichment or {}
                gardener_data = enrichment.get("gardener", {})
                gardener_data.update(
                    {
                        "version": "2.0",
                        "method": result.method,
                        "confidence": result.confidence,
                    }
                )
                if result.original_color:
                    gardener_data["original_color"] = result.original_color
                if result.taxonomy_candidates:
                    gardener_data["taxonomy_candidates"] = result.taxonomy_candidates
                    candidates_found += len(result.taxonomy_candidates)
                enrichment["gardener"] = gardener_data
                dp_obj.enrichment = enrichment
                update_fields.append("enrichment")

                if update_fields:
                    dp_obj.save(update_fields=update_fields)

                processed += 1

            self.stdout.write(f"  Batch {batch_start // batch_size + 1}: {len(all_results)} products processed")

        if dry_run:
            self.stdout.write(self.style.WARNING(f"DRY RUN: would process {total} products"))
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Normalized {processed} dealer products: "
                    f"{colors_resolved} colors, {sizes_resolved} sizes resolved. "
                    f"{candidates_found} taxonomy candidates found."
                )
            )

    def _normalize_oscar_products(
        self,
        normalizer,
        brand: str | None,
        normalize_all: bool,
        force: bool,
        batch_size: int,
        dry_run: bool,
    ):
        """Normalize Oscar Product records."""
        from django.apps import apps

        Product = apps.get_model("catalogue", "Product")

        qs = Product.objects.all()

        if brand:
            qs = qs.filter(brand__name__iexact=brand)
        if not force:
            # Skip already normalized
            qs = qs.exclude(normalized_data__gardener_version="2.0")

        total = qs.count()
        self.stdout.write(f"Found {total} Oscar products to normalize")

        if total == 0:
            self.stdout.write(self.style.SUCCESS("Nothing to normalize"))
            return

        processed = 0
        colors_resolved = 0
        sizes_resolved = 0

        for batch_start in range(0, total, batch_size):
            batch_qs = qs.select_related("brand")[batch_start : batch_start + batch_size]

            products = []
            for p in batch_qs:
                products.append(
                    {
                        "id": p.id,
                        "source": "oscar",
                        "name": p.title,
                        "variant": getattr(p, "canonical_variant", "") or "",
                        "brand": p.brand.name if p.brand else "",
                        "category": "",  # Oscar has M2M categories, handled differently
                        "params_color": "",  # Oscar doesn't have params.color
                        "params_size": "",
                        "sku": getattr(p, "manufacturer_sku", "") or "",
                    }
                )

            resolved, needs_llm = normalizer.normalize(products)
            all_results = resolved + needs_llm

            for result in all_results:
                if dry_run:
                    self.stdout.write(
                        f"  [{result.id}] color={result.normalized_color or '?'} size={result.normalized_size or '?'}"
                    )
                    continue

                p_obj = Product.objects.get(pk=result.id)
                normalized_data = p_obj.normalized_data or {}

                if result.normalized_color and not normalized_data.get("normalized_color"):
                    normalized_data["normalized_color"] = result.normalized_color
                    normalized_data["original_color"] = result.original_color
                    colors_resolved += 1

                if result.normalized_size and not normalized_data.get("normalized_size"):
                    normalized_data["normalized_size"] = result.normalized_size
                    sizes_resolved += 1

                normalized_data["gardener_version"] = "2.0"
                p_obj.normalized_data = normalized_data
                p_obj.save(update_fields=["normalized_data"])
                processed += 1

            self.stdout.write(f"  Batch {batch_start // batch_size + 1}: {len(all_results)} products processed")

        if dry_run:
            self.stdout.write(self.style.WARNING(f"DRY RUN: would process {total} products"))
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Normalized {processed} Oscar products: {colors_resolved} colors, {sizes_resolved} sizes resolved."
                )
            )
