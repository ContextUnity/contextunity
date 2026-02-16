"""SecretBackend Protocol — pluggable secret storage interface."""

from __future__ import annotations

from typing import Protocol

from contextshield.secrets.models import SecretMeta, SecretValue


class SecretBackend(Protocol):
    """Pluggable secret storage backend.

    Implementations:
    - EnvSecretStore  (dev — reads from env vars + in-memory cache)
    - PgSecretStore   (production — PostgreSQL + app-level encryption)
    - VaultSecretStore (enterprise — HashiCorp Vault KV v2)
    """

    async def get(
        self, path: str, *, version: int = 0, tenant_id: str = ""
    ) -> SecretValue | None:
        """Get a secret. version=0 means latest."""
        ...

    async def put(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        tags: dict[str, str] | None = None,
        ttl_seconds: int = 0,
    ) -> SecretMeta:
        """Store or update a secret. Returns metadata with new version."""
        ...

    async def list(
        self, prefix: str = "", *, tenant_id: str = ""
    ) -> list[SecretMeta]:
        """List secrets (metadata only, no values)."""
        ...

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Rotate a secret. Returns (old_version, new_version)."""
        ...

    async def delete(
        self, path: str, *, version: int = 0, tenant_id: str = ""
    ) -> bool:
        """Soft-delete a secret (or specific version). Returns success."""
        ...


__all__ = ["SecretBackend"]
