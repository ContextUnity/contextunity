"""Public SDK-boundary tests for supplementary model providers."""

from unittest.mock import AsyncMock, patch

import pytest

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import (
    GroqConfig,
    HuggingFaceHubConfig,
    InceptionConfig,
)
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    AudioPart,
    ModelRequest,
    ModelResponse,
    ProviderInfo,
    TextPart,
)

# isort: split
import models.provider_test_support as provider_test_support


@pytest.fixture
def config() -> RouterConfig:
    return RouterConfig(
        groq=GroqConfig(api_key="test-groq-key"),
        hf_hub=HuggingFaceHubConfig(api_key="test-hf-key"),
        inception=InceptionConfig(api_key="test-inception-key", reasoning_effort="medium"),
    )


class TestExtraProviders:
    @pytest.mark.parametrize(
        ("model_key", "provider"),
        [
            ("groq/llama-3.3-70b-versatile", "groq"),
            ("openai/gpt-6-luna", "openai"),
            ("openrouter/openai/gpt-5.6-luna", "openrouter"),
            ("inception/mercury-2", "inception"),
            ("runpod/test-model", "runpod"),
            ("local/test-model", "local"),
            ("local-vllm/test-model", "local-vllm"),
        ],
    )
    @pytest.mark.anyio
    async def test_groq_generate(self, config: RouterConfig, model_key: str, provider: str) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="Groq response")
                    )
                ]
            )
        )
        constructor_kwargs: dict[str, object] = {}

        def build_client(**kwargs: object) -> provider_test_support.RecordingOpenAIClient:
            constructor_kwargs.update(kwargs)
            return client

        with patch("openai.AsyncOpenAI", side_effect=build_client):
            model = model_registry.create_llm(model_key, config=config, api_key="tenant-key")

        response = await model.generate(ModelRequest(parts=[TextPart(text="Hello")]))

        assert response.text == "Groq response"
        assert response.raw_provider.provider == provider
        assert constructor_kwargs["api_key"] == "tenant-key"
        assert constructor_kwargs["max_retries"] == 0
        if provider in {"groq", "openai"}:
            asr_response = ModelResponse(
                text="transcribed audio",
                raw_provider=ProviderInfo(
                    provider="groq",
                    model_name="llama-3.3-70b-versatile",
                    model_key=model_key,
                ),
            )
            with patch(
                f"contextunity.router.modules.models.llm.{provider}.generate_asr_openai_compat",
                new_callable=AsyncMock,
                return_value=asr_response,
            ) as asr_call:
                await model.generate(
                    ModelRequest(parts=[AudioPart(mime="audio/wav", data_b64="YQ==")])
                )

            assert asr_call.await_args is not None
            assert asr_call.await_args.kwargs["api_key"] == "tenant-key"

    @pytest.mark.anyio
    async def test_hf_hub_generate_text(self, config: RouterConfig) -> None:
        client = provider_test_support.HFHubClientFake(text="HF Hub response")
        with patch(
            "contextunity.router.modules.models.llm.hf_hub.load_async_inference_client",
            return_value=client,
        ):
            model = model_registry.create_llm(
                "hf-hub/mistralai/Mistral-7B-Instruct-v0.2", config=config
            )

        response = await model.generate(ModelRequest(parts=[TextPart(text="Hello")]))

        assert response.text == "HF Hub response"
        assert response.raw_provider.provider == "hf-hub"

    @pytest.mark.anyio
    async def test_inception_generate(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="Mercury-2 response")
                    )
                ]
            )
        )
        with patch("openai.AsyncOpenAI", return_value=client):
            model = model_registry.create_llm("inception/mercury-2", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="Hello")]))

        assert response.text == "Mercury-2 response"
        assert response.raw_provider.provider == "inception"
        assert response.raw_provider.model_name == "mercury-2"


pytestmark = pytest.mark.ordinary
