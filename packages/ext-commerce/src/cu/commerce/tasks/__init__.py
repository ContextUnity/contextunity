"""Background tasks for cu.commerce via Huey (Redis).

Run the worker: python manage.py run_huey

This is a Django app so djhuey autodiscovery finds the task modules.
"""

from django.apps import AppConfig


class TasksConfig(AppConfig):
    name = \"cu.commerce.tasks\"
    verbose_name = "Background Tasks"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        """Import all task modules so Huey registers them."""
        import cu.commerce.tasks.brain_sync  # noqa: F401
        import cu.commerce.tasks.harvester  # noqa: F401
        import cu.commerce.tasks.images  # noqa: F401
        import cu.commerce.tasks.matcher  # noqa: F401
        import cu.commerce.tasks.sync  # noqa: F401
