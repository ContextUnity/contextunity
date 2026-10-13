"""Django application metadata for the ContextUnity integration."""

from __future__ import annotations

from django.apps import AppConfig


class ContextUnityConfig(AppConfig):
    """Register the integration package with Django's application registry."""

    name: str = "contextunity.django"


__all__ = ["ContextUnityConfig"]
