"""Oscar partner abstract models (minimal surface for commerce)."""

from decimal import Decimal

from django.db import models

class AbstractPartner(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    code: str
    name: str

    @property
    def display_name(self) -> str: ...

class AbstractStockRecord(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    product: models.ForeignKey
    partner: models.ForeignKey
    partner_sku: str
    price_currency: str
    price: Decimal | None
    num_in_stock: int | None
    num_allocated: int | None
    low_stock_threshold: int | None
    date_created: object
    date_updated: object

    @property
    def net_stock_level(self) -> int: ...
