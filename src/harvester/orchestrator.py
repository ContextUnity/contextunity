import logging
from .models import Dealer, ImportRaw, DealerProductCurrent
from .base import BaseFetcher, BaseTransformer

logger = logging.getLogger(__name__)


class HarvestOrchestrator:
    """
    Orchestrates the Fetch -> Buffer -> Transform -> Current state flow.
    """

    def __init__(self, dealer_code: str):
        self.dealer, _ = Dealer.objects.get_or_create(
            code=dealer_code, defaults={"name": dealer_code}
        )

    async def run(self, fetcher: BaseFetcher, transformer: BaseTransformer):
        logger.info(f"Starting harvest for {self.dealer.code}")

        # 1. Fetch
        raw_items = await fetcher.fetch()

        # 2. Buffer in ImportRaw
        import_record = ImportRaw.objects.create(
            dealer=self.dealer,
            source=fetcher.__class__.__name__,
            row_count=len(raw_items),
            status="new",
        )

        # 3. Transform & Update Current State
        success_count = 0
        for raw_item in raw_items:
            try:
                data = transformer.transform(raw_item)
                sku = data.pop("sku")

                DealerProductCurrent.objects.update_or_create(
                    dealer=self.dealer,
                    sku=sku,
                    defaults={
                        "name": data.get("name", ""),
                        "category": data.get("category", ""),
                        "brand_name": data.get("brand_name", ""),
                        "quantity": data.get("quantity", 0),
                        "price_retail": data.get("price_retail"),
                        "currency": data.get("currency", "UAH"),
                        "extra_attrs": data.get("extra_attrs", {}),
                        "raw_payload": raw_item,
                    },
                )
                success_count += 1
            except Exception as e:
                logger.error(
                    f"Transformation failed for SKU {raw_item.get('sku', 'unknown')}: {e}"
                )

        import_record.status = "ok" if success_count == len(raw_items) else "partial"
        import_record.last_comment = (
            f"Successfully processed {success_count}/{len(raw_items)} items."
        )
        import_record.save()

        logger.info(
            f"Harvest complete for {self.dealer.code}. {success_count} items updated."
        )
        return success_count
