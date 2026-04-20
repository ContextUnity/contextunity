"""Tests for Shield PKIHandler."""

import json
from types import SimpleNamespace

import pytest
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.shield.db import ShieldDB
from contextunity.shield.service.handlers.pki import PKIHandler
from google.protobuf.struct_pb2 import Struct


class FakeContext:
    def __init__(self, metadata=None):
        self._metadata = tuple(metadata or tuple())

    def invocation_metadata(self):
        return self._metadata


def make_response(payload):
    return SimpleNamespace(payload=payload)


def make_request(payload_dict):
    s = Struct()
    s.update(payload_dict)
    return SimpleNamespace(payload=s)


@pytest.fixture
def db(tmp_path):
    db_path = str(tmp_path / "test_pki_handler.db")
    return ShieldDB(db_path)


@pytest.fixture
def handler(db):
    return PKIHandler(db, make_response)


@pytest.mark.asyncio
async def test_policy_escalation_blocked(db, handler):
    """Verify project project scoped setting of reserved permissions is blocked."""
    project_id = "test-proj"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )

    # Attempt to add admin:read directly -> must fail
    res = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "set_permissions",
                "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.ADMIN_READ],
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )
    assert res.payload.get("error") == "forbidden"

    # Attempt to add shield:policy:write directly -> must fail
    res = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "set_permissions",
                "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_POLICY_WRITE],
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )
    assert res.payload.get("error") == "forbidden"


@pytest.mark.asyncio
async def test_session_token_tenant_isolation(db, handler):
    """Verify issued project session tokens remain tenant-scoped."""
    project_id = "test-proj"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )
    # Manually configure the DB directly bypassing validation to simulate a policy that *has* elevated permissions
    import time

    conn = db._conn()
    conn.execute(
        "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
        (json.dumps([Permissions.ADMIN_READ, Permissions.SHIELD_SESSION_TOKEN_ISSUE]), time.time(), project_id),
    )
    conn.commit()
    conn.close()

    # Authenticate and issue token
    bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    bootstrap_auth = dict(bootstrap_backend.get_auth_metadata())["authorization"]

    resp = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    # Verify returned token
    pub_b64, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)

    session_token_str = resp.payload["session_token"]
    verified_token = verify_token_string(session_token_str, verifier)

    assert verified_token is not None
    assert verified_token.allowed_tenants == (project_id,)
    assert verified_token.can_access_tenant(project_id) is True
    assert verified_token.can_access_tenant("other-tenant") is False
