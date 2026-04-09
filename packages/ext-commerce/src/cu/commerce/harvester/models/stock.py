from django.db import models

from .dealer import Dealer
from .products import DealerProduct


class DealerStockCurrent(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    product = models.ForeignKey(DealerProduct, on_delete=models.CASCADE, related_name="stock_current")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    valid_at = models.DateTimeField(auto_now=True)
    raw_payload = models.JSONField(default=dict)

    class Meta:
        db_table = "harvester_dealer_stock_current"
        unique_together = ("dealer", "product")


class DealerStockHist(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    product = models.ForeignKey(DealerProduct, on_delete=models.CASCADE, related_name="stock_hist")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    changed_at = models.DateTimeField(auto_now_add=True)
    raw_payload = models.JSONField(default=dict)

    class Meta:
        db_table = "harvester_dealer_stock_hist"
