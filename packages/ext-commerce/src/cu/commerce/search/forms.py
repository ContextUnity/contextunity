"""
Search forms for PostgreSQL FTS.

Simple search form without Haystack dependencies.
"""

from django import forms
from django.utils.translation import gettext_lazy as _


class SearchForm(forms.Form):
    """Simple search form."""

    q = forms.CharField(
        required=False,
        label=_("Search"),
        widget=forms.TextInput(
            attrs={
                "placeholder": _("Пошук..."),
                "class": "form-control",
                "autocomplete": "off",
            }
        ),
    )


class BrowseCategoryForm(SearchForm):
    """Form for browsing all products with optional search."""

    pass


class CategoryForm(SearchForm):
    """Form for browsing a specific category with optional search."""

    def __init__(self, categories=None, *args, **kwargs):
        self.categories = categories
        super().__init__(*args, **kwargs)
