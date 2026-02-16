from __future__ import annotations

import os
from enum import Enum

from pydantic import Field, field_validator

from contextcore.config import SharedConfig, load_shared_config_from_env


class SecretBackendType(str, Enum):
    ENV = "env"
    POSTGRES = "postgres"
    VAULT = "vault"


class EncryptionBackendType(str, Enum):
    FERNET = "fernet"
    AES256 = "aes256"
    AGE = "age"
    KMS_TRANSIT = "kms_transit"
    PLAINTEXT = "plaintext"


class ShieldConfig(SharedConfig):
    """ContextShield service configuration."""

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

    @field_validator("shield_encryption_key")
    @classmethod
    def validate_master_key(cls, v: str, info) -> str:
        # We can implement basic validation here if needed
        # For now, allow empty string only if backend is plaintext or env (which doesn't use it)
        return v


def load_shield_config() -> ShieldConfig:
    """Load Shield configuration from environment variables."""
    base_config = load_shared_config_from_env()

    # Extend base config with Shield-specific fields
    return ShieldConfig(
        **base_config.model_dump(),
        shield_secret_backend=os.getenv("SHIELD_SECRET_BACKEND", "env"),
        shield_secret_dsn=os.getenv("SHIELD_SECRET_DSN", ""),
        shield_encryption_backend=os.getenv("SHIELD_ENCRYPTION_BACKEND", "fernet"),
        shield_encryption_key=os.getenv("SHIELD_ENCRYPTION_KEY", ""),
        shield_secret_acl_path=os.getenv("SHIELD_SECRET_ACL_PATH", ""),
    )


__all__ = ["ShieldConfig", "load_shield_config", "SecretBackendType", "EncryptionBackendType"]
