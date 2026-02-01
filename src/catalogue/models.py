"""ContextCommerce Catalogue Models.

Extends Oscar's catalogue models with:
- Brain integration (embedding_id, brain_unit_id)
- Semantic search (via pgvector)
- Harvester integration (harvester_id)
"""

from django.db import models
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from oscar.apps.catalogue.abstract_models import AbstractCategory, AbstractProduct


class Brand(models.Model):
    """Brand model with Brain Knowledge Graph integration."""

    name = models.CharField(_("Name"), max_length=255, unique=True, db_index=True)
    slug = models.SlugField(_("Slug"), max_length=255, unique=True)
    description_summary = models.TextField(
        _("Description Summary"), blank=True
    )  # Lexicon Output
    brain_node_id = models.CharField(max_length=64, blank=True)  # Graph Ref

    class Meta:
        db_table = "catalogue_brand"
        verbose_name = _("Brand")
        verbose_name_plural = _("Brands")

    def __str__(self):
        return self.name


class Category(AbstractCategory):
    """Category model extending Oscar's AbstractCategory.

    Oscar's AbstractCategory uses treebeard MP_Node (path, depth, numchild)
    which is fundamentally similar to LTREE for hierarchy.
    """

    is_ready_for_site = models.BooleanField(default=False)

    class Meta(AbstractCategory.Meta):
        db_table = "catalogue_category"


class Product(AbstractProduct):
    """Product model with semantic search and Brain integration.

    Key features:
    - Local vector search via pgvector (embedding field)
    - Brain KG integration (brain_unit_id)
    - Harvester SSoT link (harvester_id)
    """

    brand = models.ForeignKey(
        Brand,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name=_("Brand"),
        null=True,
        blank=True,
    )
    canonical_model_name = models.CharField(
        _("Canonical Model Name"), max_length=255, db_index=True, blank=True
    )
    canonical_variant = models.CharField(
        _("Canonical Variant"), max_length=255, blank=True
    )
    manufacturer_sku = models.CharField(
        _("Manufacturer SKU (MPN)"), max_length=128, db_index=True, blank=True
    )
    harvester_id = models.BigIntegerField(
        _("Harvester SSoT ID"), db_index=True, null=True, blank=True
    )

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

    # Content & History
    site_urls = models.JSONField(_("Site URL History"), default=list, blank=True)
    extra_attrs = models.JSONField(_("Extra Attributes"), default=dict, blank=True)

    # Brain Integration - legacy embedding reference
    brain_embedding_id = models.CharField(max_length=64, blank=True)

    # Phase 4: Local pgvector embedding for fast search
    # Note: For full pgvector support, uncomment when migrating:
    # from pgvector.django import VectorField
    # embedding = VectorField(dimensions=1536, null=True, blank=True)
    embedding_model = models.CharField(
        max_length=50, default="text-embedding-3-small", blank=True
    )
    embedding_updated_at = models.DateTimeField(null=True, blank=True)

    # Brain Unit reference for KG operations
    brain_unit_id = models.CharField(
        max_length=36, null=True, blank=True, db_index=True
    )

    class Meta(AbstractProduct.Meta):
        db_table = "catalogue_product"

    def __str__(self):
        return f"{self.brand.name if self.brand else ''} {self.title}"

    def get_content_for_embedding(self) -> str:
        """Generate content string for embedding."""
        brand_name = self.brand.name if self.brand else "N/A"
        return (
            f"Product: {self.title}. "
            f"Brand: {brand_name}. "
            f"SKU: {self.upc}. "
            f"{self.description or ''}"
        )

    async def update_embedding(self, embedding: list[float]) -> None:
        """Update product embedding and timestamp.

        This is called after embedding generation, typically via Temporal.
        """
        # Note: When VectorField is enabled, use:
        # self.embedding = embedding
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
            from pgvector.django import CosineDistance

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
            from django.contrib.postgres.search import SearchRank, SearchVector
            from pgvector.django import CosineDistance

            text_weight = 1 - semantic_weight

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


# Required for Oscar fork
from oscar.apps.catalogue.models import *  # noqa: F403, E402
