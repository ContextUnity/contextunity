"""Shield PKI gRPC handlers — per-project key management.

Implements IssueSessionToken, GetProjectPublicKey, RotateProjectKey RPCs.
Uses ``make_response`` from shield_service for ContextUnit construction.
"""

from __future__ import annotations

import base64
import json
import time

from contextunity.core import context_unit_pb2, get_context_unit_logger
from google.protobuf.json_format import MessageToDict

logger = get_context_unit_logger(__name__)

ContextUnit = context_unit_pb2.ContextUnit


def _parse(request: ContextUnit) -> dict:
    """Extract dict from protobuf Struct payload."""
    return MessageToDict(request.payload)


class PKIHandler:
    """Handles per-project PKI operations via ShieldDB."""

    def __init__(self, db, make_response) -> None:
        from contextunity.shield.db import ShieldDB

        self._db: ShieldDB = db
        self._respond = make_response

    def _verify_project_bootstrap_token(self, context, project_id: str, required_permission: str):
        """Verify project-scoped HMAC bootstrap token for PKI operations."""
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

    async def issue_session_token(self, request: ContextUnit, context) -> ContextUnit:
        """Authenticate project and issue Ed25519-signed session token.

        Request payload: { project_id, hmac_proof }
        """
        payload = _parse(request)
        project_id = payload.get("projectId") or payload.get("project_id", "")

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

        # Get policy for permission constraints
        policy = self._db.get_policy(project_id)
        permissions = list(policy.allowed_permissions) if policy else []
        max_ttl = policy.max_ttl_seconds if policy else 86400

        key_info = self._db.get_public_key(project_id)
        if not key_info:
            return self._respond({"error": "internal", "message": "Key info not found"})

        _pub_b64, _algorithm, kid = key_info
        now = time.time()
        expires_at = now + max_ttl

        # Determine if project has administrative access (empty allowed_tenants = all tenants)
        is_admin = "admin:read" in permissions or "admin:write" in permissions
        allowed_tenants = [] if is_admin else [project_id]

        # Build ContextToken-compatible payload and sign with project's Ed25519 key
        token_payload = json.dumps(
            {
                "token_id": f"session:{project_id}:{int(now)}",
                "permissions": permissions,
                "allowed_tenants": allowed_tenants,
                "exp_unix": expires_at,
                "agent_id": f"project:{project_id}",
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

    async def sync_project_policy(self, request: ContextUnit, context) -> ContextUnit:
        """Parse manifest and sync project policy.

        Request payload: { project_id, manifest_yaml }
        """
        import yaml
        from contextunity.shield.manifest import extract_permissions_from_manifest

        payload = _parse(request)
        project_id = payload.get("projectId") or payload.get("project_id", "")
        manifest_yaml = payload.get("manifestYaml") or payload.get("manifest_yaml", "")

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})
        if not manifest_yaml:
            return self._respond({"error": "validation", "message": "Missing 'manifest_yaml'"})

        try:
            manifest_dict = yaml.safe_load(manifest_yaml)
        except yaml.YAMLError as e:
            return self._respond({"error": "validation", "message": f"Invalid YAML: {e}"})

        manifest_project_id = manifest_dict.get("project", {}).get("id")
        if manifest_project_id and manifest_project_id != project_id:
            return self._respond(
                {
                    "error": "validation",
                    "message": f"Project ID mismatch: request={project_id}, manifest={manifest_project_id}",
                }
            )

        permissions = extract_permissions_from_manifest(manifest_dict)

        policy = self._db.get_policy(project_id)
        if policy:
            logger.info("Syncing existing policy via gRPC for '%s'", project_id)
            updated_policy = self._db.update_policy(project_id, only_permissions=list(permissions))
        else:
            logger.info("Auto-creating project '%s' via gRPC sync...", project_id)
            from contextunity.core.cli.mint import generate_hmac_secret

            hmac_secret = generate_hmac_secret(urlsafe=True)
            self._db.create_project(project_id, hmac_secret=hmac_secret, permissions=list(permissions))
            updated_policy = self._db.get_policy(project_id)

        return self._respond(
            {
                "updated": True,
                "allowed_permissions": list(updated_policy.allowed_permissions)
                if updated_policy
                else list(permissions),
            }
        )

    async def get_project_public_key(self, request: ContextUnit, context) -> ContextUnit:
        """Return project's Ed25519 public key for verification.

        Request payload: { project_id }
        """
        payload = _parse(request)
        project_id = payload.get("projectId") or payload.get("project_id", "")

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

        key_info = self._db.get_public_key(project_id)
        if not key_info:
            return self._respond({"error": "not_found", "message": f"Project '{project_id}' not found"})

        pub_b64, algorithm, kid = key_info
        return self._respond({"public_key_b64": pub_b64, "algorithm": algorithm, "kid": kid})

    async def rotate_project_key(self, request: ContextUnit, context) -> ContextUnit:
        """Rotate Ed25519 keypair for a project.

        Request payload: { project_id }
        """
        payload = _parse(request)
        project_id = payload.get("projectId") or payload.get("project_id", "")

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
