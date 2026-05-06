"""Environment variable helpers and systemd-creds secret reader.

Provides ``get_env``, ``get_bool_env``, ``set_env_default`` for
typed env access, and ``_read_credential`` for reading secrets
from systemd ``LoadCredential`` paths with env fallback.
"""

from __future__ import annotations

import os

# ── Environment helpers ──────────────────────────────────────────────


def get_env(name: str, default: str | None = None) -> str | None:
    """Read a stripped env variable, returning *default* when empty or absent."""
    val = os.environ.get(name)
    if val is None:
        return default
    s = val.strip()
    return s if s else default


def get_bool_env(name: str, default: bool | None = None) -> bool | None:
    """Read a boolean env variable (true/false/yes/no/1/0/on/off)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    v = raw.strip().lower()
    if v in {"1", "true", "yes", "y", "on"}:
        return True
    if v in {"0", "false", "no", "n", "off"}:
        return False
    return default


def set_env_default(name: str, value: str) -> None:
    """Set an environment variable default value.

    Prefer config/YAML/env inputs; use this only for SDK feature flags
    that must exist before third-party imports instantiate clients.
    """
    os.environ.setdefault(name, value)


# ── Secret reading (Tier 1 — systemd-creds) ─────────────────────────


def _read_credential(cred_name: str, fallback_value: str | None = None) -> str:
    """Read secret from systemd LoadCredential path, fallback to env."""
    # Guard against path traversal (cred_name must be a simple filename)
    if os.sep in cred_name or cred_name.startswith("."):
        return fallback_value or ""

    cred_path = os.environ.get("CREDENTIALS_DIRECTORY")
    if cred_path:
        full_path = os.path.join(cred_path, cred_name)
        if os.path.exists(full_path):
            with open(full_path) as f:
                return f.read().strip()
    return fallback_value or ""
