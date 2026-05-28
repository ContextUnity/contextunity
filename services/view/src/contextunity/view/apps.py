"""Django app config for ContextUnity."""

import os

from contextunity.core import get_contextunit_logger
from django.apps import AppConfig

logger = get_contextunit_logger(__name__)


class ContextviewConfig(AppConfig):
    """App config for ContextUnity."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "contextunity.view"
    label = "contextview"
    verbose_name = "ContextUnity"

    def ready(self):
        """Initialize signing backend (dev server only).

        MCP server runs as a separate systemd unit in production
        (contextunity-view-mcp.service). Under Django dev server,
        MCP is started in-process via RUN_MAIN guard.
        """
        # Only start in the reloader child (dev server) — not the parent process.
        # Under Gunicorn, signing is initialized per-request or externally.
        if os.environ.get("RUN_MAIN") != "true":  # nosec
            return

        import threading
        import time

        from contextunity.core.signing import get_signing_backend, set_signing_backend

        def init_signing():
            """Initialize the token signing backend with retries."""
            attempts = 0
            while True:
                try:
                    bag = get_signing_backend(project_id="contextview")
                    set_signing_backend(bag)
                    logger.info(
                        "contextview signing backend initialized after %d attempts", attempts + 1
                    )
                    break
                except Exception as e:
                    attempts += 1
                    logger.warning(
                        "contextview failed to initialize signing backend (attempt %d): %s. "
                        "Retrying in 2s...",
                        attempts,
                        e,
                    )
                    time.sleep(2)

        threading.Thread(target=init_signing, name="signing-init", daemon=True).start()

        try:
            from contextunity.view.mcp.server import start_mcp_background

            start_mcp_background()
        except Exception as e:
            logger.warning("MCP server failed to start: %s", e)
