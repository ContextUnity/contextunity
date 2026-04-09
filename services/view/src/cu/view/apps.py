"""Django app config for ContextUnity."""

import os

from cu.core import get_context_unit_logger
from django.apps import AppConfig

logger = get_context_unit_logger(__name__)


class ContextviewConfig(AppConfig):
    """App config for ContextUnity."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "cu.view"
    label = "contextview"
    verbose_name = "ContextUnity"

    def ready(self):
        """Start MCP server alongside Django."""
        # Only start in the main process (not the reloader child)
        if os.environ.get("RUN_MAIN") != "true":  # nosec
            return

        from cu.core.signing import get_signing_backend, set_signing_backend

        try:
            bag = get_signing_backend(project_id="cu.view")
            set_signing_backend(bag)
            logger.info("cu.view signing backend initialized")
        except Exception as e:
            logger.warning("cu.view failed to initialize signing backend: %s", e)

        try:
            from cu.view.mcp.server import start_mcp_background

            start_mcp_background()
        except Exception as e:
            logger.warning("MCP server failed to start: %s", e)
