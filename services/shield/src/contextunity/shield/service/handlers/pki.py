"""Shield PKI gRPC handlers — per-project key management.
Implements IssueSessionToken, GetProjectPublicKey, RotateProjectKey RPCs.
Uses ``make_response`` from shield_service for ContextUnit construction.
"""

from __future__ import annotations

import base64
import json
import time
from typing import TYPE_CHECKING, Callable, Mapping, cast

from contextunity.core import contextunit_pb2, get_contextunit_logger
from google.protobuf.json_format import MessageToDict

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB


def _parse(request: ContextUnit) -> dict[str, object]:
    """Extract dict from protobuf Struct payload.

    Args:
        request (ContextUnit): The request payload containing parameters.

    Returns:
        dict[str, object]: A dictionary containing the results.
    """
    return MessageToDict(request.payload)


class PKIHandler:
    """Handles per-project PKI operations via ShieldDB."""

    def __init__(self, db: "ShieldDB", make_response: Callable[[Mapping[str, object]], ContextUnit]) -> None:
        """Initialize a new instance of PKIHandler.

        Args:
            db ('ShieldDB'): The database connection or session instance.
            make_response (Callable[[Mapping[str, object]], ContextUnit]): The make response parameter.
        """
        self._db = db
        self._respond = make_response

    def _verify_project_bootstrap_token(self, context, project_id: str, required_permission: str):
        """Verify project-scoped HMAC bootstrap token for PKI operations.

        Args:
            context (Any): The request context payload.
            project_id (str): The identifier of the project.
            required_permission (str): The required permission parameter.
        """
        from contextunity.core.permissions import expand_permissions
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import verify_token_string

        token_str = ""
        metadata = dict(context.invocation_metadata())
        auth_header = metadata.get("authorization", "")
        if auth_header.startswith("Bearer "):
            token_str = auth_header[7:].strip()

        if not token_str:
            return None, self._respond(
                {"error": "unauthenticated", "message": "Missing HMAC authorization bootstrap proof"}
            )

        conn = self._db._conn()
        row = conn.execute(
            "SELECT hmac_secret_encrypted FROM project_keys WHERE project_id = ?", (project_id,)
        ).fetchone()
        conn.close()

        if not row or not row[0]:
            return None, self._respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})

        hmac_secret = self._db._decrypt_secret(row[0])
        hmac_backend = HmacBackend(project_id, hmac_secret)

        verified_token = verify_token_string(token_str, hmac_backend)
        if not verified_token:
            return None, self._respond(
                {"error": "unauthenticated", "message": "Invalid HMAC bootstrap proof signature or format"}
            )

        effective_permissions = set(expand_permissions(verified_token.permissions))
        if required_permission not in effective_permissions:
            return None, self._respond(
                {
                    "error": "permission_denied",
                    "message": f"Bootstrap token lacks required permission '{required_permission}'",
                }
            )

        if not verified_token.can_access_tenant(project_id):
            return None, self._respond(
                {
                    "error": "permission_denied",
                    "message": f"Bootstrap token is not scoped for project '{project_id}'",
                }
            )

        return verified_token, None

    # Predefined map of service → permissions. Same as Shield CLI project-create.
    # Only these permissions can be auto-provisioned via manifest services.
    _SERVICE_PERMISSIONS_MAP: dict[str, list[str]] = {
        "brain": ["brain:read", "brain:write", "trace:read", "trace:write", "memory:read", "memory:write"],
        "router": ["router:execute", "tool:*", "graph:*", "shield:secrets:read", "privacy:*"],
        "worker": ["worker:execute", "worker:schedule"],
        "shield": ["shield:secrets:read", "shield:secrets:write", "shield:session_token:issue"],
    }

    @staticmethod
    def _is_project_scoped_runtime_permission(permission: str, project_id: str) -> bool:
        """Allow bootstrap-scoped runtime permissions that are bound to this project.

        Args:
            permission (str): The permission parameter.
            project_id (str): The identifier of the project.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return permission in {
            f"tools:register:{project_id}",
            "tools:register",
            f"stream:executor:{project_id}",
            "stream:executor",
        }

    async def issue_session_token(self, request: ContextUnit, context) -> ContextUnit:
        """Authenticate project and issue Ed25519-signed session token.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = _parse(request)
        project_id = cast(str, payload.get("projectId") or payload.get("project_id", ""))

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        from contextunity.core.permissions import Permissions

        _verified_token, error_response = self._verify_project_bootstrap_token(
            context,
            project_id,
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
        )
        if error_response:
            return error_response

        # Get project's private key for signing
        private_key = self._db.get_private_key(project_id)
        if not private_key:
            return self._respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

        # Auto-provision service permissions from manifest (additive-only)
        required_services = payload.get("requiredServices") or payload.get("required_services")
        if required_services and isinstance(required_services, dict):
            needed: set[str] = set()
            for svc, enabled in required_services.items():
                if enabled and isinstance(svc, str) and svc in self._SERVICE_PERMISSIONS_MAP:
                    needed.update(self._SERVICE_PERMISSIONS_MAP[svc])
            if needed:
                policy = self._db.get_policy(project_id)
                existing = set(policy.allowed_permissions) if policy else set()
                missing = needed - existing
                if missing:
                    merged = sorted(existing | missing)
                    self._db.update_policy(project_id, only_permissions=merged)
                    logger.info(
                        "Auto-provisioned permissions for '%s': %s",
                        project_id,
                        ", ".join(sorted(missing)),
                    )

        # Get policy for permission constraints (re-read after possible update)
        policy = self._db.get_policy(project_id)
        policy_permissions = set(policy.allowed_permissions) if policy else set()
        max_ttl = policy.max_ttl_seconds if policy else 86400

        requested_obj = payload.get("requestedToken") or payload.get("requested_token")
        requested: dict[str, object] = (
            {str(k): v for k, v in requested_obj.items()} if isinstance(requested_obj, dict) else {}
        )
        requested_permissions_raw = requested.get("permissions", [])
        requested_permissions = (
            [str(p) for p in requested_permissions_raw if str(p)] if isinstance(requested_permissions_raw, list) else []
        )
        if requested_permissions:
            denied = [
                p
                for p in requested_permissions
                if p not in policy_permissions and not self._is_project_scoped_runtime_permission(p, project_id)
            ]
            if denied:
                return self._respond(
                    {
                        "error": "permission_denied",
                        "message": f"Requested permissions exceed project policy: {sorted(denied)}",
                    }
                )
            permissions = requested_permissions
        else:
            permissions = list(policy_permissions)

        key_info = self._db.get_public_key(project_id)
        if not key_info:
            return self._respond({"error": "internal", "message": "Key info not found"})

        _pub_b64, _algorithm, kid = key_info
        now = time.time()
        requested_exp_raw = requested.get("exp_unix")
        requested_exp = float(str(requested_exp_raw)) if requested_exp_raw else None
        expires_at = min(now + max_ttl, requested_exp) if requested_exp else now + max_ttl

        # Session tokens issued from a project bootstrap proof must remain bound to that project.
        # Cross-tenant scope must only be minted by a separate platform-admin workflow.
        requested_tenants_raw = requested.get("allowed_tenants", [])
        requested_tenants = requested_tenants_raw if isinstance(requested_tenants_raw, list) else []
        allowed_tenants = [str(t) for t in requested_tenants if str(t)] or [project_id]
        if any(t != project_id for t in allowed_tenants):
            return self._respond(
                {"error": "permission_denied", "message": "Requested token tenant scope exceeds project"}
            )

        # Build ContextToken-compatible payload and sign with project's Ed25519 key
        token_payload = json.dumps(
            {
                "token_id": f"session:{project_id}:{int(now)}",
                "permissions": permissions,
                "allowed_tenants": allowed_tenants,
                "exp_unix": expires_at,
                "user_id": str(requested.get("user_id")) if requested.get("user_id") else None,
                "agent_id": str(requested.get("agent_id")) if requested.get("agent_id") else f"project:{project_id}",
                "user_namespace": str(requested.get("user_namespace"))
                if requested.get("user_namespace")
                else "default",
            }
        ).encode()

        payload_b64 = base64.b64encode(token_payload).decode()
        sig_b64 = base64.b64encode(private_key.sign(payload_b64.encode())).decode()

        return self._respond(
            {
                "session_token": f"{kid}.{payload_b64}.{sig_b64}",
                "kid": kid,
                "expires_at": expires_at,
                "permissions": permissions,
            }
        )

    def _verify_admin_token(self, token_str: str) -> tuple[str, ContextUnit | None]:
        """Verify admin token. Returns (project_id, error_response_or_None).

        Args:
            token_str (str): The raw string representation of the token.

        Returns:
            tuple[str, ContextUnit | None]: An instance of tuple[str, ContextUnit | None].
        """
        import hashlib
        import hmac

        if not token_str or not token_str.startswith("shield-admin:"):
            return "", self._respond({"error": "unauthenticated"})

        parts = token_str.split(":", 2)  # shield-admin:{project_id}:{secret}
        if len(parts) != 3:
            return "", self._respond({"error": "invalid_token_format"})

        project_id = parts[1]
        token_hash = hashlib.sha256(token_str.encode()).hexdigest()

        conn = self._db._conn()
        row = conn.execute(
            "SELECT admin_token_hash FROM project_keys WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        conn.close()

        if not row or not row[0]:
            return "", self._respond({"error": "no_admin_token"})

        if not hmac.compare_digest(row[0], token_hash):
            return "", self._respond({"error": "invalid_admin_token"})

        return project_id, None

    def _extract_bearer(self, context) -> str:
        """extract bearer.

        Args:
            context (Any): The request context payload.

        Returns:
            str: The resulting string value.
        """
        metadata = dict(context.invocation_metadata())
        auth_header = metadata.get("authorization", "")
        if auth_header.startswith("Bearer "):
            return auth_header[7:].strip()
        return ""

    async def sync_project_policy(self, request: ContextUnit, context) -> ContextUnit:
        """Admin-authenticated policy management.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        admin_token = self._extract_bearer(context)
        project_id, error = self._verify_admin_token(admin_token)
        if error:
            return error

        payload = _parse(request)
        action = cast(str, payload.get("action", ""))
        req_project = cast(str, payload.get("project_id", ""))

        if req_project != project_id:
            return self._respond({"error": "forbidden", "message": "Token scoped to different project"})

        match action:
            case "set_permissions":
                raw_permissions = payload.get("permissions", [])
                perm_source = raw_permissions if isinstance(raw_permissions, list) else []
                perms = [str(p).strip() for p in perm_source if str(p).strip()]
                if any(
                    p.startswith("admin:") or p.startswith("shield:policy:") or p.startswith("shield:project_key:")
                    for p in perms
                ):
                    return self._respond(
                        {
                            "error": "forbidden",
                            "message": "Project admin token cannot grant reserved administrative permissions",
                        }
                    )
                policy = self._db.update_policy(project_id, only_permissions=perms)
                return self._respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
            case "reset_hmac":
                new_secret = self._db.reset_hmac(project_id)
                return self._respond({"status": "ok", "new_hmac_secret": new_secret})
            case "view_policy":
                policy = self._db.get_policy(project_id)
                if not policy:
                    return self._respond({"error": "not_found", "message": f"No policy for '{project_id}'"})
                return self._respond(
                    {
                        "project_id": policy.project_id,
                        "max_ttl_seconds": policy.max_ttl_seconds,
                        "allowed_permissions": list(policy.allowed_permissions),
                        "created_at": policy.created_at,
                        "updated_at": policy.updated_at,
                    }
                )
            case _:
                return self._respond({"error": "unknown_action"})

    async def get_project_public_key(self, request: ContextUnit, context) -> ContextUnit:
        """Return project's Ed25519 public key for verification.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = _parse(request)
        project_id = cast(str, payload.get("projectId") or payload.get("project_id", ""))

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        key_info = self._db.get_public_key(project_id)
        if not key_info:
            return self._respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

        pub_b64, algorithm, kid = key_info
        return self._respond({"public_key_b64": pub_b64, "algorithm": algorithm, "kid": kid})

    async def rotate_project_key(self, request: ContextUnit, context) -> ContextUnit:
        """Rotate Ed25519 keypair for a project.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = _parse(request)
        project_id = cast(str, payload.get("projectId") or payload.get("project_id", ""))

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        from contextunity.core.permissions import Permissions

        _verified_token, error_response = self._verify_project_bootstrap_token(
            context,
            project_id,
            Permissions.SHIELD_PROJECT_KEY_ROTATE,
        )
        if error_response:
            return error_response

        try:
            record = self._db.rotate_key(project_id)
        except ValueError as e:
            return self._respond({"error": "not_found", "message": str(e)})

        return self._respond(
            {
                "new_public_key_b64": record.public_key_b64,
                "kid": record.kid,
                "rotation_count": record.rotation_count,
            }
        )


__all__ = ["PKIHandler"]
