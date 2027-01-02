"""contextunity.shield service configuration."""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    load_service_config,
)
from contextunity.shield.exceptions import ShieldValidationError
from contextunity.shield.key_derivation import KeyPurpose, validate_canonical_master_key
from pydantic import ConfigDict, Field, ValidationInfo, field_validator


class SecretBackendType(StrEnum):
    """Supported secret storage backend selectors."""

    ENV = "env"
    SQLITE = "sqlite"
    POSTGRES = "postgres"
    VAULT = "vault"


class EncryptionBackendType(StrEnum):
    """Configured encryption backend selectors."""

    FERNET = "fernet"
    AES256 = "aes256"
    AGE = "age"
    KMS_TRANSIT = "kms_transit"
    PLAINTEXT = "plaintext"


class ShieldConfig(ServiceConfig):
    """contextunity.shield service configuration."""

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    # Server settings
    port: int = 50054

    # Secret Store Configuration
    shield_secret_backend: SecretBackendType = Field(
        default=SecretBackendType.SQLITE,
        description="Backend for storing secrets: sqlite (persistent) or env (in-memory, DEV_MODE only)",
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
        description="Root key from which every purpose key is derived; never used to encrypt directly",
    )
    shield_secret_store_key_version: int = Field(
        default=1,
        ge=1,
        description="Key version of stored secret values; change it only with 'contextshield rotate-purpose-key'",
    )
    shield_session_material_key_version: int = Field(
        default=1,
        ge=1,
        description="Key version of project signing keys and HMAC secrets; change it only with 'contextshield rotate-purpose-key'",
    )
    shield_trace_artifact_key_version: int = Field(
        default=1,
        ge=1,
        description="Key version of trace artifacts; artifacts of another version are unreadable",
    )
    shield_audit_log_path: str = Field(
        default="",
        description="Path to compliance audit log files",
    )

    @field_validator("shield_encryption_key")
    @classmethod
    def validate_master_key(cls, v: str, _info: ValidationInfo) -> str:
        """Return the configured secret-store encryption key unchanged.

        Args:
            v: Configured encryption key value.
            _info: Pydantic validation context.

        Returns:
            The input value.
        """
        return v

    @field_validator("shield_master_key")
    @classmethod
    def validate_shield_master_key(cls, v: str, _info: ValidationInfo) -> str:
        """Validate the master key during configuration loading."""
        if v:
            try:
                _ = validate_canonical_master_key(v)
            except ShieldValidationError as exc:
                raise ValueError(str(exc)) from exc
        return v

    def key_version(self, purpose: KeyPurpose) -> int:
        """Return the configured key version of an encryption purpose."""
        match purpose:
            case KeyPurpose.SECRET_STORE:
                return self.shield_secret_store_key_version
            case KeyPurpose.SESSION_MATERIAL:
                return self.shield_session_material_key_version
            case KeyPurpose.TRACE_ARTIFACT:
                return self.shield_trace_artifact_key_version


def load_config(config_path: str | None = None) -> ShieldConfig:
    """Load Shield settings with service-specific environment mappings.

    Args:
        config_path: Optional configuration file path passed to the shared loader.

    Returns:
        Parsed Shield service configuration.
    """
    env_mappings = {
        "SHIELD_SECRET_BACKEND": "shield_secret_backend",
        "SHIELD_SECRET_DSN": "shield_secret_dsn",
        "SHIELD_ENCRYPTION_BACKEND": "shield_encryption_backend",
        "SHIELD_ENCRYPTION_KEY": "shield_encryption_key",
        "SHIELD_SECRET_ACL_PATH": "shield_secret_acl_path",
        "SHIELD_DB_PATH": "shield_db_path",
        "SHIELD_MASTER_KEY": "shield_master_key",
        "SHIELD_SECRET_STORE_KEY_VERSION": "shield_secret_store_key_version",
        "SHIELD_SESSION_MATERIAL_KEY_VERSION": "shield_session_material_key_version",
        "SHIELD_TRACE_ARTIFACT_KEY_VERSION": "shield_trace_artifact_key_version",
        "SHIELD_AUDIT_LOG_PATH": "shield_audit_log_path",
    }

    return load_service_config(
        ShieldConfig,
        "shield",
        env_mappings=env_mappings,
        config_path=config_path,
    )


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
