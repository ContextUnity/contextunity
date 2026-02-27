from django.db import models


class Dealer(models.Model):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True, db_index=True)
    config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Configuration: price columns, mapping rules",
    )
    credential_value = models.TextField(
        blank=True,
        default="",
        help_text="Session cookie, API key, or other credential",
    )
    credential_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the credential expires",
    )
    credential_type = models.CharField(
        max_length=20,
        blank=True,
        default="",
        choices=[
            ("", "None"),
            ("cookie", "Session Cookie"),
            ("api_key", "API Key"),
            ("password", "Password"),
        ],
    )

    class Meta:
        db_table = "harvester_dealer"

    def __str__(self):
        return self.name


class ImportPayload(models.Model):
    """
    Stores raw import payloads with content-based deduplication.
    Multiple ImportRaw records can reference the same payload if content is identical.
    """

    content_hash = models.CharField(max_length=64, unique=True)
    payload = models.JSONField(default=dict)
    size_bytes = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "harvester_import_payload"
        managed = False  # Table already exists in DB

    def __str__(self):
        return f"Payload {self.id} ({self.size_bytes} bytes)"


class ImportRaw(models.Model):
    """
    Tracks raw imports from dealers with content-based deduplication.
    Links to ImportPayload for actual data storage.
    """

    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="imports")
    source = models.CharField(max_length=100, help_text="Source identifier e.g. 'supplier:stock'")
    payload = models.ForeignKey(
        ImportPayload,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="imports",
        db_column="payload_id",
    )
    row_count = models.IntegerField(null=True, blank=True, help_text="Number of rows in payload")

    STATUS_CHOICES = [
        ("new", "New"),
        ("ok", "OK"),
        ("duplicate", "Duplicate"),
        ("transformed", "Transformed"),
        ("error", "Error"),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)

    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    last_comment = models.TextField(blank=True)

    class Meta:
        db_table = "harvester_import_raw"
        managed = False  # Table already exists in DB

    def __str__(self):
        return f"{self.dealer.code}:{self.source} @ {self.received_at.strftime('%Y-%m-%d %H:%M')}"

    @property
    def content_hash(self):
        """Get content hash from linked payload."""
        return self.payload.content_hash if self.payload else None

    @property
    def size_bytes(self):
        """Get size from linked payload."""
        return self.payload.size_bytes if self.payload else 0


class Country(models.Model):
    name = models.CharField(max_length=100, unique=True, db_index=True)
    code = models.CharField(max_length=3, blank=True)

    class Meta:
        db_table = "harvester_country"

    def __str__(self):
        return self.name


class Brand(models.Model):
    name = models.CharField(max_length=255, unique=True, db_index=True)
    country = models.ForeignKey(Country, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        db_table = "harvester_brand"

    def __str__(self):
        return self.name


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

    # --- Enrichment (single JSON field) ---
    # Structure: {
    #   "taxonomy": {"status": "done", "result": {...}, "tokens": 50, "at": "..."},
    #   "ner": {"status": "pending", "result": null},
    #   "params": {"status": "done", "result": {...}},
    #   "tech": {"status": "pending", "result": null},
    #   "kg": {"status": "done", "relations": [...]}
    # }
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


# =====================================================
# Price Models (Dealer-Specific)
# =====================================================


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


class Taxonomy(models.Model):
    """Registry of synchronized taxonomy files to Brain."""

    key = models.CharField(max_length=100, unique=True, help_text="e.g. categories, colors, sizes")
    name = models.CharField(max_length=255)
    brain_unit_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Last successfully synced Unit ID from Brain",
    )
    last_sync_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "harvester_taxonomy"
        verbose_name_plural = "Taxonomies"

    def __str__(self):
        return self.name


class TaxonomyTerm(models.Model):
    """
    Canonical taxonomy term (e.g. 'navy', 'tents', 'XL').
    Populated from Brain/YAMLs initially, then managed in Admin.
    """

    DOMAIN_CHOICES = [
        ("colors", "Colors"),
        ("sizes", "Sizes"),
        ("categories", "Categories"),
        ("brands", "Brands"),
    ]

    domain = models.CharField(max_length=50, choices=DOMAIN_CHOICES, db_index=True)
    slug = models.CharField(max_length=255, db_index=True, help_text="Canonical code (e.g. 'navy')")
    name = models.CharField(max_length=255, help_text="Human readable name")

    # Metadata for LLM context (e.g. "Also known as Dark Blue")
    description = models.TextField(blank=True)

    class Meta:
        db_table = "harvester_taxonomy_term"
        unique_together = ("domain", "slug")
        ordering = ["domain", "name"]

    def __str__(self):
        return f"[{self.domain}] {self.name} ({self.slug})"


class TaxonomyMapping(models.Model):
    """
    Mapping rule: Raw String -> Canonical Term.
    Used for normalization.
    """

    term = models.ForeignKey(TaxonomyTerm, on_delete=models.CASCADE, related_name="mappings")
    raw_value = models.CharField(
        max_length=500,
        db_index=True,
        help_text="Input string from supplier (normalized lowercase)",
    )

    SOURCE_CHOICES = [
        ("manual", "Manual"),
        ("llm", "LLM Proposal"),
        ("yaml", "YAML Import"),
        ("system", "System"),
    ]
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="system")
    is_approved = models.BooleanField(default=True, help_text="Only approved mappings are used in production")
    confidence = models.FloatField(default=1.0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "harvester_taxonomy_mapping"
        unique_together = ("term", "raw_value")

    def __str__(self):
        return f"'{self.raw_value}' -> {self.term.slug}"


from django.db.models import BooleanField, CharField, DateTimeField, IntegerField, JSONField, OneToOneField


class HoroshopSyncConfig(models.Model):
    """Конфігурація push-синхронізації Oscar → Horoshop."""

    class Meta:
        db_table = "harvester_horoshop_sync_config"
        verbose_name = "Horoshop Sync Config"
        verbose_name_plural = "Horoshop Sync Config"

    enabled = BooleanField("Увімкнути Push-синхронізацію", default=False)
    dry_run = BooleanField("Dry Run режим", default=True)
    batch_size = IntegerField("Розмір батчу", default=50)

    push_children_only = BooleanField("Push тільки CHILD", default=True)
    push_only_public = BooleanField("Push тільки публічні", default=True)

    sync_title = BooleanField("Синхронізувати назву", default=True)
    sync_description = BooleanField("Синхронізувати опис", default=True)
    sync_price = BooleanField("Синхронізувати ціни", default=True)
    sync_stock = BooleanField("Синхронізувати наявність", default=True)
    sync_visibility = BooleanField("Синхронізувати видимість", default=True)
    sync_seo = BooleanField("Синхронізувати SEO", default=False)
    sync_characteristics = BooleanField("Синхронізувати характеристики", default=False)
    sync_brand = BooleanField("Синхронізувати бренд", default=False)
    sync_primary_category = BooleanField("Синхронізувати основну категорію", default=False)
    sync_alt_categories = BooleanField("Синхронізувати додаткові категорії", default=False)
    sync_icons = BooleanField("Синхронізувати іконки", default=False)
    sync_slug = BooleanField("Синхронізувати slug", default=False)

    sync_images = BooleanField("Синхронізувати зображення", default=False)
    images_override = BooleanField("Перезаписати зображення", default=False)
    gallery_common_override = BooleanField("Перезаписати загальну галерею", default=False)
    images_source = CharField(max_length=20, default="oscar")

    last_sync_at = DateTimeField("Останній час синхронізації", null=True, blank=True)
    incremental_mode = BooleanField("Інкрементальна синхронізація", default=True)
    max_products_per_run = IntegerField("Максимум товарів за запуск", default=500)
    error_threshold = IntegerField("Поріг помилок для зупинки", default=50)


class HoroshopSyncLog(models.Model):
    """Журнал push-синхронізації."""

    class Meta:
        db_table = "harvester_horoshop_sync_log"
        ordering = ["-started_at"]

    started_at = DateTimeField(auto_now_add=True)
    finished_at = DateTimeField(null=True, blank=True)
    status = CharField(max_length=20, default="pending")
    products_pushed = IntegerField(default=0)
    products_created = IntegerField(default=0)
    products_updated = IntegerField(default=0)
    products_skipped = IntegerField(default=0)
    products_errored = IntegerField(default=0)
    images_uploaded = IntegerField(default=0)

    sync_config_snapshot = JSONField(default=dict)
    errors = JSONField(default=list)
    api_responses = JSONField(default=list)
    triggered_by = CharField(max_length=50, default="manual")


class HoroshopProductSyncStatus(models.Model):
    """Статус синхронізації конкретного товару."""

    class Meta:
        db_table = "harvester_horoshop_product_sync"

    product = OneToOneField("catalogue.Product", on_delete=models.CASCADE, related_name="horoshop_sync")
    last_pushed_at = DateTimeField(null=True, blank=True)
    last_push_status = CharField(max_length=20, default="never")
    last_push_error = models.TextField(blank=True)
    last_pushed_hash = CharField(max_length=64, blank=True)
    exclude_from_sync = BooleanField("Виключити", default=False)
