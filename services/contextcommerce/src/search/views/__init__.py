"""
Search views package - Oscar compatibility layer.

Exports classes that Oscar expects at search.views.*
"""

from src.search.views_module import (
    AutocompleteView,
    FacetedSearchView,
)
from src.search.views.catalogue import (
    CatalogueView,
    ProductCategoryView,
)

__all__ = [
    "AutocompleteView",
    "FacetedSearchView",
    "CatalogueView",
    "ProductCategoryView",
]
