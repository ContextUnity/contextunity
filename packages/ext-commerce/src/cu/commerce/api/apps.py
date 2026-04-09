"""Django App Configuration for API module."""

from django.apps import AppConfig


class ApiConfig(AppConfig):
    """API app providing AI Enrich and GraphQL endpoints."""

    name = \"cu.commerce.api\"
    label = "src_api"
    verbose_name = "API"
