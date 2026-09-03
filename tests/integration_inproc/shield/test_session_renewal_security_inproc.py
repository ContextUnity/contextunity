"""Session-renewal security guarantees through the public gRPC endpoint."""

from __future__ import annotations

import time

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string

from tests.integration_inproc.shield.tenant_transport_context import ShieldTransport

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def _issue(
    shield: ShieldTransport,
    payload: dict[str, object],
    metadata: tuple[tuple[str, str | bytes], ...],
) -> dict[str, object]:
    return dict(await shield.issue_session_token(payload, metadata))


@pytest.mark.asyncio
async def test_session_renewal_caps_expiry_and_inherits_identity(
    shield: ShieldTransport,
) -> None:
    """A renewable child cannot outlive or impersonate its parent session."""
    project_id = "renewal-security"
    hmac_secret = "renewal-security-bootstrap"
    record = shield.create_project(
        project_id,
        hmac_secret=hmac_secret,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ],
    )
    parent = await _issue(
        shield,
        {
            "project_id": project_id,
            "requested_token": {
                "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ],
                "allowed_tenants": [project_id],
                "user_id": "parent-user",
                "agent_id": "parent-agent",
                "user_namespace": "pro",
                "exp_unix": time.time() + 120,
            },
        },
        tuple(HmacBackend(project_id, hmac_secret).get_auth_metadata()),
    )
    parent_token = get_str(parent, "session_token")
    assert parent_token

    child = await _issue(
        shield,
        {
            "project_id": project_id,
            "requested_token": {
                "permissions": [Permissions.BRAIN_READ],
                "allowed_tenants": [project_id],
                "user_id": "spoofed-user",
                "agent_id": "spoofed-agent",
                "user_namespace": "admin",
                "exp_unix": time.time() + 600,
            },
        },
        (("authorization", f"Bearer {parent_token}"),),
    )
    child_token = get_str(child, "session_token")
    assert child_token

    public_key_info = await shield.public_key(project_id)
    public_key_b64 = get_str(public_key_info, "public_key_b64")
    kid = get_str(public_key_info, "kid")
    assert public_key_b64 and kid
    verifier = Ed25519Backend(public_key_b64=public_key_b64, kid=kid)
    parent_claims = verify_token_string(parent_token, verifier)
    child_claims = verify_token_string(child_token, verifier)
    assert parent_claims is not None
    assert child_claims is not None
    assert child_claims.exp_unix is not None
    assert parent_claims.exp_unix is not None
    assert child_claims.exp_unix <= parent_claims.exp_unix
    assert child_claims.user_id == parent_claims.user_id
    assert child_claims.agent_id == parent_claims.agent_id
    assert child_claims.user_namespace == parent_claims.user_namespace
    assert child_claims.permissions == (Permissions.BRAIN_READ,)
    assert child_claims.allowed_tenants == (project_id,)
    assert parent_claims.revocation_id
    revoked = await shield.sync_project_policy(
        {
            "project_id": project_id,
            "action": "revoke_token",
            "revocation_id": parent_claims.revocation_id,
        },
        (("authorization", f"Bearer {record.admin_token}"),),
    )
    assert get_str(revoked, "status") == "ok"
    rejected = await _issue(
        shield,
        {
            "project_id": project_id,
            "requested_token": {"permissions": [Permissions.BRAIN_READ]},
        },
        (("authorization", f"Bearer {parent_token}"),),
    )
    assert get_str(rejected, "error") == "unauthenticated"
