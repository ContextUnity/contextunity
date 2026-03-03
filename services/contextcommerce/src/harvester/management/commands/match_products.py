import logging

from asgiref.sync import async_to_sync
from catalogue.models import Product
from cortex.matcher import match_product
from django.core.management.base import BaseCommand
from harvester.models import DealerProduct

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Bulk matches DealerProducts to canonical Oscar Products."

    def add_arguments(self, parser):
        parser.add_argument("--dealer", type=int, help="Only match for specific dealer ID")
        parser.add_argument("--limit", type=int, default=1000, help="Max products to process")
        parser.add_argument("--use-agent", action="store_true", help="Use LangGraph agent for fuzzy/semantic matching")

    def handle(self, *args, **options):
        dealer_id = options["dealer"]
        limit = options["limit"]
        use_agent = options["use_agent"]

        # Get pending dealer products
        qs = DealerProduct.objects.filter(matching_status="pending", canonical_product__isnull=True)
        if dealer_id:
            qs = qs.filter(dealer_id=dealer_id)

        pending_products = list(qs[:limit])
        self.stdout.write(f"Found {len(pending_products)} pending products to match.")

        matched_count = 0
        agent_matched_count = 0

        for dp in pending_products:
            # 1. Rule-based: Exact SKU/UPC match
            if dp.sku:
                # Oscar `Product.upc` corresponds to `sku` or article
                exact_match = Product.objects.filter(upc=dp.sku).first()
                if not exact_match:
                    # sometimes sku is UPC, sometimes it has a prefix. Try exact first.
                    exact_match = Product.objects.filter(upc__iexact=dp.sku).first()

                if exact_match:
                    self._link_product(dp, exact_match, status="matched", confidence=1.0, note="SKU Exact Match")
                    matched_count += 1
                    continue

            # 2. Rule-based: Exact EAN match (if available)
            if dp.ean:
                # EAN is usually stored in extra_attrs or upc
                exact_match = Product.objects.filter(upc=dp.ean).first()
                if exact_match:
                    self._link_product(dp, exact_match, status="matched", confidence=1.0, note="EAN Exact Match")
                    matched_count += 1
                    continue

            # 3. Fuzzy/Semantic matching using the Cortex LangGraph Agent
            if use_agent:
                try:
                    # Call async match_product function via async_to_sync
                    result = async_to_sync(match_product)(
                        name=dp.name, sku=dp.sku, brand=dp.brand.name if dp.brand else ""
                    )

                    best_match = result.get("best_match")
                    confidence = result.get("confidence", 0.0)

                    if best_match and confidence >= 0.85:
                        oscar_id = best_match.get("metadata", {}).get("product_id") or best_match.get("id")
                        if oscar_id:
                            try:
                                agent_match = Product.objects.get(id=oscar_id)
                                self._link_product(
                                    dp,
                                    agent_match,
                                    status="matched",
                                    confidence=confidence,
                                    note="LangGraph Semantic Match",
                                )
                                agent_matched_count += 1
                                continue
                            except Product.DoesNotExist:
                                pass
                    elif best_match and confidence >= 0.5:
                        # Need manual review
                        dp.matching_status = "manual"
                        dp.matching_confidence = confidence
                        dp.matching_notes = f"Low confidence Agent match: {best_match.get('content', '')}"
                        dp.save(update_fields=["matching_status", "matching_confidence", "matching_notes"])
                        continue

                except Exception as e:
                    logger.error(f"LangGraph Agent failure for DP {dp.id}: {e}")

            # No match found, leave as pending or mark as new product
            # Usually we leave it pending for human review or explicitly mark it
            pass

        self.stdout.write(
            self.style.SUCCESS(f"Finished. Auto-matched: {matched_count}. Agent-matched: {agent_matched_count}.")
        )

    def _link_product(self, dp: DealerProduct, oscar_product: Product, status: str, confidence: float, note: str):
        dp.canonical_product = oscar_product
        dp.matching_status = status
        dp.matching_confidence = confidence
        dp.matching_notes = note
        dp.save(update_fields=["canonical_product", "matching_status", "matching_confidence", "matching_notes"])
        logger.info(f"Linked {dp.id} to Oscar Product {oscar_product.id} ({note})")
