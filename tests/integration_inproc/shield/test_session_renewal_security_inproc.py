"""Session-renewal security guarantees through the public gRPC endpoint."""

from __future__ import annotations

import time
from types import SimpleNamespace

import grpc
import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_float, get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.shield.service.handlers import pki_session

from tests.integration_inproc.shield.tenant_transport_context import ShieldTransport, failure_status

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
    rejected = _issue(
        shield,
        {
            "project_id": project_id,
            "requested_token": {"permissions": [Permissions.BRAIN_READ]},
        },
        (("authorization", f"Bearer {parent_token}"),),
    )
    assert await failure_status(rejected) is grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("offset", "renews"), [(-10.0, True), (0.0, False), (1.0, False)], ids=["live", "boundary", "expired"]
)
async def test_parent_that_expires_after_ingress_cannot_renew(
    shield: ShieldTransport, monkeypatch: pytest.MonkeyPatch, offset: float, renews: bool
) -> None:
    """Issuance checks the parent lifetime again at the time it stamps on the child."""
    project_id = "renewal-in-flight"
    hmac_secret = "renewal-in-flight-bootstrap"
    _ = shield.create_project(project_id, hmac_secret=hmac_secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    parent = await _issue(
        shield,
        {"project_id": project_id, "requested_token": {"exp_unix": time.time() + 120}},
        tuple(HmacBackend(project_id, hmac_secret).get_auth_metadata()),
    )
    parent_expiry = get_float(parent, "expires_at")
    issued_at = parent_expiry + offset
    monkeypatch.setattr(pki_session, "time", SimpleNamespace(time=lambda: issued_at))

    renewal = _issue(
        shield, {"project_id": project_id}, (("authorization", f"Bearer {get_str(parent, 'session_token')}"),)
    )

    if renews:
        child = await renewal
        key = await shield.public_key(project_id)
        verifier = Ed25519Backend(public_key_b64=get_str(key, "public_key_b64"), kid=get_str(key, "kid"))
        claims = verify_token_string(get_str(child, "session_token"), verifier)
        assert claims is not None and claims.exp_unix is not None
        assert claims.iat == issued_at
        assert issued_at < claims.exp_unix <= parent_expiry
    else:
        with pytest.raises(grpc.aio.AioRpcError) as failure:
            _ = await renewal
        assert failure.value.code() is grpc.StatusCode.UNAUTHENTICATED
        assert "[SHIELD_UNAUTHENTICATED]" in str(failure.value.details())
