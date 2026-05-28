"""Secret backend factory."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.shield.config import SecretBackendType
from contextunity.shield.exceptions import ShieldSecretBackendError
from contextunity.shield.secrets.backend import SecretBackend
from contextunity.shield.secrets.env_store import EnvSecretStore

logger = get_contextunit_logger(__name__)


def create_secret_backend(
    backend_type: SecretBackendType | str = SecretBackendType.ENV,
    **kwargs,
) -> SecretBackend:
    """Create a secret backend instance.

    Args:
        backend_type: SecretBackendType or string ("env", "postgres", or "vault")
        **kwargs: Backend-specific configuration

    Returns:
        SecretBackend instance
    """
    # Coerce string input to enum member if matching
    if isinstance(backend_type, str) and not isinstance(backend_type, SecretBackendType):
        try:
            backend_type = SecretBackendType(backend_type.lower())
        except ValueError:
            pass

    match backend_type:
        case SecretBackendType.ENV:
            return EnvSecretStore()
        case SecretBackendType.POSTGRES:
            raise NotImplementedError(
                "PgSecretStore not yet implemented. See plans/shield/high_secrets_vault_and_encryption.md Phase 1."
            )
        case SecretBackendType.VAULT:
            raise NotImplementedError(
                "VaultSecretStore not yet implemented. See plans/shield/high_secrets_vault_and_encryption.md Phase 5."
            )
        case _:
            raise ShieldSecretBackendError(f"Unknown secret backend: {backend_type}. Supported: env, postgres, vault")


__all__ = ["create_secret_backend"]
