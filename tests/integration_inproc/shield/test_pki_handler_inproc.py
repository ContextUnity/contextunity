"""PKI and revocation contracts through the public Shield grpc.aio seam."""

from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.core.token_utils.serialization import token_to_payload_dict
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound, TokenKind
from contextunity.shield.db import ProjectKeyRecord, ShieldDB
from contextunity.shield.helpers import protobuf_response
from contextunity.shield.service.handlers import pki_bootstrap
from contextunity.shield.service.handlers.pki import PKIHandler
from fakeredis import FakeAsyncRedis
from typer.testing import CliRunner

from tests.integration_inproc.shield.tenant_transport_context import ShieldTransport, failure_status

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _metadata(project_id: str, secret: str) -> tuple[tuple[str, str | bytes], ...]:
    return tuple(HmacBackend(project_id, secret).get_auth_metadata())


async def _issue(
    shield: ShieldTransport,
    project_id: str,
    secret: str,
    *,
    requested: dict[str, object] | None = None,
    required_services: dict[str, bool] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {"project_id": project_id}
    if requested is not None:
        payload["requested_token"] = requested
    if required_services is not None:
        payload["required_services"] = required_services
    return dict(await shield.issue_session_token(payload, _metadata(project_id, secret)))


async def _admin(
    shield: ShieldTransport,
    project_id: str,
    admin_token: str,
    action: str,
    **fields: object,
) -> dict[str, object]:
    return dict(
        await shield.sync_project_policy(
            {"project_id": project_id, "action": action, **fields},
            (("authorization", f"Bearer {admin_token}"),),
        )
    )


def _admin_token(record: ProjectKeyRecord) -> str:
    token = record.admin_token
    assert isinstance(token, str)
    return token


async def _invoke_cli(shield: ShieldTransport, args: list[str], *, stdin: str = "") -> tuple[int, str]:
    """Run the public CLI (local or remote mode) in a thread while the real grpc.aio server stays live."""
    from contextunity.shield.cli import app
    from contextunity.shield.config import load_shield_config

    config = load_shield_config()
    original_url = config.shield_url
    config.shield_url = shield.address
    try:
        result = await asyncio.to_thread(CliRunner().invoke, app, args, input=stdin)
        return result.exit_code, result.stdout
    finally:
        config.shield_url = original_url


async def _renew(shield: ShieldTransport, project_id: str, bearer: str) -> dict[str, object]:
    return dict(
        await shield.issue_session_token(
            {"project_id": project_id},
            (("authorization", f"Bearer {bearer}"),),
        )
    )


async def _verified(shield: ShieldTransport, project_id: str, payload: dict[str, object]) -> ContextToken:
    key = await shield.public_key(project_id)
    public_key = get_str(key, "public_key_b64")
    kid = get_str(key, "kid")
    token = get_str(payload, "session_token")
    assert public_key and kid and token
    verified = verify_token_string(token, Ed25519Backend(public_key_b64=public_key, kid=kid))
    assert verified is not None
    return verified


@pytest.mark.asyncio
async def test_worker_policy_uses_shared_service_permission_contract(shield: ShieldTransport) -> None:
    from contextunity.core.signing.service_auth import service_session_permissions

    worker_perms = list(service_session_permissions("worker"))
    project = "worker-map-proj"
    shield.create_project(
        project,
        hmac_secret="worker-map-proj-bootstrap",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, *worker_perms],
    )
    response = await _issue(shield, project, "worker-map-proj-bootstrap", required_services={"worker": True})
    token = await _verified(shield, project, response)
    assert set(worker_perms) <= set(token.permissions)


@pytest.mark.asyncio
async def test_policy_escalation_blocked(shield: ShieldTransport) -> None:
    project = "policy-proj"
    record = shield.create_project(
        project, hmac_secret="policy-proj-bootstrap", permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE]
    )
    widened = _admin(shield, project, _admin_token(record), "set_permissions", permissions=[Permissions.ADMIN_READ])
    assert await failure_status(widened) is grpc.StatusCode.PERMISSION_DENIED
    assert (
        await failure_status(
            _admin(
                shield, project, _admin_token(record), "set_permissions", permissions=[Permissions.SHIELD_POLICY_WRITE]
            )
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_session_token_tenant_isolation(shield: ShieldTransport) -> None:
    project = "tenant-isolation"
    shield.create_project(
        project, hmac_secret=f"{project}-bootstrap", permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE]
    )
    token = await _verified(shield, project, await _issue(shield, project, f"{project}-bootstrap"))
    assert token.allowed_tenants == (project,)
    assert token.can_access_tenant(project)
    assert not token.can_access_tenant("other-tenant")


@pytest.mark.asyncio
async def test_session_token_can_issue_attenuated_child_without_hmac(shield: ShieldTransport) -> None:
    project = "renewable-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(
        project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ]
    )
    parent = await _issue(
        shield,
        project,
        secret,
        requested={"agent_id": "parent-agent", "user_id": "parent-user"},
    )
    parent_token = get_str(parent, "session_token")
    assert parent_token
    parent_claims = await _verified(shield, project, parent)
    assert parent_claims.exp_unix is not None
    child = await shield.issue_session_token(
        {
            "project_id": project,
            "requestedToken": {
                "permissions": [Permissions.BRAIN_READ],
                "allowed_tenants": [project],
                "agent_id": "child-agent",
                "user_id": "child-user",
                "exp_unix": time.time() + 86400,
            },
        },
        (("authorization", f"Bearer {parent_token}"),),
    )
    token = await _verified(shield, project, dict(child))
    assert token.permissions == (Permissions.BRAIN_READ,)
    assert token.allowed_tenants == (project,)
    assert token.agent_id == parent_claims.agent_id
    assert token.user_id == parent_claims.user_id
    assert token.exp_unix is not None and token.exp_unix <= parent_claims.exp_unix


@pytest.mark.asyncio
async def test_session_token_cannot_escalate_child_permissions(shield: ShieldTransport) -> None:
    project = "bounded-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(
        project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.BRAIN_READ]
    )
    parent = await _issue(shield, project, secret, requested={"permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE]})
    assert (
        await failure_status(
            shield.issue_session_token(
                {"project_id": project, "requested_token": {"permissions": [Permissions.BRAIN_READ]}},
                (("authorization", f"Bearer {get_str(parent, 'session_token')}"),),
            )
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_session_token_rejects_tenant_scope_beyond_policy(shield: ShieldTransport) -> None:
    project = "notenant-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    assert (
        await failure_status(_issue(shield, project, secret, requested={"allowed_tenants": [f"{project}-staging"]}))
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_project_admin_set_tenants_narrows_but_cannot_widen(shield: ShieldTransport) -> None:
    project = "multitenant-proj"
    secret = f"{project}-bootstrap"
    record = shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    staging = f"{project}-staging"
    shield.set_tenant_ceiling(project, [staging])

    assert (
        await failure_status(
            _admin(shield, project, _admin_token(record), "set_tenants", allowed_tenants=[staging, "unrelated-tenant"])
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )
    policy = shield.project_policy(project)
    assert policy is not None and policy.allowed_tenants == (staging,)
    assert (
        await failure_status(
            _issue(shield, project, secret, requested={"allowed_tenants": [project, "unrelated-tenant"]})
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )

    narrowed = await _admin(shield, project, _admin_token(record), "set_tenants", allowed_tenants=[project])
    assert narrowed["status"] == "ok"
    policy = shield.project_policy(project)
    assert policy is not None and policy.allowed_tenants == (project,)
    assert (
        await failure_status(_issue(shield, project, secret, requested={"allowed_tenants": [project, staging]}))
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_platform_tenant_ceiling_bounds_cross_tenant_mint(shield: ShieldTransport) -> None:
    project = "multitenant-proj2"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    staging = f"{project}-staging"
    shield.set_tenant_ceiling(project, [staging])
    token = await _verified(
        shield, project, await _issue(shield, project, secret, requested={"allowed_tenants": [project, staging]})
    )
    assert set(token.allowed_tenants) == {project, staging}
    assert (
        await failure_status(
            _issue(shield, project, secret, requested={"allowed_tenants": [project, "unrelated-tenant"]})
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_required_services_do_not_mutate_project_policy(shield: ShieldTransport) -> None:
    project = "service-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    assert (
        await failure_status(_issue(shield, project, secret, required_services={"brain": True}))
        is grpc.StatusCode.PERMISSION_DENIED
    )
    policy = shield.project_policy(project)
    assert policy is not None
    assert policy.allowed_permissions == (Permissions.SHIELD_SESSION_TOKEN_ISSUE,)


@pytest.mark.asyncio
async def test_session_token_rejects_past_exp_unix(shield: ShieldTransport) -> None:
    project = "exp-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    assert (
        await failure_status(_issue(shield, project, secret, requested={"exp_unix": 1.0}))
        is grpc.StatusCode.INVALID_ARGUMENT
    )


def _bootstrap_backend(shield: ShieldTransport, project: str) -> HmacBackend:
    """Create a project that may issue sessions and rotate its key, and return its bootstrap signer."""
    secret = f"{project}-bootstrap"
    permissions = [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE]
    shield.create_project(project, hmac_secret=secret, permissions=permissions)
    return HmacBackend(project, secret)


async def _present_bearer(
    shield: ShieldTransport, project: str, metadata: Sequence[tuple[str, str | bytes]]
) -> tuple[tuple[grpc.StatusCode, grpc.StatusCode], tuple[str, str]]:
    """Present a bad bearer to issuance and rotation; return their statuses and the key id before and after."""
    payload = {"project_id": project}
    before = await shield.public_key(project)
    statuses = (
        await failure_status(shield.issue_session_token(payload, metadata)),
        await failure_status(shield.rotate_project_key_raw(payload, metadata)),
    )
    after = await shield.public_key(project)
    return statuses, (get_str(before, "kid"), get_str(after, "kid"))


@pytest.mark.asyncio
@pytest.mark.parametrize(("lifetime", "elapsed"), [(-1, 0), (600, 600)], ids=["at-ingress", "during-verification"])
async def test_expired_bootstrap_bearer_cannot_issue_session_or_rotate_project_key(
    shield: ShieldTransport, monkeypatch: pytest.MonkeyPatch, lifetime: int, elapsed: int
) -> None:
    """A signed bootstrap bearer that expires before or right after verification cannot mint a session or rotate a key."""
    project = "expired-bootstrap-proj"
    backend = _bootstrap_backend(shield, project)
    start = time.time()
    monkeypatch.setattr(pki_bootstrap, "time", SimpleNamespace(time=lambda: start + elapsed))
    expired_bearer = backend.create_grpc_metadata(
        ContextToken(
            token_id="expired-bootstrap",
            project_binding=ProjectBound(project),
            permissions=(Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE),
            allowed_tenants=(project,),
            exp_unix=start + lifetime,
        )
    )

    (issuance, rotation), (kid_before, kid_after) = await _present_bearer(shield, project, expired_bearer)

    assert issuance is grpc.StatusCode.UNAUTHENTICATED
    assert rotation is grpc.StatusCode.UNAUTHENTICATED
    assert kid_before == f"{project}:session-v1"
    assert kid_after == kid_before


@pytest.mark.asyncio
async def test_platform_bound_bearer_has_no_authority_over_a_project_named_platform(shield: ShieldTransport) -> None:
    """The reserved key-owner name does not turn platform authority into project authority."""
    project = "platform"
    bearer = _bootstrap_backend(shield, project).create_grpc_metadata(
        ContextToken(
            token_id="platform-bootstrap",
            project_binding=PlatformBound(),
            permissions=(Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE),
            allowed_tenants=(project,),
            exp_unix=time.time() + 600,
        )
    )

    statuses, (kid_before, kid_after) = await _present_bearer(shield, project, bearer)

    assert statuses == (grpc.StatusCode.PERMISSION_DENIED, grpc.StatusCode.PERMISSION_DENIED)
    assert kid_after == kid_before


@pytest.mark.asyncio
async def test_active_session_can_rotate_project_key(shield: ShieldTransport) -> None:
    """An active project session with rotation permission retains its authorized path."""
    project = "rotate-active-session"
    secret = f"{project}-bootstrap"
    shield.create_project(
        project,
        hmac_secret=secret,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE],
    )
    bearer = get_str(await _issue(shield, project, secret), "session_token")
    assert bearer
    before = await shield.public_key(project)

    rotated = await shield.rotate_project_key_raw({"project_id": project}, (("authorization", f"Bearer {bearer}"),))
    after = await shield.public_key(project)

    assert get_str(rotated, "kid") == get_str(after, "kid")
    assert get_str(after, "kid") != get_str(before, "kid")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "expiry",
    ["not-a-timestamp", float("nan"), float("inf"), -float("inf"), True],
    ids=["text", "nan", "positive-infinity", "negative-infinity", "boolean"],
)
async def test_malformed_bootstrap_expiry_cannot_issue_session_or_rotate_project_key(
    shield: ShieldTransport, expiry: object
) -> None:
    """A signed bearer with a malformed expiry follows the typed authentication denial path."""
    project = "malformed-bootstrap-expiry-proj"
    backend = _bootstrap_backend(shield, project)
    raw_token = backend.sign(
        json.dumps(
            {
                "token_id": "malformed-bootstrap-expiry",
                "project_binding": {"kind": "project", "project_id": project},
                "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE],
                "allowed_tenants": [project],
                "exp_unix": expiry,
            }
        ).encode()
    ).serialize()
    malformed_bearer = (("authorization", f"Bearer {raw_token}"),)

    (issuance, rotation), (kid_before, kid_after) = await _present_bearer(shield, project, malformed_bearer)

    assert issuance is grpc.StatusCode.UNAUTHENTICATED
    assert rotation is grpc.StatusCode.UNAUTHENTICATED
    assert kid_before == f"{project}:session-v1"
    assert kid_after == kid_before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("revocation", "expected_status"),
    [
        ("token", grpc.StatusCode.UNAUTHENTICATED),
        ("token_reason_unavailable", grpc.StatusCode.UNAUTHENTICATED),
        ("epoch", grpc.StatusCode.UNAUTHENTICATED),
        ("corrupt_epoch", grpc.StatusCode.UNAVAILABLE),
    ],
)
async def test_revoked_session_cannot_rotate_project_key(
    shield: ShieldTransport,
    fake_redis: FakeAsyncRedis,
    revocation: str,
    expected_status: grpc.StatusCode,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Key rotation checks Shield session revocation before changing the key."""
    project = f"rotate-revoked-{revocation}"
    secret = f"{project}-bootstrap"
    record = shield.create_project(
        project,
        hmac_secret=secret,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE],
    )
    issued = await _issue(shield, project, secret)
    bearer = get_str(issued, "session_token")
    revocation_id = get_str(issued, "revocation_id")
    assert bearer and revocation_id
    before = await shield.public_key(project)

    if revocation.startswith("token"):
        assert (
            get_str(
                await _admin(shield, project, _admin_token(record), "revoke_token", revocation_id=revocation_id),
                "status",
            )
            == "ok"
        )
    elif revocation == "epoch":
        assert get_str(await _admin(shield, project, _admin_token(record), "revoke_all"), "status") == "ok"
    else:
        await fake_redis.set(f"contextunity:epoch:{project}", "invalid")

    if revocation == "token_reason_unavailable":
        read = fake_redis.get

        async def fail_reason_read(key: str) -> object:
            if key.startswith("contextunity:revoked:"):
                raise ConnectionError("reason read failed")
            return await read(key)

        monkeypatch.setattr(fake_redis, "get", fail_reason_read)

    rotation = shield.rotate_project_key_raw({"project_id": project}, (("authorization", f"Bearer {bearer}"),))
    for refused in (rotation, _renew(shield, project, bearer)):
        with pytest.raises(grpc.aio.AioRpcError) as failure:
            _ = await refused
        assert failure.value.code() is expected_status
        assert f"[SHIELD_{expected_status.name}]" in str(failure.value.details())
    refusals = [message for message in caplog.messages if f"admin revoke ({project})" in message]
    assert len(refusals) == (2 if revocation == "token" else 0)
    without_reason = [message for message in caplog.messages if "revocation reason unavailable" in message]
    assert len(without_reason) == (2 if revocation == "token_reason_unavailable" else 0)
    after = await shield.public_key(project)

    assert get_str(after, "kid") == get_str(before, "kid")


@pytest.mark.asyncio
async def test_session_token_rejects_garbage_exp_unix(shield: ShieldTransport) -> None:
    project = "garbage-exp-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    assert (
        await failure_status(_issue(shield, project, secret, requested={"exp_unix": "garbage"}))
        is grpc.StatusCode.INVALID_ARGUMENT
    )


@pytest.mark.asyncio
async def test_session_token_clamps_future_exp_to_policy_ttl(shield: ShieldTransport) -> None:
    project = "future-exp-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    response = await _issue(shield, project, secret, requested={"exp_unix": time.time() + 10 * 365 * 86400})
    token = await _verified(shield, project, response)
    assert token.exp_unix is not None and token.exp_unix <= time.time() + 3605


@pytest.mark.asyncio
async def test_issue_session_token_includes_distinct_revocation_id(shield: ShieldTransport) -> None:
    project = "revoke-inc1-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    response = await _issue(shield, project, secret)
    token = await _verified(shield, project, response)
    revocation_id = get_str(response, "revocation_id")
    assert revocation_id.startswith(f"session:{project}:")
    assert token.revocation_id == revocation_id and token.revocation_id != token.token_id


@pytest.mark.asyncio
async def test_issue_session_token_includes_precise_iat(shield: ShieldTransport) -> None:
    project = "revoke-inc1b-proj"
    secret = f"{project}-bootstrap"
    shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    before = time.time()
    token = await _verified(shield, project, await _issue(shield, project, secret))
    assert token.iat is not None and before <= token.iat <= time.time()


@pytest.mark.asyncio
async def test_revoke_token_action_denylists_the_token(shield: ShieldTransport, fake_redis: FakeAsyncRedis) -> None:
    project = "revoke-inc2-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    revocation_id = f"session:{project}:abc123"
    response = await _admin(shield, project, _admin_token(record), "revoke_token", revocation_id=revocation_id)
    assert response["status"] == "ok"
    assert await fake_redis.exists(f"contextunity:revoked:{revocation_id}")


@pytest.mark.asyncio
async def test_revoke_token_rejects_missing_revocation_id(shield: ShieldTransport) -> None:
    project = "revoke-inc2b-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    missing = _admin(shield, project, _admin_token(record), "revoke_token")
    assert await failure_status(missing) is grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_revoke_token_rejects_cross_project_revocation_id(shield: ShieldTransport) -> None:
    project = "revoke-inc2c-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    assert (
        await failure_status(
            _admin(
                shield, project, _admin_token(record), "revoke_token", revocation_id="session:someone-elses-project:xyz"
            )
        )
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_ttl", [0, -1, -3600])
async def test_revoke_token_rejects_non_positive_ttl(
    shield: ShieldTransport, fake_redis: FakeAsyncRedis, bad_ttl: int
) -> None:
    project = "revoke-inc2d-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    revocation_id = f"session:{project}:abc123"
    assert (
        await failure_status(
            _admin(
                shield, project, _admin_token(record), "revoke_token", revocation_id=revocation_id, ttl_seconds=bad_ttl
            )
        )
        is grpc.StatusCode.INVALID_ARGUMENT
    )
    assert not await fake_redis.exists(f"contextunity:revoked:{revocation_id}")


@pytest.mark.asyncio
async def test_revoke_all_action_bumps_project_epoch(shield: ShieldTransport, fake_redis: FakeAsyncRedis) -> None:
    project = "revoke-inc4-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    response = await _admin(shield, project, _admin_token(record), "revoke_all")
    assert response["status"] == "ok" and "epoch" in response
    assert await fake_redis.get(f"contextunity:epoch:{project}") is not None


@pytest.mark.asyncio
async def test_reset_hmac_action_accepts_explicit_secret(shield: ShieldTransport) -> None:
    project = "reset-hmac-proj"
    record = shield.create_project(project, hmac_secret="bootstrap-123")
    secret = "my-explicit-secret-4f9Kq2Zx7Lw8Rb"
    response = await _admin(shield, project, _admin_token(record), "reset_hmac", hmac_secret=secret)
    assert response["status"] == "ok" and response["new_hmac_secret"] == secret


@pytest.mark.asyncio
async def test_reset_hmac_action_generates_secret_when_not_specified(shield: ShieldTransport) -> None:
    project = "reset-hmac-proj2"
    record = shield.create_project(project, hmac_secret="bootstrap-123")
    generated = {"", "bootstrap-123"}
    for fields in ({}, {"hmac_secret": None}):
        response = await _admin(shield, project, _admin_token(record), "reset_hmac", **fields)
        assert response["status"] == "ok"
        secret = get_str(response, "new_hmac_secret")
        assert secret not in generated
        generated.add(secret)


@pytest.mark.asyncio
async def test_old_bootstrap_hmac_cannot_mint_after_remote_reset(shield: ShieldTransport) -> None:
    project = "reset-hmac-mint-proj"
    old_secret = "old-bootstrap-secret"
    record = shield.create_project(
        project, hmac_secret=old_secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE]
    )
    assert get_str(await _issue(shield, project, old_secret), "session_token")
    reset = await _admin(shield, project, _admin_token(record), "reset_hmac")
    assert reset["status"] == "ok"
    assert await failure_status(_issue(shield, project, old_secret)) is grpc.StatusCode.UNAUTHENTICATED
    new_secret = get_str(reset, "new_hmac_secret")
    assert get_str(await _issue(shield, project, new_secret), "session_token")


@pytest.mark.asyncio
async def test_cli_reset_hmac_rejects_old_bootstrap_and_accepts_new(shield: ShieldTransport, tmp_path: Path) -> None:
    project = "cli-reset-hmac-proj"
    old_secret = "old-bootstrap-secret"
    new_secret = "new-bootstrap-secret-4f9Kq2Zx7Lw8"
    secret_file = tmp_path / "hmac-secret"
    secret_file.write_text(new_secret, encoding="utf-8")
    record = shield.create_project(
        project,
        hmac_secret=old_secret,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )
    exit_code, _stdout = await _invoke_cli(
        shield,
        [
            "project-reset-hmac",
            project,
            "--hmac-secret-file",
            str(secret_file),
            "--admin-token-file",
            "-",
        ],
        stdin=_admin_token(record),
    )
    assert exit_code == 0
    assert await failure_status(_issue(shield, project, old_secret)) is grpc.StatusCode.UNAUTHENTICATED
    assert get_str(await _issue(shield, project, new_secret), "session_token")


@pytest.mark.asyncio
async def test_local_cli_tenant_ceiling_bounds_session_grants_and_remote_widening_is_denied(
    shield: ShieldTransport,
) -> None:
    project = "cli-tenant-ceiling-proj"
    secret = "tenant-ceiling-bootstrap"
    staging = f"{project}-staging"
    record = shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    remote_code, _stdout = await _invoke_cli(
        shield,
        ["project-policy", project, "--tenants", staging, "--admin-token-file", "-"],
        stdin=_admin_token(record),
    )
    assert remote_code != 0
    policy = shield.project_policy(project)
    assert policy is not None and policy.allowed_tenants == ()

    local_code, _stdout = await _invoke_cli(shield, ["project-policy", project, "--tenants", staging])
    assert local_code == 0
    policy = shield.project_policy(project)
    assert policy is not None and policy.allowed_tenants == (staging,)
    granted = await _issue(shield, project, secret, requested={"allowed_tenants": [project, staging]})
    assert get_str(granted, "session_token")
    assert (
        await failure_status(_issue(shield, project, secret, requested={"allowed_tenants": [project, "foreign"]}))
        is grpc.StatusCode.PERMISSION_DENIED
    )


@pytest.mark.asyncio
async def test_cli_revoke_token_is_rejected_by_session_consumer(
    shield: ShieldTransport, fake_redis: FakeAsyncRedis
) -> None:
    project = "cli-revoke-token-proj"
    secret = "revoke-token-bootstrap"
    record = shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    issued = await _issue(shield, project, secret)
    bearer = get_str(issued, "session_token")
    revocation_id = get_str(issued, "revocation_id")
    exit_code, _stdout = await _invoke_cli(
        shield,
        [
            "project-policy",
            project,
            "--admin-token-file",
            "-",
            "--revoke-token",
            revocation_id,
        ],
        stdin=_admin_token(record),
    )
    assert exit_code == 0
    assert await fake_redis.exists(f"contextunity:revoked:{revocation_id}")
    assert await failure_status(_renew(shield, project, bearer)) is grpc.StatusCode.UNAUTHENTICATED


@pytest.mark.asyncio
async def test_cli_revoke_all_rejects_pre_epoch_session_and_accepts_post_epoch_session(
    shield: ShieldTransport, fake_redis: FakeAsyncRedis
) -> None:
    project = "cli-revoke-all-proj"
    secret = "revoke-all-bootstrap"
    record = shield.create_project(project, hmac_secret=secret, permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])
    pre_epoch_bearer = get_str(await _issue(shield, project, secret), "session_token")
    exit_code, _stdout = await _invoke_cli(
        shield,
        ["project-policy", project, "--admin-token-file", "-", "--revoke-all"],
        stdin=_admin_token(record),
    )
    assert exit_code == 0
    assert await fake_redis.get(f"contextunity:epoch:{project}") is not None
    assert await failure_status(_renew(shield, project, pre_epoch_bearer)) is grpc.StatusCode.UNAUTHENTICATED
    post_epoch_bearer = get_str(await _issue(shield, project, secret), "session_token")
    assert get_str(await _renew(shield, project, post_epoch_bearer), "session_token")


_REPLY_PROJECT = "cli-reply-proj"
_REVOCATION_ID = f"session:{_REPLY_PROJECT}:abc"
_SUPPLIED_HMAC = "Zk3vQ9xLr7TnB2wYc5HdM8sJf4GpA6eU"
_VIEW = ("project-policy",)
_SET = ("project-policy", "--set", "brain:read, brain:write")
_TENANTS = ("project-policy", "--tenants", "tenant-b")
_REVOKE = ("project-policy", "--revoke-token", _REVOCATION_ID)
_REVOKE_ALL = ("project-policy", "--revoke-all")
_RESET = ("project-reset-hmac",)
_RESET_SUPPLIED = ("project-reset-hmac", "--hmac-secret-file")
_CONFIRMED: dict[tuple[str, ...], dict[str, object]] = {
    _VIEW: {"project_id": _REPLY_PROJECT, "max_ttl_seconds": 0, "allowed_permissions": ["p"], "allowed_tenants": []},
    _SET: {"status": "ok", "allowed_permissions": ["brain:read", "brain:write"]},
    _TENANTS: {"status": "ok", "allowed_tenants": ["tenant-b"]},
    _REVOKE: {"status": "ok", "revoked": _REVOCATION_ID},
    _REVOKE_ALL: {"status": "ok", "epoch": 1700000000.5},
    _RESET: {"status": "ok", "new_hmac_secret": "generated-by-shield"},
    _RESET_SUPPLIED: {"status": "ok", "new_hmac_secret": _SUPPLIED_HMAC},
}


async def _run_against_reply(
    shield: ShieldTransport,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    command: tuple[str, ...],
    reply: dict[str, object],
) -> tuple[int, str]:
    """Run one remote admin command while the live server answers OK with ``reply``."""

    async def _reply(_self: PKIHandler, _request: object, _context: object) -> contextunit_pb2.ContextUnit:
        return protobuf_response(reply)

    monkeypatch.setattr(PKIHandler, "sync_project_policy", _reply)
    secret_file = tmp_path / "hmac-secret"
    secret_file.write_text(_SUPPLIED_HMAC, encoding="utf-8")
    options = [*command[1:], str(secret_file)] if command is _RESET_SUPPLIED else list(command[1:])
    return await _invoke_cli(
        shield, [command[0], _REPLY_PROJECT, "--admin-token-file", "-", *options], stdin="shield-admin:x:y"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("command", _CONFIRMED, ids=" ".join)
async def test_cli_fails_when_the_reply_does_not_confirm_the_action(
    shield: ShieldTransport, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, command: tuple[str, ...]
) -> None:
    confirmed = _CONFIRMED[command]
    exit_code, output = await _run_against_reply(shield, monkeypatch, tmp_path, command, confirmed)
    assert exit_code == 0 and "❌" not in output

    unconfirmed: list[dict[str, object]] = [
        {},
        {"error": "unauthenticated", "message": "Invalid project admin credentials"},
        {**confirmed, "error": "unauthenticated"},
        *({key: value for key, value in confirmed.items() if key != missing} for missing in confirmed),
        *({**confirmed, key: wrong} for key in confirmed for wrong in (True, "", "other", ["other", 7], {"at": 1})),
        *({**confirmed, key: ["other"]} for key in confirmed if command is not _VIEW),
        *({**confirmed, key: number} for key in confirmed for number in (0, -1) if key != "max_ttl_seconds"),
    ]
    if command is _RESET:
        unconfirmed.remove({**confirmed, "new_hmac_secret": "other"})
    for reply in unconfirmed:
        exit_code, output = await _run_against_reply(shield, monkeypatch, tmp_path, command, reply)
        assert exit_code == 1, reply
        assert "did not confirm" in output and _REPLY_PROJECT in output
        assert not any(claim in output for claim in ("✅", "📋", "now invalid", "New HMAC Secret")), reply


@pytest.mark.asyncio
async def test_cli_reports_only_the_policy_fields_of_the_reply(
    shield: ShieldTransport, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for command, allowed, tenants in ((_SET, "brain:read, brain:write", "unknown"), (_TENANTS, "unknown", "tenant-b")):
        _, output = await _run_against_reply(shield, monkeypatch, tmp_path, command, _CONFIRMED[command])
        assert [line.split(maxsplit=1)[1] for line in output.splitlines()[-2:]] == [allowed, tenants]


@pytest.mark.asyncio
async def test_cli_rejects_an_empty_revocation_id(shield: ShieldTransport, fake_redis: FakeAsyncRedis) -> None:
    project = "cli-empty-revocation-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    command = ["project-policy", project, "--admin-token-file", "-", "--revoke-token", ""]
    for extra, message in (([], "Missing 'revocation_id'"), (["--revoke-all"], "not both")):
        exit_code, output = await _invoke_cli(shield, [*command, *extra], stdin=_admin_token(record))
        assert exit_code == 1
        assert message in output
    assert not await fake_redis.exists("contextunity:revoked:", f"contextunity:epoch:{project}")


def _project_signed(
    shield: ShieldTransport,
    record: ProjectKeyRecord,
    token: ContextToken,
    *,
    raw_overrides: dict[str, object] | None = None,
) -> str:
    """Sign claims with the project's Shield key, as a tampering holder of that key would."""
    key = ShieldDB(str(shield.db_path), master_key=shield.master_key, dev_mode=False).get_private_key(record.project_id)
    assert key is not None
    claims: dict[str, object] = dict(token_to_payload_dict(token))
    if raw_overrides is not None:
        claims.update(raw_overrides)
    payload = base64.b64encode(json.dumps(claims).encode()).decode()
    return f"{record.kid}.{payload}.{base64.b64encode(key.sign(payload.encode())).decode()}"


@pytest.mark.asyncio
async def test_same_second_sessions_are_distinct_and_independently_revocable(
    shield: ShieldTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = "same-second-proj"
    secret = f"{project}-bootstrap"
    record = shield.create_project(
        project,
        hmac_secret=secret,
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE],
    )
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    first = await _issue(shield, project, secret)
    second = await _issue(shield, project, secret)
    claims = [await _verified(shield, project, response) for response in (first, second)]

    assert claims[0].token_id != claims[1].token_id
    assert claims[0].revocation_id != claims[1].revocation_id
    for token in claims:
        assert str(uuid.UUID(token.token_id, version=4)) == token.token_id
        assert token.token_kind is TokenKind.SESSION
        assert token.project_binding == ProjectBound(project)
        assert token.iat == now

    bearers = [get_str(response, "session_token") for response in (first, second)]
    for bearer in bearers:
        assert get_str(await _renew(shield, project, bearer), "session_token")

    await _admin(shield, project, _admin_token(record), "revoke_token", revocation_id=claims[0].revocation_id)
    assert await failure_status(_renew(shield, project, bearers[0])) is grpc.StatusCode.UNAUTHENTICATED
    assert get_str(await _renew(shield, project, bearers[1]), "session_token")
    rotated = await shield.rotate_project_key_raw({"project_id": project}, (("authorization", f"Bearer {bearers[1]}"),))
    assert get_str(rotated, "kid")


# Decodes as a JSON integer but is not a finite timestamp; NaN and Infinity never pass decoding.
_OVERSIZED_IAT = 10**400
_NULL_IAT: Literal["null"] = "null"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "legacy_id", "iat_offset", "stored_epoch", "accepted"),
    [
        (TokenKind.SESSION, False, 60.0, True, True),
        (None, True, 60.0, True, True),
        (None, True, None, False, True),
        (TokenKind.SESSION, False, -60.0, True, False),
        (TokenKind.SESSION, False, None, True, False),
        (None, True, None, True, False),
        (None, True, _OVERSIZED_IAT, True, False),
        (None, True, _OVERSIZED_IAT, False, False),
        (None, True, _NULL_IAT, False, False),
        (TokenKind.SESSION, False, None, False, False),
        (TokenKind.SESSION, False, _NULL_IAT, False, False),
        (TokenKind.SESSION, False, _OVERSIZED_IAT, False, False),
        (TokenKind.ROOT, False, 60.0, True, False),
        (TokenKind.SERVICE, False, 60.0, True, False),
        (None, False, 60.0, True, False),
    ],
    ids=[
        "session",
        "legacy",
        "clean-store-legacy-omitted-iat",
        "pre-epoch",
        "no-iat",
        "legacy-omitted-iat",
        "legacy-non-finite-iat",
        "clean-store-legacy-non-finite-iat",
        "clean-store-legacy-null-iat",
        "clean-store-no-iat",
        "clean-store-session-null-iat",
        "clean-store-non-finite-iat",
        "root",
        "service",
        "stripped",
    ],
)
async def test_parent_session_authority_comes_from_signed_claims(
    shield: ShieldTransport,
    fake_redis: FakeAsyncRedis,
    kind: TokenKind | None,
    legacy_id: bool,
    iat_offset: float | Literal["null"] | None,
    stored_epoch: bool,
    accepted: bool,
) -> None:
    project = "signed-parent-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    epoch = time.time() - 30
    if stored_epoch:
        await fake_redis.set(f"contextunity:epoch:{project}", repr(epoch))
    raw_overrides: dict[str, object] | None = {"iat": None} if iat_offset == _NULL_IAT else None
    iat_value: float | None = (
        None
        if iat_offset is None or iat_offset == _NULL_IAT
        else (iat_offset if iat_offset == _OVERSIZED_IAT else epoch + iat_offset)
    )
    parent = ContextToken(
        token_id=f"session:{project}:1" if legacy_id else str(uuid.uuid4()),
        token_kind=kind,
        project_binding=ProjectBound(project),
        permissions=(Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE),
        allowed_tenants=(project,),
        exp_unix=time.time() + 600,
        iat=iat_value,
        revocation_id=f"session:{project}:parent",
    )
    bearer = _project_signed(shield, record, parent, raw_overrides=raw_overrides)
    metadata = (("authorization", f"Bearer {bearer}"),)

    renewal = _renew(shield, project, bearer)
    rotation = shield.rotate_project_key_raw({"project_id": project}, metadata)

    if accepted:
        assert get_str(await renewal, "session_token")
        assert get_str(await rotation, "kid")
    else:
        assert await failure_status(renewal) is grpc.StatusCode.UNAUTHENTICATED
        assert await failure_status(rotation) is grpc.StatusCode.UNAUTHENTICATED
        assert get_str(await shield.public_key(project), "kid") == record.kid


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True], ids=["session", "legacy"])
async def test_parent_session_without_expiry_cannot_renew(shield: ShieldTransport, legacy: bool) -> None:
    project = "no-expiry-parent-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    parent = ContextToken(
        token_id=f"session:{project}:1" if legacy else str(uuid.uuid4()),
        token_kind=None if legacy else TokenKind.SESSION,
        project_binding=ProjectBound(project),
        permissions=(Permissions.SHIELD_SESSION_TOKEN_ISSUE,),
        allowed_tenants=(project,),
        iat=time.time(),
        revocation_id=f"session:{project}:parent",
    )
    assert (
        await failure_status(_renew(shield, project, _project_signed(shield, record, parent)))
        is grpc.StatusCode.UNAUTHENTICATED
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exp_offset", "revocation_id"),
    [
        (None, "rid"),
        (_OVERSIZED_IAT, "rid"),
        (600.0, None),
        (600.0, ""),
        (600.0, "  "),
        (600.0, 123),
    ],
    ids=["no-exp", "non-finite-exp", "no-rid", "empty-rid", "blank-rid", "non-string-rid"],
)
async def test_session_parent_without_expiry_or_revocation_identity_is_denied(
    shield: ShieldTransport,
    exp_offset: float | None,
    revocation_id: str | int | None,
) -> None:
    project = "incomplete-parent-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    wire_rid = revocation_id if isinstance(revocation_id, str) else None
    raw_overrides: dict[str, object] | None = (
        None if isinstance(revocation_id, str) or revocation_id is None else {"revocation_id": revocation_id}
    )
    parent = ContextToken(
        token_id=str(uuid.uuid4()),
        token_kind=TokenKind.SESSION,
        project_binding=ProjectBound(project),
        permissions=(Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.SHIELD_PROJECT_KEY_ROTATE),
        allowed_tenants=(project,),
        exp_unix=exp_offset if exp_offset is None or exp_offset == _OVERSIZED_IAT else time.time() + exp_offset,
        iat=time.time(),
        revocation_id=wire_rid,
    )
    bearer = _project_signed(shield, record, parent, raw_overrides=raw_overrides)

    rotation = shield.rotate_project_key_raw({"project_id": project}, (("authorization", f"Bearer {bearer}"),))
    assert await failure_status(_renew(shield, project, bearer)) is grpc.StatusCode.UNAUTHENTICATED
    assert await failure_status(rotation) is grpc.StatusCode.UNAUTHENTICATED
    assert get_str(await shield.public_key(project), "kid") == record.kid


@pytest.mark.asyncio
async def test_legacy_session_without_revocation_identity_cannot_rotate_project_key(shield: ShieldTransport) -> None:
    project = "legacy-no-rid-proj"
    record = shield.create_project(project, hmac_secret=f"{project}-bootstrap")
    session = ContextToken(
        token_id=f"session:{project}:1",
        project_binding=ProjectBound(project),
        permissions=(Permissions.SHIELD_PROJECT_KEY_ROTATE,),
        allowed_tenants=(project,),
        exp_unix=time.time() + 600,
        iat=time.time(),
    )
    bearer = _project_signed(shield, record, session)
    rotation = shield.rotate_project_key_raw({"project_id": project}, (("authorization", f"Bearer {bearer}"),))
    assert await failure_status(rotation) is grpc.StatusCode.UNAUTHENTICATED
    assert get_str(await shield.public_key(project), "kid") == record.kid
