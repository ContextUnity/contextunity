"""ContextUnity Django app."""

__version__ = "0.1.0"

# Celery app
from config.celery import app as celery_app

__all__ = ["celery_app"]
