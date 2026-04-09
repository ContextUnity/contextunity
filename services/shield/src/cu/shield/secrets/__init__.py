"""cu.shield Secrets Subsystem.

Provides encrypted secret storage, retrieval, rotation, and audit.
Pluggable backends: env (dev), postgres (production), vault (enterprise).
"""

from cu.shield.secrets.backend import SecretBackend
from cu.shield.secrets.env_store import EnvSecretStore
from cu.shield.secrets.factory import create_secret_backend
from cu.shield.secrets.models import SecretMeta, SecretStoreConfig, SecretValue

__all__ = [
    "SecretBackend",
    "SecretValue",
    "SecretMeta",
    "SecretStoreConfig",
    "EnvSecretStore",
    "create_secret_backend",
]
