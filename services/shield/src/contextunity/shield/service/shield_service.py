"""gRPC service implementation for ContextShield policy engine."""

from __future__ import annotations

import time
from typing import Mapping, cast

import grpc
from contextunity.core import contextunit_pb2, get_contextunit_logger, shield_pb2_grpc
from contextunity.core.authz.context import get_auth_context
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.shield.config import ShieldConfig
from contextunity.shield.firewall import Shield
from contextunity.shield.secrets.factory import create_secret_backend
from contextunity.shield.service.handlers.secrets import SecretsHandler

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


async def _validate_tenant_access(context, tenant_id: str) -> None:
    """Validate that the caller token has access to the requested tenant.

    Args:
        context (Any): The request context payload.
        tenant_id (str): The tenant id parameter.
    """
    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None

    if not token:
        logger.warning("Shield: request rejected — no verified auth token in context")
        await context.abort(
            grpc.StatusCode.UNAUTHENTICATED,
            "Missing or invalid ContextToken.",
        )
        return

    if not tenant_id:
        await context.abort(
            grpc.StatusCode.PERMISSION_DENIED,
            "Missing tenant_id in production mode.",
        )
        return

    if hasattr(token, "can_access_tenant") and not token.can_access_tenant(tenant_id):
        await context.abort(
            grpc.StatusCode.PERMISSION_DENIED,
            f"Tenant access denied: {tenant_id}",
        )


async def _validate_secret_path_access(context, requested_path: str) -> None:
    """Validate if token has path-restricted access to this exact secret.

    Args:
        context (Any): The request context payload.
        requested_path (str): The requested path parameter.
    """
    from contextunity.core.authz.context import get_auth_context

    auth_ctx = get_auth_context()
    token = auth_ctx.token if auth_ctx else None

    if not token or not requested_path:
        return

    permissions = getattr(token, "permissions", ())

    narrowed_paths = [
        p.replace("shield:secrets:read:", "") for p in permissions if p.startswith("shield:secrets:read:")
    ]

    if narrowed_paths and requested_path not in narrowed_paths:
        logger.warning(
            "Token provenance %s attempted to read '%s' but is restricted to %s",
            getattr(token, "provenance", []),
            requested_path,
            narrowed_paths,
        )
        await context.abort(
            grpc.StatusCode.PERMISSION_DENIED,
            f"Token scope restricts reading secret: {requested_path}",
        )
        return

    if narrowed_paths:
        return

    if "shield:secrets:read" in permissions:
        return


def make_response(payload: Mapping[str, object], original_unit: ContextUnit | None = None) -> ContextUnit:
    """Helper to create a response ContextUnit.

    Args:
        payload (Mapping[str, object]): The payload dictionary to process.
        original_unit (ContextUnit | None): The original unit parameter.

    Returns:
        ContextUnit: An instance of ContextUnit.
    """
    from google.protobuf.json_format import ParseDict
    from google.protobuf.struct_pb2 import Struct

    s = Struct()
    ParseDict(dict(payload), s)

    return ContextUnit(payload=s)


class ShieldService(shield_pb2_grpc.ShieldServiceServicer):
    """contextunity.shield gRPC Service Implementation."""

    def __init__(self, config: ShieldConfig):
        """Initialize a new instance of ShieldService.

        Args:
            config (ShieldConfig): The configuration settings dict or object.
        """
        self.config = config
        self.firewall = Shield(
            injection_enabled=True,
            jailbreak_enabled=True,
            fail_closed=True,
        )
        # Create secret backend from config
        secret_backend = create_secret_backend(
            backend_type=config.shield_secret_backend,
        )
        self.secrets = SecretsHandler(backend=secret_backend)

        # PKI database (for per-project key management)
        from contextunity.shield.db import ShieldDB
        from contextunity.shield.service.handlers.pki import PKIHandler

        db_path = getattr(config, "shield_db_path", "") or "/opt/contextunity.shield/data/shield.db"
        master_key = getattr(config, "shield_master_key", "")
        self._shield_db = ShieldDB(db_path, master_key=master_key)
        self._pki = PKIHandler(self._shield_db, make_response)

        logger.info(
            "Shield Service initialized (secret_backend=%s, db=%s)",
            str(config.shield_secret_backend),
            db_path,
        )

    # --- Firewall RPCs ---

    @grpc_error_handler
    async def Scan(self, request: ContextUnit, context) -> ContextUnit:
        """Scan text for security threats.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        start = time.monotonic()

        # Convert Struct to dict
        req_payload = dict(request.payload.fields)
        text = ""
        rag_context = ""

        # Protobuf Struct handling is tricky, simplified access:
        if "text" in req_payload:
            text = req_payload["text"].string_value
        if "context" in req_payload:
            rag_context = req_payload["context"].string_value

        result = self.firewall.check(user_input=text, context=rag_context)

        response_payload = {
            "allowed": result.allowed,
            "blocked": result.blocked,
            "reason": result.reason,
            "severity": result.severity.name,
            "latency_ms": (time.monotonic() - start) * 1000,
            "threats": [
                {
                    "validator": f.validator,
                    "reason": f.reason,
                    "severity": f.severity.name if hasattr(f.severity, "name") else str(f.severity),
                }
                for f in result.flags
            ],
        }

        return make_response(response_payload)

    # --- Secret RPCs ---

    def _parse_payload(self, request: ContextUnit) -> dict[str, object]:
        """Extract dict from protobuf Struct payload.

        Args:
            request (ContextUnit): The request payload containing parameters.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        from google.protobuf.json_format import MessageToDict

        return MessageToDict(request.payload)

    @grpc_error_handler
    async def GetSecret(self, request: ContextUnit, context) -> ContextUnit:
        """Getsecret.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = self._parse_payload(request)
        path = cast(str, payload.get("path", ""))
        version = int(cast(int | str | float | bool, payload.get("version", 0)))
        tenant_id = cast(str, payload.get("tenant_id", ""))

        if not path:
            return make_response({"error": "validation", "message": "Missing 'path'"})

        await _validate_tenant_access(context, tenant_id)
        await _validate_secret_path_access(context, path)

        secret = await self.secrets._backend.get(path, version=version, tenant_id=tenant_id)
        if secret is None:
            return make_response({"error": "not_found", "message": f"Secret '{path}' not found"})

        resp = {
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
    async def PutSecret(self, request: ContextUnit, context) -> ContextUnit:
        """Putsecret.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = self._parse_payload(request)
        path = cast(str, payload.get("path", ""))
        value = cast(str, payload.get("value", ""))
        tenant_id = cast(str, payload.get("tenant_id", ""))
        created_by = cast(str, payload.get("created_by", ""))
        tags = cast(dict[str, str], payload.get("tags", {}))
        ttl_seconds = int(cast(int | str | float | bool, payload.get("ttl_seconds", 0)))

        if not path or not value:
            return make_response({"error": "validation", "message": "Missing 'path' or 'value'"})

        await _validate_tenant_access(context, tenant_id)

        logger.info("PutSecret path=%s tenant=%s by=%s", path, tenant_id, created_by)

        meta = await self.secrets._backend.put(
            path,
            value,
            tenant_id=tenant_id,
            created_by=created_by,
            tags=tags,
            ttl_seconds=ttl_seconds,
        )
        resp = {
            "path": meta.path,
            "version": meta.version,
            "created_at": meta.created_at.isoformat(),
            "status": "ok",
        }
        if meta.expires_at:
            resp["expires_at"] = meta.expires_at.isoformat()
        return make_response(resp)

    @grpc_error_handler
    async def ListSecrets(self, request: ContextUnit, context) -> ContextUnit:
        """Listsecrets.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = self._parse_payload(request)
        prefix = cast(str, payload.get("prefix", ""))
        tenant_id = cast(str, payload.get("tenant_id", ""))

        await _validate_tenant_access(context, tenant_id)

        metas = await self.secrets._backend.list(prefix, tenant_id=tenant_id)
        return make_response(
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

    @grpc_error_handler
    async def RotateSecret(self, request: ContextUnit, context) -> ContextUnit:
        """Rotatesecret.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = self._parse_payload(request)
        path = cast(str, payload.get("path", ""))
        new_value = cast(str, payload.get("new_value", ""))
        tenant_id = cast(str, payload.get("tenant_id", ""))
        created_by = cast(str, payload.get("created_by", ""))

        if not path or not new_value:
            return make_response({"error": "validation", "message": "Missing 'path' or 'new_value'"})

        await _validate_tenant_access(context, tenant_id)

        old_ver, new_ver = await self.secrets._backend.rotate(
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

    @grpc_error_handler
    async def Encrypt(self, request: ContextUnit, context) -> ContextUnit:
        """Encrypt.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Encrypt RPC is not implemented")
        return make_response({"error": "unimplemented", "message": "Encrypt RPC is not implemented"})

    @grpc_error_handler
    async def Decrypt(self, request: ContextUnit, context) -> ContextUnit:
        """Decrypt.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        await context.abort(grpc.StatusCode.UNIMPLEMENTED, "Decrypt RPC is not implemented")
        return make_response({"error": "unimplemented", "message": "Decrypt RPC is not implemented"})

    # --- GetStats ---

    @grpc_error_handler
    async def GetStats(self, request: ContextUnit, context) -> ContextUnit:
        """Getstats.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        return make_response(
            {
                "status": "ok",
                "version": "0.4.0",
                "service": "contextunity.shield",
                "projects": len(self._shield_db.list_projects()),
            }
        )

    # --- PKI RPCs ---

    @grpc_error_handler
    async def SyncProjectPolicy(self, request: ContextUnit, context) -> ContextUnit:
        """Syncprojectpolicy.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        return await self._pki.sync_project_policy(request, context)

    @grpc_error_handler
    async def IssueSessionToken(self, request: ContextUnit, context) -> ContextUnit:
        """Issuesessiontoken.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        return await self._pki.issue_session_token(request, context)

    @grpc_error_handler
    async def GetProjectPublicKey(self, request: ContextUnit, context) -> ContextUnit:
        """Getprojectpublickey.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        return await self._pki.get_project_public_key(request, context)

    @grpc_error_handler
    async def RotateProjectKey(self, request: ContextUnit, context) -> ContextUnit:
        """Rotateprojectkey.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        return await self._pki.rotate_project_key(request, context)
