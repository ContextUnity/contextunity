"""
Search views for PostgreSQL FTS.

Provides:
- AutocompleteView: Live search suggestions using TrigramSimilarity
- FacetedSearchView: Full search results page (compatibility alias)
"""
from django.http import JsonResponse
from django.views import View
from django.views.generic import ListView
from django.contrib.postgres.search import TrigramSimilarity
from django.utils.translation import gettext_lazy as _

from oscar.core.loading import get_model

from .search_handlers import PostgresSearchHandler
from .facets import FacetBuilder

Product = get_model('catalogue', 'Product')


class AutocompleteView(View):
    """
    Autocomplete API for live search suggestions.
    
    Uses TrigramSimilarity for typo-tolerant matching.
    
    GET /search/autocomplete/?q=gore
    Returns: {"results": [{"id": 1, "title": "Gore-Tex Jacket", "url": "/...", "image": "..."}]}
    """
    
    min_query_length = 2
    max_results = 10
    similarity_threshold = 0.1
    
    def get(self, request):
        query = request.GET.get('q', '').strip()
        
        if len(query) < self.min_query_length:
            return JsonResponse({'results': []})
        
        # Trigram similarity search
        products = (
            Product.objects.browsable()
            .annotate(similarity=TrigramSimilarity('title', query))
            .filter(similarity__gt=self.similarity_threshold)
            .order_by('-similarity')[:self.max_results]
        )
        
        results = []
        for p in products:
            image_url = None
            primary_image = p.primary_image()
            if primary_image and hasattr(primary_image, 'original'):
                try:
                    image_url = primary_image.original.url
                except Exception:
                    pass
            
            results.append({
                'id': p.id,
                'title': p.title,
                'url': p.get_absolute_url(),
                'image': image_url,
                'similarity': round(p.similarity, 3),
            })
        
        return JsonResponse({'results': results})


class FacetedSearchView(ListView):
    """
    Full search results page using PostgreSQL FTS.
    
    Compatibility replacement for Oscar's Haystack-based FacetedSearchView.
    """
    template_name = 'oscar/search/results.html'
    context_object_name = 'results'
    paginate_by = 20
    
    def get_queryset(self):
        handler = PostgresSearchHandler(
            request=self.request,
            full_path=self.request.get_full_path(),
        )
        self._search_handler = handler
        return handler.get_results()
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        query = self.request.GET.get('q', '')
        context['query'] = query
        context['form'] = {'q': query}  # Minimal form compatibility
        context['suggestion'] = None
        
        # Build facets
        if hasattr(self, '_search_handler'):
            facet_builder = FacetBuilder(self._search_handler.get_queryset())
            context['facet_data'] = facet_builder.get_all_facets()
            context['has_facets'] = bool(context['facet_data'].get('categories'))
        else:
            context['facet_data'] = {}
            context['has_facets'] = False
        
        return context
