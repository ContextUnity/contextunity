"""Typed lazy boundary for optional ``langchain_openai.ChatOpenAI``."""

from __future__ import annotations

from typing import Protocol

from contextunity.core.exceptions import ConfigurationError
from langchain_core.language_models.chat_models import BaseChatModel

from ..boundary_common import load_sdk_attribute


class _ChatOpenAIFactory(Protocol):
    def __call__(self, **kwargs: object) -> BaseChatModel: ...


def load_chat_openai_factory() -> _ChatOpenAIFactory:
    """Return a callable that constructs ``ChatOpenAI`` when installed."""
    try:
        factory_obj = load_sdk_attribute(
            module_names=("langchain_openai",),
            attribute_name="ChatOpenAI",
            error_message="langchain_openai.ChatOpenAI is unavailable",
        )
    except ConfigurationError as exc:
        raise ModuleNotFoundError(
            "OpenAI chat execution requires `contextunity.router[models-openai]`."
        ) from exc

    if not callable(factory_obj):
        raise ConfigurationError("langchain_openai.ChatOpenAI is unavailable")

    def construct(**kwargs: object) -> BaseChatModel:
        """Construct and validate the optional LangChain chat model."""
        model: object = factory_obj(**kwargs)
        if not isinstance(model, BaseChatModel):
            raise ConfigurationError("ChatOpenAI returned an incompatible instance")
        return model

    return construct


__all__ = ["load_chat_openai_factory"]
