"""Django app config for ContextUnity."""

from django.apps import AppConfig


class ContextunityConfig(AppConfig):
    """App config for ContextUnity."""
    
    default_auto_field = "django.db.models.BigAutoField"
    name = "src.contextunity"
    verbose_name = "ContextUnity"
