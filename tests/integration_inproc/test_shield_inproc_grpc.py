"""In-process Shield Scan: real SDK → interceptor → servicer → firewall."""

from __future__ import annotations

import asyncio
import sqlite3
<<<<<<< HEAD
from collections.abc import AsyncIterator, Callable
=======
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
from pathlib import Path
from uuid import uuid4

import grpc
import pytest
<<<<<<< HEAD
from contextunity.core import ContextToken, ShieldClient, TokenBuilder, contextunit_pb2, shield_pb2_grpc
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.exceptions import PlatformServiceError, SecurityError
=======
from contextunity.core import ShieldClient, TokenBuilder, contextunit_pb2, shield_pb2_grpc
from contextunity.core.exceptions import PlatformServiceError
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import ContextUnit as SdkContextUnit
from contextunity.core.sdk.payload import get_bool, get_dict_list, get_float, get_str
from contextunity.core.sdk.types import TokenProviderFactory
from contextunity.core.signing import HmacBackend
from contextunity.core.signing.shield_client import request_session_token
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload
from contextunity.router.core.config import RouterConfig
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.registry import ModelRegistry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
)
from contextunity.router.service.shield_client import shield_get_secret
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _SessionBearer:
    """TokenProviderFactory that presents a Shield-issued session bearer."""

    def __init__(self, bearer: str) -> None:
        self._bearer = bearer

    def __call__(self) -> str:
        return self._bearer


def _session_token(bearer: str) -> TokenProviderFactory:
    return _SessionBearer(bearer)


async def _mint_session(shield_grpc_addr: str, *, permissions: tuple[str, ...]) -> str:
    requested = TokenBuilder().mint_root(user_ctx={}, permissions=permissions, ttl_s=3600.0)
    bearer, _kid, _expires_at = await asyncio.to_thread(
        request_session_token,
        "test-project",
        shield_grpc_addr,
        HmacBackend("test-project", "test-secret-1234"),
        None,
        requested,
    )
    return bearer


async def _mint_node_session(shield_grpc_addr: str, node_token: ContextToken) -> str:
    """Exchange one attenuated node token for the Shield session bearer it represents."""
    bearer, _kid, _expires_at = await asyncio.to_thread(
        request_session_token,
        "test-project",
        shield_grpc_addr,
        HmacBackend("test-project", "test-secret-1234"),
        None,
        node_token,
    )
    return bearer


def _credential_registry(observed_keys: list[str | None]) -> ModelRegistry:
    """Register a provider fake that only observes the post-Shield constructor boundary."""
    registry = ModelRegistry()

    @registry.register_llm("openai", "credentialed")
    class CredentialedProvider(BaseLLM):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            del config
            super().__init__(provider="openai", model_name="credentialed")
            api_key = kwargs.get("api_key")
            observed_keys.append(api_key if isinstance(api_key, str) else None)

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            return ModelResponse(text="unused", raw_provider=self.provider_info)

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="unused")

    _ = CredentialedProvider
    return registry


def _chat_credential_registry(observed_keys: list[str | None]) -> ModelRegistry:
    """Register a chat adapter fake that only observes credentials after Shield authorization."""
    registry = ModelRegistry()

    class CredentialedChatModel(BaseChatModel):
        @property
        def _llm_type(self) -> str:
            return "credentialed-chat"

        def _generate(
            self,
            messages: list[BaseMessage],
            stop: list[str] | None = None,
            run_manager: CallbackManagerForLLMRun | None = None,
            **kwargs: object,
        ) -> ChatResult:
            _ = messages, stop, run_manager, kwargs
            return ChatResult(generations=[])

    @registry.register_chat_model("openai", "credentialed")
    def create_chat_model(config: RouterConfig, **kwargs: object) -> BaseChatModel:
        del config
        api_key = kwargs.get("api_key")
        observed_keys.append(api_key if isinstance(api_key, str) else None)
        return CredentialedChatModel()

    _ = create_chat_model
    return registry


def _allow_model_secret_path() -> None:
    """Provision only the exact API-key capability needed by this in-process test."""
    from contextunity.shield.config import load_shield_config
    from contextunity.shield.db import ShieldDB

    config = load_shield_config()
    ShieldDB(
        config.shield_db_path,
        master_key=config.shield_master_key,
        dev_mode=config.dev_mode,
    ).update_policy(
        "test-project",
        add_allow=["shield:secrets:read:test-project/api_keys/openai/credentialed"],
    )


def _assert_scan_allowed(result: ContextUnitPayload) -> None:
    assert get_bool(result, "allowed") is True
    assert get_bool(result, "blocked") is False
    assert get_str(result, "severity") == "LOW"
    assert get_dict_list(result, "threats") == []
    assert get_float(result, "latency_ms") >= 0.0


@pytest.mark.asyncio
async def test_scan_roundtrip_allowed(shield_grpc_addr: str) -> None:
    """Session-minted token with shield:check scans benign content through grpc.aio."""
    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_CHECK,))
    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        result = await client.scan(content="hello from inproc tests", categories=[])
    _assert_scan_allowed(result)


@pytest.mark.asyncio
async def test_scan_permission_denied(shield_grpc_addr: str) -> None:
    """Scan RPC requires shield:check; wrong scope fails closed at the interceptor."""
    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.BRAIN_READ,))
    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.scan(content="x", categories=[])
    assert "PERMISSION_DENIED" in str(exc.value)
    assert get_str(exc.value.details, "upstream_service") == "Shield"
    assert get_str(exc.value.details, "upstream_rpc") == "Scan"


@pytest.mark.asyncio
async def test_secret_roundtrip_allowed_with_signed_session(
    shield_grpc_addr: str,
    tmp_path: Path,
) -> None:
    """An allowed public Put/Get round-trip never persists its plaintext sentinel."""
    path = "inproc/session-secret"
    value = f"sqlite-at-rest-sentinel-{uuid4()}"
    bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        stored = await client.put_secret(path=path, value=value, tags={"owner": "inproc"})
        retrieved = await client.get_secret(path=path)

    connection = sqlite3.connect(tmp_path / "shield-inproc.db")
    try:
        persisted_rows = connection.execute(
            "SELECT * FROM secrets WHERE path = ? AND tenant_id = ?",
            (path, "test-project"),
        ).fetchall()
        row = connection.execute(
            "SELECT value_encrypted, encryption_backend FROM secrets WHERE path = ? AND tenant_id = ?",
            (path, "test-project"),
        ).fetchone()
    finally:
        connection.close()

    assert row is not None
    assert len(persisted_rows) == 1
    serialized_rows = ["\n".join(str(field) for field in persisted_row) for persisted_row in persisted_rows]
    assert all(value not in serialized_row for serialized_row in serialized_rows)
    encrypted_value, encryption_backend = row
    assert isinstance(encrypted_value, str)
    assert isinstance(encryption_backend, str)
    assert encrypted_value != value
    assert encryption_backend == "fernet"
    assert get_str(stored, "path") == path
    assert get_str(stored, "status") == "ok"
    assert get_str(retrieved, "path") == path
    assert get_str(retrieved, "value") == value
    assert get_str(retrieved, "tenant_id") == "test-project"


@pytest.mark.asyncio
<<<<<<< HEAD
async def test_secret_put_overwrites_latest_value_for_allowed_tenant(shield_grpc_addr: str) -> None:
    """A permitted tenant can overwrite one path and read back the latest value through grpc.aio."""
    path = "inproc/overwrite-secret"
    tenant_id = "test-project"
    bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        first = await client.put_secret(path=path, value="initial", tenant_id=tenant_id)
        latest = await client.put_secret(path=path, value="latest", tenant_id=tenant_id)
        retrieved = await client.get_secret(path=path, tenant_id=tenant_id)

    assert get_str(first, "status") == "ok"
    assert get_str(latest, "status") == "ok"
    assert get_str(retrieved, "path") == path
    assert get_str(retrieved, "tenant_id") == tenant_id
    assert get_str(retrieved, "value") == "latest"


@pytest.mark.asyncio
async def test_router_shield_client_forwards_attenuated_token_to_production_shield(
    shield_grpc_addr: str,
    token_builder: TokenBuilder,
) -> None:
    """Router's public Shield client forwards the current scoped token unchanged."""
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(Permissions.SHIELD_SECRETS_READ,),
        allowed_tenants=("test-project",),
        ttl_s=3600.0,
    )
    seed_bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    async with ShieldClient(host=shield_grpc_addr, token=_session_token(seed_bearer)) as client:
        seeded = await client.put_secret(
            path="inproc/router-forwarded-token",
            value="router-forwarded-secret",
        )
    assert get_str(seeded, "status") == "ok"

    bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ,),
    )
    set_auth_context(VerifiedAuthContext.from_token(token, bearer))
    try:
        retrieved = await asyncio.to_thread(
            shield_get_secret,
            "inproc/router-forwarded-token",
            shield_url=shield_grpc_addr,
            tenant_id="test-project",
        )
    finally:
        reset_auth_context()

    assert retrieved == "router-forwarded-secret"


@pytest.mark.asyncio
async def test_router_shield_client_prefers_secure_node_token_over_ingress_metadata(
    shield_grpc_addr: str,
    token_builder: TokenBuilder,
    router_session_signing_backend: Callable[[str], None],
) -> None:
    """A Shield prompt read prefers its node token and otherwise rejects ingress identity."""
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token

    prompt_path = "test-project/prompts/planner"
    seed_bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    async with ShieldClient(host=shield_grpc_addr, token=_session_token(seed_bearer)) as client:
        seeded = await client.put_secret(path=prompt_path, value="node-prompt", tenant_id="test-project")
    assert get_str(seeded, "status") == "ok"

    node_token = token_builder.attenuate(
        token_builder.mint_root(
            user_ctx={},
            permissions=(Permissions.SHIELD_SECRETS_READ,),
            project_binding=ProjectBound("test-project"),
            allowed_tenants=("test-project",),
            agent_id="router",
            ttl_s=3600.0,
        ),
        permissions=(Permissions.SHIELD_SECRETS_READ,),
        allowed_tenants=("test-project",),
        agent_id="node:test-project:planner",
    )
    ingress_token = token_builder.mint_root(
        user_ctx={},
        permissions=(Permissions.SHIELD_SECRETS_READ,),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("test-project",),
        agent_id="node:test-project:ingress",
        ttl_s=3600.0,
    )
    node_bearer = await _mint_node_session(shield_grpc_addr, node_token)
    ingress_bearer = await _mint_node_session(shield_grpc_addr, ingress_token)
    router_session_signing_backend(node_bearer)

    set_auth_context(VerifiedAuthContext.from_token(ingress_token, ingress_bearer))
    token_ref = set_current_access_token(node_token)
    try:
        retrieved = await asyncio.to_thread(
            shield_get_secret,
            prompt_path,
            shield_url=shield_grpc_addr,
            tenant_id="test-project",
        )
    finally:
        reset_current_access_token(token_ref)

    try:
        with pytest.raises(SecurityError):
            await asyncio.to_thread(
                shield_get_secret,
                prompt_path,
                shield_url=shield_grpc_addr,
                tenant_id="test-project",
            )
    finally:
        reset_auth_context()

    assert retrieved == "node-prompt"


def _attenuated_model_token(token_builder: TokenBuilder) -> ContextToken:
    """Create the node-scoped capability that the registry must present to Shield."""
    path_scope = "test-project/api_keys/openai/credentialed"
    root = token_builder.mint_root(
        user_ctx={},
        permissions=(Permissions.SHIELD_SECRETS_READ, f"shield:secrets:read:{path_scope}"),
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("test-project",),
        agent_id="router",
        ttl_s=3600.0,
    )
    return token_builder.attenuate(
        root,
        permissions=(Permissions.SHIELD_SECRETS_READ, f"shield:secrets:read:{path_scope}"),
        allowed_tenants=("test-project",),
        agent_id="node:test-project:credentialed",
    )


@pytest.mark.asyncio
async def test_model_registry_resolves_credentials_through_attenuated_shield_boundary(
    shield_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Registry credential resolution reaches the real Shield gRPC boundary before the provider."""
    path = "test-project/api_keys/openai/credentialed"
    secret = "registry-shield-key"
    from contextunity.router.core.config import get_core_config

    monkeypatch.setattr(get_core_config(), "shield_url", shield_grpc_addr)
    _allow_model_secret_path()
    seed_bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    async with ShieldClient(host=shield_grpc_addr, token=_session_token(seed_bearer)) as client:
        seeded = await client.put_secret(path=path, value=secret, tenant_id="test-project")
    assert get_str(seeded, "path") == path

    node_token = _attenuated_model_token(token_builder)
    node_bearer = await _mint_node_session(shield_grpc_addr, node_token)
    set_auth_context(VerifiedAuthContext.from_token(node_token, node_bearer))
    observed_keys: list[str | None] = []
    observed_chat_keys: list[str | None] = []
    try:
        config = RouterConfig(shield_url=shield_grpc_addr)
        model = await asyncio.to_thread(
            _credential_registry(observed_keys).create_llm,
            "openai/credentialed",
            config=config,
            tenant_id="test-project",
            shield_key_name="openai/credentialed",
        )
        chat_model = await asyncio.to_thread(
            _chat_credential_registry(observed_chat_keys).create_chat_model,
            "openai/credentialed",
            config=config,
            tenant_id="test-project",
            shield_key_name="openai/credentialed",
        )
    finally:
        reset_auth_context()

    assert isinstance(model, BaseLLM)
    assert isinstance(chat_model, BaseChatModel)
    assert observed_keys == [secret]
    assert observed_chat_keys == [secret]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["tenant", "path", "transport"])
async def test_model_registry_shield_credential_failures_are_fail_closed(
    shield_grpc_addr: str,
    token_builder: TokenBuilder,
    failure: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tenant, path, and transport failures never construct the provider or expose its secret."""
    secret = "must-not-cross-shield-boundary"
    from contextunity.router.core.config import get_core_config

    _allow_model_secret_path()
    node_token = _attenuated_model_token(token_builder)
    node_bearer = await _mint_node_session(shield_grpc_addr, node_token)
    set_auth_context(VerifiedAuthContext.from_token(node_token, node_bearer))
    observed_keys: list[str | None] = []
    try:
        tenant_id = "other-tenant" if failure == "tenant" else "test-project"
        shield_key_name = "openai/other" if failure == "path" else "openai/credentialed"
        shield_url = "127.0.0.1:1" if failure == "transport" else shield_grpc_addr
        monkeypatch.setattr(get_core_config(), "shield_url", shield_url)
        with pytest.raises(SecurityError) as error:
            await asyncio.to_thread(
                _credential_registry(observed_keys).create_llm,
                "openai/credentialed",
                config=RouterConfig(shield_url=shield_url),
                tenant_id=tenant_id,
                shield_key_name=shield_key_name,
            )
    finally:
        reset_auth_context()

    assert observed_keys == []
    assert secret not in str(error.value)


@pytest.mark.asyncio
=======
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
async def test_secret_get_without_read_permission_discloses_no_plaintext(
    shield_grpc_addr: str,
) -> None:
    """A valid signed session without read scope cannot receive a seeded secret value."""
    path = "inproc/read-forbidden-secret"
    value = "must-not-leak-from-get-secret"
    allowed_bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    denied_bearer = await _mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_WRITE,),
    )

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(allowed_bearer)) as client:
        await client.put_secret(path=path, value=value)

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(denied_bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.get_secret(path=path)

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)
    assert not get_str(exc.value.details, "value")


@pytest.mark.asyncio
async def test_secret_put_without_write_permission_does_not_disclose_or_persist(
    shield_grpc_addr: str,
) -> None:
    """Removing write scope aborts public PutSecret without exposing or storing its value."""
    path = "inproc/forbidden-secret"
    value = "must-not-persist-or-leak"
    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_SECRETS_READ,))

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.put_secret(path=path, value=value)
        missing = await client.get_secret(path=path)

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)
    assert get_str(missing, "error") == "not_found"
    assert value not in str(missing)


@pytest.mark.asyncio
async def test_secret_put_rejects_altered_tenant_binding(shield_grpc_addr: str) -> None:
    """A signed secret session cannot move its write to a tenant outside its binding."""
    value = "tenant-bound-secret"
    bearer = await _mint_session(shield_grpc_addr, permissions=(Permissions.SHIELD_SECRETS_WRITE,))

    async with ShieldClient(host=shield_grpc_addr, token=_session_token(bearer)) as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.put_secret(
                path="inproc/altered-tenant-secret",
                value=value,
                tenant_id="other-tenant",
            )

    assert "PERMISSION_DENIED" in str(exc.value)
    assert value not in str(exc.value)
    assert value not in str(exc.value.details)


@pytest.mark.asyncio
async def test_issue_session_token_accepts_public_bootstrap_hmac(shield_grpc_addr: str) -> None:
    """IssueSessionToken publicly accepts the project HMAC and returns a session bearer."""
    request = SdkContextUnit(payload={"project_id": "test-project"}).to_protobuf(contextunit_pb2)
    channel = grpc.aio.insecure_channel(shield_grpc_addr)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        response = await stub.IssueSessionToken(
            request,
            metadata=HmacBackend("test-project", "test-secret-1234").get_auth_metadata(),
        )
    finally:
        await channel.close()

    payload = SdkContextUnit.from_protobuf(response).payload
    assert get_str(payload, "session_token")
    assert get_str(payload, "kid")
    assert get_float(payload, "expires_at") > 0.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("project_id", "bootstrap_secret"),
    [
        pytest.param("test-project", "wrong-bootstrap-secret", id="incorrect-proof"),
        pytest.param("other-project", "test-secret-1234", id="altered-project-binding"),
        pytest.param("test-project", None, id="malformed-proof"),
    ],
)
async def test_issue_session_token_fails_closed_for_invalid_bootstrap_proof(
    shield_grpc_addr: str,
    project_id: str,
    bootstrap_secret: str | None,
) -> None:
    """Malformed, incorrect, or wrong-project bootstrap proofs never mint a session token."""
    request = SdkContextUnit(payload={"project_id": project_id}).to_protobuf(contextunit_pb2)
    metadata = (
        HmacBackend("test-project", bootstrap_secret).get_auth_metadata()
        if bootstrap_secret is not None
        else (("authorization", "Bearer malformed-bootstrap-proof"),)
    )
    channel = grpc.aio.insecure_channel(shield_grpc_addr)
    try:
        stub = shield_pb2_grpc.ShieldServiceStub(channel)
        response = await stub.IssueSessionToken(request, metadata=metadata)
    finally:
        await channel.close()

    payload = SdkContextUnit.from_protobuf(response).payload
    assert get_str(payload, "error") == "unauthenticated"
    assert not get_str(payload, "session_token")
