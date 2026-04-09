"""cu.commerce Catalogue Models.

Extends Oscar's catalogue models with:
- Brain integration (embedding_id, brain_unit_id)
- Semantic search (via pgvector)
- Harvester integration (harvester_id)

i18n Strategy:
- Primary fields (name, title, description) = Ukrainian (canonical)
- translations JSONField = {"en": {...}, "de": {...}} for other languages
- Primary language configurable via Wagtail Settings > Language Settings
"""

from django.db import models
from django.utils.translation import gettext_lazy as _
from oscar.apps.catalogue.abstract_models import (
    AbstractAttributeOption,
    AbstractAttributeOptionGroup,
    AbstractCategory,
    AbstractProduct,
    AbstractProductAttribute,
    AbstractProductAttributeValue,
    AbstractProductClass,
)

from cu.commerce.core.translations import TranslationMixin

# Brand and Technology snippets in src_wiki for Product linking
# Product.brand -> FK(Brand snippet)
# Product.technologies -> M2M(Technology snippet)
# Optional wiki Pages extend snippets with rich content


class Category(TranslationMixin, AbstractCategory):
    """Category model extending Oscar's AbstractCategory.

    Oscar's AbstractCategory uses treebeard MP_Node (path, depth, numchild)
    which is fundamentally similar to LTREE for hierarchy.

    i18n: name/description = Ukrainian (primary), translations for en/de/etc.

    Inherited from AbstractCategory:
        - name, slug, description, long_description
        - meta_title, meta_description
        - image (ImageField)
        - is_public, ancestors_are_public
        - path, depth, numchild (treebeard)
    """

    is_ready_for_site = models.BooleanField(default=False)

    # External system ID (e.g., Horoshop page ID)
    external_id = models.CharField(
        _("External ID"),
        max_length=100,
        db_index=True,
        blank=True,
        help_text=_("ID in external system (Horoshop, etc.)"),
    )

    translations = models.JSONField(
        _("Translations"),
        default=dict,
        blank=True,
        help_text=_(
            '{"lang_code": {"name": "...", "slug": "...", "description": "...", "meta_title": "...", "meta_description": "..."}}'
        ),
    )

    # Horoshop image URL (original source, before local download)
    image_url = models.URLField(
        _("Image URL"),
        max_length=500,
        blank=True,
        help_text=_("Original image URL from Horoshop"),
    )

    # Slug history for SEO-safe renames (301 redirects)
    # Structure: [{"slug": "old-slug", "changed_at": "2026-02-08T12:00:00"}]
    slug_history = models.JSONField(
        _("Slug History"),
        default=list,
        blank=True,
        help_text=_("Previous slugs for 301 redirects"),
    )

    class Meta(AbstractCategory.Meta):
        db_table = "catalogue_category"

    def change_slug(self, new_slug: str) -> None:
        """Change slug, saving old slug to history for 301 redirects."""
        from django.utils import timezone

        if self.slug and self.slug != new_slug:
            history = self.slug_history or []
            # Don't duplicate
            existing_slugs = {h["slug"] for h in history}
            if self.slug not in existing_slugs:
                history.append(
                    {
                        "slug": self.slug,
                        "changed_at": timezone.now().isoformat(),
                    }
                )
            self.slug_history = history
        self.slug = new_slug

    def move_to_parent(self, new_parent: "Category | None") -> None:
        """Move category to a new parent using treebeard API.

        This changes the category's position in the tree.
        Saves old full_name path to slug_history for redirects.
        """
        from django.utils import timezone

        # Save old path for redirect
        old_full = self.full_name
        history = self.slug_history or []
        history.append(
            {
                "slug": self.slug,
                "full_name": old_full,
                "moved_at": timezone.now().isoformat(),
                "type": "parent_change",
            }
        )
        self.slug_history = history
        self.save(update_fields=["slug_history"])

        if new_parent:
            self.move(new_parent, pos="last-child")
        else:
            # Move to root
            self.move(Category.get_first_root_node(), pos="last-sibling")


class Product(TranslationMixin, AbstractProduct):
    """Product model with semantic search and Brain integration.

    Key features:
    - Local vector search via pgvector (embedding field)
    - Brain KG integration (brain_unit_id)
    - Harvester SSoT link (harvester_id)
    - i18n: title/description = Ukrainian (primary), translations for en/de/etc.

    Note: 'title' and 'description' contain the canonical (Ukrainian) content.
    Use get_title('en') for English translation with fallback to Ukrainian.
    """

    translations = models.JSONField(
        _("Translations"),
        default=dict,
        blank=True,
        help_text=_('{"lang_code": {"title": "...", "description": "...", "slug": "..."}}'),
    )

    # Brand - link to Brand snippet (not Page)
    brand = models.ForeignKey(
        "src_wiki.Brand",
        on_delete=models.SET_NULL,
        related_name="products",
        verbose_name=_("Brand"),
        null=True,
        blank=True,
    )

    # Technologies - ManyToMany to Technology snippet (not Page)
    technologies = models.ManyToManyField(
        "src_wiki.Technology",
        blank=True,
        related_name="products",
        verbose_name=_("Technologies"),
        help_text="Technologies used in this product (Gore-Tex, Vibram, etc.)",
    )

    # Catalog pages where this product appears
    # Links to wiki.BrandCatalogPage
    catalog_pages = models.ManyToManyField(
        "src_wiki.BrandCatalogPage",
        blank=True,
        related_name="products",
        verbose_name=_("Catalog Pages"),
        help_text="Brand catalog pages where this product appears",
    )
    canonical_model_name = models.CharField(_("Canonical Model Name"), max_length=255, db_index=True, blank=True)
    canonical_variant = models.CharField(_("Canonical Variant"), max_length=255, blank=True)
    manufacturer_sku = models.CharField(_("Manufacturer SKU (MPN)"), max_length=128, db_index=True, blank=True)
    harvester_id = models.BigIntegerField(_("Harvester SSoT ID"), db_index=True, null=True, blank=True)

    gender = models.CharField(
        _("Gender"),
        max_length=20,
        choices=[
            ("men", _("Men")),
            ("women", _("Women")),
            ("unisex", _("Unisex")),
            ("kids", _("Kids")),
        ],
        blank=True,
    )

    # Pricing — sale_price is the discounted price (when on promotion)
    # Retail price lives in StockRecord.price (Oscar standard)
    # When sale_price is set and < StockRecord.price → product is on sale
    sale_price = models.DecimalField(
        _("Sale Price"),
        decimal_places=2,
        max_digits=12,
        blank=True,
        null=True,
        help_text=_("Discounted price (lower than retail). When set, retail price is shown crossed out."),
    )

    # Content & History
    site_urls = models.JSONField(_("Site URL History"), default=list, blank=True)
    extra_attrs = models.JSONField(_("Extra Attributes"), default=dict, blank=True)

    # Category metadata: primary category + URL history for redirects
    # Uses Oscar's standard ProductCategory M2M for categories list
    # This JSON tracks which is "primary" and old URLs for 301 redirects
    # Structure: {"primary_id": 123, "url_history": [{"path": "/old/", "moved_at": "..."}]}
    category_meta = models.JSONField(
        _("Category Metadata"),
        default=dict,
        blank=True,
        help_text=_('{"primary_id": category_id, "url_history": [...]}'),
    )

    # Brain Integration - legacy embedding reference
    brain_embedding_id = models.CharField(max_length=64, blank=True)

    # Phase 4: Local pgvector embedding for fast search
    # Note: For full pgvector support, uncomment when migrating:
    # from pgvector.django import VectorField
    # embedding = VectorField(dimensions=1536, null=True, blank=True)
    embedding_model = models.CharField(max_length=50, default="text-embedding-3-small", blank=True)
    embedding_updated_at = models.DateTimeField(null=True, blank=True)

    # Brain Unit reference for KG operations
    brain_unit_id = models.CharField(max_length=36, null=True, blank=True, db_index=True)

    # Gardener normalization results
    # Stores: product_type, model_name, manufacturer_sku, normalized_category,
    #         normalized_color, original_color, normalized_size, gender,
    #         gardener_version, normalized_at
    normalized_data = models.JSONField(
        _("Normalized Data"),
        default=dict,
        blank=True,
        help_text=_("Gardener normalization results for matching and search."),
    )

    class Meta(AbstractProduct.Meta):
        db_table = "catalogue_product"

    def __str__(self):
        return f"{self.brand.name if self.brand else ''} {self.title}"

    # =========================================
    # Primary/Secondary Category Methods
    # =========================================

    @property
    def primary_category(self) -> "Category | None":
        """Get the primary category for URL generation.

        Returns the category marked as primary in category_meta,
        or falls back to the first category if not set.
        """
        primary_id = self.category_meta.get("primary_id")
        if primary_id:
            return self.categories.filter(id=primary_id).first()
        # Fallback to first category
        return self.categories.first()

    @property
    def secondary_categories(self):
        """Get all non-primary categories."""
        primary_id = self.category_meta.get("primary_id")
        if primary_id:
            return self.categories.exclude(id=primary_id)
        # If no primary set, all except first are secondary
        first = self.categories.first()
        if first:
            return self.categories.exclude(id=first.id)
        return self.categories.none()

    def set_primary_category(self, category: "Category", save_history: bool = True) -> None:
        """Change primary category, optionally saving old URL for redirect.

        Args:
            category: The new primary category
            save_history: If True, save old URL for 301 redirect
        """
        from django.utils import timezone

        # Ensure category is in M2M relationship
        if not self.categories.filter(id=category.id).exists():
            self.categories.add(category)

        # Save old URL to history if changing primary
        if save_history:
            old_primary = self.primary_category
            if old_primary and old_primary.id != category.id:
                old_url = self.get_absolute_url()
                history = self.category_meta.setdefault("url_history", [])
                history.append(
                    {
                        "path": old_url,
                        "from_category_id": old_primary.id,
                        "moved_at": timezone.now().isoformat(),
                    }
                )

        # Set new primary
        self.category_meta["primary_id"] = category.id
        self.save(update_fields=["category_meta"])

    def add_secondary_category(self, category: "Category") -> None:
        """Add a secondary (non-primary) category."""
        self.categories.add(category)

    def get_absolute_url(self) -> str:
        """Generate URL for product detail page.

        Uses Oscar's standard format: /catalogue/{slug}_{pk}/
        This matches the 'catalogue:detail' URL pattern.
        """
        from django.urls import reverse

        return reverse("catalogue:detail", kwargs={"product_slug": self.slug, "pk": self.pk})

    def get_url_history(self) -> list[dict]:
        """Get URL history for redirect checking."""
        return self.category_meta.get("url_history", [])

    def check_url_redirect(self, path: str) -> str | None:
        """Check if path needs redirect (is in URL history).

        Returns new URL if redirect needed, None otherwise.
        """
        for entry in self.get_url_history():
            if entry.get("path") == path:
                return self.get_absolute_url()
        return None

    def get_content_for_embedding(self) -> str:
        """Generate content string for embedding."""
        brand_name = self.brand.name if self.brand else "N/A"
        return f"Product: {self.title}. Brand: {brand_name}. SKU: {self.upc}. {self.description or ''}"

    async def update_embedding(self, embedding: list[float]) -> None:
        """Update product embedding and timestamp.

        This is called after embedding generation, typically via Huey brain sync tasks.
        """
        # Note: When VectorField is enabled, use:
        # self.embedding = embedding
        from django.utils import timezone

        self.embedding_updated_at = timezone.now()
        self._skip_brain_sync = True  # Avoid recursive sync
        await self.asave(update_fields=["embedding_updated_at"])

    @classmethod
    def semantic_search(cls, query_embedding: list[float], limit: int = 10):
        """Local vector search using pgvector.

        Fast local search, no gRPC overhead.
        Falls back gracefully if pgvector not configured.

        Args:
            query_embedding: Query embedding (1536 dimensions).
            limit: Maximum results.

        Returns:
            QuerySet annotated with 'distance' field.
        """
        try:
            from pgvector.django import CosineDistance  # noqa: F401

            # Note: Enable when VectorField is added to model
            # return (
            #     cls.objects.filter(embedding__isnull=False)
            #     .annotate(distance=CosineDistance("embedding", query_embedding))
            #     .order_by("distance")[:limit]
            # )
            return cls.objects.none()  # Placeholder until VectorField migration
        except ImportError:
            return cls.objects.none()

    @classmethod
    def hybrid_search(
        cls,
        query: str,
        query_embedding: list[float],
        limit: int = 10,
        semantic_weight: float = 0.7,
    ):
        """Hybrid full-text + semantic search.

        Combines:
        - Full-text PostgreSQL search on title/description
        - Semantic similarity via pgvector

        Args:
            query: Text query for full-text.
            query_embedding: Embedding for semantic.
            limit: Max results.
            semantic_weight: Weight 0-1 for semantic vs text.

        Returns:
            QuerySet with hybrid_score annotation.
        """
        try:
            from django.contrib.postgres.search import SearchRank, SearchVector  # noqa: F401
            from pgvector.django import CosineDistance  # noqa: F401

            _text_weight = 1 - semantic_weight  # noqa: F841

            # Note: Enable when VectorField is added
            # return (
            #     cls.objects.filter(embedding__isnull=False)
            #     .annotate(
            #         text_rank=SearchRank(SearchVector("title", "description"), query),
            #         vector_distance=CosineDistance("embedding", query_embedding),
            #         hybrid_score=(semantic_weight * (1 - F("vector_distance")))
            #         + (text_weight * F("text_rank")),
            #     )
            #     .order_by("-hybrid_score")[:limit]
            # )
            return cls.objects.none()  # Placeholder
        except ImportError:
            return cls.objects.none()


# ============================================================
# Oscar Model Extensions with JSONField Translations
# ============================================================
#
# Translation strategy:
# - `name` field = English (canonical, from Oscar abstract)
# - `translations` JSONField = {"uk": "Назва", "de": "Name", ...}
#
# To get translated value:
#   obj.get_name('uk')  # Returns Ukrainian or falls back to English
#   obj.get_name()      # Returns English (canonical name)
#
# This approach:
# - Language-agnostic (no hardcoded language codes)
# - Works with Oscar's existing name field
# - No extra tables (unlike django-parler)
# - Infinitely extensible languages
# - No migrations needed to add languages


class ProductClass(TranslationMixin, AbstractProductClass):
    """ProductClass with JSON translations.

    name = English name (from Oscar abstract)
    translations = {"uk": "Українська назва", "de": "Deutscher Name"}
    """

    external_id = models.CharField(
        _("External ID"),
        max_length=100,
        db_index=True,
        blank=True,
        help_text=_("Horoshop template ID"),
    )
    translations = models.JSONField(
        _("Translations"),
        default=dict,
        blank=True,
        help_text=_('{"uk": "Назва українською", "de": "German name"}'),
    )

    class Meta(AbstractProductClass.Meta):
        app_label = "catalogue"


class ProductAttribute(TranslationMixin, AbstractProductAttribute):
    """ProductAttribute with JSON translations and source mapping.

    source_keys: maps external system attribute keys to this attribute.
        Format: {"horoshop": "brend", "prom": "brand_name", ...}
        Used by sync connectors to look up the correct Oscar attribute
        for a given source system's characteristic key.

    needs_review: True for auto-generated attributes that haven't been
        manually verified. These usually have camelCase-derived names
        that need proper translation/naming.
    """

    translations = models.JSONField(_("Translations"), default=dict, blank=True)
    source_keys = models.JSONField(
        _("Source Keys"),
        default=dict,
        blank=True,
        help_text=_('Maps source system keys to this attribute. Example: {"horoshop": "brend", "prom": "brand_name"}'),
    )
    needs_review = models.BooleanField(
        _("Needs Review"),
        default=False,
        help_text=_("Auto-generated attribute that needs manual naming/translation review"),
    )

    class Meta(AbstractProductAttribute.Meta):
        app_label = "catalogue"


class ProductAttributeValue(TranslationMixin, AbstractProductAttributeValue):
    """ProductAttributeValue with JSON translations for multilingual values.

    Canonical value (value_text etc.) = Ukrainian (primary language).
    translations JSONField stores other languages:
        {"en": {"value_text": "English value"}}
    """

    translations = models.JSONField(_("Translations"), default=dict, blank=True)

    def get_value_text(self, lang: str | None = None) -> str:
        """Get translated text value."""
        return self.get_translated("value_text", lang)

    class Meta(AbstractProductAttributeValue.Meta):
        app_label = "catalogue"


class AttributeOptionGroup(TranslationMixin, AbstractAttributeOptionGroup):
    """AttributeOptionGroup with JSON translations.

    Example: name="Color", translations={"uk": "Колір"}
    Maps to Horoshop Reference Book.
    """

    external_id = models.CharField(
        _("External ID"),
        max_length=100,
        db_index=True,
        blank=True,
        help_text=_("Horoshop reference book ID"),
    )
    translations = models.JSONField(_("Translations"), default=dict, blank=True)

    class Meta(AbstractAttributeOptionGroup.Meta):
        app_label = "catalogue"


class AttributeOption(TranslationMixin, AbstractAttributeOption):
    """AttributeOption with JSON translations.

    Example: option="Black", translations={"uk": {"option": "Чорний", "slug": "chornyi"}}
    Maps to Horoshop Reference Value.
    """

    external_id = models.CharField(
        _("External ID"),
        max_length=100,
        db_index=True,
        blank=True,
        help_text=_("Horoshop reference value ID"),
    )
    translations = models.JSONField(_("Translations"), default=dict, blank=True)

    def get_option(self, lang: str | None = None) -> str:
        """Get translated option value, falling back to English.

        Args:
            lang: Language code. None = English canonical.
        """
        if lang is None:
            return self.option

        translations = self.translations or {}
        if lang in translations:
            data = translations[lang]
            if isinstance(data, str):
                return data
            elif isinstance(data, dict) and "option" in data:
                return data["option"]
        return self.option

    def get_slug(self, lang: str | None = None) -> str:
        """Get translated slug, falling back to English option slugified."""
        from django.utils.text import slugify

        from cu.commerce.core.translations import make_slug

        if lang is None:
            return slugify(self.option)

        translations = self.translations or {}
        if lang in translations:
            data = translations[lang]
            if isinstance(data, dict):
                if "slug" in data:
                    return data["slug"]
                if "option" in data:
                    return make_slug(data["option"], transliterate=True)
        return slugify(self.option)

    class Meta(AbstractAttributeOption.Meta):
        app_label = "catalogue"


class PatchAuditLog(models.Model):
    """Audit trail for AI and manual patches to product fields.

    Tracks every change made via AI Copilot or bulk operations,
    including old/new values, confidence scores, and provenance.
    """

    APPLIED_BY_CHOICES = [
        ("user", "User"),
        ("auto", "Auto-applied"),
        ("ai", "AI Agent"),
    ]

    product = models.ForeignKey(
        "catalogue.Product",
        on_delete=models.CASCADE,
        related_name="patch_audit_logs",
    )
    user = models.ForeignKey(
        "auth.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    patch_type = models.CharField(
        max_length=50,
        db_index=True,
        help_text="E.g. CATALOG_PATCH_TITLE, CATALOG_PATCH_DESCRIPTION",
    )
    field_name = models.CharField(max_length=100)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)

    confidence = models.FloatField(null=True, blank=True)
    sources = models.JSONField(
        default=list,
        blank=True,
        help_text="Provenance: which agent/tool produced the patch",
    )

    applied_at = models.DateTimeField(auto_now_add=True)
    applied_by = models.CharField(
        max_length=20,
        choices=APPLIED_BY_CHOICES,
        default="user",
    )

    class Meta:
        db_table = "catalogue_patch_audit_log"
        ordering = ["-applied_at"]
        indexes = [
            models.Index(fields=["product", "-applied_at"]),
            models.Index(fields=["patch_type"]),
        ]

    def __str__(self):
        return f"Patch {self.patch_type} on Product#{self.product_id} ({self.applied_by})"


# Required for Oscar fork
from oscar.apps.catalogue.models import *  # noqa: F403, E402
