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


class AvailableRevocationStore:
    async def get_reason(self, _revocation_id):
        return None

    async def get_project_epoch(self, _project_id):
        return None


def make_response(payload):
    return SimpleNamespace(payload=payload)


def make_request(payload_dict):
    s = Struct()
    s.update(payload_dict)
    return SimpleNamespace(payload=s)


def test_worker_policy_uses_shared_service_permission_contract() -> None:
    from contextunity.core.signing.service_auth import service_session_permissions

    assert PKIHandler._SERVICE_PERMISSIONS_MAP["worker"] == list(service_session_permissions("worker"))


@pytest.fixture
def db(tmp_path):
    db_path = str(tmp_path / "test_pki_handler.db")
    return ShieldDB(db_path, dev_mode=True)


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


@pytest.mark.asyncio
async def test_session_token_can_issue_attenuated_child_without_hmac(db, handler):
    project_id = "renewable-proj"
    permissions = [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ]
    record = db.create_project(project_id, hmac_secret="bootstrap-123", permissions=permissions)
    bootstrap = HmacBackend(project_id, record.hmac_secret)
    parent_response = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext(list(bootstrap.get_auth_metadata())),
    )
    parent = parent_response.payload["session_token"]
    handler._revocation_store = AvailableRevocationStore()

    child_response = await handler.issue_session_token(
        make_request(
            {
                "project_id": project_id,
                "requested_token": {
                    "permissions": [Permissions.BRAIN_READ],
                    "allowed_tenants": [project_id],
                    "agent_id": "service:worker",
                },
            }
        ),
        FakeContext([("authorization", f"Bearer {parent}")]),
    )

    public_key, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=public_key, kid=kid)
    parent_claims = verify_token_string(parent, verifier)
    child = verify_token_string(child_response.payload["session_token"], verifier)
    assert parent_claims is not None
    assert child is not None
    assert child.permissions == (Permissions.BRAIN_READ,)
    assert child.allowed_tenants == (project_id,)
    assert child.agent_id == "service:worker"
    assert child.exp_unix is not None and parent_claims.exp_unix is not None
    assert child.exp_unix > parent_claims.exp_unix


@pytest.mark.asyncio
async def test_session_token_cannot_escalate_child_permissions(db, handler):
    project_id = "bounded-proj"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ],
    )
    bootstrap = HmacBackend(project_id, record.hmac_secret)
    parent_response = await handler.issue_session_token(
        make_request(
            {
                "project_id": project_id,
                "requested_token": {
                    "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE],
                },
            }
        ),
        FakeContext(list(bootstrap.get_auth_metadata())),
    )
    handler._revocation_store = AvailableRevocationStore()

    denied = await handler.issue_session_token(
        make_request(
            {
                "project_id": project_id,
                "requested_token": {"permissions": [Permissions.BRAIN_READ]},
            }
        ),
        FakeContext([("authorization", f"Bearer {parent_response.payload['session_token']}")]),
    )

    assert denied.payload["error"] == "permission_denied"
    assert "parent session" in denied.payload["message"]


@pytest.mark.asyncio
async def test_session_token_rejects_tenant_scope_beyond_policy(db, handler):
    """Requesting a tenant outside the project's own id must fail at the Shield
    mint when no policy grant exists — no self-declared cross-tenant scope."""
    project_id, bootstrap_auth = _bootstrap_project(db, "notenant-proj")

    resp = await handler.issue_session_token(
        make_request({"project_id": project_id, "requestedToken": {"allowed_tenants": ["notenant-proj-staging"]}}),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    assert resp.payload.get("error") == "permission_denied"
    assert "set_tenants" in resp.payload.get("message", "")


@pytest.mark.asyncio
async def test_set_tenants_grants_cross_tenant_mint(db, handler):
    """Admin-provisioned policy.allowed_tenants must let issue_session_token
    mint a token covering the granted multi-tenant scope (v1alpha7 Phase E1)."""
    project_id = "multitenant-proj"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )

    grant_res = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "set_tenants",
                "allowed_tenants": [f"{project_id}-staging"],
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )
    assert grant_res.payload["status"] == "ok"
    assert grant_res.payload["allowed_tenants"] == [f"{project_id}-staging"]

    bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    bootstrap_auth = dict(bootstrap_backend.get_auth_metadata())["authorization"]

    resp = await handler.issue_session_token(
        make_request(
            {
                "project_id": project_id,
                "requestedToken": {"allowed_tenants": [project_id, f"{project_id}-staging"]},
            }
        ),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    pub_b64, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
    verified_token = verify_token_string(resp.payload["session_token"], verifier)
    assert verified_token is not None
    assert set(verified_token.allowed_tenants) == {project_id, f"{project_id}-staging"}


@pytest.mark.asyncio
async def test_set_tenants_grant_does_not_widen_beyond_granted_set(db, handler):
    """A policy grant for tenant X must not let the caller mint tenant Y too."""
    project_id = "multitenant-proj2"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )

    await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "set_tenants", "allowed_tenants": [f"{project_id}-staging"]}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    bootstrap_auth = dict(bootstrap_backend.get_auth_metadata())["authorization"]

    resp = await handler.issue_session_token(
        make_request(
            {"project_id": project_id, "requestedToken": {"allowed_tenants": [project_id, "unrelated-tenant"]}}
        ),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    assert resp.payload.get("error") == "permission_denied"


@pytest.mark.asyncio
async def test_required_services_do_not_mutate_project_policy(db, handler):
    """IssueSessionToken must not auto-provision policy from required_services."""
    project_id, bootstrap_auth = _bootstrap_project(db, "service-proj")

    resp = await handler.issue_session_token(
        make_request({"project_id": project_id, "required_services": {"brain": True}}),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    assert resp.payload.get("error") == "permission_denied"
    policy = db.get_policy(project_id)
    assert policy is not None
    assert policy.allowed_permissions == (Permissions.SHIELD_SESSION_TOKEN_ISSUE,)


def _bootstrap_project(db, project_id="exp-proj"):
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )
    bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    bootstrap_auth = dict(bootstrap_backend.get_auth_metadata())["authorization"]
    return project_id, bootstrap_auth


@pytest.mark.asyncio
async def test_session_token_rejects_past_exp_unix(db, handler):
    """exp_unix in the past must be rejected, not issued as an expired-but-signed token."""
    project_id, bootstrap_auth = _bootstrap_project(db)
    resp = await handler.issue_session_token(
        make_request({"project_id": project_id, "requestedToken": {"exp_unix": 1.0}}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    assert resp.payload.get("error") == "invalid_argument"


@pytest.mark.asyncio
async def test_session_token_rejects_garbage_exp_unix(db, handler):
    """Non-numeric exp_unix must produce invalid_argument, not an unhandled exception."""
    project_id, bootstrap_auth = _bootstrap_project(db)
    resp = await handler.issue_session_token(
        make_request({"project_id": project_id, "requestedToken": {"exp_unix": "garbage"}}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    assert resp.payload.get("error") == "invalid_argument"


@pytest.mark.asyncio
async def test_session_token_clamps_future_exp_to_policy_ttl(db, handler):
    """A far-future exp_unix is clamped to the policy max TTL."""
    import time

    project_id, bootstrap_auth = _bootstrap_project(db)
    far_future = time.time() + 10 * 365 * 86400
    resp = await handler.issue_session_token(
        make_request({"project_id": project_id, "requestedToken": {"exp_unix": far_future}}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    assert "session_token" in resp.payload

    pub_b64, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
    verified_token = verify_token_string(resp.payload["session_token"], verifier)
    assert verified_token is not None
    assert verified_token.exp_unix is not None
    assert verified_token.exp_unix <= time.time() + 3600 + 5  # default policy max_ttl (1h) + slack


# ── Token Revocation Model (Increments 1, 2, 4) ─────────────────────


@pytest.mark.asyncio
async def test_issue_session_token_includes_distinct_revocation_id(db, handler):
    """Session tokens must carry a revocation_id distinct from token_id so a
    single token can be denylisted individually (Increment 1)."""
    project_id, bootstrap_auth = _bootstrap_project(db, "revoke-inc1-proj")

    resp = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", bootstrap_auth)]),
    )

    revocation_id = resp.payload["revocation_id"]
    assert revocation_id.startswith(f"session:{project_id}:")

    pub_b64, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
    verified_token = verify_token_string(resp.payload["session_token"], verifier)
    assert verified_token is not None
    assert verified_token.revocation_id == revocation_id
    assert verified_token.revocation_id != verified_token.token_id


@pytest.mark.asyncio
async def test_issue_session_token_includes_precise_iat(db, handler):
    """Session tokens must carry a precise (float) iat distinct from the
    coarser int(now) embedded in token_id — fixes a race where a token issued
    within the same second as a revoke_all bump could be wrongly rejected."""
    import time

    project_id, bootstrap_auth = _bootstrap_project(db, "revoke-inc1b-proj")

    before = time.time()
    resp = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    after = time.time()

    pub_b64, _, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)
    verified_token = verify_token_string(resp.payload["session_token"], verifier)
    assert verified_token is not None
    assert verified_token.iat is not None
    assert before <= verified_token.iat <= after


class _InMemoryRedis:
    """Minimal async Redis double — enough for RevocationStore.revoke/bump_project_epoch."""

    def __init__(self):
        self.data: dict[str, str] = {}

    async def set(self, key, value, *, ex=None):
        self.data[key] = value
        return True

    async def get(self, key):
        return self.data.get(key)

    async def exists(self, key):
        return int(key in self.data)

    async def aclose(self):
        return None


def _wire_fake_revocation_store(handler: PKIHandler) -> _InMemoryRedis:
    """Inject an in-memory Redis double so revoke_token/revoke_all don't need real Redis."""
    from contextunity.shield.revocation import RevocationStore

    fake_redis = _InMemoryRedis()
    store = RevocationStore()
    store._redis = fake_redis
    handler._revocation_store = store
    return fake_redis


@pytest.mark.asyncio
async def test_revoke_token_action_denylists_the_token(db, handler):
    """Increment 2: an admin can denylist a single session token by its revocation_id."""
    project_id = "revoke-inc2-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")
    fake_redis = _wire_fake_revocation_store(handler)
    revocation_id = f"session:{project_id}:abc123"

    res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "revoke_token", "revocation_id": revocation_id}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["status"] == "ok"
    assert res.payload["revoked"] == revocation_id
    assert f"contextunity:revoked:{revocation_id}" in fake_redis.data


@pytest.mark.asyncio
async def test_revoke_token_rejects_missing_revocation_id(db, handler):
    project_id = "revoke-inc2b-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")

    res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "revoke_token"}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["error"] == "validation"


@pytest.mark.asyncio
async def test_revoke_token_rejects_cross_project_revocation_id(db, handler):
    """An admin token for project A must not be able to revoke a (guessed or
    known) revocation_id that belongs to a different project."""
    project_id = "revoke-inc2c-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")
    _wire_fake_revocation_store(handler)

    res = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "revoke_token",
                "revocation_id": "session:someone-elses-project:xyz",
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["error"] == "forbidden"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ttl", [0, -1, -3600])
async def test_revoke_token_rejects_non_positive_ttl(db, handler, bad_ttl):
    """A zero/negative ttl_seconds must be rejected with a validation error,
    not passed through to Redis SET EX (which errors and turns revoke into a
    failed incident action)."""
    project_id = "revoke-inc2d-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")
    fake_redis = _wire_fake_revocation_store(handler)
    revocation_id = f"session:{project_id}:abc123"

    res = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "revoke_token",
                "revocation_id": revocation_id,
                "ttl_seconds": bad_ttl,
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["error"] == "validation"
    assert f"contextunity:revoked:{revocation_id}" not in fake_redis.data


@pytest.mark.asyncio
async def test_revoke_all_action_bumps_project_epoch(db, handler):
    """Increment 4: revoke_all is an O(1) epoch bump, not per-token enumeration."""
    project_id = "revoke-inc4-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")
    fake_redis = _wire_fake_revocation_store(handler)

    res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "revoke_all"}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["status"] == "ok"
    assert "epoch" in res.payload
    assert f"contextunity:epoch:{project_id}" in fake_redis.data


# ── reset_hmac (remote parity with revoke_token/revoke_all) ─────────


@pytest.mark.asyncio
async def test_reset_hmac_action_accepts_explicit_secret(db, handler):
    """reset_hmac over SyncProjectPolicy (remote/admin-token path) must honor
    an explicit hmac_secret, matching the local CLI's --hmac-secret option."""
    project_id = "reset-hmac-proj"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")

    res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "reset_hmac", "hmac_secret": "my-explicit-secret"}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["status"] == "ok"
    assert res.payload["new_hmac_secret"] == "my-explicit-secret"


@pytest.mark.asyncio
async def test_reset_hmac_action_generates_secret_when_not_specified(db, handler):
    project_id = "reset-hmac-proj2"
    record = db.create_project(project_id, hmac_secret="bootstrap-123")

    res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "reset_hmac"}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    assert res.payload["status"] == "ok"
    assert res.payload["new_hmac_secret"]
    assert res.payload["new_hmac_secret"] != "bootstrap-123"


@pytest.mark.asyncio
async def test_old_bootstrap_hmac_cannot_mint_after_remote_reset(db, handler):
    """Contract test: after a remote reset_hmac, the OLD HMAC secret must no
    longer authenticate IssueSessionToken. This is the "revoke the minter"
    half of incident response — revoking a token alone is not enough if the
    attacker still holds the bootstrap secret."""
    project_id = "reset-hmac-mint-proj"
    record = db.create_project(
        project_id,
        hmac_secret="old-bootstrap-secret",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )
    old_bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    old_bootstrap_auth = dict(old_bootstrap_backend.get_auth_metadata())["authorization"]

    # Sanity check: the old secret works BEFORE reset.
    resp_before = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", old_bootstrap_auth)]),
    )
    assert "session_token" in resp_before.payload

    reset_res = await handler.sync_project_policy(
        make_request({"project_id": project_id, "action": "reset_hmac"}),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )
    assert reset_res.payload["status"] == "ok"

    # The OLD bootstrap secret must now be rejected.
    resp_after = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", old_bootstrap_auth)]),
    )
    assert resp_after.payload.get("error") == "unauthenticated"

    # The NEW secret must work.
    new_secret = reset_res.payload["new_hmac_secret"]
    new_bootstrap_backend = HmacBackend(project_id, new_secret)
    new_bootstrap_auth = dict(new_bootstrap_backend.get_auth_metadata())["authorization"]
    resp_new = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", new_bootstrap_auth)]),
    )
    assert "session_token" in resp_new.payload
