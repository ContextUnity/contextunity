"""Session issuance and attenuation for Shield PKI handlers."""

from __future__ import annotations

import base64
import json
import math
import secrets
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.core.permissions import Permissions, expand_permissions, service_session_permissions
from contextunity.core.token_utils.identity import TokenKind, is_session_token, new_token_id
from contextunity.core.token_utils.serialization import token_to_payload_dict
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload, is_json_dict, is_object_list
from contextunity.shield.db.sqlite_access import run_blocking
from contextunity.shield.exceptions import ShieldNotFoundError, ShieldUnauthenticatedError, ShieldValidationError
from contextunity.shield.helpers import ShieldResponseFactory, request_payload
from contextunity.shield.service.handlers.pki_bootstrap import (
    ShieldServicerContext,
    denial,
    project_id_from_payload,
    require_live_session,
    verify_project_bootstrap_token,
)

ContextUnit = contextunit_pb2.ContextUnit

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.db.models import ProjectPolicy
    from contextunity.shield.db.pki import ProjectSigningKey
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


def _required_service_permissions(payload: ContextUnitPayload) -> set[str]:
    """Collect the permissions implied by the enabled ``requiredServices``."""
    required_services = payload.get("requiredServices")
    if required_services is None:
        required_services = payload.get("required_services")
    permissions: set[str] = set()
    if is_json_dict(required_services):
        for service, enabled in required_services.items():
            if enabled and service in _SERVICE_PERMISSIONS_MAP:
                permissions.update(_SERVICE_PERMISSIONS_MAP[service])
    return permissions


def _requested_strings(requested: ContextUnitPayload, key: str) -> list[str]:
    raw = requested.get(key, [])
    return [entry for entry in raw if isinstance(entry, str) and entry] if is_object_list(raw) else []


def _grant_permissions(
    requested: ContextUnitPayload,
    policy_permissions: set[str],
    parent: ContextToken | None,
    project_id: str,
) -> list[str]:
    """Attenuate requested permissions by project policy and the parent session."""
    wanted = _requested_strings(requested, "permissions")
    if not wanted:
        return list(parent.permissions) if parent else list(policy_permissions)
    denied = [
        permission
        for permission in wanted
        if permission not in policy_permissions and not _is_project_scoped_runtime_permission(permission, project_id)
    ]
    if denied:
        raise denial(project_id, f"Requested permissions exceed project policy: {sorted(denied)}")
    if parent:
        parent_permissions = set(expand_permissions(parent.permissions))
        denied = [permission for permission in wanted if permission not in parent_permissions]
        if denied:
            raise denial(project_id, f"Requested permissions exceed parent session: {sorted(denied)}")
    return wanted


def _expiry(requested: ContextUnitPayload, now: float, max_ttl: int, parent: ContextToken | None) -> float:
    """Clamp the requested expiry to the policy TTL and the parent's lifetime."""
    parent_expiry: float | None = None
    if parent:
        parent_expiry = parent.exp_unix
        # The parent was live at ingress; it can expire during the revocation and key reads.
        if parent_expiry is None or parent_expiry <= now:
            raise ShieldUnauthenticatedError("Parent session token has no valid future expiry")

    expires_at = now + max_ttl
    requested_exp_raw = requested.get("exp_unix")
    if requested_exp_raw is not None:
        try:
            requested_exp = float(str(requested_exp_raw))
        except ValueError:
            raise ShieldValidationError("exp_unix must be a numeric Unix timestamp") from None
        if not now < requested_exp < math.inf:
            raise ShieldValidationError("exp_unix must be a finite time in the future")
        expires_at = min(expires_at, requested_exp)
    return expires_at if parent_expiry is None else min(expires_at, parent_expiry)


def _grant_tenants(
    requested: ContextUnitPayload,
    policy: ProjectPolicy | None,
    parent: ContextToken | None,
    project_id: str,
) -> list[str]:
    """Attenuate requested tenants by the project ceiling and the parent session."""
    wanted = _requested_strings(requested, "allowed_tenants")
    if not wanted:
        return list(parent.allowed_tenants) if parent else [project_id]
    grantable = set(policy.allowed_tenants) | {project_id} if policy else {project_id}
    denied = [tenant for tenant in wanted if tenant not in grantable]
    if denied:
        raise denial(
            project_id,
            f"Requested token tenant scope exceeds project policy: {sorted(denied)}. "
            "A platform operator must widen the project tenant ceiling "
            "(local `contextshield project-policy --tenants`) before issuing a session token.",
        )
    if parent:
        denied = [tenant for tenant in wanted if not parent.can_access_tenant(tenant)]
        if denied:
            raise denial(project_id, f"Requested tenant scope exceeds parent session: {sorted(denied)}")
    return wanted


def _session_claims(
    requested: ContextUnitPayload,
    policy: ProjectPolicy | None,
    parent: ContextToken | None,
    project_id: str,
    permissions: list[str],
) -> ContextToken:
    """Build the new session token; identity is inherited from a parent session."""
    now = time.time()
    expires_at = _expiry(requested, now, policy.max_ttl_seconds if policy else 3600, parent)
    tenants = _grant_tenants(requested, policy, parent, project_id)
    if parent:
        user_id, agent_id, user_namespace = parent.user_id, parent.agent_id, parent.user_namespace
    else:
        user_id = str(requested.get("user_id")) if requested.get("user_id") else None
        agent_id = str(requested.get("agent_id")) if requested.get("agent_id") else f"project:{project_id}"
        user_namespace = str(requested.get("user_namespace")) if requested.get("user_namespace") else "default"
    return ContextToken(
        token_id=new_token_id(),
        token_kind=TokenKind.SESSION,
        project_binding=ProjectBound(project_id),
        permissions=tuple(permissions),
        allowed_tenants=tuple(tenants),
        exp_unix=expires_at,
        iat=now,
        revocation_id=f"session:{project_id}:{secrets.token_urlsafe(12)}",
        user_id=user_id,
        agent_id=agent_id,
        user_namespace=user_namespace,
    )


def _issuance_material(db: ShieldDB, project_id: str) -> tuple[ProjectSigningKey, ProjectPolicy | None]:
    signing_key = db.get_signing_key(project_id)
    if signing_key is None:
        raise ShieldNotFoundError(f"Project '{project_id}' not found")
    return signing_key, db.get_policy(project_id)


async def issue_session_token(
    db: ShieldDB,
    respond: ShieldResponseFactory,
    get_revocation_store: Callable[[], RevocationStore],
    request: ContextUnit,
    context: ShieldServicerContext,
) -> ContextUnit:
    """Authenticate a project and issue an attenuated Ed25519 session token.

    The token carries a fresh UUIDv4 ``token_id``, the signed ``session`` kind,
    ``ProjectBound``, ``iat`` and a distinct ``revocation_id``.
    """
    payload = request_payload(request)
    project_id = project_id_from_payload(payload)
    if not project_id:
        raise ShieldValidationError("Missing 'project_id'")

    verified_token = await verify_project_bootstrap_token(
        db, context, project_id, Permissions.SHIELD_SESSION_TOKEN_ISSUE
    )
    parent = verified_token if is_session_token(verified_token.token_id, verified_token.token_kind) else None
    if parent:
        await require_live_session(get_revocation_store, parent, project_id)

    signing_key, policy = await run_blocking(_issuance_material, db, project_id)
    policy_permissions: set[str] = set(policy.allowed_permissions) if policy else set()
    missing_required = _required_service_permissions(payload) - policy_permissions
    if missing_required:
        raise denial(
            project_id,
            f"Required service permissions exceed project policy: {sorted(missing_required)}. "
            "Sync project policy explicitly before issuing a session token.",
        )

    requested_obj = payload.get("requestedToken") or payload.get("requested_token")
    requested: ContextUnitPayload = {}
    if is_json_dict(requested_obj):
        requested.update(requested_obj)
    permissions = _grant_permissions(requested, policy_permissions, parent, project_id)

    token = _session_claims(requested, policy, parent, project_id, permissions)
    payload_b64 = base64.b64encode(json.dumps(token_to_payload_dict(token)).encode()).decode()
    sig_b64 = base64.b64encode(signing_key.private_key.sign(payload_b64.encode())).decode()
    return respond(
        {
            "session_token": f"{signing_key.kid}.{payload_b64}.{sig_b64}",
            "kid": signing_key.kid,
            "expires_at": token.exp_unix,
            "permissions": permissions,
            "revocation_id": token.revocation_id,
        }
    )
