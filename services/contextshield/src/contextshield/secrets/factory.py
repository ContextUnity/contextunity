"""Secret backend factory."""

from __future__ import annotations

from contextcore import get_context_unit_logger

from contextshield.secrets.backend import SecretBackend
from contextshield.secrets.env_store import EnvSecretStore

logger = get_context_unit_logger(__name__)


def create_secret_backend(backend_type: str = "env", **kwargs) -> SecretBackend:
    """Create a secret backend instance.

    Args:
        backend_type: "env", "postgres", or "vault"
        **kwargs: Backend-specific configuration

    Returns:
        SecretBackend instance
    """
    match backend_type:
        case "env":
            return EnvSecretStore()
        case "postgres":
            raise NotImplementedError(
                "PgSecretStore not yet implemented. See plans/shield/high_secrets_vault_and_encryption.md Phase 1."
            )
        case "vault":
            raise NotImplementedError(
                "VaultSecretStore not yet implemented. See plans/shield/high_secrets_vault_and_encryption.md Phase 5."
            )
        case _:
            raise ValueError(f"Unknown secret backend: {backend_type}. Supported: env, postgres, vault")


__all__ = ["create_secret_backend"]
