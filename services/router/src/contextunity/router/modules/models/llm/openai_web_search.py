"""Responses API implementation isolated from the Chat Completions adapter."""

from __future__ import annotations

from collections.abc import Callable

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError

from ..boundary_common import await_call
from ..provider_usage import openai_provider_usage_details
from ..types import ModelRequest, ModelResponse, ProviderInfo, TextPart, UsageStats
from .openai_boundary import responses_output_text
from .openai_evidence import usage_counter

logger = get_contextunit_logger(__name__)


async def generate_openai_web_search(
    request: ModelRequest,
    *,
    client: object | None,
    model_name: str,
    provider_info: ProviderInfo,
    raise_typed_error: Callable[[Exception, ProviderInfo], None],
) -> ModelResponse:
    """Execute the explicitly opted-in Responses API web-search request."""
    input_text = request.system or ""
    for part in request.parts:
        if isinstance(part, TextPart):
            input_text += "\n" + part.text
    logger.debug("OpenAI Responses API request with web_search (model=%s)", model_name)
    try:
        if client is None:
            raise ConfigurationError("OpenAI client is not initialized")
        responses_api: object = getattr(client, "responses", None)
        if responses_api is None:
            raise ConfigurationError(
                "OpenAI client does not expose responses API", provider="openai"
            )
        create_responses = getattr(responses_api, "create", None)
        if not callable(create_responses):
            raise ConfigurationError("OpenAI responses API is unavailable", provider="openai")
        response = await await_call(
            create_responses,
            model=model_name,
            tools=[{"type": "web_search_preview"}],
            input=input_text,
        )
    except Exception as exc:
        raise_typed_error(exc, provider_info)
        raise
    usage = None
    usage_obj: object = getattr(response, "usage", None)
    if usage_obj is not None:
        input_tokens = usage_counter(usage_obj, "input_tokens")
        output_tokens = usage_counter(usage_obj, "output_tokens")
        total_tokens = usage_counter(usage_obj, "total_tokens")
        usage = UsageStats(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            provider_details=(
                openai_provider_usage_details(
                    usage=usage_obj, input_tokens=input_tokens, output_tokens=output_tokens
                )
                if input_tokens is not None and output_tokens is not None
                else None
            ),
        )
    return ModelResponse(
        text=responses_output_text(response),
        usage=usage,
        raw_provider=provider_info,
    )
