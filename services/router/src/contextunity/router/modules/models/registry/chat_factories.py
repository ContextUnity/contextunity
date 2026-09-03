"""Built-in lazy LangChain chat-model factories for graph-agent execution."""

from __future__ import annotations

from contextunity.core.exceptions import ConfigurationError
from langchain_core.language_models.chat_models import BaseChatModel

from contextunity.router.core import RouterConfig

_API_KEY_ABSENT = object()


def _model_name(kwargs: dict[str, object]) -> str:
    """Extract the required provider model name from registry-normalized arguments."""
    raw = kwargs.pop("model_name", "")
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigurationError("Chat model factory requires a non-empty model_name")
    return raw.strip()


def _api_key(kwargs: dict[str, object], configured: str) -> str | None:
    """Prefer registry-resolved credentials and reject malformed explicit values."""
    raw = kwargs.pop("api_key", _API_KEY_ABSENT)
    if raw is _API_KEY_ABSENT:
        if configured and not configured.strip():
            raise ConfigurationError("Configured chat model api_key must not be whitespace-only")
        return configured or None
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigurationError(
            "Explicit chat model api_key must be a non-empty non-whitespace string"
        )
    return raw


def _require_chat_model(value: object, provider: str) -> BaseChatModel:
    """Reject an optional provider result that violates the LangChain chat contract."""
    if not isinstance(value, BaseChatModel):
        raise ConfigurationError(f"{provider} returned an incompatible chat model")
    return value


def create_openai_chat_model(config: RouterConfig, /, **kwargs: object) -> BaseChatModel:
    """Construct optional ``ChatOpenAI`` using Router configuration and resolved credentials."""
    from contextunity.router.modules.models.llm.langchain_openai_boundary import (
        load_chat_openai_factory,
    )

    values = dict(kwargs)
    client_kwargs: dict[str, object] = {
        "model": _model_name(values),
        "temperature": values.pop("temperature", config.llm.temperature),
        "timeout": values.pop("timeout", config.llm.timeout_sec),
    }
    api_key = _api_key(values, config.openai.api_key)
    if api_key is not None:
        client_kwargs["api_key"] = api_key
    if config.openai.organization:
        client_kwargs["organization"] = config.openai.organization
    return load_chat_openai_factory()(**client_kwargs)


def create_anthropic_chat_model(config: RouterConfig, /, **kwargs: object) -> BaseChatModel:
    """Construct ``ChatAnthropic`` using Router configuration and resolved credentials."""
    from contextunity.router.modules.models.llm.langchain_anthropic_boundary import (
        load_chat_anthropic_factory,
    )

    values = dict(kwargs)
    client_kwargs: dict[str, object] = {
        "model": _model_name(values),
        "temperature": values.pop("temperature", config.llm.temperature),
        "max_tokens": values.pop("max_output_tokens", config.llm.max_output_tokens),
        "timeout": values.pop("timeout", config.llm.timeout_sec),
    }
    api_key = _api_key(values, config.anthropic.api_key)
    if api_key is not None:
        client_kwargs["api_key"] = api_key
    return load_chat_anthropic_factory()(**client_kwargs)


def create_vertex_chat_model(config: RouterConfig, /, **kwargs: object) -> BaseChatModel:
    """Construct optional ``ChatVertexAI`` with the configured ADC credential path."""
    from contextunity.router.modules.models.llm.vertex_boundary import (
        load_adc_credentials,
        load_chat_vertex_ai,
        load_credentials_from_file,
        refresh_credentials,
    )

    project_id = config.vertex.project_id
    location = config.vertex.location
    if not project_id or not location:
        raise ConfigurationError(
            "Vertex chat execution requires vertex.project_id and vertex.location"
        )
    credentials = (
        load_credentials_from_file(config.vertex.credentials_path)
        if config.vertex.credentials_path
        else load_adc_credentials()
    )
    if credentials is None:
        raise ConfigurationError(
            "Vertex chat execution requires valid Application Default Credentials"
        )
    refresh_credentials(credentials)
    values = dict(kwargs)
    return _require_chat_model(
        load_chat_vertex_ai(
            model_name=_model_name(values),
            project=project_id,
            location=location,
            temperature=values.pop("temperature", config.llm.temperature),
            max_output_tokens=values.pop("max_output_tokens", config.llm.max_output_tokens),
            streaming=values.pop("streaming", True),
            credentials=credentials,
        ),
        "ChatVertexAI",
    )


__all__ = [
    "create_anthropic_chat_model",
    "create_openai_chat_model",
    "create_vertex_chat_model",
]
