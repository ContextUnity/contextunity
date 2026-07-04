"""contextunity.shield Secrets Subsystem.

Provides encrypted secret storage, retrieval, rotation, and audit.
Pluggable backends: env (dev), postgres (production), vault (enterprise).
"""

from contextunity.shield.secrets.backend import SecretBackend
from contextunity.shield.secrets.env_store import EnvSecretStore
from contextunity.shield.secrets.factory import create_secret_backend
from contextunity.shield.secrets.models import SecretMeta, SecretStoreConfig, SecretValue
from contextunity.shield.secrets.sqlite_store import SqliteSecretStore

__all__ = [
    "SecretBackend",
    "SecretValue",
    "SecretMeta",
    "SecretStoreConfig",
    "EnvSecretStore",
    "SqliteSecretStore",
    "create_secret_backend",
]
