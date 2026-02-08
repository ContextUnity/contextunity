# Migration: Haystack/Whoosh → PostgreSQL Full-Text Search

## Overview

Replace Django Oscar's Haystack-based search with native PostgreSQL FTS.
This provides better performance, no external dependencies, and native Ukrainian language support.

**Target:** 100k+ products with sub-100ms search response times.

---

## Master Prompt (for LLM Code Generation)

Use this prompt to generate complete search architecture:

```markdown
# Project: Migration from Haystack to PostgreSQL FTS in Django Oscar

**Role:** You are a Senior Django Developer specializing in e-commerce and PostgreSQL.

**Task:** Provide a production-ready implementation to replace Django Oscar's Haystack search with native PostgreSQL Full-Text Search.

**Scope of Work:**
1. **SearchHandler:** A class `PostgresSearchHandler` that replaces Oscar's default. It must support:
   - `SearchVector` with weights: Title (A), Description (B), Attributes (C).
   - `SearchQuery` with 'websearch' or 'plain' parsing.
   - `SearchRank` for sorting.
2. **Faceting:** Implement a manual faceting system (category counts, price ranges, brand counts) using Django `Count` and `Q` objects, as Haystack's automatic faceting will no longer work.
3. **Autocomplete (Suggester):** A dedicated API view or method using `TrigramSimilarity` for "live search" suggestions.
4. **Integration:** - Override the `catalogue` app's `CatalogueView`.
   - Instructions to remove `django-haystack` from `INSTALLED_APPS` and settings.
5. **Database Optimization:** Provide a migration using `TrigramExtension`, `BtreeGinExtension`, and `GinIndex` on search fields.

**Constraints:**
- Use `django.contrib.postgres.search`.
- Maintain compatibility with `oscar.apps.catalogue.models.Product`.
- Ensure performance for up to 100k products.

**Output Structure:**
- `search/search_handlers.py`
- `search/views.py` (for autocomplete)
- `catalogue/views.py` (override)
- `migrations/xxxx_search_indexes.py`
- `settings_updates.py` (what to remove/add)
```

---

## Migration Checklist

| Етап | Що зробити | Навіщо |
|------|-----------|--------|
| 1. Очищення | Видалити `haystack` з `INSTALLED_APPS` та видалити `HAYSTACK_CONNECTIONS` | Прибрати залежність від Java/Elasticsearch |
| 2. Індекси | Створити `GinIndex` для поля `title` та `description` | Щоб пошук займав 10мс, а не 2 секунди |
| 3. Хендлер | Замінити `SearchHandler` у `CatalogueView` | Oscar почне брати дані з БД через Postgres FTS |
| 4. Фронтенд | Підключити JS до нового API `autocomplete_suggestions` | Отримати "живі" підказки під час введення |

---

## Architecture

```
src/search/
├── __init__.py
├── apps.py              # Django app config
├── search_handlers.py   # PostgresSearchHandler (replaces Haystack)
├── facets.py            # Manual faceting with Count/Q objects
├── views.py             # Autocomplete API endpoint
└── signals.py           # Search vector update signals (optional)

src/catalogue/
└── views.py             # Override CatalogueView, ProductCategoryView
```

## Step 1: Database Migration

Create migration for pg_trgm extension and GIN indexes:

```python
# src/catalogue/migrations/XXXX_search_indexes.py
from django.contrib.postgres.operations import (
    BtreeGinExtension,
    TrigramExtension,
)
from django.contrib.postgres.indexes import GinIndex
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('catalogue', 'XXXX_previous'),
    ]

    operations = [
        # Enable required PostgreSQL extensions
        TrigramExtension(),
        BtreeGinExtension(),
        
        # Add SearchVectorField to Product (optional - for pre-computed vectors)
        # migrations.AddField(
        #     model_name='product',
        #     name='search_vector',
        #     field=SearchVectorField(null=True),
        # ),
        
        # Add GIN indexes for full-text search
        migrations.AddIndex(
            model_name='product',
            index=GinIndex(
                fields=['title'],
                name='product_title_gin',
                opclasses=['gin_trgm_ops'],
            ),
        ),
        migrations.AddIndex(
            model_name='product',
            index=GinIndex(
                fields=['upc'],
                name='product_upc_gin', 
                opclasses=['gin_trgm_ops'],
            ),
        ),
    ]
```

## Step 2: PostgresSearchHandler

Core search handler that replaces Oscar's Haystack-based search:

```python
# src/search/search_handlers.py
from django.contrib.postgres.search import (
    SearchQuery,
    SearchRank,
    SearchVector,
    TrigramSimilarity,
)
from django.db.models import Q, F, Value, Count
from django.db.models.functions import Greatest

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


class PostgresSearchHandler:
    """
    PostgreSQL Full-Text Search handler for Oscar.
    
    Replaces Haystack with native PostgreSQL FTS:
    - SearchVector with weights (Title A, Description B, Attributes C)
    - SearchQuery with websearch/plain parsing
    - SearchRank for relevance ordering
    - TrigramSimilarity for typo tolerance
    """
    
    def __init__(self, request, full_path, categories=None):
        self.request = request
        self.full_path = full_path
        self.categories = categories
        self.query = request.GET.get('q', '').strip()
        
    def get_search_vector(self):
        """Build weighted search vector."""
        return (
            SearchVector('title', weight='A', config='simple') +
            SearchVector('upc', weight='A', config='simple') +
            SearchVector('description', weight='B', config='simple')
            # Add more fields as needed:
            # SearchVector('meta_title', weight='C', config='simple')
        )
    
    def get_search_query(self):
        """Parse user query into SearchQuery."""
        if not self.query:
            return None
        # websearch supports: quotes, AND, OR, - (exclude)
        return SearchQuery(self.query, config='simple', search_type='websearch')
    
    def get_queryset(self):
        """Get base queryset with optional category filtering."""
        qs = Product.objects.browsable().base_queryset()
        
        if self.categories:
            qs = qs.filter(categories__in=self.categories)
        
        return qs.distinct()
    
    def search(self):
        """Execute search and return ranked results."""
        qs = self.get_queryset()
        
        if not self.query:
            return qs.order_by('-date_updated')
        
        search_vector = self.get_search_vector()
        search_query = self.get_search_query()
        
        # Annotate with search ranking and trigram similarity
        qs = qs.annotate(
            search_rank=SearchRank(search_vector, search_query),
            title_similarity=TrigramSimilarity('title', self.query),
        ).annotate(
            # Combined relevance score
            relevance=Greatest(
                F('search_rank') * 2,  # Boost FTS matches
                F('title_similarity'),
                Value(0.0)
            )
        )
        
        # Filter: FTS match OR trigram similarity > threshold
        qs = qs.filter(
            Q(search_rank__gt=0.0) | 
            Q(title_similarity__gt=0.1)
        )
        
        # Order by relevance
        return qs.order_by('-relevance', '-date_updated')
    
    def get_results(self):
        """Main entry point - returns search results."""
        return self.search()
```

## Step 3: Manual Faceting

Replace Haystack's automatic faceting with manual Django queries:

```python
# src/search/facets.py
from django.db.models import Count, Min, Max, Q
from collections import OrderedDict

from oscar.core.loading import get_model

Category = get_model('catalogue', 'Category')


class FacetBuilder:
    """
    Build facets (filters) from a product queryset.
    
    Provides:
    - Category counts
    - Brand counts
    - Price ranges
    - Attribute value counts
    """
    
    def __init__(self, queryset):
        self.queryset = queryset
    
    def get_category_facets(self):
        """Get category counts for products in queryset."""
        return (
            self.queryset
            .values('categories__id', 'categories__name', 'categories__slug')
            .annotate(count=Count('id', distinct=True))
            .filter(count__gt=0)
            .order_by('-count')[:20]
        )
    
    def get_brand_facets(self):
        """Get brand counts from JSON metadata field."""
        # Assuming brand is stored in Product.metadata['brand']
        return (
            self.queryset
            .exclude(metadata__brand__isnull=True)
            .values('metadata__brand')
            .annotate(count=Count('id', distinct=True))
            .order_by('-count')[:20]
        )
    
    def get_price_range(self):
        """Get min/max price for price range facet."""
        from oscar.core.loading import get_model
        StockRecord = get_model('partner', 'StockRecord')
        
        prices = StockRecord.objects.filter(
            product__in=self.queryset
        ).aggregate(
            min_price=Min('price'),
            max_price=Max('price')
        )
        return prices
    
    def get_price_buckets(self):
        """Get price bucket counts."""
        from oscar.core.loading import get_model
        StockRecord = get_model('partner', 'StockRecord')
        
        buckets = [
            (0, 1000, 'Under ₴1000'),
            (1000, 3000, '₴1000 - ₴3000'),
            (3000, 5000, '₴3000 - ₴5000'),
            (5000, 10000, '₴5000 - ₴10000'),
            (10000, None, 'Over ₴10000'),
        ]
        
        result = []
        for min_p, max_p, label in buckets:
            q = Q(price__gte=min_p)
            if max_p:
                q &= Q(price__lt=max_p)
            
            count = StockRecord.objects.filter(
                product__in=self.queryset
            ).filter(q).values('product').distinct().count()
            
            if count > 0:
                result.append({
                    'label': label,
                    'min': min_p,
                    'max': max_p,
                    'count': count,
                })
        return result
    
    def get_all_facets(self):
        """Get all facets combined."""
        return {
            'categories': list(self.get_category_facets()),
            'price_range': self.get_price_range(),
            'price_buckets': self.get_price_buckets(),
            # 'brands': list(self.get_brand_facets()),
        }
```

## Step 4: Autocomplete API

Trigram-based autocomplete for "live search":

```python
# src/search/views.py
from django.http import JsonResponse
from django.views import View
from django.contrib.postgres.search import TrigramSimilarity

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


class AutocompleteView(View):
    """
    Autocomplete API for live search suggestions.
    
    Uses TrigramSimilarity for typo-tolerant matching.
    
    GET /search/autocomplete/?q=gore
    Returns: [{"title": "Gore-Tex Jacket", "url": "/...", "price": "1500"}]
    """
    
    def get(self, request):
        query = request.GET.get('q', '').strip()
        
        if len(query) < 2:
            return JsonResponse({'results': []})
        
        # Trigram similarity search
        products = (
            Product.objects.browsable()
            .annotate(similarity=TrigramSimilarity('title', query))
            .filter(similarity__gt=0.1)
            .order_by('-similarity')[:10]
        )
        
        results = [
            {
                'id': p.id,
                'title': p.title,
                'url': p.get_absolute_url(),
                'image': p.primary_image().original.url if p.primary_image() else None,
            }
            for p in products
        ]
        
        return JsonResponse({'results': results})
```

## Step 5: Override CatalogueView

Override Oscar's catalogue views to use PostgresSearchHandler:

```python
# src/catalogue/views.py
from django.views.generic import ListView
from django.contrib import messages
from django.shortcuts import redirect, get_object_or_404
from django.http import Http404, HttpResponsePermanentRedirect
from django.utils.translation import gettext_lazy as _
from urllib.parse import quote

from oscar.core.loading import get_model, get_class

from src.search.search_handlers import PostgresSearchHandler
from src.search.facets import FacetBuilder

Product = get_model('catalogue', 'Product')
Category = get_model('catalogue', 'Category')


class CatalogueView(ListView):
    """
    Browse all products using PostgreSQL FTS.
    """
    model = Product
    template_name = 'oscar/catalogue/browse.html'
    context_object_name = 'products'
    paginate_by = 20
    
    def get_queryset(self):
        handler = PostgresSearchHandler(
            request=self.request,
            full_path=self.request.get_full_path(),
        )
        self.search_handler = handler
        return handler.get_results()
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['query'] = self.request.GET.get('q', '')
        context['summary'] = _('All products')
        
        # Build facets
        facet_builder = FacetBuilder(self.get_queryset())
        context['facet_data'] = facet_builder.get_all_facets()
        context['has_facets'] = bool(context['facet_data'].get('categories'))
        
        return context


class ProductCategoryView(ListView):
    """
    Browse products in a category using PostgreSQL FTS.
    """
    model = Product
    template_name = 'oscar/catalogue/category.html'
    context_object_name = 'products'
    paginate_by = 20
    enforce_paths = True
    
    def get(self, request, *args, **kwargs):
        self.category = self.get_category()
        
        if not self.is_viewable(self.category, request):
            raise Http404()
        
        potential_redirect = self.redirect_if_necessary(
            request.path, self.category
        )
        if potential_redirect:
            return potential_redirect
        
        try:
            return super().get(request, *args, **kwargs)
        except Http404:
            messages.error(request, _('The given page number was invalid.'))
            return redirect(self.category.get_absolute_url())
    
    def get_category(self):
        return get_object_or_404(Category, pk=self.kwargs['pk'])
    
    def is_viewable(self, category, request):
        return category.is_public or request.user.is_staff
    
    def redirect_if_necessary(self, current_path, category):
        if self.enforce_paths:
            expected_path = category.get_absolute_url()
            if expected_path != quote(current_path):
                return HttpResponsePermanentRedirect(expected_path)
    
    def get_queryset(self):
        categories = self.category.get_descendants_and_self()
        
        handler = PostgresSearchHandler(
            request=self.request,
            full_path=self.request.get_full_path(),
            categories=categories,
        )
        self.search_handler = handler
        return handler.get_results()
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['category'] = self.category
        context['query'] = self.request.GET.get('q', '')
        
        # Build facets
        facet_builder = FacetBuilder(self.get_queryset())
        context['facet_data'] = facet_builder.get_all_facets()
        context['has_facets'] = bool(context['facet_data'].get('categories'))
        
        return context
```

## Step 6: Settings Updates

```python
# config/settings.py - CHANGES

# REMOVE from INSTALLED_APPS:
# "oscar.apps.search.apps.SearchConfig",

# ADD to INSTALLED_APPS (at same position):
"src.search.apps.SearchConfig",

# REMOVE entirely:
# HAYSTACK_CONNECTIONS = {...}
# OSCAR_SEARCH_FACETS = {...}

# ADD:
# PostgreSQL FTS doesn't require additional settings
# Facets are configured in src/search/facets.py
```

## Step 7: URL Configuration

```python
# config/urls.py - ADD

from src.search.views import AutocompleteView

urlpatterns = [
    # ... existing patterns ...
    path('search/autocomplete/', AutocompleteView.as_view(), name='autocomplete'),
]
```

## Step 8: Remove Haystack

```bash
# Remove from dependencies
uv remove django-haystack whoosh

# Delete obsolete files
rm -rf whoosh_index/
rm src/catalogue/search_indexes.py  # if exists
```

## Step 9: Run Migration

```bash
# Create and apply migration
cd contextcommerce
uv run python manage.py makemigrations catalogue --name pg_search_indexes
uv run python manage.py migrate
```

## Performance Optimizations

### Pre-computed SearchVector (Optional)

For large catalogs (50k+ products), add a pre-computed SearchVectorField:

```python
# src/catalogue/models.py
from django.contrib.postgres.search import SearchVectorField
from django.contrib.postgres.indexes import GinIndex

class Product(AbstractProduct):
    search_vector = SearchVectorField(null=True)
    
    class Meta:
        indexes = [
            GinIndex(fields=['search_vector']),
        ]
```

Update via trigger or management command:
```python
# Management command to rebuild search vectors
Product.objects.update(
    search_vector=(
        SearchVector('title', weight='A', config='simple') +
        SearchVector('description', weight='B', config='simple')
    )
)
```

### Batch Update After Sync

Add to sync.py after bulk import:

```python
def refresh_search_vectors():
    """Rebuild search vectors after bulk import."""
    from django.db import connection
    with connection.cursor() as cursor:
        # If using pre-computed SearchVectorField
        cursor.execute("""
            UPDATE catalogue_product 
            SET search_vector = 
                setweight(to_tsvector('simple', coalesce(title, '')), 'A') ||
                setweight(to_tsvector('simple', coalesce(upc, '')), 'A') ||
                setweight(to_tsvector('simple', coalesce(description, '')), 'B')
        """)
```

## Testing

```python
# src/search/tests.py
from django.test import TestCase
from oscar.core.loading import get_model

from src.search.search_handlers import PostgresSearchHandler

Product = get_model('catalogue', 'Product')


class PostgresSearchHandlerTest(TestCase):
    def test_empty_query_returns_all(self):
        handler = PostgresSearchHandler(self.request, '/')
        results = handler.get_results()
        self.assertEqual(results.count(), Product.objects.browsable().count())
    
    def test_search_by_title(self):
        handler = PostgresSearchHandler(self.request, '/?q=gore-tex')
        results = handler.get_results()
        self.assertTrue(all('gore' in p.title.lower() for p in results[:5]))
    
    def test_trigram_typo_tolerance(self):
        handler = PostgresSearchHandler(self.request, '/?q=goretex')  # typo
        results = handler.get_results()
        self.assertGreater(results.count(), 0)
```

## Rollback Plan

If issues occur, revert to Haystack:

1. Restore `oscar.apps.search.apps.SearchConfig` in INSTALLED_APPS
2. Restore HAYSTACK_CONNECTIONS settings
3. Reinstall: `uv add django-haystack whoosh`
4. Rebuild index: `python manage.py rebuild_index`
