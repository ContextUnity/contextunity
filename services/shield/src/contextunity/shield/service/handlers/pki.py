"""Shield PKI gRPC handlers — per-project key management.
Implements IssueSessionToken, GetProjectPublicKey, RotateProjectKey RPCs.
Uses ``make_response`` from shield_service for ContextUnit construction.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.grpc_metadata import extract_bearer_token
from contextunity.core.permissions import service_session_permissions
from contextunity.core.tokens import ContextToken
from contextunity.core.types import ContextUnitPayload, is_json_dict, is_object_list
from contextunity.shield.db.sqlite_access import fetch_one, sql_optional_text
from contextunity.shield.helpers import (
    ShieldResponseFactory,
    get_int,
    get_str,
    payload_str_list,
    request_payload,
)
from grpc.aio import ServicerContext

# Default lifetime for a revoke_token denylist entry when the caller does not
# specify ttl_seconds. Chosen to comfortably exceed the current default
# session-token TTL (see ProjectPolicy.max_ttl_seconds) with margin.
_DEFAULT_REVOKE_TTL_SECONDS = 86400

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit
ShieldServicerContext = ServicerContext[ContextUnit, ContextUnit]

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.revocation import RevocationStore


def _project_id_from_payload(payload: ContextUnitPayload) -> str:
    """Resolve project id from camelCase or snake_case payload keys."""
    project = get_str(payload, "projectId") or get_str(payload, "project_id")
    return project


class PKIHandler:
    """Handles per-project PKI operations via ShieldDB."""

    _db: ShieldDB
    _respond: ShieldResponseFactory
    _redis_url: str
    _revocation_store: RevocationStore | None

    def __init__(
        self,
        db: ShieldDB,
        make_response: ShieldResponseFactory,
        *,
        redis_url: str = "redis://localhost:6379/0",
    ) -> None:
        """Initialize a new instance of PKIHandler.

        Args:
            db ('ShieldDB'): The database connection or session instance.
            make_response (Callable[[Mapping[str, object]], ContextUnit]): The make response parameter.
            redis_url: Redis URL backing the revoke_token/revoke_all actions
                (lazily connected on first use — see ``_get_revocation_store``).
        """
        self._db = db
        self._respond = make_response
        self._redis_url = redis_url
        self._revocation_store = None

    def _get_revocation_store(self) -> RevocationStore:
        """Lazily construct the Redis-backed RevocationStore."""
        if self._revocation_store is None:
            from contextunity.shield.revocation import RevocationStore

            self._revocation_store = RevocationStore(redis_url=self._redis_url)
        return self._revocation_store

    def _verify_project_bootstrap_token(
        self,
        context: ShieldServicerContext,
        project_id: str,
        required_permission: str,
    ) -> tuple[ContextToken | None, ContextUnit | None]:
        """Verify a project bootstrap HMAC or renewable Shield session token.

        Args:
            context (Any): The request context payload.
            project_id (str): The identifier of the project.
            required_permission (str): The required permission parameter.
        """
        from contextunity.core.ed25519 import Ed25519Backend
        from contextunity.core.permissions import expand_permissions
        from contextunity.core.signing import HmacBackend
        from contextunity.core.token_utils import verify_token_string

        token_str = extract_bearer_token(context)

        if not token_str:
            return None, self._respond(
                {"error": "unauthenticated", "message": "Missing HMAC authorization bootstrap proof"}
            )

        conn = self._db.open_connection()
        try:
            row = fetch_one(
                conn,
                "SELECT hmac_secret_encrypted FROM project_keys WHERE project_id = ?",
                (project_id,),
            )
        finally:
            conn.close()

        if row is None:
            return None, self._respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})

        encrypted_hmac = sql_optional_text(row, "hmac_secret_encrypted")
        if not encrypted_hmac:
            return None, self._respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})

        hmac_secret = self._db.decrypt_hmac_secret_text(encrypted_hmac)
        if not hmac_secret:
            return None, self._respond({"error": "unauthenticated", "message": "Project has no HMAC secret registered"})
        token_kid = token_str.split(".", 1)[0]
        if token_kid.startswith(f"{project_id}:") and "hmac" not in token_kid:
            key_info = self._db.get_public_key(project_id)
            if not key_info:
                return None, self._respond(
                    {"error": "unauthenticated", "message": "Project has no public key registered"}
                )
            public_key_b64, _algorithm, registered_kid = key_info
            if token_kid != registered_kid:
                return None, self._respond(
                    {"error": "unauthenticated", "message": "Session token key id is not active"}
                )
            verifier = Ed25519Backend(public_key_b64=public_key_b64, kid=registered_kid)
        else:
            verifier = HmacBackend(project_id, hmac_secret)

        verified_token = verify_token_string(token_str, verifier)
        if not verified_token:
            return None, self._respond(
                {"error": "unauthenticated", "message": "Invalid project bootstrap or session token"}
            )

        from contextunity.core.auth_posture import (
            LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
            VerifierAuthority,
            resolve_verified_project_binding,
        )
        from contextunity.core.tokens import ProjectBound

        try:
            binding = resolve_verified_project_binding(
                verified_token,
                authority=(
                    VerifierAuthority.SHIELD_PROJECT if "hmac" not in token_kid else VerifierAuthority.PLATFORM_HMAC
                ),
                verifier_project_id=project_id,
                allow_legacy_project=LEGACY_PROJECT_BINDING_MIGRATION_ENABLED,
            )
        except PermissionError:
            return None, self._respond({"error": "unauthenticated", "message": "Token project binding is invalid"})
        if not isinstance(binding, ProjectBound) or binding.project_id != project_id:
            return None, self._respond(
                {"error": "permission_denied", "message": "Token is not bound to the requested project"}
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
        service: list(service_session_permissions(service)) for service in ("brain", "router", "worker", "shield")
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

    async def issue_session_token(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Authenticate project and issue Ed25519-signed session token.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = request_payload(request)
        project_id = _project_id_from_payload(payload)

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        from contextunity.core.permissions import Permissions, expand_permissions

        _verified_token, error_response = self._verify_project_bootstrap_token(
            context,
            project_id,
            Permissions.SHIELD_SESSION_TOKEN_ISSUE,
        )
        if error_response:
            return error_response
        assert _verified_token is not None
        parent_is_session = _verified_token.token_id.startswith("session:")

        if parent_is_session:
            try:
                revocations = self._get_revocation_store()
                if _verified_token.revocation_id and await revocations.get_reason(_verified_token.revocation_id):
                    return self._respond({"error": "unauthenticated", "message": "Parent session token is revoked"})
                epoch = await revocations.get_project_epoch(project_id)
                if epoch is not None and (_verified_token.iat is None or _verified_token.iat < epoch):
                    return self._respond(
                        {"error": "unauthenticated", "message": "Parent session token predates project epoch"}
                    )
            except Exception:
                logger.exception("Session renewal revocation check failed for project %s", project_id)
                return self._respond({"error": "unavailable", "message": "Session revocation state is unavailable"})

        # Get project's private key for signing
        private_key = self._db.get_private_key(project_id)
        if not private_key:
            return self._respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

        required_services = payload.get("requiredServices")
        if required_services is None:
            required_services = payload.get("required_services")
        required_service_permissions: set[str] = set()
        if is_json_dict(required_services):
            for svc, enabled in required_services.items():
                if enabled and svc in self._SERVICE_PERMISSIONS_MAP:
                    required_service_permissions.update(self._SERVICE_PERMISSIONS_MAP[svc])

        # Get policy for permission constraints.
        policy = self._db.get_policy(project_id)
        policy_permissions: set[str] = set(policy.allowed_permissions) if policy else set()
        max_ttl = policy.max_ttl_seconds if policy else 3600
        missing_required = required_service_permissions - policy_permissions
        if missing_required:
            return self._respond(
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
            for key, value in requested_obj.items():
                requested[str(key)] = value
        requested_permissions_raw = requested.get("permissions", [])
        requested_permissions: list[str] = []
        if is_object_list(requested_permissions_raw):
            requested_permissions = [entry for entry in requested_permissions_raw if isinstance(entry, str) and entry]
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
            if parent_is_session:
                parent_permissions = set(expand_permissions(_verified_token.permissions))
                denied_by_parent = [p for p in requested_permissions if p not in parent_permissions]
                if denied_by_parent:
                    return self._respond(
                        {
                            "error": "permission_denied",
                            "message": f"Requested permissions exceed parent session: {sorted(denied_by_parent)}",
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
        requested_exp: float | None = None
        if requested_exp_raw:
            try:
                requested_exp = float(str(requested_exp_raw))
            except (TypeError, ValueError):
                return self._respond(
                    {"error": "invalid_argument", "message": "exp_unix must be a numeric Unix timestamp"}
                )
            if requested_exp <= now:
                return self._respond({"error": "invalid_argument", "message": "exp_unix must be in the future"})
        expires_at = min(now + max_ttl, requested_exp) if requested_exp else now + max_ttl

        # Session tokens issued from a project bootstrap proof must remain bound
        # to a grantable scope. Cross-tenant scope is never adopted from the
        # manifest or self-declared by the caller — it must be admin-provisioned
        # via the `set_tenants` policy action first (v1alpha7 Phase E1 / OQ #1).
        # This is the "separate platform-admin workflow" this comment used to
        # promise without implementing: the *granting* path is admin-only
        # (sync_project_policy set_tenants); the *minting* path stays this one
        # function — issue_session_token remains the sole minter of session tokens.
        requested_tenants_raw = requested.get("allowed_tenants", [])
        requested_tenants: list[str] = []
        if is_object_list(requested_tenants_raw):
            requested_tenants = [entry for entry in requested_tenants_raw if isinstance(entry, str) and entry]
        if not requested_tenants:
            allowed_tenants = [project_id]
        else:
            # Empty allowed_tenants on the policy grants nothing beyond the
            # project's own id — mirrors DelegationChain's "empty means nothing"
            # semantics; a project can never mint itself extra scope.
            grantable = set(policy.allowed_tenants) | {project_id} if policy else {project_id}
            denied_tenants = [t for t in requested_tenants if t not in grantable]
            if denied_tenants:
                return self._respond(
                    {
                        "error": "permission_denied",
                        "message": (
                            f"Requested token tenant scope exceeds project policy: {sorted(denied_tenants)}. "
                            "Sync project policy (set_tenants) before issuing a session token."
                        ),
                    }
                )
            if parent_is_session:
                denied_by_parent = [
                    tenant for tenant in requested_tenants if not _verified_token.can_access_tenant(tenant)
                ]
                if denied_by_parent:
                    return self._respond(
                        {
                            "error": "permission_denied",
                            "message": f"Requested tenant scope exceeds parent session: {sorted(denied_by_parent)}",
                        }
                    )
            allowed_tenants = requested_tenants

        # Build ContextToken-compatible payload and sign with project's Ed25519 key.
        # revocation_id is a distinct random identifier (NOT the token_id timestamp)
        # so a single token can be denylisted individually. iat is the precise
        # (float) issue time, used exclusively by backend_resolver.is_token_revoked
        # for the project-wide epoch (revoke-all) comparison — token_id's
        # truncated int(now) is kept only for identification, never for the
        # epoch comparison itself (that comparison needs sub-second precision
        # to avoid rejecting tokens issued right after a revoke_all).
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
                "revocation_id": revocation_id,
            }
        )

    def _verify_admin_token(self, token_str: str) -> tuple[str, ContextUnit | None]:
        """Verify admin token. Returns (project_id, error_response_or_None).

        Args:
            token_str (str): The raw string representation of the token.

        Returns:
            tuple[str, ContextUnit | None]: An instance of tuple[str, ContextUnit | None].
        """
        from contextunity.shield.token_hash import verify_admin_token_hash

        if not token_str or not token_str.startswith("shield-admin:"):
            return "", self._respond({"error": "unauthenticated"})

        parts = token_str.split(":", 2)  # shield-admin:{project_id}:{secret}
        if len(parts) != 3:
            return "", self._respond({"error": "invalid_token_format"})

        project_id = parts[1]

        conn = self._db.open_connection()
        try:
            row = fetch_one(
                conn,
                "SELECT admin_token_hash FROM project_keys WHERE project_id = ?",
                (project_id,),
            )
        finally:
            conn.close()

        stored_hash = sql_optional_text(row, "admin_token_hash") if row is not None else None
        if not stored_hash:
            return "", self._respond({"error": "no_admin_token"})

        if not verify_admin_token_hash(token_str, stored_hash):
            return "", self._respond({"error": "invalid_admin_token"})

        return project_id, None

    def _extract_bearer(self, context: ShieldServicerContext) -> str:
        """extract bearer.

        Args:
            context (Any): The request context payload.

        Returns:
            str: The resulting string value.
        """
        return extract_bearer_token(context)

    async def sync_project_policy(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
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

        payload = request_payload(request)
        action = get_str(payload, "action")
        req_project = get_str(payload, "project_id")

        if req_project != project_id:
            return self._respond({"error": "forbidden", "message": "Token scoped to different project"})

        match action:
            case "set_permissions":
                perms = [entry.strip() for entry in payload_str_list(payload, "permissions") if entry.strip()]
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
            case "set_tenants":
                # Admin-only grant of the project's cross-tenant ceiling
                # (v1alpha7 Phase E1 / OQ #1). issue_session_token clamps
                # requested session-token allowed_tenants to this set unioned
                # with {project_id} — the manifest never self-declares scope.
                tenants = [entry.strip() for entry in payload_str_list(payload, "allowed_tenants") if entry.strip()]
                policy = self._db.update_policy(project_id, only_tenants=tenants)
                return self._respond({"status": "ok", "allowed_tenants": list(policy.allowed_tenants)})
            case "reset_hmac":
                requested_secret = get_str(payload, "hmac_secret") or None
                new_secret = self._db.reset_hmac(project_id, hmac_secret=requested_secret)
                return self._respond({"status": "ok", "new_hmac_secret": new_secret})
            case "revoke_token":
                revocation_id = get_str(payload, "revocation_id")
                if not revocation_id:
                    return self._respond({"error": "validation", "message": "Missing 'revocation_id'"})
                # Scope check: an admin token must only be able to revoke tokens
                # minted for its own project, even if it somehow knew or guessed
                # another project's revocation_id.
                if not revocation_id.startswith(f"session:{project_id}:"):
                    return self._respond(
                        {"error": "forbidden", "message": "revocation_id does not belong to this project"}
                    )
                ttl_seconds = get_int(payload, "ttl_seconds", _DEFAULT_REVOKE_TTL_SECONDS)
                if ttl_seconds <= 0:
                    # Redis SET EX rejects zero/negative expirations outright —
                    # validate here so a bad ttl_seconds surfaces as a clear
                    # validation error instead of a failed incident action.
                    return self._respond({"error": "validation", "message": "ttl_seconds must be a positive integer"})
                store = self._get_revocation_store()
                await store.revoke(revocation_id, ttl=ttl_seconds, reason=f"admin revoke ({project_id})")
                return self._respond({"status": "ok", "revoked": revocation_id})
            case "revoke_all":
                # O(1) revoke-all: bump the project's epoch watermark. Any
                # session token whose precise issue time (token.iat) predates
                # the new watermark is rejected on next use
                # (backend_resolver checks the same Redis key) — no key
                # rotation, no enumeration.
                store = self._get_revocation_store()
                epoch = await store.bump_project_epoch(project_id)
                return self._respond({"status": "ok", "epoch": epoch})
            case "view_policy":
                policy = self._db.get_policy(project_id)
                if not policy:
                    return self._respond({"error": "not_found", "message": f"No policy for '{project_id}'"})
                return self._respond(
                    {
                        "project_id": policy.project_id,
                        "max_ttl_seconds": policy.max_ttl_seconds,
                        "allowed_permissions": list(policy.allowed_permissions),
                        "allowed_tenants": list(policy.allowed_tenants),
                        "created_at": policy.created_at,
                        "updated_at": policy.updated_at,
                    }
                )
            case _:
                return self._respond({"error": "unknown_action"})

    async def get_project_public_key(self, request: ContextUnit, _context: ShieldServicerContext) -> ContextUnit:
        """Return project's Ed25519 public key for verification.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = request_payload(request)
        project_id = _project_id_from_payload(payload)

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        key_info = self._db.get_public_key(project_id)
        if not key_info:
            return self._respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

        pub_b64, algorithm, kid = key_info
        return self._respond({"public_key_b64": pub_b64, "algorithm": algorithm, "kid": kid})

    async def rotate_project_key(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Rotate Ed25519 keypair for a project.

        Args:
            request (ContextUnit): The request payload containing parameters.
            context (Any): The request context payload.

        Returns:
            ContextUnit: An instance of ContextUnit.
        """
        payload = request_payload(request)
        project_id = _project_id_from_payload(payload)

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
