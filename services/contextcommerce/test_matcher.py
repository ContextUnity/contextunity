import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
django.setup()

from src.mcp.tools import registry  # noqa: E402

print("Registry built:", len(registry.tools))
