"""EnvSecretStore — in-memory + env-var fallback for development.
Path convention: "{project}/{key}" → "{PROJECT}_{KEY}" (e.g. "myapp/db/url" → "MYAPP_DB_URL")
For dev/local use only. Supports PutSecret (in-memory) + GetSecret
(in-memory first, then env var fallback).
"""

from __future__ import annotations

import builtins
import os
from datetime import datetime, timedelta, timezone

from contextunity.core import get_contextunit_logger
from contextunity.shield.secrets.models import SecretMeta, SecretValue

logger = get_contextunit_logger(__name__)


def _secret_meta_from_value(sv: SecretValue) -> SecretMeta:
    """Build metadata from a stored secret value without spreading untyped dicts."""
    return SecretMeta(
        path=sv.path,
        version=sv.version,
        created_at=sv.created_at,
        updated_at=sv.updated_at,
        expires_at=sv.expires_at,
        created_by=sv.created_by,
        tenant_id=sv.tenant_id,
        tags=sv.tags,
        encryption_backend=sv.encryption_backend,
    )


class EnvSecretStore:
    """Environment variable + in-memory secret store for development.

    - PutSecret writes to in-memory dict (survives until process restart)
    - GetSecret checks in-memory first, then falls back to env var
    - Env var name: path with / replaced by _ and uppercased
    """

    def __init__(self) -> None:
        """Initialize a new instance of EnvSecretStore."""
        self._store: dict[str, SecretValue] = {}  # (path, tenant_id) → SecretValue
        logger.info("EnvSecretStore initialized (dev mode)")

    def _env_key(self, path: str) -> str:
        """Convert secret path to env var name.

        Args:
            path (str): The filesystem path.

        Returns:
            str: The resulting string value.
        """
        return path.replace("/", "_").upper()

    def _store_key(self, path: str, tenant_id: str) -> str:
        """store key.

        Args:
            path (str): The filesystem path.
            tenant_id (str): The tenant id parameter.

        Returns:
            str: The resulting string value.
        """
        return f"{tenant_id}:{path}" if tenant_id else path

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Get a secret from memory or env var.

        Args:
            path (str): The filesystem path.

        Returns:
            SecretValue | None: An instance of SecretValue | None.
        """
        _ = version
        key = self._store_key(path, tenant_id)

        # Check in-memory first
        if key in self._store:
            sv = self._store[key]
            # Check expiration
            if sv.expires_at and sv.expires_at < datetime.now(timezone.utc):
                logger.warning("Secret '%s' expired", path)
                del self._store[key]
                return None
            return sv

        # Fallback to env var
        env_name = self._env_key(path)
        env_value = os.environ.get(env_name)
        if env_value:
            logger.debug("Secret '%s' resolved from env var %s", path, env_name)
            return SecretValue(
                path=path,
                version=1,
                tenant_id=tenant_id,
                value=env_value,
                encryption_backend="none",
                created_by="env",
            )

        return None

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
        """Store a secret in memory.

        Args:
            path (str): The filesystem path.
            value (str): The value to store or update.

        Returns:
            SecretMeta: An instance of SecretMeta.
        """
        key = self._store_key(path, tenant_id)

        # Get current version
        current = self._store.get(key)
        new_version = (current.version + 1) if current else 1

        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(seconds=ttl_seconds)) if ttl_seconds > 0 else None

        sv = SecretValue(
            path=path,
            version=new_version,
            created_at=now,
            updated_at=now,
            expires_at=expires_at,
            created_by=created_by,
            tenant_id=tenant_id,
            tags=tags or {},
            value=value,
            encryption_backend="none",
        )

        self._store[key] = sv
        logger.info(
            "Stored secret '%s' v%d (tenant=%s, by=%s)",
            path,
            new_version,
            tenant_id,
            created_by,
        )

        return _secret_meta_from_value(sv)

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> builtins.list[SecretMeta]:
        """List secrets matching prefix.

        Args:
            prefix (str): The prefix parameter.

        Returns:
            builtins.list[SecretMeta]: A list of builtins.list[SecretMeta].
        """
        results: list[SecretMeta] = []
        for key, sv in self._store.items():
            if tenant_id and not key.startswith(f"{tenant_id}:"):
                continue
            if prefix and not sv.path.startswith(prefix):
                continue
            results.append(_secret_meta_from_value(sv))
        return results

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Rotate a secret. Returns (old_version, new_version).

        Args:
            path (str): The filesystem path.
            new_value (str): The new value parameter.

        Returns:
            tuple[int, int]: An instance of tuple[int, int].
        """
        _ = invalidate_previous
        key = self._store_key(path, tenant_id)
        current = self._store.get(key)
        old_version = current.version if current else 0

        meta = await self.put(
            path,
            new_value,
            tenant_id=tenant_id,
            created_by=created_by,
        )
        return old_version, meta.version

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        """Delete a secret from memory.

        Args:
            path (str): The filesystem path.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        _ = version
        key = self._store_key(path, tenant_id)
        if key in self._store:
            del self._store[key]
            logger.info("Deleted secret '%s' (tenant=%s)", path, tenant_id)
            return True
        return False


__all__ = ["EnvSecretStore"]
