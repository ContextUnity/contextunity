"""Public provider seams backed by typed SDK-boundary fakes."""

from unittest.mock import patch

import pytest

from contextunity.router.core import RouterConfig
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    TextDeltaEvent,
    TextPart,
)

# isort: split
import models.provider_test_support as provider_test_support


@pytest.mark.anyio
async def test_anthropic_uses_typed_visible_text_and_excludes_reasoning_blocks() -> None:
    from langchain_core.messages import AIMessage

    client = provider_test_support.AnthropicClientFake(
        response=AIMessage(
            content=[
                {"type": "thinking", "thinking": "hidden-provider-reasoning"},
                {"type": "text", "text": "visible response"},
                {"type": "tool_use", "id": "tool-1", "name": "lookup", "input": {}},
            ]
        )
    )

    def factory(**kwargs: object) -> provider_test_support.AnthropicClientFake:
        del kwargs
        return client

    with patch(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary."
        "load_chat_anthropic_factory",
        return_value=factory,
    ):
        model = model_registry.create_llm("anthropic/claude-sonnet-4.5", config=RouterConfig())

    response = await model.generate(ModelRequest(parts=[TextPart(text="test")]))

    assert response.text == "visible response"
    assert "hidden-provider-reasoning" not in response.text


@pytest.mark.anyio
async def test_anthropic_stream_uses_typed_visible_text_blocks() -> None:
    from langchain_core.messages import AIMessage, AIMessageChunk

    client = provider_test_support.AnthropicClientFake(
        response=AIMessage(content="unused"),
        stream_chunks=(
            AIMessageChunk(
                content=[
                    {"type": "thinking", "thinking": "hidden-stream-reasoning"},
                    {"type": "text", "text": "visible "},
                    {"type": "tool_use", "id": "tool-1", "name": "lookup", "input": {}},
                ]
            ),
            AIMessageChunk(content="response"),
        ),
    )

    def factory(**kwargs: object) -> provider_test_support.AnthropicClientFake:
        del kwargs
        return client

    with patch(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary."
        "load_chat_anthropic_factory",
        return_value=factory,
    ):
        model = model_registry.create_llm("anthropic/claude-sonnet-4.5", config=RouterConfig())

    events = [event async for event in model.stream(ModelRequest(parts=[TextPart(text="test")]))]

    deltas = [event.delta for event in events if isinstance(event, TextDeltaEvent)]
    final = next(event for event in reversed(events) if isinstance(event, FinalTextEvent))
    assert deltas == ["visible ", "response"]
    assert final.text == "visible response"
    assert "hidden-stream-reasoning" not in final.text


@pytest.fixture
def config() -> RouterConfig:
    return RouterConfig()


class TestOpenAILLM:
    @pytest.mark.anyio
    async def test_generate(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="OpenAI response")
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.1", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="test")]))

        assert response.text == "OpenAI response"

    @pytest.mark.anyio
    async def test_gpt5_omits_null_max_tokens(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5-mini", config=config)

        await model.generate(ModelRequest(parts=[TextPart(text="test")]))

        assert "max_tokens" not in client.completions.calls[-1]

    @pytest.mark.anyio
    async def test_json_object_from_model_request(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content='{"ok": true}')
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5-mini", config=config)

        await model.generate(
            ModelRequest(
                parts=[TextPart(text='Return {"status":"ok"} as json')],
                response_format="json_object",
            )
        )

        assert client.completions.calls[-1]["response_format"] == {"type": "json_object"}

    @pytest.mark.anyio
    async def test_json_object_from_provider_config(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content='{"ok": true}')
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-4o-mini", config=config)

        await model.generate(
            ModelRequest(
                parts=[TextPart(text='Return {"status":"ok"} as json')],
                provider_config={"response_format": "json_object"},
            )
        )

        assert client.completions.calls[-1]["response_format"] == {"type": "json_object"}

    @pytest.mark.anyio
    async def test_generation_params_from_model_request(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-4o-mini", config=config)

        await model.generate(
            ModelRequest(
                parts=[TextPart(text="test")],
                temperature=0.1,
                max_output_tokens=256,
            )
        )

        assert client.completions.calls[-1]["temperature"] == 0.1
        assert client.completions.calls[-1]["max_tokens"] == 256

    @pytest.mark.anyio
    async def test_stream(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="unused")
                    )
                ]
            ),
            stream_chunks=(provider_test_support.OpenAIStreamChunk(delta="chunk"),),
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.1", config=config)

        events = [
            event async for event in model.stream(ModelRequest(parts=[TextPart(text="test")]))
        ]

        final = next(event for event in reversed(events) if isinstance(event, FinalTextEvent))
        assert final.text == "chunk"


class TestHuggingFaceLLM:
    @pytest.mark.anyio
    async def test_sync_generation_requires_transformers(self, config: RouterConfig) -> None:
        model = model_registry.create_llm("hf/distilgpt2", config=config)

        with patch(
            "contextunity.router.modules.models.llm.huggingface.load_transformers_pipeline",
            side_effect=RuntimeError("Load failed"),
        ):
            with pytest.raises(RuntimeError, match="Load failed"):
                await model.generate(ModelRequest(parts=[TextPart(text="test")]))

    def test_token_count_fallback(self, config: RouterConfig) -> None:
        model = model_registry.create_llm("hf/distilgpt2", config=config)

        with patch(
            "contextunity.router.modules.models.llm.huggingface.load_transformers_pipeline",
            side_effect=RuntimeError("No transformers"),
        ):
            assert model.get_token_count("hello world test") == 3


class TestProviderCapabilities:
    def test_openai_capabilities_by_model(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="unused")
                    )
                ]
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.1", config=config)

        assert model.capabilities.supports_text is True
        assert model.capabilities.supports_image is True


pytestmark = pytest.mark.ordinary
