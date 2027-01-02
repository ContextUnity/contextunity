"""Secret backend factory."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.shield.config import SecretBackendType
from contextunity.shield.exceptions import ShieldSecretBackendError
from contextunity.shield.secrets.backend import SecretBackend
from contextunity.shield.secrets.env_store import EnvSecretStore

logger = get_contextunit_logger(__name__)


def create_secret_backend(
    backend_type: SecretBackendType | str = SecretBackendType.SQLITE,
    *,
    db_path: str = "",
    master_key: str = "",
    dev_mode: bool = False,
    secret_store_key_version: int = 1,
) -> SecretBackend:
    """Create a secret backend instance.

    Args:
        backend_type: SecretBackendType or string ("env", "sqlite", "postgres", "vault").
        db_path: SQLite database path (required for the "sqlite" backend).
        master_key: Root key for encrypting secrets at rest ("sqlite" backend).
        dev_mode: Admits the in-memory "env" backend and plaintext "sqlite"
            storage for local development only.
        secret_store_key_version: Secret-store key version ("sqlite" backend).

    Returns:
        SecretBackend instance

    Raises:
        ConfigurationError: The "env" backend is selected outside dev mode.
    """
    # Coerce string input to enum member if matching
    if not isinstance(backend_type, SecretBackendType):
        try:
            backend_type = SecretBackendType(str(backend_type).lower())
        except ValueError:
            pass

    match backend_type:
        case SecretBackendType.ENV:
            if not dev_mode:
                raise ConfigurationError(
                    "SHIELD_SECRET_BACKEND=env is an in-memory development backend and is refused outside "
                    "DEV_MODE; use SHIELD_SECRET_BACKEND=sqlite with SHIELD_MASTER_KEY."
                )
            return EnvSecretStore()
        case SecretBackendType.SQLITE:
            from contextunity.shield.secrets.sqlite_store import SqliteSecretStore

            return SqliteSecretStore(
                db_path or "data/shield.db",
                master_key=master_key,
                dev_mode=dev_mode,
                key_version=secret_store_key_version,
            )
        case SecretBackendType.POSTGRES:
            raise NotImplementedError(
                "PgSecretStore is deferred until Shield is multi-instance. Use the 'sqlite' "
                "backend for a persistent, encrypted store. See the Secrets Vault plan (MVP Revision)."
            )
        case SecretBackendType.VAULT:
            raise NotImplementedError("VaultSecretStore not yet implemented. See the Secrets Vault plan (Phase 5).")
        case _:
            raise ShieldSecretBackendError(
                f"Unknown secret backend: {backend_type}. Supported: env, sqlite, postgres, vault"
            )


__all__ = ["create_secret_backend"]
