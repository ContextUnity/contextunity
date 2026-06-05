"""Oscar application config base."""

from collections.abc import Sequence

from django.apps import AppConfig
from django.urls import URLPattern, URLResolver

class OscarConfig(AppConfig):
    name: str
    label: str
    namespace: str

    def ready(self) -> None: ...
    def get_urls(self) -> list[URLPattern | URLResolver]: ...
    def post_process_urls(self, urlpatterns: Sequence[URLPattern | URLResolver]) -> list[URLPattern | URLResolver]: ...
