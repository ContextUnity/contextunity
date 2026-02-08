"""
PostgreSQL Full-Text Search handler for Oscar.

Replaces Haystack with native PostgreSQL FTS:
- SearchVector with weights (Title A, Description B, Attributes C)
- SearchQuery with websearch/plain parsing
- SearchRank for relevance ordering
- TrigramSimilarity for typo tolerance
"""
from django.contrib.postgres.search import (
    SearchQuery,
    SearchRank,
    SearchVector,
    TrigramSimilarity,
)
from django.db.models import Q, F, Value
from django.db.models.functions import Greatest

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


class PostgresSearchHandler:
    """
    PostgreSQL Full-Text Search handler for Oscar.
    
    Usage:
        handler = PostgresSearchHandler(request, full_path, categories=None)
        results = handler.get_results()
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
        )
    
    def get_search_query(self):
        """Parse user query into SearchQuery."""
        if not self.query:
            return None
        # websearch supports: quotes, AND, OR, - (exclude)
        try:
            return SearchQuery(self.query, config='simple', search_type='websearch')
        except Exception:
            # Fallback to plain if websearch parsing fails
            return SearchQuery(self.query, config='simple', search_type='plain')
    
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
            Q(title_similarity__gt=0.2)
        )
        
        # Order by relevance
        return qs.order_by('-relevance', '-date_updated')
    
    def get_results(self):
        """Main entry point - returns search results."""
        return self.search()
