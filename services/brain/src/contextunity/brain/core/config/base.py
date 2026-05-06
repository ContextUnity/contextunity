"""Base configuration utilities and imports.

Environment helpers are re-exported from ``contextunity.core.config``
which is the canonical single source.
"""

from __future__ import annotations

# Try to import tomllib for Python 3.11+ TOML support
try:
    import tomllib  # type: ignore[import-untyped]
except ImportError:
    # Fallback for older Python versions
    tomllib = None  # type: ignore[assignment]


# ── Re-export canonical env helpers from core ────────────────────────
from contextunity.core.config import get_bool_env, get_env, set_env_default

# Security policy constants (moved from security/policies.py)
DEFAULT_READ_PERMISSION = "RAG_READ"
DEFAULT_WRITE_PERMISSION = "RAG_WRITE"

__all__ = [
    "get_env",
    "get_bool_env",
    "set_env_default",
    "tomllib",
    "DEFAULT_READ_PERMISSION",
    "DEFAULT_WRITE_PERMISSION",
]
