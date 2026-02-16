"""ContextShield Secrets Subsystem.

Provides encrypted secret storage, retrieval, rotation, and audit.
Pluggable backends: env (dev), postgres (production), vault (enterprise).
"""

from contextshield.secrets.backend import SecretBackend
from contextshield.secrets.env_store import EnvSecretStore
from contextshield.secrets.factory import create_secret_backend
from contextshield.secrets.models import SecretMeta, SecretStoreConfig, SecretValue

__all__ = [
    "SecretBackend",
    "SecretValue",
    "SecretMeta",
    "SecretStoreConfig",
    "EnvSecretStore",
    "create_secret_backend",
]
