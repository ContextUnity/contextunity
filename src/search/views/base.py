"""
BaseSearchView - Oscar expects this at search.views.base
"""
from django.views.generic import ListView
from django.conf import settings

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


class BaseSearchView(ListView):
    """
    Base search view for PostgreSQL FTS.
    
    Replaces Haystack's FacetedSearchView.
    """
    model = Product
    paginate_by = getattr(settings, 'OSCAR_PRODUCTS_PER_PAGE', 20)
    context_object_name = 'products'
    form_name = 'form'
    
    def get_queryset(self):
        from src.search.search_handlers import PostgresSearchHandler
        
        handler = PostgresSearchHandler(
            request=self.request,
            full_path=self.request.get_full_path(),
        )
        self._search_handler = handler
        return handler.get_results()
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        from src.search.facets import FacetBuilder
        
        context['query'] = self.request.GET.get('q', '')
        
        if hasattr(self, '_search_handler'):
            facet_builder = FacetBuilder(self._search_handler.get_queryset())
            context['facet_data'] = facet_builder.get_all_facets()
            context['has_facets'] = bool(context['facet_data'].get('categories'))
            context['facets'] = {'fields': context['facet_data']}
        else:
            context['facet_data'] = {}
            context['has_facets'] = False
            context['facets'] = {'fields': {}}
        
        context['selected_facets'] = []
        context[self.form_name] = {'q': context['query']}
        
        return context
