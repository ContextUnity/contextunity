"""gRPC service implementation for ContextShield policy engine."""

from __future__ import annotations

import time
from collections.abc import Mapping

import grpc
from contextunity.core import contextunit_pb2, get_contextunit_logger, shield_pb2_grpc
from contextunity.core.authz.context import get_auth_context
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.sdk.execution_trace_artifacts import (
    ProtectExecutionTraceArtifactRequest,
    UnprotectExecutionTraceArtifactRequest,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.shield.config import ShieldConfig
from contextunity.shield.db import ShieldDB
from contextunity.shield.firewall import Shield
from contextunity.shield.helpers import (
    get_int,
    get_str,
    request_payload,
    require_str_dict,
    struct_to_payload,
)
from contextunity.shield.secrets.factory import create_secret_backend
from contextunity.shield.service.handlers.pki import PKIHandler
from contextunity.shield.service.handlers.secrets import (
    SecretsHandler,
    require_secret_access,
    validate_secret_path,
)
from contextunity.shield.trace_artifact_protector import TraceArtifactProtector
from grpc.aio import ServicerContext

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]


async def _resolve_tenant_id(context: ShieldServicerContext, payload_tenant_id: str | None = None) -> str:
    """Derive canonical tenant from the verified token (SPOT)."""
    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None

    if not token:
        logger.warning("Shield: request rejected — no verified auth token in context")
        await context.abort(
            grpc.StatusCode.UNAUTHENTICATED,
            "Missing or invalid ContextToken.",
        )

    from contextunity.core.authz import resolve_token_tenant
    from contextunity.core.exceptions import ConfigurationError, SecurityError

    try:
        return resolve_token_tenant(
            token,
            requested_tenant_id=payload_tenant_id,
            boundary="Shield RPC",
        )
    except (ConfigurationError, SecurityError) as exc:
        await context.abort(
            grpc.StatusCode.PERMISSION_DENIED,
            str(exc),
        )


_validate_tenant_access = _resolve_tenant_id


def make_response(payload: Mapping[str, object]) -> ContextUnit:
    """Helper to create a response ContextUnit."""
    from google.protobuf.json_format import ParseDict
    from google.protobuf.struct_pb2 import Struct

    struct = Struct()
    _ = ParseDict(dict(payload), struct)

    return ContextUnit(payload=struct)


class ShieldService(shield_pb2_grpc.ShieldServiceServicer):
    """contextunity.shield gRPC Service Implementation."""

    config: ShieldConfig
    firewall: Shield
    secrets: SecretsHandler
    _shield_db: ShieldDB
    _pki: PKIHandler
    _trace_artifact_protector: TraceArtifactProtector | None

    def __init__(self, config: ShieldConfig) -> None:
        """Initialize ShieldService from configuration."""
        self.config = config
        self.firewall = Shield(
            injection_enabled=True,
            jailbreak_enabled=True,
            fail_closed=True,
        )

        db_path = config.shield_db_path or "/opt/contextunity.shield/data/shield.db"
        master_key = config.shield_master_key
        if not master_key and not config.dev_mode:
            from contextunity.core.exceptions import ConfigurationError

            raise ConfigurationError(
                "SHIELD_MASTER_KEY is required outside dev mode: project private keys "
                "must be encrypted at rest. Set SHIELD_MASTER_KEY (Fernet key) or "
                "DEV_MODE=1 for local development."
            )

        # The sqlite secret backend reuses the same DB file + master key as PKI.
        secret_backend = create_secret_backend(
            backend_type=config.shield_secret_backend,
            db_path=db_path,
            master_key=master_key,
            dev_mode=config.dev_mode,
        )
        self.secrets = SecretsHandler(backend=secret_backend)

        self._shield_db = ShieldDB(db_path, master_key=master_key, dev_mode=config.dev_mode)
        self._pki = PKIHandler(self._shield_db, make_response, redis_url=config.redis.url)
        self._trace_artifact_protector = TraceArtifactProtector(master_key) if master_key else None

        logger.info(
            "Shield Service initialized (secret_backend=%s, db=%s)",
            str(config.shield_secret_backend),
            db_path,
        )

    @grpc_error_handler
    async def Scan(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Scan text for security threats."""
        start = time.monotonic()

        payload = struct_to_payload(request.payload)
        text = get_str(payload, "text")
        rag_context = get_str(payload, "context")

        # Tenant guard (v1alpha7 Phase E2): unlike secrets:read:{tenant}/...,
        # Scan has no tenant-namespaced resource — a token with no tenant
        # scope at all (e.g. a service-level scanner) may legitimately call
        # Scan with no tenant claim. Only enforce membership when the caller
        # actually asserts a tenant_id; a bare token check still applies so
        # this handler fails closed if invoked without any verified token.
        auth_ctx = get_auth_context()
        token = auth_ctx.token if auth_ctx else None
        if not token:
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing or invalid ContextToken.")

        payload_tenant = get_str(payload, "tenant_id") or None
        if payload_tenant and not token.can_access_tenant(payload_tenant):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED,
                f"Tenant access denied: {payload_tenant}",
            )

        result = self.firewall.check(user_input=text, context=rag_context)

        response_payload: ContextUnitPayload = {
            "allowed": result.allowed,
            "blocked": result.blocked,
            "reason": result.reason,
            "severity": result.severity.name,
            "latency_ms": (time.monotonic() - start) * 1000,
            "threats": [
                {
                    "validator": flag.validator,
                    "reason": flag.reason,
                    "severity": flag.severity.name if hasattr(flag.severity, "name") else str(flag.severity),
                }
                for flag in result.flags
            ],
        }

        return make_response(response_payload)

    @grpc_error_handler
    async def GetSecret(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """GetSecret RPC."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        version = get_int(payload, "version", 0)
        payload_tenant = get_str(payload, "tenant_id") or None
        tenant_id = await _resolve_tenant_id(context, payload_tenant)
        if not path:
            return make_response({"error": "validation", "message": "Missing 'path'"})

        validate_secret_path(path)
        require_secret_access(path, tenant_id, operation="read")

        secret = await self.secrets.backend.get(path, version=version, tenant_id=tenant_id)
        if secret is None:
            return make_response({"error": "not_found", "message": f"Secret '{path}' not found"})

        resp: ContextUnitPayload = {
            "path": secret.path,
            "value": secret.value,
            "version": secret.version,
            "created_at": secret.created_at.isoformat(),
            "tenant_id": secret.tenant_id,
            "tags": secret.tags,
        }
        if secret.expires_at:
            resp["expires_at"] = secret.expires_at.isoformat()
        return make_response(resp)

    @grpc_error_handler
    async def PutSecret(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """PutSecret RPC."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        value = get_str(payload, "value")
        payload_tenant = get_str(payload, "tenant_id") or None
        created_by = get_str(payload, "created_by")
        tags = require_str_dict(payload, "tags")
        ttl_seconds = get_int(payload, "ttl_seconds", 0)

        if not path or not value:
            return make_response({"error": "validation", "message": "Missing 'path' or 'value'"})

        tenant_id = await _resolve_tenant_id(context, payload_tenant)

        logger.info("PutSecret path=%s tenant=%s by=%s", path, tenant_id, created_by)

        meta = await self.secrets.backend.put(
            path,
            value,
            tenant_id=tenant_id,
            created_by=created_by,
            tags=tags,
            ttl_seconds=ttl_seconds,
        )
        resp: ContextUnitPayload = {
            "path": meta.path,
            "version": meta.version,
            "created_at": meta.created_at.isoformat(),
            "status": "ok",
        }
        if meta.expires_at:
            resp["expires_at"] = meta.expires_at.isoformat()
        return make_response(resp)

    @grpc_error_handler
    async def ListSecrets(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """ListSecrets RPC."""
        payload = request_payload(request)
        prefix = get_str(payload, "prefix")
        payload_tenant = get_str(payload, "tenant_id") or None
        tenant_id = await _resolve_tenant_id(context, payload_tenant)

        metas = await self.secrets.backend.list(prefix, tenant_id=tenant_id)
        return make_response(
            {
                "secrets": [
                    {
                        "path": meta.path,
                        "version": meta.version,
                        "created_at": meta.created_at.isoformat(),
                        "tenant_id": meta.tenant_id,
                        "tags": meta.tags,
                    }
                    for meta in metas
                ]
            }
        )

    @grpc_error_handler
    async def RotateSecret(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """RotateSecret RPC."""
        payload = request_payload(request)
        path = get_str(payload, "path")
        new_value = get_str(payload, "new_value")
        payload_tenant = get_str(payload, "tenant_id") or None
        created_by = get_str(payload, "created_by")

        if not path or not new_value:
            return make_response({"error": "validation", "message": "Missing 'path' or 'new_value'"})

        tenant_id = await _resolve_tenant_id(context, payload_tenant)

        old_ver, new_ver = await self.secrets.backend.rotate(
            path,
            new_value,
            tenant_id=tenant_id,
            created_by=created_by,
        )
        return make_response(
            {
                "path": path,
                "old_version": old_ver,
                "new_version": new_ver,
                "status": "ok",
            }
        )

    async def _authorize_trace_artifact_binding(
        self,
        *,
        tenant_id: str,
        project_id: str,
        context: ShieldServicerContext,
    ) -> None:
        """Bind artifact cryptography to the verified tenant and project token."""
        resolved_tenant = await _resolve_tenant_id(context, tenant_id)
        auth_ctx = get_auth_context()
        token = auth_ctx.token if auth_ctx else None
        if (
            token is None
            or resolved_tenant != tenant_id
            or not isinstance(token.project_binding, ProjectBound)
            or token.project_binding.project_id != project_id
        ):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED,
                "Trace artifact protection binding denied.",
            )

    @grpc_error_handler
    async def Encrypt(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Protect one closed identity-bound Execution Trace artifact payload."""
        protector = self._trace_artifact_protector
        if protector is None:
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                "Trace artifact protector is unavailable.",
            )
        params = ProtectExecutionTraceArtifactRequest.model_validate(request_payload(request))
        await self._authorize_trace_artifact_binding(
            tenant_id=params.identity.tenant_id,
            project_id=params.identity.project_id,
            context=context,
        )
        envelope = protector.protect(params)
        return make_response(envelope.model_dump(mode="json"))

    @grpc_error_handler
    async def Decrypt(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Unprotect one artifact only after exact identity authorization."""
        protector = self._trace_artifact_protector
        if protector is None:
            await context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                "Trace artifact protector is unavailable.",
            )
        params = UnprotectExecutionTraceArtifactRequest.model_validate(request_payload(request))
        await self._authorize_trace_artifact_binding(
            tenant_id=params.envelope.identity.tenant_id,
            project_id=params.envelope.identity.project_id,
            context=context,
        )
        plaintext = protector.unprotect(params)
        return make_response(plaintext.model_dump(mode="json"))

    @grpc_error_handler
    async def GetStats(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """GetStats RPC."""
        _ = request
        _ = context
        project_count = len(self._shield_db.list_projects())
        return make_response(
            {
                "status": "ok",
                "version": "0.4.0",
                "service": "contextunity.shield",
                "projects": project_count,
            }
        )

    @grpc_error_handler
    async def SyncProjectPolicy(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """SyncProjectPolicy RPC."""
        return await self._pki.sync_project_policy(request, context)

    @grpc_error_handler
    async def IssueSessionToken(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """IssueSessionToken RPC."""
        return await self._pki.issue_session_token(request, context)

    @grpc_error_handler
    async def GetProjectPublicKey(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """GetProjectPublicKey RPC."""
        return await self._pki.get_project_public_key(request, context)

    @grpc_error_handler
    async def RotateProjectKey(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """RotateProjectKey RPC."""
        return await self._pki.rotate_project_key(request, context)
