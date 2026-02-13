"""
Facet builder for PostgreSQL-based search.

Provides manual faceting (filters) since Haystack's automatic faceting is gone:
- Category counts
- Brand counts
- Price ranges/buckets
- Attribute value counts
"""

from django.db.models import Count, Min, Max, Q
from collections import OrderedDict

from oscar.core.loading import get_model

Category = get_model("catalogue", "Category")


class FacetBuilder:
    """
    Build facets (filters) from a product queryset.

    Usage:
        facets = FacetBuilder(queryset).get_all_facets()
    """

    def __init__(self, queryset):
        self.queryset = queryset

    def get_category_facets(self, limit=20):
        """Get category counts for products in queryset."""
        return list(
            self.queryset.values(
                "categories__id", "categories__name", "categories__slug"
            )
            .annotate(count=Count("id", distinct=True))
            .filter(count__gt=0, categories__id__isnull=False)
            .order_by("-count")[:limit]
        )

    def get_brand_facets(self, limit=20):
        """
        Get brand counts.

        Assumes brand is stored in metadata JSON field or as FK.
        Adjust based on your actual model structure.
        """
        # Option 1: If brand is a FK
        try:
            return list(
                self.queryset.filter(brand__isnull=False)
                .values("brand__id", "brand__name")
                .annotate(count=Count("id", distinct=True))
                .order_by("-count")[:limit]
            )
        except Exception:
            return []

    def get_price_range(self):
        """Get min/max price for price range facet."""
        from oscar.core.loading import get_model

        StockRecord = get_model("partner", "StockRecord")

        prices = StockRecord.objects.filter(product__in=self.queryset).aggregate(
            min_price=Min("price"), max_price=Max("price")
        )
        return prices

    def get_price_buckets(self):
        """Get price bucket counts."""
        from oscar.core.loading import get_model

        StockRecord = get_model("partner", "StockRecord")

        # Define price buckets (adjust for your currency/market)
        buckets = [
            (0, 1000, "До ₴1000"),
            (1000, 3000, "₴1000 - ₴3000"),
            (3000, 5000, "₴3000 - ₴5000"),
            (5000, 10000, "₴5000 - ₴10000"),
            (10000, None, "Понад ₴10000"),
        ]

        result = []
        for min_p, max_p, label in buckets:
            q = Q(price__gte=min_p)
            if max_p:
                q &= Q(price__lt=max_p)

            count = (
                StockRecord.objects.filter(product__in=self.queryset)
                .filter(q)
                .values("product")
                .distinct()
                .count()
            )

            if count > 0:
                result.append(
                    {
                        "label": label,
                        "min": min_p,
                        "max": max_p,
                        "count": count,
                    }
                )
        return result

    def get_all_facets(self):
        """Get all facets combined."""
        return {
            "categories": self.get_category_facets(),
            "price_range": self.get_price_range(),
            "price_buckets": self.get_price_buckets(),
            "brands": self.get_brand_facets(),
        }
