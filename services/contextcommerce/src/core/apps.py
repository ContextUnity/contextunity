"""Core app configuration."""

from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Core utilities and translations."""
    
    name = 'src.core'
    label = 'src_core'
    verbose_name = 'Core Utilities'
    default_auto_field = 'django.db.models.BigAutoField'
