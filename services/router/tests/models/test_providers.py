"""Public provider seams backed by typed SDK-boundary fakes."""

import os
from unittest.mock import patch

import httpx2 as sdk_httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import ClassificationRequest

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import OpenAIConfig
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    ModelInvocationGateway,
)
from contextunity.router.modules.models.llm.types import (
    OpenAIProviderConfig,
    ReasoningEffort,
    parse_reasoning_effort,
)
from contextunity.router.modules.models.registry import model_registry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelAuthenticationError,
    ModelCapability,
    ModelCapabilityError,
    ModelError,
    ModelRateLimitError,
    ModelRequest,
    TextDeltaEvent,
    TextPart,
    UsageStats,
)
from contextunity.router.toon_evaluation import (
    TOON_EVAL_RESPONSE_MODEL,
    ToonCandidateAdapter,
    evaluate_authorized_result,
    record_provider_outcome,
)

# isort: split
import models.provider_test_support as provider_test_support


@pytest.mark.anyio
async def test_anthropic_uses_typed_visible_text_and_excludes_reasoning_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    constructor_kwargs: dict[str, object] = {}

    def factory(**kwargs: object) -> provider_test_support.AnthropicClientFake:
        constructor_kwargs.update(kwargs)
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
    assert constructor_kwargs["max_retries"] == 0

    rejected_kwargs: list[dict[str, object]] = []

    def reject_api_key(**kwargs: object) -> provider_test_support.AnthropicClientFake:
        rejected_kwargs.append(dict(kwargs))
        raise TypeError("unsupported api_key")

    with patch(
        "contextunity.router.modules.models.llm.langchain_anthropic_boundary."
        "load_chat_anthropic_factory",
        return_value=reject_api_key,
    ):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        with pytest.raises(TypeError, match="unsupported api_key"):
            model_registry.create_llm(
                "anthropic/claude-sonnet-4.5",
                config=RouterConfig(),
                api_key="anthropic-tenant-key",
            )

    assert len(rejected_kwargs) == 1
    assert rejected_kwargs[0]["api_key"] == "anthropic-tenant-key"
    assert rejected_kwargs[0]["max_retries"] == 0
    assert "ANTHROPIC_API_KEY" not in os.environ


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
    _EXTENDED_REASONING_EFFORTS: tuple[ReasoningEffort, ...] = ("xhigh", "max")

    @pytest.mark.parametrize("effort", _EXTENDED_REASONING_EFFORTS)
    def test_openai_provider_config_and_parser_preserve_extended_reasoning_effort(
        self, effort: ReasoningEffort
    ) -> None:
        """Manifest-derived provider config retains every Luna-supported effort."""
        assert parse_reasoning_effort(effort) == effort
        assert OpenAIProviderConfig(reasoning_effort=effort).reasoning_effort == effort

    def test_luna_usage_uses_the_pinned_price_table(self) -> None:
        from contextunity.router.modules.models.pricing import get_default_model

        default_model = get_default_model(model_type="llm", tier="balanced")
        assert default_model == "openai/gpt-6-luna"
        usage = UsageStats(input_tokens=1_000_000, output_tokens=1_000_000).estimate_cost(
            "gpt-6-luna"
        )

        assert usage.input_cost == 0.20
        assert usage.output_cost == 0.75
        assert usage.total_cost == 0.95

    def test_direct_provider_fallbacks_resolve_to_luna(self, config: RouterConfig) -> None:
        """Constructor fallbacks use the same first-party Luna baseline as Router config."""
        del config
        from contextunity.router.modules.models.llm.openai import DEFAULT_OPENAI_MODEL_NAME
        from contextunity.router.modules.models.llm.openrouter import DEFAULT_OPENROUTER_MODEL_NAME
        from contextunity.router.modules.models.llm.rlm import DEFAULT_RLM_MODEL_NAME

        assert DEFAULT_OPENAI_MODEL_NAME == "gpt-6-luna"
        assert DEFAULT_OPENROUTER_MODEL_NAME == "openai/gpt-5.6-luna"
        assert DEFAULT_RLM_MODEL_NAME == "gpt-5.6-luna"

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

        await model.generate(ModelRequest(parts=[TextPart(text="test")], temperature=0))

        assert "max_tokens" not in client.completions.calls[-1]
        assert "temperature" not in client.completions.calls[-1]

    @pytest.mark.anyio
    async def test_luna_omits_absent_reasoning_effort_and_temperature_for_unary_and_stream(
        self, config: RouterConfig
    ) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model="gpt-5.6-luna",
            ),
            stream_chunks=(provider_test_support.OpenAIStreamChunk(delta="stream"),),
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.6-luna", config=config)

        await model.generate(ModelRequest(parts=[TextPart(text="unary")], temperature=0))
        _ = [
            event
            async for event in model.stream(
                ModelRequest(parts=[TextPart(text="stream")], temperature=0)
            )
        ]

        assert len(client.completions.calls) == 2
        for call in client.completions.calls:
            assert call["model"] == "gpt-5.6-luna"
            assert "reasoning_effort" not in call
            assert "temperature" not in call

    @pytest.mark.anyio
    @pytest.mark.parametrize("effort", ("none", "xhigh", "max"))
    async def test_luna_preserves_explicit_reasoning_effort_without_temperature_for_unary_and_stream(
        self, config: RouterConfig, effort: ReasoningEffort
    ) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model="gpt-5.6-luna",
            ),
            stream_chunks=(provider_test_support.OpenAIStreamChunk(delta="stream"),),
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.6-luna", config=config)

        request = ModelRequest(
            parts=[TextPart(text="test")],
            temperature=0,
            provider_config={"reasoning_effort": effort},
        )
        await model.generate(request)
        _ = [event async for event in model.stream(request)]

        assert len(client.completions.calls) == 2
        for call in client.completions.calls:
            assert call["reasoning_effort"] == effort
            assert "temperature" not in call

    @pytest.mark.anyio
    async def test_gpt54_no_reasoning_preserves_temperature_and_response_identity(
        self, config: RouterConfig
    ) -> None:
        """The feasibility snapshot forwards its admitted Chat Completions parameters."""
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model="gpt-5.4-mini-2026-03-17",
                usage=provider_test_support.OpenAIUsage(
                    prompt_tokens=17, completion_tokens=3, total_tokens=20
                ),
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.4-mini-2026-03-17", config=config)

        response = await model.generate(
            ModelRequest(
                parts=[TextPart(text="test")],
                temperature=0,
                provider_config={"reasoning_effort": "none"},
            )
        )

        call = client.completions.calls[-1]
        assert call["model"] == "gpt-5.4-mini-2026-03-17"
        assert call["reasoning_effort"] == "none"
        assert call["temperature"] == 0
        assert response.raw_provider.provider == "openai"
        assert response.raw_provider.model_name == "gpt-5.4-mini-2026-03-17"
        assert response.raw_provider.model_key == "openai/gpt-5.4-mini-2026-03-17"
        assert response.raw_provider.response_model == "gpt-5.4-mini-2026-03-17"
        assert response.usage is not None
        assert response.usage.input_tokens == 17

    @pytest.mark.anyio
    @pytest.mark.parametrize("prompt_tokens", [None, True, "17", -1])
    async def test_openai_invalid_prompt_tokens_are_not_synthesized_as_evidence(
        self, config: RouterConfig, prompt_tokens: object | None
    ) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model="  ",
                usage=provider_test_support.OpenAIUsage(
                    prompt_tokens=prompt_tokens, completion_tokens=2, total_tokens=2
                ),
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.4-mini-2026-03-17", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="test")]))

        assert response.raw_provider.model_name == "gpt-5.4-mini-2026-03-17"
        assert response.raw_provider.response_model is None
        assert response.usage is not None
        assert response.usage.input_tokens is None

    @pytest.mark.anyio
    async def test_api_response_model_is_distinct_evidence_from_requested_identity(
        self, config: RouterConfig
    ) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model="gpt-5.6-luna-other-snapshot",
                usage=provider_test_support.OpenAIUsage(
                    prompt_tokens=17, completion_tokens=3, total_tokens=20
                ),
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.6-luna", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="test")]))
        receipt = evaluate_authorized_result(
            scenario_id="search-01",
            tool_name="brain_search",
            shape="search",
            result={"id": "cell-1"},
            adapter=ToonCandidateAdapter(
                encode=lambda _: "official", decode=lambda _: {"id": "cell-1"}
            ),
        )
        outcome = record_provider_outcome(
            receipt.toon_receipt,
            response_model=response.raw_provider.response_model,
            input_tokens=response.usage.input_tokens if response.usage is not None else None,
            answer_correct=True,
        )

        assert response.raw_provider.model_name == "gpt-5.6-luna"
        assert response.raw_provider.model_key == "openai/gpt-5.6-luna"
        assert response.raw_provider.response_model == "gpt-5.6-luna-other-snapshot"
        assert response.raw_provider.response_model != TOON_EVAL_RESPONSE_MODEL
        assert outcome.answer_result == "unavailable"
        assert outcome.fallback_reason == "model_mismatch"

    @pytest.mark.anyio
    async def test_missing_prompt_tokens_do_not_become_feasibility_usage(
        self, config: RouterConfig
    ) -> None:
        client = provider_test_support.RecordingOpenAIClient(
            provider_test_support.OpenAIChatCompletion(
                choices=[
                    provider_test_support.OpenAIChoice(
                        message=provider_test_support.OpenAIMessage(content="ok")
                    )
                ],
                model=TOON_EVAL_RESPONSE_MODEL,
                usage=provider_test_support.OpenAIUsageWithoutPromptTokens(
                    completion_tokens=3, total_tokens=3
                ),
            )
        )
        with patch(
            "contextunity.router.modules.models.llm.openai.load_async_openai_client",
            return_value=client,
        ):
            model = model_registry.create_llm("openai/gpt-5.6-luna", config=config)

        response = await model.generate(ModelRequest(parts=[TextPart(text="test")]))
        receipt = evaluate_authorized_result(
            scenario_id="search-02",
            tool_name="brain_search",
            shape="search",
            result={"id": "cell-1"},
            adapter=ToonCandidateAdapter(
                encode=lambda _: "official", decode=lambda _: {"id": "cell-1"}
            ),
        )
        outcome = record_provider_outcome(
            receipt.toon_receipt,
            response_model=response.raw_provider.response_model,
            input_tokens=response.usage.input_tokens if response.usage is not None else None,
            answer_correct=True,
        )

        assert response.usage is not None
        assert response.usage.input_tokens is None
        assert outcome.answer_result == "unavailable"
        assert outcome.fallback_reason == "invalid_provider_usage"

    @pytest.mark.anyio
    @pytest.mark.parametrize(
        ("status_code", "expected_error", "expected_retryable"),
        [
            (400, ModelError, False),
            (401, ModelAuthenticationError, False),
            (403, ModelAuthenticationError, False),
            (429, ModelRateLimitError, True),
            (503, ModelError, True),
        ],
    )
    async def test_single_attempt_policy_prevents_retryable_openai_sdk_retry(
        self,
        config: RouterConfig,
        status_code: int,
        expected_error: type[Exception],
        expected_retryable: bool,
    ) -> None:
        from openai import AsyncOpenAI as SDKAsyncOpenAI

        requests: list[sdk_httpx.Request] = []
        sdk_kwargs: dict[str, object] = {}
        sdk_clients: list[SDKAsyncOpenAI] = []

        def respond(request: sdk_httpx.Request) -> sdk_httpx.Response:
            requests.append(request)
            return sdk_httpx.Response(
                status_code,
                request=request,
                json={"error": {"message": "injected provider failure", "type": "error"}},
            )

        def build_sdk_client(
            *,
            api_key: str | None = None,
            organization: str | None = None,
            base_url: str | None = None,
            max_retries: int = 2,
        ) -> SDKAsyncOpenAI:
            sdk_kwargs["max_retries"] = max_retries
            client = SDKAsyncOpenAI(
                api_key=api_key or "test-openai-key",
                organization=organization,
                base_url=base_url,
                max_retries=max_retries,
                http_client=sdk_httpx.AsyncClient(transport=sdk_httpx.MockTransport(respond)),
            )
            sdk_clients.append(client)
            return client

        runtime_config = config.model_copy(
            update={"openai": OpenAIConfig(api_key="test-openai-key")}
        )
        with patch("openai.AsyncOpenAI", side_effect=build_sdk_client):
            model = model_registry.create_llm(
                "openai/gpt-5.4-mini-2026-03-17", config=runtime_config
            )

        policy = RetryPolicy(
            max_attempts=1,
            backoff="none",
            retry_on=["rate_limit", "network"],
        )
        with pytest.raises(expected_error) as caught:
            await model.generate(ModelRequest(parts=[TextPart(text="test")]), retry_policy=policy)

        assert type(caught.value) is expected_error
        assert model.is_retryable(caught.value, policy) is expected_retryable
        assert sdk_kwargs["max_retries"] == 0
        assert len(requests) == 1
        for sdk_client in sdk_clients:
            await sdk_client.close()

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
    async def test_gpt_56_luna_declares_and_uses_json_object_fallback(
        self, config: RouterConfig
    ) -> None:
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
            model = model_registry.create_llm("openai/gpt-5.6-luna", config=config)

        assert model.model_key == "openai/gpt-5.6-luna"
        assert ModelCapability.STRUCTURED_OUTPUT in model.model_capabilities
        await model.generate(
            ModelRequest(
                parts=[TextPart(text='Return {"ok": true}.')],
                response_format="json_object",
            )
        )
        assert client.completions.calls[-1]["model"] == "gpt-5.6-luna"
        assert client.completions.calls[-1]["response_format"] == {"type": "json_object"}

    @pytest.mark.anyio
    async def test_unsupported_openai_model_is_rejected_by_native_classifier_gateway(
        self, config: RouterConfig
    ) -> None:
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
            model = model_registry.create_llm("openai/gpt-5-mini", config=config)

        assert ModelCapability.STRUCTURED_OUTPUT not in model.model_capabilities
        request = ClassificationRequest.model_validate(
            {"subject": "item", "options": [{"option_id": "a", "description": "item"}]}
        )
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()), None
        )
        with pytest.raises(
            ModelCapabilityError, match="No candidate model supports classification"
        ):
            await gateway.classify(
                request,
                [model],
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )
        assert client.completions.calls == []

    @pytest.mark.anyio
    async def test_gpt_56_luna_web_search_is_rejected_by_native_classifier_gateway(
        self, config: RouterConfig
    ) -> None:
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
            model = model_registry.create_llm(
                "openai/gpt-5.6-luna", config=config, enable_web_search=True
            )

        assert ModelCapability.STRUCTURED_OUTPUT not in model.model_capabilities
        request = ClassificationRequest.model_validate(
            {"subject": "item", "options": [{"option_id": "a", "description": "item"}]}
        )
        gateway = ModelInvocationGateway(
            AgenticGuidancePolicy(default_agentic_guidance_release()), None
        )
        with pytest.raises(
            ModelCapabilityError, match="No candidate model supports classification"
        ):
            await gateway.classify(
                request,
                [model],
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )
        assert client.completions.calls == []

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
