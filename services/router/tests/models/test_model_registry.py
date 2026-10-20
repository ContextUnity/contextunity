"""Public ModelRegistry and fallback gateway contracts."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from importlib.util import find_spec

import pytest
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.tokens import TokenBuilder
from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable

from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config.providers import (
    AnthropicConfig,
    OpenAIConfig,
    SubQConfig,
    TypeSafeConfig,
    VertexConfig,
)
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.core.exceptions import RouterRegistryError
from contextunity.router.modules.models.base import BaseClassifier, BaseEmbeddings, BaseLLM
from contextunity.router.modules.models.classifier import fallback as classifier_fallback
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.pricing import get_model_price
from contextunity.router.modules.models.registry import (
    ModelRegistry,
    model_registry,
)
from contextunity.router.modules.models.registry import main as registry_main
from contextunity.router.modules.models.registry.types import (
    BUILTIN_CHAT_MODELS,
    BUILTIN_EMBEDDINGS,
    BUILTIN_LLMS,
)
from contextunity.router.modules.models.types import (
    ErrorEvent,
    FinalTextEvent,
    ModelQuotaExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    TextPart,
    UsageStats,
)


class RegistryProvider(BaseLLM):
    """Typed registered provider with behavior declared by its subclass."""

    response_text = "response"
    fail_generate = False
    initial_stream_error = False

    def __init__(self, config: RouterConfig, **kwargs: object) -> None:
        del config
        super().__init__(provider="test", model_name=self.response_text)
        configured_key = kwargs.get("api_key")
        self.api_key = configured_key if isinstance(configured_key, str) else None

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        if self.fail_generate:
            raise ModelQuotaExhaustedError("quota", provider_info=self.provider_info)
        return ModelResponse(text=self.response_text, raw_provider=self.provider_info)

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        if self.initial_stream_error:
            yield ErrorEvent(error="provider stream unavailable")
            return
        yield TextDeltaEvent(delta=self.response_text)
        yield FinalTextEvent(text=self.response_text)


class CostedRegistryProvider(RegistryProvider):
    """Typed provider whose public response declares its provider cost."""

    cost = 0.0

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        return ModelResponse(
            text=self.response_text,
            usage=UsageStats(input_tokens=10, output_tokens=5, total_cost=self.cost),
            raw_provider=self.provider_info,
        )


class RegistryEmbeddingsProvider(BaseEmbeddings):
    """Typed embeddings provider used for lifecycle isolation coverage."""

    def __init__(self, config: RouterConfig, **kwargs: object) -> None:
        del config, kwargs
        super().__init__(provider="test", model_name="embeddings")

    async def embed_query(self, text: str) -> list[float]:
        del text
        return [1.0]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] for _ in texts]


def test_legacy_fallback_wrapper_artifacts_are_removed() -> None:
    """The public registry and classifier modules no longer expose wrappers."""
    assert not hasattr(ModelRegistry, "get_llm_with_fallback")
    assert not hasattr(model_registry, "get_llm_with_fallback")
    assert not hasattr(registry_main, "FallbackModel")
    assert not hasattr(classifier_fallback, "StructuredOutputLLMClassifier")
    assert find_spec("contextunity.router.modules.models.fallback_context") is None
    assert find_spec("contextunity.router.modules.models.registry.fallback") is None


class RegistryChatModel(BaseChatModel):
    """Deterministic LangChain chat model registered through the public registry seam."""

    @property
    def _llm_type(self) -> str:
        return "registry-test-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: object,
    ) -> ChatResult:
        _ = messages, stop, run_manager, kwargs
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="chat response"))])

    def bind_tools(
        self,
        tools: Sequence[object],
        *,
        tool_choice: str | None = None,
        **kwargs: object,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        _ = tools, tool_choice, kwargs
        return self


def _registry_chat_factory(config: RouterConfig, **kwargs: object) -> BaseChatModel:
    """Build the typed chat provider used by registry tests."""
    del config, kwargs
    return RegistryChatModel()


def invalid_builtin_chat_factory(config: RouterConfig, **kwargs: object) -> object:
    """Represent an untrusted lazy provider factory with an invalid runtime result."""
    _ = config, kwargs
    return "not-a-chat-model"


@pytest.fixture
def registry() -> ModelRegistry:
    return ModelRegistry()


@pytest.fixture
def config() -> RouterConfig:
    return RouterConfig()


def test_invalid_model_key_is_rejected_at_registry_ingress(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    with pytest.raises(RouterRegistryError, match="LLM key must be 'provider/name'"):
        registry.create_llm("no-slash", config=config)


def test_registry_distinguishes_omitted_shield_reference_from_explicit_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Omitted Shield references retain token inference while None selects C0 credentials."""
    from contextunity.router.service import shield_client

    registry = ModelRegistry()
    registry.register_llm("openai", "test")(RegistryProvider)
    config = RouterConfig(
        openai=OpenAIConfig(api_key="managed-openai-key"),
        shield_url="shield.test",
    )
    token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["shield:secrets:read:tenant-a/api_keys/openai/test"],
        ttl_s=3600,
        allowed_tenants=["tenant-a"],
    )
    shield_paths: list[tuple[str, str]] = []

    def get_secret(path: str, *, tenant_id: str, shield_url: str | None = None) -> str:
        _ = shield_url
        shield_paths.append((path, tenant_id))
        return "shield-openai-key"

    monkeypatch.setattr(shield_client, "shield_get_secret", get_secret)
    token_ref = set_current_access_token(token)
    try:
        inferred = registry.create_llm("openai/test", config=config, tenant_id="tenant-a")
        managed = registry.create_llm(
            "openai/test",
            config=config,
            tenant_id="tenant-a",
            shield_key_name=None,
        )
    finally:
        reset_current_access_token(token_ref)

    assert isinstance(inferred, RegistryProvider)
    assert isinstance(managed, RegistryProvider)
    assert inferred.api_key == "shield-openai-key"
    assert managed.api_key == "managed-openai-key"
    assert shield_paths == [("tenant-a/api_keys/openai/test", "tenant-a")]


def test_registry_explicit_shield_reference_does_not_fall_back_to_local_c0_credentials(
    registry: ModelRegistry,
) -> None:
    """An explicit BYOK reference requires Shield even when local C0 credentials exist."""
    registry.register_llm("openai", "test")(RegistryProvider)
    fallback_constructions: list[str] = []

    @registry.register_llm("local", "qwen2.5")
    class LocalFallbackProvider(RegistryProvider):
        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            super().__init__(config, **kwargs)
            fallback_constructions.append("local")

    _ = LocalFallbackProvider

    config = RouterConfig(
        openai=OpenAIConfig(api_key="managed-openai-key"),
        local_mode=True,
    )

    with pytest.raises(SecurityError, match="requires a tenant context"):
        registry.create_llm(
            "openai/test",
            config=config,
            shield_key_name="OPENAI_API_KEY",
        )

    with pytest.raises(SecurityError, match="requires Shield secret"):
        registry.create_llm(
            "openai/test",
            config=config,
            tenant_id="tenant-a",
            shield_key_name="OPENAI_API_KEY",
        )

    with pytest.raises(SecurityError, match="requires a tenant context"):
        registry.resolve_llm_candidates(
            "openai/test",
            fallback_keys=["local/qwen2.5"],
            config=config,
            shield_key_name="OPENAI_API_KEY",
        )

    with pytest.raises(SecurityError, match="requires Shield secret"):
        registry.resolve_llm_candidates(
            "openai/test",
            fallback_keys=["local/qwen2.5"],
            config=config,
            tenant_id="tenant-a",
            shield_key_name="OPENAI_API_KEY",
        )

    assert fallback_constructions == []

    caller_authorized = registry.resolve_llm_candidates(
        "openai/test",
        config=config,
        api_key="caller-key",
        shield_key_name="OPENAI_API_KEY",
    )
    assert len(caller_authorized) == 1
    assert isinstance(caller_authorized[0].model, RegistryProvider)
    assert caller_authorized[0].model.api_key == "caller-key"


@pytest.mark.asyncio
async def test_registry_registers_and_executes_typed_chat_models(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    """Agent-facing chat registration returns a runnable BaseChatModel without an LLM facade."""

    @registry.register_chat_model("test", "agent")
    def create_chat_model(config: RouterConfig, **kwargs: object) -> BaseChatModel:
        _ = config, kwargs
        return RegistryChatModel()

    _ = create_chat_model
    response = await registry.create_chat_model("test/agent", config=config).ainvoke(
        [AIMessage(content="request")]
    )

    assert response.text == "chat response"


def test_registry_instances_isolate_explicit_registrations(config: RouterConfig) -> None:
    """Fresh registries keep explicit LLM, embeddings, and chat providers isolated."""
    first = ModelRegistry()
    second = ModelRegistry()

    first.register_llm("test", "isolated")(RegistryProvider)
    first.register_embeddings("test", "isolated")(RegistryEmbeddingsProvider)

    first.register_chat_model("test", "isolated")(_registry_chat_factory)
    assert isinstance(first.create_llm("test/isolated", config=config), RegistryProvider)
    assert isinstance(
        first.create_embeddings("test/isolated", config=config), RegistryEmbeddingsProvider
    )
    assert isinstance(first.create_chat_model("test/isolated", config=config), RegistryChatModel)
    with pytest.raises(KeyError, match="unknown key"):
        second.create_llm("test/isolated", config=config)
    with pytest.raises(KeyError, match="unknown key"):
        second.create_embeddings("test/isolated", config=config)
    with pytest.raises(RouterRegistryError, match="unknown key"):
        second.create_chat_model("test/isolated", config=config)


def test_fresh_registry_lazily_resolves_builtin_defaults(
    config: RouterConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fresh registries still lazily resolve configured defaults and chat factories."""
    module = __name__
    configured = config.model_copy(
        update={
            "models": config.models.model_copy(
                update={
                    "default_llm": "test/default-llm",
                    "default_embeddings": "test/default-embeddings",
                }
            )
        }
    )
    monkeypatch.setitem(BUILTIN_LLMS, "test/default-llm", f"{module}:RegistryProvider")
    monkeypatch.setitem(
        BUILTIN_EMBEDDINGS, "test/default-embeddings", f"{module}:RegistryEmbeddingsProvider"
    )
    monkeypatch.setitem(
        BUILTIN_CHAT_MODELS, "test/default-chat", f"{module}:_registry_chat_factory"
    )

    registry = ModelRegistry()

    assert isinstance(registry.get_llm(config=configured), RegistryProvider)
    assert isinstance(registry.get_embeddings(config=configured), RegistryEmbeddingsProvider)
    assert isinstance(
        registry.create_chat_model("test/default-chat", config=configured), RegistryChatModel
    )


@pytest.mark.asyncio
async def test_global_registry_resolves_anthropic_chat_factory_with_explicit_and_configured_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The production singleton preserves explicit and configured chat credentials."""
    calls: list[dict[str, object]] = []

    def build_chat_model(**kwargs: object) -> BaseChatModel:
        calls.append(dict(kwargs))
        return RegistryChatModel()

    def load_chat_factory() -> object:
        return build_chat_model

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary.load_chat_anthropic_factory",
        load_chat_factory,
    )

    environment_config = RouterConfig(anthropic=AnthropicConfig(api_key="config-key"))

    explicit = model_registry.create_chat_model(
        "anthropic/claude-test",
        config=environment_config,
        api_key="explicit-key",
    )
    environment = model_registry.create_chat_model(
        "anthropic/claude-test",
        config=environment_config,
    )

    assert all(isinstance(model, BaseChatModel) for model in (explicit, environment))
    assert calls == [
        {
            "model": "claude-test",
            "temperature": 0.2,
            "max_tokens": 1024,
            "timeout": 60.0,
            "api_key": "explicit-key",
        },
        {
            "model": "claude-test",
            "temperature": 0.2,
            "max_tokens": 1024,
            "timeout": 60.0,
            "api_key": "config-key",
        },
    ]


def test_global_registry_rejects_unknown_chat_provider(config: RouterConfig) -> None:
    """Unknown agent providers fail before any optional SDK is imported."""
    with pytest.raises(RouterRegistryError, match="unknown key"):
        model_registry.create_chat_model("unknown/model", config=config)


def test_registry_rejects_invalid_lazy_chat_factory(
    config: RouterConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lazy builtin that violates the public BaseChatModel contract fails closed."""
    factory_path = f"{invalid_builtin_chat_factory.__module__}:invalid_builtin_chat_factory"
    monkeypatch.setitem(BUILTIN_CHAT_MODELS, "invalid/*", factory_path)

    with pytest.raises(RouterRegistryError, match="did not return a BaseChatModel"):
        ModelRegistry().create_chat_model("invalid/model", config=config)


@pytest.mark.parametrize("api_key", ["", 7])
def test_global_registry_rejects_invalid_explicit_chat_api_key(api_key: object) -> None:
    """An explicit empty or malformed API key must not permit ambient SDK credentials."""
    with pytest.raises(ConfigurationError, match="api_key"):
        model_registry.create_chat_model(
            "openai/gpt-test",
            config=RouterConfig(openai=OpenAIConfig(api_key="configured-key")),
            api_key=api_key,
        )


@pytest.mark.parametrize(
    ("model_key", "config"),
    [
        ("openai/gpt-test", RouterConfig(openai=OpenAIConfig(api_key="configured-key"))),
        (
            "anthropic/claude-test",
            RouterConfig(anthropic=AnthropicConfig(api_key="configured-key")),
        ),
    ],
)
def test_global_registry_rejects_whitespace_explicit_chat_api_key(
    model_key: str, config: RouterConfig
) -> None:
    """Whitespace-only explicit credentials must not reach an ambient SDK fallback."""
    with pytest.raises(ConfigurationError, match="api_key"):
        model_registry.create_chat_model(model_key, config=config, api_key=" \t ")


@pytest.mark.parametrize(
    ("model_key", "config"),
    [
        ("openai/gpt-test", RouterConfig(openai=OpenAIConfig(api_key=" \t "))),
        ("anthropic/claude-test", RouterConfig(anthropic=AnthropicConfig(api_key=" \t "))),
    ],
)
def test_global_registry_rejects_whitespace_configured_chat_api_key(
    model_key: str, config: RouterConfig
) -> None:
    """Whitespace-only configured credentials must not reach an ambient SDK fallback."""
    with pytest.raises(ConfigurationError, match="api_key"):
        model_registry.create_chat_model(model_key, config=config)


def test_global_registry_resolves_openai_chat_factory_with_config_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The global registry constructs the optional OpenAI chat factory lazily."""
    calls: list[dict[str, object]] = []

    def build_chat_model(**kwargs: object) -> BaseChatModel:
        calls.append(dict(kwargs))
        return RegistryChatModel()

    def load_chat_factory() -> object:
        return build_chat_model

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.langchain_openai_boundary.load_chat_openai_factory",
        load_chat_factory,
    )

    model = model_registry.create_chat_model(
        "openai/gpt-test",
        config=RouterConfig(openai=OpenAIConfig(api_key="config-key", organization="org-test")),
    )

    assert isinstance(model, BaseChatModel)
    assert calls == [
        {
            "model": "gpt-test",
            "temperature": 0.2,
            "timeout": 60.0,
            "api_key": "config-key",
            "organization": "org-test",
        }
    ]


def test_global_registry_reports_missing_openai_optional_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing optional OpenAI integration fails with its declared installation route."""

    def unavailable(**kwargs: object) -> object:
        _ = kwargs
        raise ConfigurationError("langchain_openai.ChatOpenAI is unavailable")

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.langchain_openai_boundary.load_sdk_attribute",
        unavailable,
    )

    with pytest.raises(ModuleNotFoundError, match="models-openai"):
        model_registry.create_chat_model("openai/gpt-test", config=RouterConfig())


def test_global_registry_reports_missing_anthropic_optional_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing optional Anthropic integration fails with its declared installation route."""

    def unavailable(**kwargs: object) -> object:
        _ = kwargs
        raise ConfigurationError("langchain_anthropic.ChatAnthropic is unavailable")

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary.load_sdk_attribute",
        unavailable,
    )

    with pytest.raises(ModuleNotFoundError, match="models-anthropic"):
        model_registry.create_chat_model("anthropic/claude-test", config=RouterConfig())


class VertexTestCredential:
    """Minimal credential object accepted by the Vertex production boundary."""

    def refresh(self, request: object) -> None:
        _ = request


def test_global_registry_resolves_vertex_factory_with_configured_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The global registry passes validated Vertex config and credentials to ChatVertexAI."""
    credential = VertexTestCredential()
    refreshes: list[VertexTestCredential] = []
    calls: list[dict[str, object]] = []

    def load_credentials(path: str) -> VertexTestCredential:
        assert path == "/tmp/vertex.json"
        return credential

    def refresh_credentials(value: VertexTestCredential) -> None:
        refreshes.append(value)

    def build_chat_model(**kwargs: object) -> BaseChatModel:
        calls.append(dict(kwargs))
        return RegistryChatModel()

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_credentials_from_file",
        load_credentials,
    )
    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.refresh_credentials",
        refresh_credentials,
    )
    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_chat_vertex_ai",
        build_chat_model,
    )

    model = model_registry.create_chat_model(
        "vertex/gemini-test",
        config=RouterConfig(
            vertex=VertexConfig(
                project_id="project-test",
                location="europe-west4",
                credentials_path="/tmp/vertex.json",
            )
        ),
    )

    assert isinstance(model, BaseChatModel)
    assert refreshes == [credential]
    assert calls == [
        {
            "model_name": "gemini-test",
            "project": "project-test",
            "location": "europe-west4",
            "temperature": 0.2,
            "max_output_tokens": 1024,
            "streaming": True,
            "credentials": credential,
        }
    ]


def test_global_registry_rejects_vertex_without_required_config_or_adc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vertex fails closed before optional SDK loading when config or ADC is unavailable."""
    with pytest.raises(ConfigurationError, match="project_id"):
        model_registry.create_chat_model("vertex/gemini-test", config=RouterConfig())

    def no_adc() -> None:
        return None

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_adc_credentials",
        no_adc,
    )
    with pytest.raises(ConfigurationError, match="Application Default Credentials"):
        model_registry.create_chat_model(
            "vertex/gemini-test",
            config=RouterConfig(vertex=VertexConfig(project_id="project-test")),
        )


def test_global_registry_rejects_invalid_or_missing_vertex_optional_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vertex rejects a missing optional provider and an invalid returned object."""
    credential = VertexTestCredential()

    def load_credentials(path: str) -> VertexTestCredential:
        _ = path
        return credential

    def refresh_credentials(value: VertexTestCredential) -> None:
        _ = value

    def missing_provider(**kwargs: object) -> object:
        _ = kwargs
        raise ModuleNotFoundError("Vertex chat execution requires `contextunity.router[vertex]`.")

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_credentials_from_file",
        load_credentials,
    )
    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.refresh_credentials",
        refresh_credentials,
    )
    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_chat_vertex_ai",
        missing_provider,
    )
    config = RouterConfig(
        vertex=VertexConfig(project_id="project-test", credentials_path="/tmp/key")
    )
    with pytest.raises(ModuleNotFoundError, match=r"\[vertex\]"):
        model_registry.create_chat_model("vertex/gemini-test", config=config)

    def invalid_provider(**kwargs: object) -> object:
        _ = kwargs
        return "not-a-chat-model"

    monkeypatch.setattr(
        "contextunity.router.modules.models.llm.vertex_boundary.load_chat_vertex_ai",
        invalid_provider,
    )
    with pytest.raises(ConfigurationError, match="incompatible chat model"):
        model_registry.create_chat_model("vertex/gemini-test", config=config)


def test_registry_resolves_native_candidates_in_declared_order_without_duplicates(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    @registry.register_llm("primary", "model")
    class PrimaryProvider(RegistryProvider):
        response_text = "primary"

    @registry.register_llm("backup", "model")
    class BackupProvider(RegistryProvider):
        response_text = "backup"

    @registry.register_llm("last", "model")
    class LastProvider(RegistryProvider):
        response_text = "last"

    _ = PrimaryProvider, BackupProvider, LastProvider
    config_before = config.model_dump(mode="python")

    candidates = registry.resolve_llm_candidates(
        "primary/model",
        fallback_keys=["backup/model", "primary/model", "last/model", "backup/model"],
        config=config,
    )

    assert [candidate.candidate_id for candidate in candidates] == [
        "primary/model",
        "backup/model",
        "last/model",
    ]
    assert [candidate.model.model_key for candidate in candidates] == [
        "test/primary",
        "test/backup",
        "test/last",
    ]
    assert config.model_dump(mode="python") == config_before


def test_global_fallback_chain_excludes_frontier_models(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    """Automatic global fallback does not add frontier catalog models."""

    @registry.register_llm("test", "primary")
    class PrimaryProvider(RegistryProvider):
        response_text = "primary"

    @registry.register_llm("openai", "gpt-6-astra")
    class FrontierProvider(RegistryProvider):
        response_text = "frontier"

    @registry.register_llm("openai", "gpt-6-luna")
    class BalancedProvider(RegistryProvider):
        response_text = "balanced"

    _ = PrimaryProvider, FrontierProvider, BalancedProvider
    configured = config.model_copy(
        update={
            "openai": OpenAIConfig(api_key="test-key"),
            "models": config.models.model_copy(
                update={
                    "fallback_llms": ["openai/gpt-6-astra", "openai/gpt-6-luna"],
                    "allow_global_fallback": True,
                }
            ),
        }
    )

    candidates = registry.resolve_llm_candidates("test/primary", config=configured)

    assert [candidate.candidate_id for candidate in candidates] == [
        "test/primary",
        "openai/gpt-6-luna",
    ]

    builtin_registry = ModelRegistry()
    missing_openai_key = config.model_copy(
        update={
            "openai": OpenAIConfig(api_key=""),
            "models": config.models.model_copy(
                update={
                    "fallback_llms": ["local/qwen2.5"],
                    "allow_global_fallback": True,
                }
            ),
        }
    )
    candidates_without_managed_key = builtin_registry.resolve_llm_candidates(
        "openai/gpt-6-luna",
        config=missing_openai_key,
    )

    assert [candidate.candidate_id for candidate in candidates_without_managed_key] == [
        "local/qwen2.5"
    ]
    assert candidates_without_managed_key[0].model.model_key == "local/qwen2.5"

    caller_key_registry = ModelRegistry()
    caller_key_registry.register_llm("openai", "gpt-6-luna")(RegistryProvider)
    caller_key_registry.register_llm("local", "qwen2.5")(RegistryProvider)
    candidates_with_caller_key = caller_key_registry.resolve_llm_candidates(
        "openai/gpt-6-luna",
        fallback_keys=["local/qwen2.5"],
        config=missing_openai_key,
        api_key="caller-key",
    )

    assert [candidate.candidate_id for candidate in candidates_with_caller_key] == [
        "openai/gpt-6-luna",
        "local/qwen2.5",
    ]
    caller_key_model = candidates_with_caller_key[0].model
    assert isinstance(caller_key_model, RegistryProvider)
    assert caller_key_model.api_key == "caller-key"

    all_missing_registry = ModelRegistry()
    all_missing_registry.register_llm("openai", "unavailable")(RegistryProvider)
    all_missing_registry.register_llm("anthropic", "unavailable")(RegistryProvider)
    no_provider_credentials = RouterConfig(
        openai=OpenAIConfig(api_key=" "),
        anthropic=AnthropicConfig(api_key=""),
    )

    with pytest.raises(RouterRegistryError, match="No eligible LLM candidates"):
        all_missing_registry.resolve_llm_candidates(
            "openai/unavailable",
            fallback_keys=["anthropic/unavailable"],
            config=no_provider_credentials,
            api_key=" ",
        )


def test_global_fallback_chain_excludes_models_missing_catalog_tier(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    """Automatic global fallback skips candidates whose tier cannot be verified."""

    @registry.register_llm("test", "primary")
    class PrimaryProvider(RegistryProvider):
        response_text = "primary"

    @registry.register_llm("test", "uncataloged")
    class UncatalogedProvider(RegistryProvider):
        response_text = "uncataloged"

    @registry.register_llm("openai", "gpt-6-luna")
    class BalancedProvider(RegistryProvider):
        response_text = "balanced"

    _ = PrimaryProvider, UncatalogedProvider, BalancedProvider
    configured = config.model_copy(
        update={
            "openai": OpenAIConfig(api_key="test-key"),
            "models": config.models.model_copy(
                update={
                    "fallback_llms": ["test/uncataloged", "openai/gpt-6-luna"],
                    "allow_global_fallback": True,
                }
            ),
        }
    )

    candidates = registry.resolve_llm_candidates("test/primary", config=configured)

    assert [candidate.candidate_id for candidate in candidates] == [
        "test/primary",
        "openai/gpt-6-luna",
    ]


def test_explicit_fallback_candidate_can_use_frontier_model(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    """An explicitly supplied fallback candidate retains its declared authorization."""

    @registry.register_llm("test", "primary")
    class PrimaryProvider(RegistryProvider):
        response_text = "primary"

    @registry.register_llm("openai", "gpt-6-astra")
    class FrontierProvider(RegistryProvider):
        response_text = "frontier"

    _ = PrimaryProvider, FrontierProvider
    configured = config.model_copy(update={"openai": OpenAIConfig(api_key="test-key")})
    candidates = registry.resolve_llm_candidates(
        "test/primary",
        fallback_keys=["openai/gpt-6-astra"],
        config=configured,
    )

    assert [candidate.candidate_id for candidate in candidates] == [
        "test/primary",
        "openai/gpt-6-astra",
    ]


@pytest.mark.parametrize("model_key", ["jev/classifier", "openai/decisions", "subq/classifier"])
def test_native_classifier_registry_keys_are_catalog_classifiers_and_resolve_native_adapters(
    registry: ModelRegistry,
    model_key: str,
) -> None:
    config = RouterConfig(
        typesafe=TypeSafeConfig(api_key="typesafe-test"),
        openai=OpenAIConfig(api_key="openai-test"),
        subq=SubQConfig(api_key="subq-test"),
    )

    catalog_entry = get_model_price(model_key)
    candidates = registry.create_classification_candidates(model_key, config=config)

    assert catalog_entry is not None
    assert catalog_entry.model_type == "classifier"
    assert len(candidates) == 1
    assert isinstance(candidates[0], BaseClassifier)


def test_registry_resolution_fails_closed_before_constructing_an_unknown_primary_backup(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    backup_constructions: list[str] = []

    @registry.register_llm("backup", "model")
    class BackupProvider(RegistryProvider):
        response_text = "backup"

        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            super().__init__(config, **kwargs)
            backup_constructions.append("backup")

    _ = BackupProvider

    with pytest.raises(KeyError, match="unknown key 'missing/model'"):
        registry.resolve_llm_candidates(
            "missing/model", fallback_keys=["backup/model"], config=config
        )

    assert backup_constructions == []


@pytest.mark.asyncio
async def test_native_gateway_redacts_provider_error_text_from_safe_telemetry(
    registry: ModelRegistry, config: RouterConfig
) -> None:
    provider_secret = "provider-detail-must-not-reach-client"

    @registry.register_llm("primary", "failing")
    class FailingProvider(RegistryProvider):
        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            raise RuntimeError(provider_secret)

    _ = FailingProvider

    from .test_invocation_fallback_gateway import Capture, gateway

    candidates = registry.resolve_llm_candidates("primary/failing", config=config)
    observer = Capture()
    with pytest.raises(RuntimeError, match=provider_secret):
        await gateway(observer).generate_pool(
            candidates,
            ModelRequest(parts=[TextPart(text="request")]),
            context=ModelInvocationContext.platform_generation(),
            strategy="fallback",
        )

    assert len(observer.failed) == 1
    assert provider_secret not in repr(observer.failed[0])


def test_registry_resolves_explicit_and_configured_credentials_in_order(
    registry: ModelRegistry,
) -> None:
    environment_config = RouterConfig(openai=OpenAIConfig(api_key="environment-key"))
    observed_keys: list[str | None] = []

    @registry.register_llm("openai", "credentialed")
    class CredentialedProvider(RegistryProvider):
        response_text = "credentialed"

        def __init__(self, config: RouterConfig, **kwargs: object) -> None:
            super().__init__(config, **kwargs)
            observed_keys.append(self.api_key)

    _ = CredentialedProvider

    explicit = registry.create_llm(
        "openai/credentialed",
        config=environment_config,
        tenant_id="tenant-a",
        api_key="explicit-key",
    )
    configured = registry.create_llm(
        "openai/credentialed", config=environment_config, tenant_id="tenant-a"
    )

    _ = explicit, configured
    assert observed_keys == ["explicit-key", "environment-key"]


pytestmark = pytest.mark.ordinary
