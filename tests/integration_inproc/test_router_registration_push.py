"""In-process public RegisterManifest gRPC contracts."""

from __future__ import annotations

import time
import uuid
from base64 import b64encode
from pathlib import Path
from typing import TypedDict

import grpc
import pytest
from contextunity.core import ContextToken
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.sdk.payload import get_str
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ProjectBound, TokenKind
from contextunity.core.types import JsonValue
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tests.integration_inproc.router.harness import ManifestBundleBuilder, RouterHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT_ID = "registration-push-project"
_TENANT_ID = "registration-push-tenant"
_GRAPH_KEY = "registration-push-graph"


def _push_bundle(project_id: str = _PROJECT_ID) -> ManifestBundleBuilder:
    return ManifestBundleBuilder(
        project_id=project_id,
        allowed_tenants=(_TENANT_ID,),
        default_graph=_GRAPH_KEY,
    ).with_federated_tools(
        _GRAPH_KEY,
        [
            {
                "name": "medical_lookup",
                "type": "bidi",
                "description": "Read tenant-scoped medical records",
                "config": {"graph_key": _GRAPH_KEY},
            }
        ],
        allowed_tools=("medical_lookup",),
    )


class _IdentityClaims(TypedDict, total=False):
    token_id: str
    token_kind: TokenKind


def _setup_ed25519_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    project_id: str,
    *,
    token_id: str | None = None,
    token_kind: TokenKind | None = None,
) -> tuple[ContextToken, str]:
    kid = f"{project_id}:session-v1"
    private_key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "session.key"
    private_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_key_b64 = b64encode(
        private_key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    ).decode()
    signing_backend = Ed25519Backend(private_key_path=str(private_path), kid=kid)
    token = ContextToken(
        token_id=token_id or f"session:{project_id}:100",
        token_kind=token_kind,
        project_binding=ProjectBound(project_id),
        permissions=(f"tools:register:{project_id}",),
        allowed_tenants=(_TENANT_ID,),
        iat=100.0,
        exp_unix=time.time() + 600 if token_kind is TokenKind.SESSION else None,
        revocation_id=f"session:{project_id}:revocation",
    )
    raw_token = serialize_token(token, backend=signing_backend)

    async def fetch_public_key(*_args: object, **_kwargs: object) -> tuple[str, str]:
        return public_key_b64, kid

    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "fake-shield")
    monkeypatch.setattr("contextunity.core.token_utils.fetch_project_public_key_async", fetch_public_key)
    return token, raw_token


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["registration-push-project", "session-hmac-project"])
async def test_register_manifest_projects_public_graph_and_tools(prefix: str) -> None:
    """A no-Shield HMAC registration is admitted whatever the project is named."""
    project_id = f"{prefix}-{uuid.uuid4().hex}"
    async with RouterHarness(project_id=project_id, tenants=(_TENANT_ID,)) as harness:
        payload = await harness.register_manifest(_push_bundle(project_id))

    assert get_str(payload, "status") == "ok"
    assert payload["hash_matched"] is False
    assert get_str(payload, "graph") == _GRAPH_KEY
    assert payload["registered_tools"] == ["medical_lookup"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("forbidden_key", "forbidden_value"),
    [
        ("project_secret", "not-a-registration-field"),
        ("tools", []),
        ("secrets", {"ROUTER_SECRET": "not-a-registration-field"}),
    ],
)
async def test_register_manifest_rejects_secret_or_legacy_bundle_fields(
    forbidden_key: str,
    forbidden_value: JsonValue,
) -> None:
    bundle = _push_bundle().with_extra_field(forbidden_key, forbidden_value)
    async with RouterHarness(project_id=_PROJECT_ID, tenants=(_TENANT_ID,)) as harness:
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await harness.register_manifest(bundle)

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
@pytest.mark.parametrize("credential", ["missing", "foreign-project"])
async def test_register_manifest_fails_closed_for_missing_or_foreign_credentials(
    credential: str,
) -> None:
    async with RouterHarness(project_id=_PROJECT_ID, tenants=(_TENANT_ID,)) as harness:
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await harness.register_manifest(
                _push_bundle(),
                include_token=credential != "missing",
                token_project_id="other-project" if credential == "foreign-project" else _PROJECT_ID,
            )

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation_state", ["active", "explicit", "epoch", "backend-error"])
@pytest.mark.parametrize(
    "identity_claims",
    [{}, {"token_id": "0b8f5c1e-9a2d-4f6b-8c3e-1d2a3b4c5d6e", "token_kind": TokenKind.SESSION}],
    ids=["legacy", "signed-session"],
)
async def test_register_manifest_verifies_ed25519_session_revocation_before_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    revocation_state: str,
    identity_claims: _IdentityClaims,
) -> None:
    """Public registration accepts a valid session and rejects every shared revocation denial."""
    project_id = f"session-register-{uuid.uuid4().hex}"
    token, raw_token = _setup_ed25519_session(tmp_path, monkeypatch, project_id, **identity_claims)
    redis_error = (
        ConnectionError("isolated revocation backend unavailable") if revocation_state == "backend-error" else None
    )
    bundle = _push_bundle(project_id).with_services({"shield": {"enabled": True}})
    async with RouterHarness(
        project_id=project_id,
        tenants=(_TENANT_ID,),
        redis_mode="memory",
        redis_error=redis_error,
    ) as harness:
        assert harness.redis is not None
        if revocation_state == "explicit":
            await harness.redis.set(f"contextunity:revoked:{token.revocation_id}", "revoked")
        elif revocation_state == "epoch":
            await harness.redis.set(f"contextunity:epoch:{project_id}", "101")
        if revocation_state == "active":
            payload = await harness.register_manifest(bundle, raw_bearer=raw_token)
            assert get_str(payload, "status") == "ok"
            assert await harness.redis.get(f"router:registrations:{project_id}") is not None
            assert await harness.redis.get(f"router:registrations:{project_id}:hash") is not None
        else:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await harness.register_manifest(bundle, raw_bearer=raw_token)
            assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED
            assert await harness.redis.get(f"router:registrations:{project_id}") is None
            assert await harness.redis.get(f"router:registrations:{project_id}:hash") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("token_kind", [TokenKind.ROOT, TokenKind.SERVICE, None], ids=["root", "service", "stripped"])
async def test_register_manifest_rejects_shield_signed_non_session_kind(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    token_kind: TokenKind | None,
) -> None:
    project_id = f"session-register-{uuid.uuid4().hex}"
    _, raw_token = _setup_ed25519_session(
        tmp_path, monkeypatch, project_id, token_id=str(uuid.uuid4()), token_kind=token_kind
    )
    bundle = _push_bundle(project_id).with_services({"shield": {"enabled": True}})
    async with RouterHarness(project_id=project_id, tenants=(_TENANT_ID,), redis_mode="memory") as harness:
        assert harness.redis is not None
        with pytest.raises(grpc.aio.AioRpcError) as exc:
            await harness.register_manifest(bundle, raw_bearer=raw_token)
        assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED
        assert await harness.redis.get(f"router:registrations:{project_id}") is None
