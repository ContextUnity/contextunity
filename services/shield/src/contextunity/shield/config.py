"""contextunity.shield service configuration."""

from __future__ import annotations

from enum import Enum

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    _read_credential,
    get_env,
    load_service_config,
)
from pydantic import Field, field_validator


class SecretBackendType(str, Enum):
    """Represent and manage Secret Backend Type logic within the system."""

    ENV = "env"
    POSTGRES = "postgres"
    VAULT = "vault"


class EncryptionBackendType(str, Enum):
    """Represent and manage Encryption Backend Type logic within the system."""

    FERNET = "fernet"
    AES256 = "aes256"
    AGE = "age"
    KMS_TRANSIT = "kms_transit"
    PLAINTEXT = "plaintext"


class ShieldConfig(ServiceConfig):
    """contextunity.shield service configuration."""

    # Server settings
    port: int = 50054

    # Secret Store Configuration
    shield_secret_backend: SecretBackendType = Field(
        default=SecretBackendType.ENV,
        description="Backend for storing secrets: env, postgres, vault",
    )
    shield_secret_dsn: str = Field(
        default="",
        description="PostgreSQL DSN for 'postgres' secret backend",
    )

    # Master Encryption Configuration
    shield_encryption_backend: EncryptionBackendType = Field(
        default=EncryptionBackendType.FERNET,
        description="Backend for encrypting secrets at rest",
    )
    shield_encryption_key: str = Field(
        default="",
        description="Master encryption key (Fernet URL-safe base64 or other format)",
    )

    # ACL
    shield_secret_acl_path: str = Field(
        default="",
        description="Path to YAML file with ACL rules",
    )

    # PKI Database
    shield_db_path: str = Field(
        default="data/shield.db",
        description="Path to Shield's SQLite PKI database",
    )
    shield_master_key: str = Field(
        default="",
        description="Fernet key for encrypting private keys at rest",
    )
    shield_audit_log_path: str = Field(
        default="",
        description="Path to compliance audit log files",
    )

    @field_validator("shield_encryption_key")
    @classmethod
    def validate_master_key(cls, v: str, _info) -> str:
        """Validate the given master key.

        Args:
            v (str): The v parameter.
            _info (Any): The  info parameter.

        Returns:
            str: The resulting string value.
        """
        # We can implement basic validation here if needed
        # For now, allow empty string only if backend is plaintext or env (which doesn't use it)
        return v


def load_config(config_path: str | None = None) -> ShieldConfig:
    """Load shield config through the unified config loader.

    Args:
        config_path (str | None): The config path parameter.

    Returns:
        ShieldConfig: An instance of ShieldConfig.
    """
    extra = {
        "shield_secret_backend": get_env("SHIELD_SECRET_BACKEND", "env"),
        "shield_secret_dsn": get_env("SHIELD_SECRET_DSN", ""),
        "shield_encryption_backend": get_env("SHIELD_ENCRYPTION_BACKEND", "fernet"),
        "shield_encryption_key": _read_credential(
            "shield_encryption_key",
            get_env("SHIELD_ENCRYPTION_KEY", ""),
        ),
        "shield_secret_acl_path": get_env("SHIELD_SECRET_ACL_PATH", ""),
        "shield_db_path": get_env("SHIELD_DB_PATH", "data/shield.db"),
        "shield_master_key": _read_credential("shield_master_key", get_env("SHIELD_MASTER_KEY", "")),
        "shield_audit_log_path": get_env("SHIELD_AUDIT_LOG_PATH", ""),
    }

    return load_service_config(ShieldConfig, "shield", extra_env=extra, config_path=config_path)


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
reset_config = _registry.reset

# Backward compatibility
load_shield_config = get_config

__all__ = [
    "ShieldConfig",
    "get_config",
    "load_config",
    "load_shield_config",
    "reset_config",
    "SecretBackendType",
    "EncryptionBackendType",
]
