"""Data models for the Secrets subsystem."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class SecretMeta(BaseModel):
    """Metadata about a stored secret (no value)."""

    path: str
    version: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime | None = None
    created_by: str = ""
    tenant_id: str = ""
    tags: dict[str, str] = Field(default_factory=dict)
    encryption_backend: str = "none"


class SecretValue(SecretMeta):
    """Full secret including decrypted value."""

    value: str  # decrypted plaintext — NEVER log this


class SecretStoreConfig(BaseModel):
    """Configuration for the Secret Store subsystem."""

    backend_type: str = Field(
        default="env",
        description="Secret backend: env, postgres, vault",
    )
    dsn: str = Field(default="", description="PostgreSQL DSN for postgres backend")

    # Vault (optional)
    vault_url: str = Field(default="", description="Vault server URL")
    vault_token: str = Field(default="", description="Vault token (dev only)")

    # ACL
    acl_path: str = Field(default="", description="Path to ACL config YAML")


__all__ = ["SecretMeta", "SecretValue", "SecretStoreConfig"]
