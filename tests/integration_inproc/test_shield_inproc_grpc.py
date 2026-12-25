"""Router Shield client and model-credential resolution against the production Shield server."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable

import pytest
from contextunity.core import ContextToken, ShieldClient, TokenBuilder
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str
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

from tests.integration_inproc.shield.session_support import mint_node_session, mint_session
from tests.integration_inproc.shield.tenant_transport_context import BearerToken

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROMPT_PATH = "test-project/prompts/planner"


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


def _prompt_tokens(token_builder: TokenBuilder) -> tuple[ContextToken, ContextToken]:
    """Return the attenuated planner node token and a sibling ingress node token."""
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
    return node_token, ingress_token


async def _seed_secret(shield_grpc_addr: str, path: str, value: str) -> ContextUnitPayload:
    """Store one test-project secret through the public RPC."""
    seed_bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(seed_bearer)) as client:
        return await client.put_secret(path=path, value=value, tenant_id="test-project")


async def _create_both_models(
    shield_grpc_addr: str,
    observed_keys: list[str | None],
    observed_chat_keys: list[str | None],
) -> tuple[BaseLLM, BaseChatModel]:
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
    return model, chat_model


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
    seed_bearer = await mint_session(
        shield_grpc_addr,
        permissions=(Permissions.SHIELD_SECRETS_READ, Permissions.SHIELD_SECRETS_WRITE),
    )
    async with ShieldClient(host=shield_grpc_addr, token=BearerToken(seed_bearer)) as client:
        seeded = await client.put_secret(path="inproc/router-forwarded-token", value="router-forwarded-secret")
    assert get_str(seeded, "status") == "ok"

    bearer = await mint_session(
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

    seeded = await _seed_secret(shield_grpc_addr, _PROMPT_PATH, "node-prompt")
    assert get_str(seeded, "status") == "ok"

    node_token, ingress_token = _prompt_tokens(token_builder)
    node_bearer = await mint_node_session(shield_grpc_addr, node_token)
    ingress_bearer = await mint_node_session(shield_grpc_addr, ingress_token)
    router_session_signing_backend(node_bearer)
    set_auth_context(VerifiedAuthContext.from_token(ingress_token, ingress_bearer))
    token_ref = set_current_access_token(node_token)
    try:
        retrieved = await asyncio.to_thread(
            shield_get_secret,
            _PROMPT_PATH,
            shield_url=shield_grpc_addr,
            tenant_id="test-project",
        )
    finally:
        reset_current_access_token(token_ref)

    try:
        with pytest.raises(SecurityError):
            await asyncio.to_thread(
                shield_get_secret,
                _PROMPT_PATH,
                shield_url=shield_grpc_addr,
                tenant_id="test-project",
            )
    finally:
        reset_auth_context()

    assert retrieved == "node-prompt"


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
    seeded = await _seed_secret(shield_grpc_addr, path, secret)
    assert get_str(seeded, "path") == path

    node_token = _attenuated_model_token(token_builder)
    node_bearer = await mint_node_session(shield_grpc_addr, node_token)
    set_auth_context(VerifiedAuthContext.from_token(node_token, node_bearer))
    observed_keys: list[str | None] = []
    observed_chat_keys: list[str | None] = []
    try:
        model, chat_model = await _create_both_models(shield_grpc_addr, observed_keys, observed_chat_keys)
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
    node_bearer = await mint_node_session(shield_grpc_addr, node_token)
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
