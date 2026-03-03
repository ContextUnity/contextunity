from django.db import models

from .brands_countries import Brand
from .dealer import Dealer


class DealerProduct(models.Model):
    """
    Raw product data from a dealer/supplier.
    Used as an intermediate staging table before syncing to the main catalogue.
    Identity is (dealer, sku) OR (dealer, name).
    """

    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="products")
    sku = models.CharField(max_length=255, db_index=True, blank=True, null=True)
    ean = models.CharField(max_length=13, db_index=True, blank=True, null=True, help_text="EAN-13 Barcode")

    # Core Attributes
    name = models.TextField()
    category = models.TextField(blank=True)  # Raw category path
    url = models.URLField(max_length=1000, blank=True)

    # Pricing & Stock
    price_retail_uah = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    price_sale_uah = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quantity = models.IntegerField(default=0)

    # Normalization & Matching
    normalized_category = models.TextField(blank=True, help_text="Matched category from Brain/Global Taxonomy")
    normalized_size = models.CharField(max_length=100, blank=True, help_text="Normalized size from sizes taxonomy")
    normalized_color = models.CharField(max_length=100, blank=True, help_text="Normalized color from colors taxonomy")
    variant = models.CharField(max_length=255, blank=True, help_text="Distinguishing feature (Size/Color/Etc)")

    # === Canonical Product Link (to Oscar) ===
    canonical_product = models.ForeignKey(
        "catalogue.Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dealer_products",
        db_index=True,
        help_text="Linked Oscar Product (canonical)",
    )

    MATCHING_STATUS_CHOICES = [
        ("pending", "Pending Matching"),
        ("pending_review", "Pending Human Review"),  # AI found candidate → awaiting approval
        ("matched", "Auto-matched (exact)"),
        ("approved", "Approved by Operator"),  # Human confirmed AI candidate
        ("manual", "Manually Linked"),
        ("rejected", "Rejected by Operator"),  # Human rejected AI candidate
        ("wrong_match", "Wrong Match"),  # Human flagged as incorrect match
        ("not_matched", "Not Matched"),
        ("conflict", "Multiple Matches"),
        ("skipped", "Skipped"),
    ]
    matching_status = models.CharField(
        max_length=20,
        choices=MATCHING_STATUS_CHOICES,
        default="pending",
        db_index=True,
        help_text="pending → pending_review (AI) → approved/rejected (human)",
    )
    matching_confidence = models.FloatField(
        null=True,
        blank=True,
        help_text="Auto-match confidence score (0.0-1.0)",
    )
    matching_notes = models.TextField(
        blank=True,
        help_text="Notes from matching process (e.g., why auto-match failed)",
    )

    # NER Extracted Fields
    product_type = models.CharField(
        max_length=100,
        blank=True,
        help_text="Product type: Куртка, Спальник, Рюкзак, etc.",
    )
    model_name = models.CharField(max_length=100, blank=True, help_text="Extracted model name")

    # Content & Media
    description = models.TextField(blank=True)
    images = models.JSONField(default=list, blank=True, help_text="List of image URLs")
    params = models.JSONField(default=dict, blank=True, help_text="Raw parameters/attributes from source")

    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True)

    # Canonical brand from wiki (Snippet)
    wiki_brand = models.ForeignKey(
        "src_wiki.Brand",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dealer_products",
        verbose_name="Wiki Brand",
        help_text="Brand snippet from wiki system (canonical)",
    )

    # Metadata includes history
    metadata = models.JSONField(default=dict, blank=True, help_text="Technical metadata & history")

    enrichment = models.JSONField(
        default=dict,
        blank=True,
        help_text="Enrichment status and results per task: taxonomy, ner, params, tech, kg",
    )
    enrichment_trace_id = models.CharField(max_length=100, blank=True, db_index=True, help_text="ContextUnit trace ID")

    # --- Product Status (workflow) ---
    STATUS_CHOICES = [
        ("raw", "Raw"),  # Just imported
        ("enriching", "Enriching"),  # Gardener processing
        ("enriched", "Enriched"),  # All enrichment done
        ("pending_approval", "Pending Approval"),  # Needs user review
        ("approved", "Approved"),  # User approved
        ("matched", "Matched"),  # Linked to Oscar product
        ("pushed", "Pushed to Catalog"),  # In Oscar catalog
        ("manual_review", "Manual Review"),  # Needs human help
        ("ignored", "Ignored"),  # Skip this product
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="raw", db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "harvester_dealer_product"  # New refined table name
        indexes = [
            models.Index(fields=["dealer", "sku"]),
            models.Index(fields=["dealer", "name"]),
            models.Index(fields=["status"]),
            models.Index(fields=["updated_at"]),
        ]
        # Unique constraint on SKU only if present
        constraints = [
            models.UniqueConstraint(
                fields=["dealer", "sku"],
                name="unique_dealer_sku",
                condition=models.Q(sku__isnull=False),
            )
        ]

    def __str__(self):
        return f"{self.sku or self.name} ({self.dealer.code})"

    @property
    def display_images(self):
        """
        Returns a list of URLs, preferring CDN version if available.
        Backward compatible for API consumers expecting list of strings.
        """
        urls = []
        for img in self.images:
            if isinstance(img, dict):
                # Prefer CDN, fallback to original
                urls.append(img.get("cdn_url") or img.get("url"))
            elif isinstance(img, str):
                # Legacy format support
                urls.append(img)
        return urls
