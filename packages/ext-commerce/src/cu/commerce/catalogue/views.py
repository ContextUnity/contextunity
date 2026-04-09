# Catalogue views - PostgreSQL FTS based views are in cu.commerce.search.views.catalogue
# This file is kept for Oscar compatibility but actual views are loaded from search app

from oscar.apps.catalogue.views import ProductDetailView

__all__ = ["ProductDetailView"]
