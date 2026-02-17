"""Dashboard app config."""

from django.apps import AppConfig


class DashboardConfig(AppConfig):
    """App config for Dashboard."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "dashboard"
    verbose_name = "Dashboard"
