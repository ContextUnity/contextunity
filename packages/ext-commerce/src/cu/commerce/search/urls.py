"""
Search URLs for autocomplete API.
"""

from django.urls import path

from .views_module import AutocompleteView

urlpatterns = [
    path("", AutocompleteView.as_view(), name="autocomplete"),
]
