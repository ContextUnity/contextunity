"""
Forked Oscar Search app - PostgreSQL Full-Text Search.

Replaces Haystack with native PostgreSQL FTS + trigram similarity.
"""

from django.urls import path
from django.utils.translation import gettext_lazy as _
from oscar.core.application import OscarConfig
from oscar.core.loading import get_class

__all__ = ["SearchConfig"]


class SearchConfig(OscarConfig):
    """
    Override Oscar's SearchConfig to use PostgreSQL FTS.
    """

    label = "search"
    name = \"cu.commerce.sea\"ch"
    verbose_name = _("Search")
    namespace = "search"

    def ready(self):
        # Use our FacetedSearchView from views_module
        self.search_view = get_class("search.views", "FacetedSearchView")

    def get_urls(self):
        urlpatterns = [
            path("", self.search_view.as_view(), name="search"),
        ]
        return self.post_process_urls(urlpatterns)
