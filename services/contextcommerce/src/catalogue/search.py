"""Product semantic search using django-pgvector.

Provides fast local vector search without gRPC overhead.
This complements Brain gRPC for taxonomy/KG operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List

from django.db import models
from django.db.models import F

if TYPE_CHECKING:
    from django.db.models import QuerySet


class ProductSearchMixin(models.Model):
    """Mixin that adds semantic search capabilities to Product model.

    Uses pgvector for fast local vector search. Embeddings are also
    synced to Brain for KG operations via Temporal workflows.
    """

    # Vector embedding for LOCAL semantic search
    # Dimension 1536 = OpenAI text-embedding-3-small
    embedding = models.BinaryField(null=True, blank=True)
    embedding_model = models.CharField(max_length=50, default="text-embedding-3-small")
    embedding_updated_at = models.DateTimeField(null=True, blank=True)

    # Reference to Brain record (for KG operations)
    brain_unit_id = models.CharField(
        max_length=36, null=True, blank=True, db_index=True
    )

    class Meta:
        abstract = True

    @classmethod
    def semantic_search(
        cls,
        query_embedding: List[float],
        limit: int = 10,
    ) -> "QuerySet":
        """Local vector search - fast, no gRPC overhead.

        Args:
            query_embedding: Query embedding vector (1536 dimensions).
            limit: Maximum results to return.

        Returns:
            QuerySet annotated with 'distance' field, ordered by similarity.
        """
        try:
            from pgvector.django import CosineDistance

            return (
                cls.objects.filter(embedding__isnull=False)
                .annotate(distance=CosineDistance("embedding", query_embedding))
                .order_by("distance")[:limit]
            )
        except ImportError:
            # pgvector not installed, return empty
            return cls.objects.none()

    @classmethod
    def hybrid_search(
        cls,
        query: str,
        query_embedding: List[float],
        limit: int = 10,
        semantic_weight: float = 0.7,
    ) -> "QuerySet":
        """Combine full-text and semantic search - local only.

        Args:
            query: Text query for full-text search.
            query_embedding: Embedding for semantic similarity.
            limit: Maximum results.
            semantic_weight: Weight for semantic vs text (0-1).

        Returns:
            QuerySet with hybrid_score annotation.
        """
        try:
            from django.contrib.postgres.search import SearchRank, SearchVector
            from pgvector.django import CosineDistance

            text_weight = 1 - semantic_weight

            return (
                cls.objects.filter(embedding__isnull=False)
                .annotate(
                    text_rank=SearchRank(SearchVector("title", "description"), query),
                    vector_distance=CosineDistance("embedding", query_embedding),
                    # Hybrid score: semantic + text (higher is better)
                    hybrid_score=(semantic_weight * (1 - F("vector_distance")))
                    + (text_weight * F("text_rank")),
                )
                .order_by("-hybrid_score")[:limit]
            )
        except ImportError:
            return cls.objects.none()


__all__ = ["ProductSearchMixin"]
