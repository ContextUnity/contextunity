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

    In-memory writes survive only until process restart. Reads fall back to an
    environment variable whose name is the uppercased path with slashes replaced
    by underscores. The environment fallback is process-shared across tenant
    selectors, and values are stored as plaintext.
    """

    def __init__(self) -> None:
        """Create an empty process-local secret map for development."""
        self._store: dict[str, SecretValue] = {}  # (path, tenant_id) → SecretValue
        logger.info("EnvSecretStore initialized (dev mode)")

    def _env_key(self, path: str) -> str:
        """Convert a logical secret path to an environment variable name.

        Args:
            path: Logical secret path, not a filesystem path.

        Returns:
            Uppercase path with slashes replaced by underscores.
        """
        return path.replace("/", "_").upper()

    def _store_key(self, path: str, tenant_id: str) -> str:
        """Build the in-memory lookup key for a tenant and secret path.

        Args:
            path: Logical secret path.
            tenant_id: Tenant namespace; an empty value uses the path alone.

        Returns:
            ``tenant_id:path`` when a tenant is supplied, otherwise ``path``.
        """
        return f"{tenant_id}:{path}" if tenant_id else path

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Read an unexpired in-memory value or the shared environment fallback.

        Args:
            path: Logical secret path used for lookup and environment mapping.
            version: Accepted for store compatibility; version selection is not
                supported by this backend.
            tenant_id: Namespace for in-memory values. Environment fallback
                uses the same variable for every tenant selector.

        Returns:
            The current value, or None if neither source has one. On expiry,
            the in-memory entry is removed and that read returns None.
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
        """Replace an in-memory secret and increment its version.

        Args:
            path: Logical secret path.
            value: Secret content held in process memory.
            tenant_id: Namespace for the in-memory entry.
            created_by: Actor label stored in metadata.
            tags: Optional metadata attached to this version.
            ttl_seconds: Positive lifetime in seconds; zero means no expiry.

        Returns:
            Metadata for the newly stored version.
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
        """List in-memory metadata whose paths match the prefix.

        The list includes matching in-memory entries, including expired entries
        until a read removes them.

        Args:
            prefix: Optional logical path prefix.
            tenant_id: Optional in-memory namespace filter; empty lists all
                namespaces.

        Returns:
            Matching in-memory secret metadata.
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
        """Replace an in-memory value and report its version transition.

        Args:
            path: Logical secret path.
            new_value: Replacement secret content.
            tenant_id: Namespace for the in-memory entry.
            created_by: Actor label for the new version.
            invalidate_previous: Accepted for store compatibility; the backend
                retains only one in-memory value per path and tenant.

        Returns:
            Previous version (zero if absent) and new version.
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
        """Remove a process-local secret entry for a path and tenant.

        Args:
            path: Logical secret path.
            version: Accepted for store compatibility; deletion is not versioned.
            tenant_id: Namespace for the in-memory entry.

        Returns:
            True if an in-memory entry was removed, otherwise False.
        """
        _ = version
        key = self._store_key(path, tenant_id)
        if key in self._store:
            del self._store[key]
            logger.info("Deleted secret '%s' (tenant=%s)", path, tenant_id)
            return True
        return False


__all__ = ["EnvSecretStore"]
