"""Public SDK-boundary tests for supplementary model providers."""

from unittest.mock import patch

import pytest

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import (
    GroqConfig,
    HuggingFaceHubConfig,
    InceptionConfig,
)
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import ModelRequest, TextPart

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
    @pytest.mark.anyio
    async def test_groq_generate(self, config: RouterConfig) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="Groq response")
                    )
                ]
            )
        )
        with patch("openai.AsyncOpenAI", return_value=client):
            model = model_registry.create_llm("groq/llama-3.3-70b-versatile", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="Hello")]))

        assert response.text == "Groq response"
        assert response.raw_provider.provider == "groq"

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
