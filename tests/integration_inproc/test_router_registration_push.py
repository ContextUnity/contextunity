"""In-process public RegisterManifest gRPC contracts."""

from __future__ import annotations

import uuid
from base64 import b64encode
from pathlib import Path

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, TokenBuilder, contextunit_pb2, router_pb2_grpc
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend, set_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ProjectBound
from contextunity.router.core.config import RouterConfig
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fakeredis import FakeAsyncRedis

from tests.integration_inproc.router_registration_push_support import (
    RegistrationClient,
    registration_bundle,
    registration_router_config,
    registration_server,
    registration_signing_backend,
    token_builder,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_FIXTURES = (registration_signing_backend, registration_router_config, token_builder)


@pytest.mark.asyncio
async def test_register_manifest_projects_public_graph_and_tools(
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    project_id = f"registration-push-project-{uuid.uuid4().hex}"
    set_signing_backend(HmacBackend(project_id, "bootstrap-secret"))
    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            payload = await client.register(registration_bundle(project_id=project_id))
        finally:
            await client.close()

    assert get_str(payload, "status") == "ok"
    assert payload["hash_matched"] is False
    assert get_str(payload, "graph") == "registration-push-graph"
    assert payload["registered_tools"] == ["medical_lookup"]


@pytest.mark.asyncio
@pytest.mark.parametrize("forbidden_key", ["project_secret", "tools", "secrets"])
async def test_register_manifest_rejects_secret_or_legacy_bundle_fields(
    forbidden_key: str,
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    bundle = registration_bundle()
    if forbidden_key == "project_secret":
        bundle[forbidden_key] = "not-a-registration-field"
    elif forbidden_key == "tools":
        bundle[forbidden_key] = []
    else:
        bundle[forbidden_key] = {"ROUTER_SECRET": "not-a-registration-field"}

    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await client.register(bundle)
        finally:
            await client.close()

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
@pytest.mark.parametrize("credential", ["missing", "foreign-project"])
async def test_register_manifest_fails_closed_for_missing_or_foreign_credentials(
    credential: str,
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await client.register(
                    registration_bundle(),
                    include_token=credential != "missing",
                    token_project_id="other-project"
                    if credential == "foreign-project"
                    else "registration-push-project",
                )
        finally:
            await client.close()

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation_state", ["active", "explicit", "epoch", "backend-error"])
async def test_register_manifest_verifies_ed25519_session_revocation_before_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    registration_router_config: RouterConfig,
    revocation_state: str,
) -> None:
    """Public registration accepts a valid session and rejects every shared revocation denial."""
    project_id = f"session-register-{uuid.uuid4().hex}"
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
        token_id=f"session:{project_id}:100",
        project_binding=ProjectBound(project_id),
        permissions=(f"tools:register:{project_id}",),
        allowed_tenants=("registration-push-tenant",),
        iat=100.0,
        revocation_id=f"session:{project_id}:revocation",
    )
    raw_token = serialize_token(token, backend=signing_backend)

    async def fetch_public_key(*_args: object, **_kwargs: object) -> tuple[str, str]:
        return public_key_b64, kid

    redis_backend = FakeAsyncRedis(decode_responses=True)

    def fake_redis_from_url(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
        if revocation_state == "backend-error":
            raise ConnectionError("isolated revocation backend unavailable")
        return redis_backend

    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "fake-shield")
    monkeypatch.setattr("contextunity.core.token_utils.fetch_project_public_key_async", fetch_public_key)
    monkeypatch.setattr("redis.asyncio.from_url", fake_redis_from_url)
    from contextunity.core.config import get_core_config

    config = get_core_config()
    monkeypatch.setattr(config.redis, "enabled", True)
    monkeypatch.setattr(config.redis, "url", "redis://isolated-registration-test/0")
    monkeypatch.setattr(registration_router_config.redis, "enabled", True)
    monkeypatch.setattr(registration_router_config.redis, "url", "redis://isolated-registration-test/0")
    if revocation_state == "explicit":
        await redis_backend.set(f"contextunity:revoked:{token.revocation_id}", "revoked")
    elif revocation_state == "epoch":
        await redis_backend.set(f"contextunity:epoch:{project_id}", "101")

    bundle = registration_bundle(project_id=project_id)
    bundle["services"] = {"shield": {"enabled": True}}
    request = ContextUnit(payload={"bundle": bundle}).to_protobuf(contextunit_pb2)
    async with registration_server(registration_router_config) as addr:
        channel = grpc.aio.insecure_channel(addr)
        try:
            stub = router_pb2_grpc.RouterServiceStub(channel)
            if revocation_state == "active":
                response = await stub.RegisterManifest(request, metadata=(("authorization", f"Bearer {raw_token}"),))
                assert get_str(ContextUnit.from_protobuf(response).payload, "status") == "ok"
                assert await redis_backend.get(f"router:registrations:{project_id}") is not None
                assert await redis_backend.get(f"router:registrations:{project_id}:hash") is not None
            else:
                with pytest.raises(grpc.aio.AioRpcError) as exc:
                    await stub.RegisterManifest(request, metadata=(("authorization", f"Bearer {raw_token}"),))
                assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED
        finally:
            await channel.close()

    if revocation_state != "active":
        assert await redis_backend.get(f"router:registrations:{project_id}") is None
        assert await redis_backend.get(f"router:registrations:{project_id}:hash") is None
