"""Main Model Registry -- singleton that loads provider config and exposes the unified model resolution API."""

from __future__ import annotations

from threading import RLock
from typing import Callable, Protocol, TypeGuard

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from langchain_core.language_models.chat_models import BaseChatModel

from contextunity.router.core import RouterConfig, get_core_config
from contextunity.router.core.config.models import CliSubscriptionProvider, CliSubscriptionsSettings
from contextunity.router.core.context import get_current_access_token
from contextunity.router.core.exceptions import RouterRegistryError

from ..base import BaseClassifier, BaseEmbeddings, BaseLLM
from ..pool_executor import ModelPoolCandidate
from ..pricing import get_model_price
from .core import ModelKey, Registry
from .types import (
    BUILTIN_CHAT_MODELS,
    BUILTIN_CLASSIFIERS,
    BUILTIN_EMBEDDINGS,
    BUILTIN_LLMS,
)

logger = get_contextunit_logger(__name__)
_CLASSIFIER_CREDENTIAL_PROVIDERS: dict[str, str] = {
    "jev/classifier": "typesafe",
    "subq/classifier": "subq",
}
_CLI_FOR_API_PROVIDER: dict[str, CliSubscriptionProvider] = {
    "anthropic": "claude",
    "openai": "codex",
    "vertex": "gemini",
}


def _has_credentials(kwargs: dict[str, object]) -> bool:
    """Report caller credentials or a tenant Shield key bound to the active token."""
    token = get_current_access_token()
    bound = token is not None and any(
        p.startswith("shield:secrets:read:") and "/api_keys/" in p for p in token.permissions
    )
    return bound or bool(kwargs.get("api_key") or kwargs.get("shield_key_name"))


def _with_cli_candidates(
    keys: list[str], settings: CliSubscriptionsSettings, kwargs: dict[str, object]
) -> list[str]:
    """Place each enabled subscription CLI ahead of its API model, unless the call has its own credentials."""
    if not settings.enabled or _has_credentials(kwargs):
        return keys
    ordered: list[str] = []
    for key in keys:
        provider, _, name = key.partition("/")
        cli = _CLI_FOR_API_PROVIDER.get(provider)
        if cli in settings.providers and (provider != "vertex" or name.startswith("gemini")):
            ordered.append(f"{cli}-cli/{name}")
        ordered.append(key)
    return list(dict.fromkeys(ordered))


class _LLMProviderCtor(Protocol):
    def __call__(self, config: RouterConfig, /, **kwargs: object) -> BaseLLM: ...


class _EmbeddingsProviderCtor(Protocol):
    def __call__(self, config: RouterConfig, /, **kwargs: object) -> BaseEmbeddings: ...


class _ClassifierProviderCtor(Protocol):
    def __call__(self, config: RouterConfig, /, **kwargs: object) -> BaseClassifier: ...


class ChatModelProviderCtor(Protocol):
    """Construct a LangChain chat model from Router model configuration."""

    def __call__(self, config: RouterConfig, /, **kwargs: object) -> BaseChatModel: ...


def _is_chat_model_factory(value: object) -> TypeGuard[ChatModelProviderCtor]:
    return callable(value)


def _is_llm_provider_ctor(cls: type[BaseLLM]) -> TypeGuard[_LLMProviderCtor]:
    return callable(cls)


def _is_embeddings_provider_ctor(cls: type[BaseEmbeddings]) -> TypeGuard[_EmbeddingsProviderCtor]:
    return callable(cls)


def _is_classifier_provider_ctor(cls: type[BaseClassifier]) -> TypeGuard[_ClassifierProviderCtor]:
    return callable(cls)


def _require_chat_model(value: object, key: str) -> BaseChatModel:
    """Validate the runtime result of a public chat-model provider factory."""
    if not isinstance(value, BaseChatModel):
        raise RouterRegistryError(
            f"Chat model registry entry '{key}' did not return a BaseChatModel"
        )
    return value


class ModelRegistry:
    """Registry for AI models."""

    def __init__(self) -> None:
        """Create empty LLM and embeddings registries with lazy builtin import maps."""
        self._llms: Registry[BaseLLM] = Registry(
            name="llms", builtin_map=BUILTIN_LLMS, item_base=BaseLLM
        )
        self._embeddings: Registry[BaseEmbeddings] = Registry(
            name="embeddings", builtin_map=BUILTIN_EMBEDDINGS, item_base=BaseEmbeddings
        )
        self._classifiers: Registry[BaseClassifier] = Registry(
            name="classifiers", builtin_map=BUILTIN_CLASSIFIERS, item_base=BaseClassifier
        )
        self._chat_models: dict[str, ChatModelProviderCtor] = {}
        self._registry_lock = RLock()

    @staticmethod
    def _key(provider: str, name: str) -> str:
        return ModelKey(provider=provider, name=name).as_str()

    def register_llm(self, provider: str, name: str) -> Callable[[type[BaseLLM]], type[BaseLLM]]:
        """Decorator: register an LLM class under ``provider/name`` in the LLM registry."""
        key = self._key(provider, name)

        def decorator(entry: type[BaseLLM]) -> type[BaseLLM]:
            self._llms.register(key, entry)
            return entry

        return decorator

    def register_embeddings(
        self, provider: str, name: str
    ) -> Callable[[type[BaseEmbeddings]], type[BaseEmbeddings]]:
        """Decorator: register an embeddings class under ``provider/name`` in the embeddings registry."""
        key = self._key(provider, name)

        def decorator(entry: type[BaseEmbeddings]) -> type[BaseEmbeddings]:
            self._embeddings.register(key, entry)
            return entry

        return decorator

    def register_chat_model(
        self, provider: str, name: str
    ) -> Callable[[ChatModelProviderCtor], ChatModelProviderCtor]:
        """Register a typed LangChain chat-model factory for agent execution."""
        key = self._key(provider, name)

        def decorator(entry: ChatModelProviderCtor) -> ChatModelProviderCtor:
            with self._registry_lock:
                if key in self._chat_models:
                    raise RouterRegistryError(f"chat models: '{key}' already registered")
                self._chat_models[key] = entry
            return entry

        return decorator

    def _chat_model_factory(self, key: str) -> ChatModelProviderCtor:
        """Resolve an exact, wildcard, or lazily imported chat-model factory."""
        with self._registry_lock:
            factory = self._chat_models.get(key)
            if factory is not None:
                return factory
            provider, separator, _name = key.partition("/")
            if separator:
                wildcard = self._chat_models.get(f"{provider}/*")
                if wildcard is not None:
                    return wildcard
            builtin = self._builtin_chat_factory(key)
            if builtin is not None:
                return builtin
        raise RouterRegistryError(f"chat models: unknown key '{key}'")

    def _builtin_chat_factory(self, key: str) -> ChatModelProviderCtor | None:
        raw = BUILTIN_CHAT_MODELS.get(key)
        if raw is None and "/" in key:
            provider, _name = key.split("/", 1)
            raw = BUILTIN_CHAT_MODELS.get(f"{provider}/*")
        if raw is None:
            return None
        module_name, separator, attribute_name = raw.partition(":")
        if not separator or not module_name or not attribute_name:
            raise RouterRegistryError(f"chat models: invalid builtin factory '{raw}'")
        import importlib

        namespace: dict[str, object] = dict(vars(importlib.import_module(module_name)))
        factory = namespace.get(attribute_name)
        if not _is_chat_model_factory(factory):
            raise RouterRegistryError(f"chat models: builtin '{raw}' is not callable")
        self._chat_models[key] = factory
        return factory

    def get_llm(self, key: str | None = None, *, config: RouterConfig | None = None) -> BaseLLM:
        """Resolve and instantiate an LLM by ``provider/model`` key.

        Falls back to ``config.models.default_llm`` when *key* is ``None``.

        Raises:
            ValueError: If the key is not in ``provider/name`` format.
        """
        cfg = config or get_core_config()
        k = key or cfg.models.default_llm
        if "/" not in k:
            raise RouterRegistryError(
                "LLM key must be 'provider/name' (e.g. 'vertex/gemini-2.5-flash-lite')"
            )
        cls = self._llms.get(k)
        provider, name = k.split("/", 1)
        kwargs: dict[str, object] = {"model_name": name}
        if provider.endswith("-cli"):
            _ = self._provider_constructor_args(k, config=cfg, kwargs={})
        if not _is_llm_provider_ctor(cls):
            raise RouterRegistryError(f"LLM registry entry '{k}' is not callable")
        return cls(cfg, **kwargs)

    def create_llm(
        self, key: str, *, config: RouterConfig | None = None, **kwargs: object
    ) -> BaseLLM:
        """Instantiate an LLM by explicit key with explicit credential precedence.

        Caller API-key kwargs win. An exact Shield capability/path wins over
        Router provider config/env; without one, the provider config is used.

        Raises:
            ValueError: If the key is not in ``provider/name`` format.
        """
        cfg, provider_kwargs = self._provider_constructor_args(key, config=config, kwargs=kwargs)
        cls = self._llms.get(key)
        if not _is_llm_provider_ctor(cls):
            raise RouterRegistryError(f"LLM registry entry '{key}' is not callable")
        return cls(cfg, **provider_kwargs)

    def create_classifier(
        self, key: str, *, config: RouterConfig | None = None, **kwargs: object
    ) -> BaseClassifier:
        """Instantiate a native classifier with Router-resolved credentials."""
        cfg = config or get_core_config()
        normalized_key = key.strip()
        credential_provider = _CLASSIFIER_CREDENTIAL_PROVIDERS.get(normalized_key)
        cfg, provider_kwargs = self._provider_constructor_args(
            normalized_key,
            config=cfg,
            kwargs=kwargs,
            credential_provider=credential_provider,
        )
        provider_kwargs.pop("model_name", None)
        if normalized_key == "jev/classifier":
            provider_kwargs["model_name"] = cfg.typesafe.default_model
        elif normalized_key == "subq/classifier":
            provider_kwargs["model_name"] = cfg.subq.default_model
        cls = self._classifiers.get(normalized_key)
        if not _is_classifier_provider_ctor(cls):
            raise RouterRegistryError(
                f"Classifier registry entry '{normalized_key}' is not callable"
            )
        return cls(cfg, **provider_kwargs)

    def create_classification_candidates(
        self,
        key: str,
        *,
        config: RouterConfig | None = None,
        **kwargs: object,
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        """Resolve one configured native classifier or structured-output model candidate."""
        normalized_key = key.strip()
        if normalized_key in BUILTIN_CLASSIFIERS:
            return (self.create_classifier(normalized_key, config=config, **kwargs),)
        return (self.create_llm(normalized_key, config=config, **kwargs),)

    def has_managed_credentials_for_classification(
        self,
        key: str,
        *,
        config: RouterConfig | None = None,
    ) -> bool:
        """Report whether a built-in remote classifier has a configured C0 API key.

        Non-built-in candidates remain eligible because custom and local providers
        may authenticate without Router-managed provider credentials.
        """
        normalized_key = key.strip()
        if normalized_key not in BUILTIN_CLASSIFIERS:
            return True
        cfg = config or get_core_config()
        provider_name = _CLASSIFIER_CREDENTIAL_PROVIDERS.get(
            normalized_key,
            normalized_key.split("/", 1)[0],
        )
        provider_config = getattr(cfg, provider_name, None)
        api_key = getattr(provider_config, "api_key", "")
        return isinstance(api_key, str) and bool(api_key.strip())

    def create_chat_model(
        self, key: str, *, config: RouterConfig | None = None, **kwargs: object
    ) -> BaseChatModel:
        """Instantiate a registered LangChain chat model for tool-calling execution.

        This dedicated path preserves the ``BaseLLM`` registry contract for
        regular Router inference while giving graph agents a statically typed
        ``BaseChatModel`` that can bind LangChain tools.
        """
        cfg, provider_kwargs = self._provider_constructor_args(key, config=config, kwargs=kwargs)
        factory = self._chat_model_factory(key)
        return _require_chat_model(factory(cfg, **provider_kwargs), key)

    def _provider_constructor_args(
        self,
        key: str,
        *,
        config: RouterConfig | None,
        kwargs: dict[str, object],
        credential_provider: str | None = None,
    ) -> tuple[RouterConfig, dict[str, object]]:
        """Resolve shared model credentials and provider constructor arguments."""
        cfg = config or get_core_config()
        if "/" not in key:
            raise RouterRegistryError(
                "LLM key must be 'provider/name' (e.g. 'vertex/gemini-2.5-flash-lite')"
            )
        provider_kwargs = dict(kwargs)

        provider, name = key.split("/", 1)
        if provider.endswith("-cli"):
            # The CLI owns its own login, so no credential is resolved or forwarded.
            if _has_credentials(provider_kwargs):
                raise SecurityError(f"Model {key!r} does not accept project credentials")
            return cfg, {"model_name": provider_kwargs.get("model_name", name)}

        # Resolve credentials in an explicit order: caller API key, attenuated
        # Shield path capability, then provider C0 config/env.
        _tid = provider_kwargs.pop("tenant_id", None)
        tenant_id: str | None = str(_tid) if _tid else None
        _ = provider_kwargs.pop("project_id", None)
        shield_key_was_supplied = "shield_key_name" in provider_kwargs
        _skn = provider_kwargs.pop("shield_key_name", None)
        shield_key_name: str | None = str(_skn) if _skn else None

        if shield_key_name and not tenant_id and "api_key" not in provider_kwargs:
            raise SecurityError(
                f"Explicit Shield reference for model {key!r} requires a tenant context"
            )

        if tenant_id and "api_key" not in provider_kwargs:
            # Auto-infer shield_key_name from ContextToken capabilities
            # SecureNode capability stripping leaves exactly one allowed path if a node has a model_secret_ref.
            if not shield_key_name and not shield_key_was_supplied:
                try:
                    ctx_token = get_current_access_token()
                    if ctx_token:
                        prefix = f"shield:secrets:read:{tenant_id}/api_keys/"
                        allowed_paths = [
                            p[len(prefix) :] for p in ctx_token.permissions if p.startswith(prefix)
                        ]
                        if len(allowed_paths) == 1:
                            shield_key_name = allowed_paths[0]
                            logger.debug(
                                "Inferred single shield_key_name from token: %s", shield_key_name
                            )
                        elif key in allowed_paths:
                            shield_key_name = key
                except Exception as e:
                    logger.debug("Token inference failed for shield_key_name: %s", e)

            if shield_key_name:
                shield_path = f"{tenant_id}/api_keys/{shield_key_name}"
                shield_url = cfg.shield_url
                if not shield_url:
                    if getattr(cfg, "local_mode", False) and not shield_key_was_supplied:
                        provider_name = credential_provider or key.split("/", 1)[0]
                        provider_config = getattr(cfg, provider_name, None)
                        configured_api_key = getattr(provider_config, "api_key", "")
                        if isinstance(configured_api_key, str) and configured_api_key:
                            provider_kwargs["api_key"] = configured_api_key
                    if "api_key" not in provider_kwargs:
                        raise SecurityError(
                            f"Model {key!r} requires Shield secret {shield_path!r}, "
                            "but Router has no Shield endpoint"
                        )
                else:
                    from contextunity.router.service.shield_client import shield_get_secret

                    secret_val = shield_get_secret(shield_path, tenant_id=tenant_id)
                    if not secret_val:
                        raise SecurityError(f"Shield secret is missing: {shield_path}")
                    provider_kwargs["api_key"] = secret_val
            else:
                provider_name = credential_provider or key.split("/", 1)[0]
                provider_config = getattr(cfg, provider_name, None)
                configured_api_key = getattr(provider_config, "api_key", "")
                if isinstance(configured_api_key, str) and configured_api_key:
                    provider_kwargs["api_key"] = configured_api_key

        if "model_name" not in provider_kwargs:
            _provider, name = key.split("/", 1)
            provider_kwargs["model_name"] = name
        return cfg, provider_kwargs

    def get_embeddings(
        self, key: str | None = None, *, config: RouterConfig | None = None
    ) -> BaseEmbeddings:
        """Resolve and instantiate an embeddings model.

        Falls back to ``config.models.default_embeddings`` when *key* is ``None``.
        """
        cfg = config or get_core_config()
        k = key or cfg.models.default_embeddings
        cls = self._embeddings.get(k)
        if not _is_embeddings_provider_ctor(cls):
            raise RouterRegistryError(f"Embeddings registry entry '{k}' is not callable")
        return cls(cfg)

    def create_embeddings(
        self, key: str, *, config: RouterConfig | None = None, **kwargs: object
    ) -> BaseEmbeddings:
        """Instantiate an embeddings model by explicit key with optional provider kwargs."""
        cfg = config or get_core_config()
        k = key.strip()
        cls = self._embeddings.get(k)
        if not _is_embeddings_provider_ctor(cls):
            raise RouterRegistryError(f"Embeddings registry entry '{k}' is not callable")
        return cls(cfg, **kwargs)

    def resolve_llm_candidates(
        self,
        key: str | None = None,
        *,
        fallback_keys: list[str] | None = None,
        config: RouterConfig | None = None,
        **kwargs: object,
    ) -> tuple[ModelPoolCandidate, ...]:
        """Resolve ordered native LLM candidates for shared pool execution.

        Args:
            key: Primary model key (provider/name)
            fallback_keys: List of fallback model keys
            config: Configuration object
            **kwargs: Provider constructor arguments applied independently to each candidate.

        Returns:
            Ordered native model candidates with registry keys as identities.

        Raises:
            RouterRegistryError: If a candidate cannot be resolved or constructed.
        """
        cfg = config or get_core_config()
        primary_key = key or cfg.models.default_llm

        # Build candidate list: primary + fallbacks
        candidate_keys = [primary_key]
        if fallback_keys:
            candidate_keys.extend(fallback_keys)
        elif cfg.models.allow_global_fallback and cfg.models.fallback_llms:
            for fallback_key in cfg.models.fallback_llms:
                price_entry = get_model_price(fallback_key)
                if price_entry is not None and price_entry.tier != "frontier":
                    candidate_keys.append(fallback_key)

        # Remove duplicates while preserving order
        seen: set[str] = set()
        unique_keys: list[str] = []
        for k in candidate_keys:
            if k not in seen:
                seen.add(k)
                unique_keys.append(k)

        unique_keys = _with_cli_candidates(unique_keys, cfg.models.cli_subscriptions, kwargs)

        tenant_id = kwargs.get("tenant_id")
        if not tenant_id:
            from contextunity.router.cortex.tenant_resolution import resolve_token_tenant

            ctx_token = get_current_access_token()
            if ctx_token is not None:
                tenant_id = resolve_token_tenant(
                    ctx_token,
                    boundary="LLM candidate registry",
                )

        candidates: list[ModelPoolCandidate] = []
        for candidate_key in unique_keys:
            model_kwargs = dict(kwargs)
            if tenant_id:
                model_kwargs["tenant_id"] = tenant_id

            candidate_config, provider_kwargs = self._provider_constructor_args(
                candidate_key,
                config=cfg,
                kwargs=model_kwargs,
            )
            cls = self._llms.get(candidate_key)
            if not _is_llm_provider_ctor(cls):
                raise RouterRegistryError(f"LLM registry entry '{candidate_key}' is not callable")

            provider_name = candidate_key.split("/", 1)[0].replace("-", "_")
            provider_config = getattr(candidate_config, provider_name, None)
            configured_api_key = getattr(provider_config, "api_key", None)
            resolved_api_key = provider_kwargs.get("api_key")
            has_resolved_api_key = isinstance(resolved_api_key, str) and bool(
                resolved_api_key.strip()
            )
            caller_api_key_supplied = "api_key" in model_kwargs
            has_configured_api_key = isinstance(configured_api_key, str) and bool(
                configured_api_key.strip()
            )
            explicit_shield_reference = bool(model_kwargs.get("shield_key_name"))
            if (
                explicit_shield_reference
                and not caller_api_key_supplied
                and not has_resolved_api_key
            ):
                raise SecurityError(
                    f"Explicit Shield reference for model {candidate_key!r} could not be resolved"
                )
            api_key_argument_supplied = caller_api_key_supplied or "api_key" in provider_kwargs
            has_effective_api_key = (
                has_resolved_api_key if api_key_argument_supplied else has_configured_api_key
            )
            if isinstance(configured_api_key, str) and not has_effective_api_key:
                logger.debug(
                    "Skipping LLM candidate %s because no provider API key is configured",
                    candidate_key,
                )
                continue

            model = cls(candidate_config, **provider_kwargs)
            candidates.append(
                ModelPoolCandidate(
                    candidate_id=candidate_key,
                    model=model,
                )
            )
        if not candidates:
            raise RouterRegistryError("No eligible LLM candidates have usable provider credentials")
        logger.debug("Resolved native LLM pool candidates: %s", unique_keys)
        return tuple(candidates)


model_registry = ModelRegistry()
