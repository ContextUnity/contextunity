from django.db import models


class Dealer(models.Model):
    code = models.CharField(max_length=50, unique=True, db_index=True)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "harvester_dealer"


class ImportRaw(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="imports")
    received_at = models.DateTimeField(auto_now_add=True)
    source = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20, default="new"
    )  # new, ok, error, transformed
    row_count = models.IntegerField(null=True)
    last_comment = models.TextField(blank=True)

    class Meta:
        db_table = "harvester_import_raw"


class DealerProductCurrent(models.Model):
    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE)
    sku = models.CharField(max_length=100, db_index=True)
    name = models.TextField()
    category = models.TextField(blank=True)
    brand_name = models.CharField(max_length=255, blank=True)
    quantity = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    price_retail = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    currency = models.CharField(max_length=3, default="UAH")
    extra_attrs = models.JSONField(default=dict)
    raw_payload = models.JSONField(default=dict)
    valid_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "harvester_dealer_product_current"
        unique_together = ("dealer", "sku")
