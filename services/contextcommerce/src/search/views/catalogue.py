"""
Catalogue views - CatalogueView and ProductCategoryView.

Oscar expects these at search.views.catalogue
"""
from urllib.parse import quote

from django.contrib import messages
from django.http import Http404, HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import ListView

from oscar.core.loading import get_model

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
    
    def get(self, request, *args, **kwargs):
        try:
            return super().get(request, *args, **kwargs)
        except Http404:
            messages.error(request, _('The given page number was invalid.'))
            return redirect('catalogue:index')
    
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
        context['summary'] = _('All products')
        
        if hasattr(self, '_search_handler'):
            facet_builder = FacetBuilder(self._search_handler.get_queryset())
            context['facet_data'] = facet_builder.get_all_facets()
            context['has_facets'] = bool(context['facet_data'].get('categories'))
        else:
            context['facet_data'] = {}
            context['has_facets'] = False
        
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
        return None
    
    def get_queryset(self):
        categories = self.category.get_descendants_and_self()
        
        handler = PostgresSearchHandler(
            request=self.request,
            full_path=self.request.get_full_path(),
            categories=categories,
        )
        self._search_handler = handler
        return handler.get_results()
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        context['category'] = self.category
        context['query'] = self.request.GET.get('q', '')
        
        if hasattr(self, '_search_handler'):
            facet_builder = FacetBuilder(self._search_handler.get_queryset())
            context['facet_data'] = facet_builder.get_all_facets()
            context['has_facets'] = bool(context['facet_data'].get('categories'))
        else:
            context['facet_data'] = {}
            context['has_facets'] = False
        
        return context
