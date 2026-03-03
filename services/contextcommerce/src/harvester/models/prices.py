from django.db import models

from .dealer import Dealer
from .products import DealerProduct


class DealerPriceColumn(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    source_id = models.CharField(max_length=50)  # e.g. "stock"
    column_key = models.CharField(max_length=100)  # normalized key
    column_name = models.CharField(max_length=255)  # original name
    currency = models.CharField(max_length=3, default="UAH")
    is_active = models.BooleanField(default=True)
    is_retail = models.BooleanField(default=False)

    class Meta:
        db_table = "harvester_dealer_price_column"


class DealerProductPriceCurrent(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    product = models.ForeignKey(DealerProduct, on_delete=models.CASCADE, related_name="price_current")
    column_name = models.CharField(max_length=100)  # Denormalized for query ease
    source_column = models.ForeignKey(DealerPriceColumn, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    valid_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "harvester_dealer_product_price_current"
        unique_together = ("product", "dealer", "column_name")


class DealerProductPriceHist(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    product = models.ForeignKey(DealerProduct, on_delete=models.CASCADE, related_name="price_hist")
    column_name = models.CharField(max_length=100)
    source_column = models.ForeignKey(DealerPriceColumn, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)
    changed_at = models.DateTimeField(auto_now_add=True)
