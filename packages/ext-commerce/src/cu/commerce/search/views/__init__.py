"""
Search views package - Oscar compatibility layer.

Exports classes that Oscar expects at search.views.*
"""

from cu.commerce.search.views.catalogue import (
    CatalogueView,
    ProductCategoryView,
)
from cu.commerce.search.views_module import (
    AutocompleteView,
    FacetedSearchView,
)

__all__ = [
    "AutocompleteView",
    "FacetedSearchView",
    "CatalogueView",
    "ProductCategoryView",
]
