"""Background tasks for ContextCommerce via Huey (Redis).

Run the worker: python manage.py run_huey

This is a Django app so djhuey autodiscovery finds the task modules.
"""

from django.apps import AppConfig


class TasksConfig(AppConfig):
    name = "src.tasks"
    verbose_name = "Background Tasks"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        """Import all task modules so Huey registers them."""
        import src.tasks.brain_sync  # noqa: F401
        import src.tasks.harvester  # noqa: F401
        import src.tasks.images  # noqa: F401
        import src.tasks.matcher  # noqa: F401
        import src.tasks.sync  # noqa: F401
