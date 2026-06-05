"""gRPC handlers for Secret Management RPCs.

Implements GetSecret, PutSecret, ListSecrets, RotateSecret.
All operations require ContextToken with "secrets:read" or "secrets:write".
Secret values are NEVER logged.
"""

from __future__ import annotations

import re

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.logging import safe_log_value
from contextunity.shield.helpers import (
    get_bool,
    get_int,
    get_str,
    protobuf_response,
    request_payload,
    require_str_dict,
)
from contextunity.shield.secrets.backend import SecretBackend

ContextUnit = contextunit_pb2.ContextUnit

PATH_VALIDATION_PATTERN = re.compile(r"^[a-zA-Z0-9/_.-]+$")

logger = get_contextunit_logger(__name__)


def _validate_secret_path(path: str) -> None:
    """Reject traversal and invalid path shapes before backend access."""
    if ".." in path:
        raise SecurityError(code="validation_failed", message="Invalid path: traversal detected.")
    if not PATH_VALIDATION_PATTERN.match(path):
        raise SecurityError(code="validation_failed", message="Invalid characters in path.")
    if len([segment for segment in path.split("/") if segment]) > 4:
        raise SecurityError(code="validation_failed", message="Path depth exceeds maximum allowed depth.")


class SecretsHandler:
    """gRPC handler for secret management RPCs."""

    _backend: SecretBackend

    def __init__(self, backend: SecretBackend) -> None:
        """Initialize a new instance of SecretsHandler.

        Args:
            backend (SecretBackend): The backend parameter.
        """
        self._backend = backend

    @property
    def backend(self) -> SecretBackend:
        """Configured secret storage backend."""
        return self._backend

    async def get_secret(self, request: ContextUnit) -> ContextUnit:
        """GetSecret — read a secret value by path."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        version = get_int(payload, "version", 0)
        tenant_id = get_str(payload, "tenant_id")

        if not path:
            return protobuf_response({"error": "validation", "message": "Missing 'path'"})

        _validate_secret_path(path)

        logger.info("GetSecret path=%s tenant=%s", path, tenant_id)

        secret = await self._backend.get(path, version=version, tenant_id=tenant_id)
        if secret is None:
            return protobuf_response({"error": "not_found", "message": f"Secret '{path}' not found"})

        response_payload: dict[str, object] = {
            "path": secret.path,
            "value": secret.value,
            "version": secret.version,
            "created_at": secret.created_at.isoformat(),
            "tenant_id": secret.tenant_id,
            "tags": secret.tags,
            "encryption_backend": secret.encryption_backend,
        }
        if secret.expires_at:
            response_payload["expires_at"] = secret.expires_at.isoformat()

        return protobuf_response(response_payload)

    async def put_secret(self, request: ContextUnit) -> ContextUnit:
        """PutSecret — store or update a secret."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        value = get_str(payload, "value")
        tenant_id = get_str(payload, "tenant_id")
        created_by = get_str(payload, "created_by")
        tags = require_str_dict(payload, "tags")
        ttl_seconds = get_int(payload, "ttl_seconds", 0)

        if not path:
            return protobuf_response({"error": "validation", "message": "Missing 'path'"})
        if not value:
            return protobuf_response({"error": "validation", "message": "Missing 'value'"})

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

        response_payload: dict[str, object] = {
            "path": meta.path,
            "version": meta.version,
            "created_at": meta.created_at.isoformat(),
            "status": "ok",
        }
        if meta.expires_at:
            response_payload["expires_at"] = meta.expires_at.isoformat()

        return protobuf_response(response_payload)

    async def list_secrets(self, request: ContextUnit) -> ContextUnit:
        """ListSecrets — list paths and metadata (NO values)."""
        payload = request_payload(request)
        prefix = get_str(payload, "prefix")
        tenant_id = get_str(payload, "tenant_id")

        logger.info("ListSecrets prefix=%s tenant=%s", prefix, tenant_id)

        metas = await self._backend.list(prefix, tenant_id=tenant_id)

        return protobuf_response(
            {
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
        )

    async def rotate_secret(self, request: ContextUnit) -> ContextUnit:
        """RotateSecret — create new version, optionally invalidate old."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        new_value = get_str(payload, "new_value")
        tenant_id = get_str(payload, "tenant_id")
        created_by = get_str(payload, "created_by")
        invalidate_previous = get_bool(payload, "invalidate_previous", False)

        if not path or not new_value:
            return protobuf_response({"error": "validation", "message": "Missing 'path' or 'new_value'"})

        logger.info("RotateSecret path=%s tenant=%s", path, tenant_id)

        old_ver, new_ver = await self._backend.rotate(
            path,
            new_value,
            tenant_id=tenant_id,
            created_by=created_by,
            invalidate_previous=invalidate_previous,
        )

        return protobuf_response(
            {
                "path": path,
                "old_version": old_ver,
                "new_version": new_ver,
                "status": "ok",
            }
        )


__all__ = ["SecretsHandler"]
