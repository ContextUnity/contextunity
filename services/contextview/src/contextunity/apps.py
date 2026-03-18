"""Django app config for ContextUnity."""

import os

from contextcore import get_context_unit_logger
from django.apps import AppConfig

logger = get_context_unit_logger(__name__)


class ContextunityConfig(AppConfig):
    """App config for ContextUnity."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "contextunity"
    verbose_name = "ContextUnity"

    def ready(self):
        """Start MCP server alongside Django."""
        # Only start in the main process (not the reloader child)
        if os.environ.get("RUN_MAIN") != "true":
            return

        try:
            from contextunity.mcp.server import start_mcp_background

            start_mcp_background()
        except Exception as e:
            logger.warning("MCP server failed to start: %s", e)
