"""Session issuance and attenuation for Shield PKI handlers."""

from __future__ import annotations

import base64
import json
import math
import secrets
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.permissions import service_session_permissions
from contextunity.core.types import ContextUnitPayload, is_json_dict, is_object_list
from contextunity.shield.helpers import ShieldResponseFactory, request_payload
from contextunity.shield.service.handlers.pki_bootstrap import (
    ShieldServicerContext,
    project_id_from_payload,
    verify_project_bootstrap_token,
)

ContextUnit = contextunit_pb2.ContextUnit
logger = get_contextunit_logger(__name__)

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.db.models import ProjectPolicy
    from contextunity.shield.revocation import RevocationStore


_SERVICE_PERMISSIONS_MAP: dict[str, list[str]] = {
    service: list(service_session_permissions(service)) for service in ("brain", "router", "worker", "shield")
}


def _is_project_scoped_runtime_permission(permission: str, project_id: str) -> bool:
    """Allow bootstrap-scoped runtime permissions bound to this project."""
    return permission in {
        f"tools:register:{project_id}",
        "tools:register",
        f"stream:executor:{project_id}",
        "stream:executor",
    }


async def issue_session_token(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    get_revocation_store: Callable[[], RevocationStore],
    request: ContextUnit,
    context: ShieldServicerContext,
) -> ContextUnit:
    """Authenticate a project and issue an attenuated Ed25519 session token."""
    from contextunity.core.permissions import Permissions, expand_permissions

    payload = request_payload(request)
    project_id = project_id_from_payload(payload)
    if not project_id:
        return respond({"error": "validation", "message": "Missing 'project_id'"})

    verified_token, error_response = verify_project_bootstrap_token(
        db, respond, context, project_id, Permissions.SHIELD_SESSION_TOKEN_ISSUE
    )
    if error_response is not None:
        return error_response
    assert verified_token is not None
    parent_is_session = verified_token.token_id.startswith("session:")
    if parent_is_session:
        try:
            revocations = get_revocation_store()
            if verified_token.revocation_id and await revocations.get_reason(verified_token.revocation_id):
                return respond({"error": "unauthenticated", "message": "Parent session token is revoked"})
            epoch = await revocations.get_project_epoch(project_id)
            if epoch is not None and (verified_token.iat is None or verified_token.iat < epoch):
                return respond({"error": "unauthenticated", "message": "Parent session token predates project epoch"})
        except Exception:
            logger.exception("Session renewal revocation check failed for project %s", project_id)
            return respond({"error": "unavailable", "message": "Session revocation state is unavailable"})

    private_key = db.get_private_key(project_id)
    if not private_key:
        return respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

    required_services = payload.get("requiredServices")
    if required_services is None:
        required_services = payload.get("required_services")
    required_service_permissions: set[str] = set()
    if is_json_dict(required_services):
        for service, enabled in required_services.items():
            if enabled and service in _SERVICE_PERMISSIONS_MAP:
                required_service_permissions.update(_SERVICE_PERMISSIONS_MAP[service])

    policy: ProjectPolicy | None = db.get_policy(project_id)
    policy_permissions: set[str] = set(policy.allowed_permissions) if policy else set()
    max_ttl = policy.max_ttl_seconds if policy else 3600
    missing_required = required_service_permissions - policy_permissions
    if missing_required:
        return respond(
            {
                "error": "permission_denied",
                "message": (
                    "Required service permissions exceed project policy: "
                    f"{sorted(missing_required)}. Sync project policy explicitly before issuing a session token."
                ),
            }
        )

    requested_obj = payload.get("requestedToken") or payload.get("requested_token")
    requested: ContextUnitPayload = {}
    if is_json_dict(requested_obj):
        requested.update(requested_obj)
    requested_permissions_raw = requested.get("permissions", [])
    requested_permissions = (
        [entry for entry in requested_permissions_raw if isinstance(entry, str) and entry]
        if is_object_list(requested_permissions_raw)
        else []
    )
    if requested_permissions:
        denied = [
            permission
            for permission in requested_permissions
            if permission not in policy_permissions
            and not _is_project_scoped_runtime_permission(permission, project_id)
        ]
        if denied:
            return respond(
                {
                    "error": "permission_denied",
                    "message": f"Requested permissions exceed project policy: {sorted(denied)}",
                }
            )
        if parent_is_session:
            parent_permissions = set(expand_permissions(verified_token.permissions))
            denied_by_parent = [
                permission for permission in requested_permissions if permission not in parent_permissions
            ]
            if denied_by_parent:
                return respond(
                    {
                        "error": "permission_denied",
                        "message": f"Requested permissions exceed parent session: {sorted(denied_by_parent)}",
                    }
                )
        permissions = requested_permissions
    else:
        permissions = list(verified_token.permissions) if parent_is_session else list(policy_permissions)

    key_info = db.get_public_key(project_id)
    if not key_info:
        return respond({"error": "internal", "message": "Key info not found"})
    _pub_b64, _algorithm, kid = key_info
    now = time.time()
    parent_expiry: float | None = None
    if parent_is_session:
        parent_expiry = verified_token.exp_unix
        if parent_expiry is None or not math.isfinite(parent_expiry) or parent_expiry <= now:
            return respond({"error": "unauthenticated", "message": "Parent session token has no valid future expiry"})

    requested_exp_raw = requested.get("exp_unix")
    requested_exp: float | None = None
    if requested_exp_raw:
        try:
            requested_exp = float(str(requested_exp_raw))
        except (TypeError, ValueError):
            return respond({"error": "invalid_argument", "message": "exp_unix must be a numeric Unix timestamp"})
        if requested_exp <= now:
            return respond({"error": "invalid_argument", "message": "exp_unix must be in the future"})
    expires_at = min(now + max_ttl, requested_exp) if requested_exp else now + max_ttl
    if parent_expiry is not None:
        expires_at = min(expires_at, parent_expiry)

    requested_tenants_raw = requested.get("allowed_tenants", [])
    requested_tenants = (
        [entry for entry in requested_tenants_raw if isinstance(entry, str) and entry]
        if is_object_list(requested_tenants_raw)
        else []
    )
    if not requested_tenants:
        allowed_tenants = list(verified_token.allowed_tenants) if parent_is_session else [project_id]
    else:
        grantable = set(policy.allowed_tenants) | {project_id} if policy else {project_id}
        denied_tenants = [tenant for tenant in requested_tenants if tenant not in grantable]
        if denied_tenants:
            return respond(
                {
                    "error": "permission_denied",
                    "message": (
                        f"Requested token tenant scope exceeds project policy: {sorted(denied_tenants)}. "
                        "A platform operator must widen the project tenant ceiling "
                        "(local `contextshield project-policy --tenants`) before issuing a session token."
                    ),
                }
            )
        if parent_is_session:
            denied_by_parent = [tenant for tenant in requested_tenants if not verified_token.can_access_tenant(tenant)]
            if denied_by_parent:
                return respond(
                    {
                        "error": "permission_denied",
                        "message": f"Requested tenant scope exceeds parent session: {sorted(denied_by_parent)}",
                    }
                )
        allowed_tenants = requested_tenants

    if parent_is_session:
        user_id = verified_token.user_id
        agent_id = verified_token.agent_id
        user_namespace = verified_token.user_namespace
    else:
        user_id = str(requested.get("user_id")) if requested.get("user_id") else None
        agent_id = str(requested.get("agent_id")) if requested.get("agent_id") else f"project:{project_id}"
        user_namespace = str(requested.get("user_namespace")) if requested.get("user_namespace") else "default"

    revocation_id = f"session:{project_id}:{secrets.token_urlsafe(12)}"
    token_payload = json.dumps(
        {
            "token_id": f"session:{project_id}:{int(now)}",
            "project_binding": {"kind": "project", "project_id": project_id},
            "permissions": permissions,
            "allowed_tenants": allowed_tenants,
            "exp_unix": expires_at,
            "iat": now,
            "revocation_id": revocation_id,
            "user_id": user_id,
            "agent_id": agent_id,
            "user_namespace": user_namespace,
        }
    ).encode()
    payload_b64 = base64.b64encode(token_payload).decode()
    sig_b64 = base64.b64encode(private_key.sign(payload_b64.encode())).decode()
    return respond(
        {
            "session_token": f"{kid}.{payload_b64}.{sig_b64}",
            "kid": kid,
            "expires_at": expires_at,
            "permissions": permissions,
            "revocation_id": revocation_id,
        }
    )
