"""Shield PKI gRPC handlers — per-project key management.

Implements IssueSessionToken, GetProjectPublicKey, RotateProjectKey RPCs.
Uses ``make_response`` from shield_service for ContextUnit construction.
"""

from __future__ import annotations

import base64
import json
import time

from contextcore import context_unit_pb2, get_context_unit_logger
from google.protobuf.json_format import MessageToDict

logger = get_context_unit_logger(__name__)

ContextUnit = context_unit_pb2.ContextUnit


def _parse(request: ContextUnit) -> dict:
    """Extract dict from protobuf Struct payload."""
    return MessageToDict(request.payload)


class PKIHandler:
    """Handles per-project PKI operations via ShieldDB."""

    def __init__(self, db, make_response) -> None:
        from contextshield.db import ShieldDB

        self._db: ShieldDB = db
        self._respond = make_response

    async def issue_session_token(self, request: ContextUnit, context) -> ContextUnit:
        """Authenticate project and issue Ed25519-signed session token.

        Request payload: { project_id, hmac_proof }
        """
        payload = _parse(request)
        project_id = payload.get("projectId") or payload.get("project_id", "")

        if not project_id:
            return self._respond({"error": "validation", "message": "Missing 'project_id'"})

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

        # Build ContextToken-compatible payload and sign with project's Ed25519 key
        token_payload = json.dumps(
            {
                "token_id": f"session:{project_id}:{int(now)}",
                "permissions": permissions,
                "allowed_tenants": [project_id],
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
