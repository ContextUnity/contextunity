"""gRPC handlers for Secret Management RPCs.
Implements GetSecret, PutSecret, ListSecrets, RotateSecret.
All operations require ContextToken with "secrets:read" or "secrets:write".
Secret values are NEVER logged.
"""

from __future__ import annotations

import re

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.logging import safe_log_value
from contextunity.shield.secrets.backend import SecretBackend

PATH_VALIDATION_PATTERN = re.compile(r"^[a-zA-Z0-9/_.-]+$")

logger = get_contextunit_logger(__name__)


class SecretsHandler:
    """gRPC handler for secret management RPCs."""

    def __init__(self, backend: SecretBackend) -> None:
        """Initialize a new instance of SecretsHandler.

        Args:
            backend (SecretBackend): The backend parameter.
        """
        self._backend = backend

    async def get_secret(self, request: ContextUnit) -> ContextUnit:
        """GetSecret — read a secret value by path.

        Args:
            request (ContextUnit): The request payload containing parameters.

        Returns:
            ContextUnit: An instance of ContextUnit.

        Raises:
            SecurityError: If security credentials fail or permissions are insufficient.
        """
        path = request.payload.get("path", "")
        version = request.payload.get("version", 0)
        tenant_id = request.payload.get("tenant_id", "")

        if not path:
            request.payload = {"error": "validation", "message": "Missing 'path'"}
            return request

        if ".." in path:
            raise SecurityError(code="validation_failed", message="Invalid path: traversal detected.")
        if not PATH_VALIDATION_PATTERN.match(path):
            raise SecurityError(code="validation_failed", message="Invalid characters in path.")
        if len([p for p in path.split("/") if p]) > 4:
            raise SecurityError(code="validation_failed", message="Path depth exceeds maximum allowed depth.")

        logger.info("GetSecret path=%s tenant=%s", path, tenant_id)

        secret = await self._backend.get(path, version=version, tenant_id=tenant_id)
        if secret is None:
            request.payload = {"error": "not_found", "message": f"Secret '{path}' not found"}
            return request

        request.payload = {
            "path": secret.path,
            "value": secret.value,  # decrypted — NEVER log this
            "version": secret.version,
            "created_at": secret.created_at.isoformat(),
            "tenant_id": secret.tenant_id,
            "tags": secret.tags,
            "encryption_backend": secret.encryption_backend,
        }
        if secret.expires_at:
            request.payload["expires_at"] = secret.expires_at.isoformat()

        return request

    async def put_secret(self, request: ContextUnit) -> ContextUnit:
        """PutSecret — store or update a secret.

        Args:
            request (ContextUnit): The request payload containing parameters.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        path = request.payload.get("path", "")
        value = request.payload.get("value", "")
        tenant_id = request.payload.get("tenant_id", "")
        created_by = request.payload.get("created_by", "")
        tags = request.payload.get("tags", {})
        ttl_seconds = request.payload.get("ttl_seconds", 0)

        if not path:
            request.payload = {"error": "validation", "message": "Missing 'path'"}
            return request
        if not value:
            request.payload = {"error": "validation", "message": "Missing 'value'"}
            return request

        logger.info(
            "PutSecret path=%s tenant=%s by=%s value=%s",
            path,
            tenant_id,
            created_by,
            safe_log_value(value),
        )

        meta = await self._backend.put(
            path,
            value,
            tenant_id=tenant_id,
            created_by=created_by,
            tags=tags,
            ttl_seconds=ttl_seconds,
        )

        request.payload = {
            "path": meta.path,
            "version": meta.version,
            "created_at": meta.created_at.isoformat(),
            "status": "ok",
        }
        if meta.expires_at:
            request.payload["expires_at"] = meta.expires_at.isoformat()

        return request

    async def list_secrets(self, request: ContextUnit) -> ContextUnit:
        """ListSecrets — list paths and metadata (NO values).

        Args:
            request (ContextUnit): The request payload containing parameters.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        prefix = request.payload.get("prefix", "")
        tenant_id = request.payload.get("tenant_id", "")

        logger.info("ListSecrets prefix=%s tenant=%s", prefix, tenant_id)

        metas = await self._backend.list(prefix, tenant_id=tenant_id)

        request.payload = {
            "secrets": [
                {
                    "path": m.path,
                    "version": m.version,
                    "created_at": m.created_at.isoformat(),
                    "tenant_id": m.tenant_id,
                    "tags": m.tags,
                }
                for m in metas
            ]
        }
        return request

    async def rotate_secret(self, request: ContextUnit) -> ContextUnit:
        """RotateSecret — create new version, optionally invalidate old.

        Args:
            request (ContextUnit): The request payload containing parameters.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        path = request.payload.get("path", "")
        new_value = request.payload.get("new_value", "")
        tenant_id = request.payload.get("tenant_id", "")
        created_by = request.payload.get("created_by", "")
        invalidate_previous = request.payload.get("invalidate_previous", False)

        if not path or not new_value:
            request.payload = {"error": "validation", "message": "Missing 'path' or 'new_value'"}
            return request

        logger.info("RotateSecret path=%s tenant=%s", path, tenant_id)

        old_ver, new_ver = await self._backend.rotate(
            path,
            new_value,
            tenant_id=tenant_id,
            created_by=created_by,
            invalidate_previous=invalidate_previous,
        )

        request.payload = {
            "path": path,
            "old_version": old_ver,
            "new_version": new_ver,
            "status": "ok",
        }
        return request


__all__ = ["SecretsHandler"]
