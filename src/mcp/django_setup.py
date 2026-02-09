"""
Django ORM bootstrap for standalone MCP server.

Must be called BEFORE importing any Django models.
"""

import os
import sys
from pathlib import Path


def setup_django():
    """Initialize Django settings and ORM for use outside manage.py."""
    # Add project root to sys.path so 'config.settings' is importable
    project_root = Path(__file__).resolve().parent.parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    import django

    django.setup()
