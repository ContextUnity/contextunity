"""gRPC handlers for Secret Management RPCs.

Implements GetSecret, PutSecret, ListSecrets, RotateSecret.
All operations require verified ContextToken auth with ``shield:secrets:*`` permissions.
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


def _secret_permission(operation: str, path: str) -> str:
    return f"shield:secrets:{operation}:{path}"


def _prompt_path_parts(path: str) -> tuple[str, str] | None:
    parts = [segment for segment in path.split("/") if segment]
    if len(parts) in (3, 4) and parts[1] == "prompts":
        return parts[0], parts[-1]
    return None


def _prompt_project_id(path: str) -> str | None:
    """Return the owning project for a prompt path or namespace prefix."""
    parts = [segment for segment in path.split("/") if segment]
    if len(parts) >= 2 and parts[1] == "prompts":
        return parts[0]
    return None


def _is_api_key_path(path: str) -> bool:
    parts = [segment for segment in path.split("/") if segment]
    return len(parts) >= 3 and parts[1].lower() == "api_keys"


def validate_secret_path(path: str) -> None:
    """Reject traversal and invalid path shapes before backend access."""
    if ".." in path:
        raise SecurityError(code="validation_failed", message="Invalid path: traversal detected.")
    if not PATH_VALIDATION_PATTERN.match(path):
        raise SecurityError(code="validation_failed", message="Invalid characters in path.")
    if len([segment for segment in path.split("/") if segment]) > 4:
        raise SecurityError(code="validation_failed", message="Path depth exceeds maximum allowed depth.")


def require_secret_access(path: str, tenant_id: str, *, operation: str) -> None:
    """Enforce tenant and protected-namespace authorization for Shield secrets."""
    if not tenant_id:
        raise SecurityError("Shield secret access requires tenant_id")

    from contextunity.core.authz.context import get_auth_context

    auth_ctx = get_auth_context()
    if auth_ctx is None:
        raise SecurityError("Shield secret access requires verified auth context")

    prompt_project_id = _prompt_project_id(path)
    if prompt_project_id is not None and auth_ctx.project_id != prompt_project_id:
        raise SecurityError("Shield prompt access denied: caller project does not own prompt")

    if auth_ctx.has_permission("admin:all"):
        return

    if not auth_ctx.can_access_tenant(tenant_id):
        raise SecurityError(f"Shield secret access denied for tenant '{tenant_id}'")

    coarse = f"shield:secrets:{operation}"
    if not auth_ctx.has_permission(coarse):
        raise SecurityError(f"Shield secret access denied: missing permission '{coarse}'")

    if operation != "read":
        return

    prompt_parts = _prompt_path_parts(path)
    if prompt_parts is not None:
        project_id, node_name = prompt_parts
        expected_agent = f"node:{project_id}:{node_name}"
        if auth_ctx.token.agent_id != expected_agent:
            raise SecurityError("Shield prompt access denied: caller is not the owning project node")
        return

    if not _is_api_key_path(path):
        return

    exact = _secret_permission(operation, path)
    if not auth_ctx.has_permission(exact):
        raise SecurityError(f"Shield secret access denied: missing permission '{exact}'")


class SecretsHandler:
    """gRPC handler for secret management RPCs."""

    _backend: SecretBackend

    def __init__(self, backend: SecretBackend) -> None:
        """Bind the backend used after request-level secret authorization.

        Args:
            backend: Store that owns secret reads, writes, and metadata.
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

        validate_secret_path(path)
        require_secret_access(path, tenant_id, operation="read")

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

        validate_secret_path(path)
        require_secret_access(path, tenant_id, operation="write")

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

        if prefix:
            validate_secret_path(prefix)
        require_secret_access(prefix, tenant_id, operation="read")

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

        validate_secret_path(path)
        require_secret_access(path, tenant_id, operation="write")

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
