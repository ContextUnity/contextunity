"""Oscar catalogue views."""

from django.http import HttpRequest, HttpResponseBase
from django.views.generic import DetailView
from oscar.apps.catalogue.models import Product

class ProductDetailView(DetailView):
    context_object_name: str
    model: type[Product]
    template_folder: str
    enforce_paths: bool
    enforce_parent: bool

    def get(self, request: HttpRequest, *args: object, **kwargs: object) -> HttpResponseBase: ...
