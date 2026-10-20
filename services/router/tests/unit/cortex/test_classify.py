"""Platform-tool tests for graph-scoped typed classification."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError, SecurityError
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
)
from contextunity.core.tokens import TokenBuilder
from contextunity.core.types import JsonDict, JsonValue, is_json_dict
from pydantic import ValidationError

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import OpenAIConfig, SubQConfig, TypeSafeConfig
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
from contextunity.router.cortex.compiler.platform_tools import classify
from contextunity.router.cortex.compiler.platform_tools.classify import (
    ClassifyConfig,
    register_classify_tool,
)
from contextunity.router.cortex.compiler.types import CompilerNodeSpec, ProjectManifest
from contextunity.router.cortex.router_censor import GraphRunControlPolicy
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime
from contextunity.router.cortex.types import GraphState, NodeFunc, require_graph_state
from contextunity.router.modules.models.base import BaseClassifier, BaseLLM
from contextunity.router.modules.models.budget import BudgetManager
from contextunity.router.modules.models.classifier import subq as subq_classifier_module
from contextunity.router.modules.models.llm import jevai
from contextunity.router.modules.models.llm import openai as openai_llm
from contextunity.router.modules.models.pool_executor import (
    ModelPoolCandidate,
    ModelPoolExecutor,
)
from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.modules.models.types import (
    ModelAuthenticationError,
    ModelBudgetExceededError,
    ModelError,
    ModelExhaustedError,
    ModelPoolStrategy,
    ModelRequest,
    ModelResponseFormatError,
)
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder

# isort: split
import models.provider_test_support as provider_test_support

pytestmark = pytest.mark.unit

_HTTPX_ASYNC_CLIENT = httpx.AsyncClient


def _request() -> ClassificationRequest:
    return ClassificationRequest.model_validate(
        {
            "subject": "Outdoor stove, brand Acme, coyote, size small",
            "options": [
                {"option_id": "sku-1", "description": "Acme stove, red, small"},
                {"option_id": "sku-2", "description": "Acme stove, coyote, small"},
            ],
        }
    )


def _state(
    request: ClassificationRequest,
    *,
    permissions: list[str] | None = None,
    router_manifest: dict[str, object] | None = None,
    graph_config: JsonDict | None = None,
) -> GraphState:
    token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["router:execute"] if permissions is None else permissions,
        ttl_s=3600,
        allowed_tenants=["tenant-a"],
    )
    graph_entry: dict[str, object] = {
        "allowed_tenants": ["tenant-a"],
        "nodes": [{"name": "classify", "type": "tool"}],
    }
    if graph_config is not None:
        graph_entry["config"] = graph_config
    project_config: dict[str, object] = {
        "project_id": "commerce",
        "allowed_tenants": ["tenant-a"],
        "registration_hash": "a" * 64,
        "graph": {"commerce_matcher": graph_entry},
    }
    if router_manifest is not None:
        project_config["router"] = router_manifest
    return require_graph_state(
        {
            "__token__": token,
            "metadata": {
                "graph_name": "tenant-a:commerce_matcher",
                "project_config": project_config,
            },
            "dynamic": {"classification_request": request.model_dump(mode="json")},
        }
    )


def _registered_executor(
    *,
    model_key: str = "jev/classifier",
    instructions: str = "Choose the same item or no match.",
) -> tuple[PlatformToolRegistry, ClassifyConfig]:
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    validated = registry.validate_config(
        "classify",
        {
            "instructions": instructions,
            "model": model_key,
            "input_key": "classification_request",
            "output_key": "classification_result",
        },
    )
    assert isinstance(validated, ClassifyConfig)
    return registry, validated


def _compiled_classify_node(
    registry: PlatformToolRegistry,
    config: ClassifyConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> NodeFunc:
    from contextunity.router.cortex.compiler.node_executors import platform as platform_executor

    monkeypatch.setattr(platform_executor, "_get_platform_registry", lambda: registry)
    node_spec: CompilerNodeSpec = {
        "name": "classify",
        "type": "tool",
        "tool_binding": "platform:classify",
        "tool_name": "classify",
        "config": {
            "tool_config": config.model_dump(mode="json"),
            "output_mode": "direct",
        },
    }
    return make_platform_node(node_spec, ProjectManifest())


def test_classify_config_accepts_optional_bounded_instructions_and_rejects_profiles() -> None:
    config_without_inline_instructions = ClassifyConfig.model_validate({})
    assert config_without_inline_instructions.instructions is None
    valid = ClassifyConfig.model_validate({"instructions": "Choose the matching option."})
    assert valid.instructions == "Choose the matching option."
    assert valid.input_key == "classification_request"
    assert valid.output_key == "classification_result"
    capacity_config = ClassifyConfig.model_validate(
        {"instructions": "Choose the matching option.", "max_choice_criteria": 255}
    )
    assert capacity_config.max_choice_criteria == 255

    for invalid in (
        {"instructions": ""},
        {"instructions": "  \t\n"},
        {"instructions": "x" * 2049},
        {"instructions": "Choose an option.", "profile_id": "commerce_matcher"},
        {"instructions": "Choose an option.", "max_choice_criteria": 0},
        {"instructions": "Choose an option.", "max_choice_criteria": True},
        {"pool": "  \t"},
    ):
        with pytest.raises(ValidationError):
            ClassifyConfig.model_validate(invalid)


@pytest.mark.parametrize(
    "model_key",
    ["", "  \t", "openai/", "openai/  ", "provider"],
    ids=["empty", "whitespace", "missing-model-name", "blank-model-name", "unqualified"],
)
def test_classify_config_rejects_blank_or_malformed_explicit_model_keys(model_key: str) -> None:
    with pytest.raises(ValidationError):
        ClassifyConfig.model_validate(
            {"instructions": "Choose the matching option.", "model": model_key}
        )


def test_classify_config_accepts_unlisted_provider_qualified_model_references() -> None:
    config = ClassifyConfig.model_validate(
        {"instructions": "Choose the matching option.", "model": "future-provider/model-v2"}
    )

    assert config.model == "future-provider/model-v2"


@pytest.mark.anyio
async def test_classify_rejects_missing_prompt_sources_before_provider_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503, request=request)

    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(respond),
        max_cost_micros=100_000_000,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config("classify", {})
    assert isinstance(config, ClassifyConfig)
    node = _compiled_classify_node(registry, config, monkeypatch)

    with pytest.raises(
        ConfigurationError,
        match="No instructions or prompt provided for tool invocation",
    ):
        await node(_state(_request()), {})

    assert provider_http_calls == []


@pytest.mark.parametrize(
    "tool_config",
    [
        pytest.param(
            {"instructions": "  \t", "model": get_default_model()},
            id="blank-node-instructions",
        ),
        pytest.param(
            {"instructions": "Choose the matching option.", "model": " "},
            id="blank-explicit-model",
        ),
        pytest.param(
            {"instructions": "Choose the matching option.", "model": "openai/"},
            id="malformed-qualified-model",
        ),
    ],
)
@pytest.mark.anyio
async def test_compiled_classify_rejects_invalid_config_before_provider_io(
    monkeypatch: pytest.MonkeyPatch,
    tool_config: dict[str, object],
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503)

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    openai_client = _mock_openai_chat(monkeypatch)
    node_spec: CompilerNodeSpec = {
        "name": "classify",
        "type": "tool",
        "tool_binding": "platform:classify",
        "tool_name": "classify",
        "config": {"tool_config": tool_config, "output_mode": "direct"},
    }

    with pytest.raises(ConfigurationError, match="tool config is invalid"):
        node = make_platform_node(node_spec, ProjectManifest())
        await node(_state(_request()), {})

    assert provider_http_calls == []
    assert openai_client.completions.calls == []


@pytest.mark.anyio
async def test_configured_choice_capacity_rejects_unsupported_model_as_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503)

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    openai_client = _mock_openai_chat(monkeypatch)
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "instructions": "Choose the matching option.",
            "model": "openai/gpt-6-luna",
            "max_choice_criteria": 3,
        },
    )
    assert isinstance(config, ClassifyConfig)
    node = _compiled_classify_node(registry, config, monkeypatch)

    with pytest.raises(ConfigurationError, match="supported only by the SubQ classifier"):
        await node(_state(_request()), {})

    assert provider_http_calls == []
    assert openai_client.completions.calls == []


@pytest.mark.anyio
async def test_classify_revalidates_node_instructions_before_provider_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503)

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    openai_client = _mock_openai_chat(monkeypatch)
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    invalid_config = ClassifyConfig.model_construct(
        instructions="  \t",
        model=get_default_model(),
    )

    with pytest.raises(PlatformServiceError, match="instructions failed validation"):
        await registry.get("classify").executor(_state(_request()), invalid_config)

    assert provider_http_calls == []
    assert openai_client.completions.calls == []


def _mock_system_one(
    monkeypatch: pytest.MonkeyPatch,
    handler: httpx.MockTransport,
    *,
    max_cost_micros: int = 10_752,
) -> None:
    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return _HTTPX_ASYNC_CLIENT(
            transport=handler,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    monkeypatch.setattr(jevai.httpx, "AsyncClient", build_client)
    router_config = RouterConfig(
        openai=OpenAIConfig(api_key="test-openai-key"),
        typesafe=TypeSafeConfig(api_key="test-system-one-key"),
    )
    monkeypatch.setattr(classify, "get_core_config", lambda: router_config)
    _mock_openai_chat(monkeypatch)
    run_id = uuid4()
    trace_id = uuid4()
    identity = ExecutionIdentity(
        tenant_id="tenant-a",
        principal_id="router",
        project_id="commerce",
        graph_id="tenant-a:commerce_matcher",
        run_id=run_id,
        trace_id=trace_id,
        registration_hash=EvidenceHash("a" * 64),
    )
    recorder = RuntimeRunRecorder(identity, CorrelationContext(run_id=run_id, trace_id=trace_id))
    policy = GraphRunControlPolicy(
        policy_version="contextunity.graph-run-control/v1",
        policy_digest=EvidenceHash("b" * 64),
        verifier_ref="node:classify",
        max_provider_attempts=4,
        max_node_attempts=4,
        max_graph_cycles=4,
        max_side_effect_attempts=4,
        max_input_tokens=64_000,
        max_output_tokens=8_000,
        max_cost_micros=max_cost_micros,
        max_wall_time_ms=60_000,
        stagnation_window=3,
        low_q_threshold=0.2,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    runtime = RouterCensorRuntime(policy=policy, identity=identity, recorder=recorder)
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_censor", lambda: runtime)


def _mock_openai_chat(
    monkeypatch: pytest.MonkeyPatch,
    *,
    response_text: str = '{"status":"uncertain","selected_option_id":null,"reason_code":"uncertain"}',
) -> provider_test_support.RecordingOpenAIClient:
    client = provider_test_support.RecordingOpenAIClient(
        provider_test_support.OpenAIChatCompletion(
            choices=[
                provider_test_support.OpenAIChoice(
                    message=provider_test_support.OpenAIMessage(content=response_text)
                )
            ]
        )
    )

    def client_factory(
        **_kwargs: object,
    ) -> provider_test_support.RecordingOpenAIClient:
        return client

    monkeypatch.setattr(openai_llm, "load_async_openai_client", client_factory)
    return client


@pytest.mark.anyio
async def test_platform_tool_calls_gateway_and_returns_profile_free_closed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {
                            "sku-1": 0.1,
                            "sku-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    registry, config = _registered_executor()
    state = _state(_request())
    token = state.get("__token__")
    assert token is not None
    registry.check_scopes("classify", token)

    result = await registry.get("classify").executor(state, config)

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert "profile_id" not in decision
    assert "profile_version" not in decision
    assert decision["confidence"] == 0.84
    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert set(provider_payload["questions"]["classification"]["criteria"]) == {
        "sku-1",
        "sku-2",
        "__no_match__",
    }
    assert provider_payload["questions"]["classification"]["instructions"] == (
        "Choose the same item or no match.\nSelect the same item or __no_match__."
    )
    assert "profile_id" not in provider_payload
    assert "profile_version" not in provider_payload


@pytest.mark.anyio
async def test_platform_tool_dispatches_native_classifier_with_request_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {
                            "sku-1": 0.1,
                            "sku-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    registry, config = _registered_executor()
    request = ClassificationRequest.model_validate(
        {
            "subject": "Outdoor stove, brand Acme, coyote, size small",
            "context": "The supplier listing is for the current market.",
            "options": [
                {"option_id": "sku-1", "description": "Acme stove, red, small"},
                {"option_id": "sku-2", "description": "Acme stove, coyote, small"},
            ],
        }
    )

    result = await registry.get("classify").executor(_state(request), config)

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["state"] == {
        "subject": request.subject,
        "context": request.context,
    }
    assert set(provider_payload["questions"]["classification"]["criteria"]) == {
        "sku-1",
        "sku-2",
        "__no_match__",
    }


@pytest.mark.anyio
async def test_platform_classify_uses_pool_candidate_prompt_through_pool_executor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []
    shield_paths: list[tuple[str, str]] = []
    pool_executions: list[tuple[ModelPoolStrategy, tuple[str, ...], tuple[object, ...]]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    from contextunity.router.service import shield_client

    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(
            openai=OpenAIConfig(api_key="test-openai-key"),
            typesafe=TypeSafeConfig(api_key="test-system-one-key"),
            shield_url="shield.test",
        ),
    )

    def get_secret(path: str, *, tenant_id: str, shield_url: str | None = None) -> str:
        _ = shield_url
        shield_paths.append((path, tenant_id))
        return "test-typesafe-key"

    monkeypatch.setattr(shield_client, "shield_get_secret", get_secret)
    original_execute = ModelPoolExecutor.execute

    async def observe_pool_execution(
        executor: ModelPoolExecutor,
        candidates: Sequence[ModelPoolCandidate],
        *,
        strategy: ModelPoolStrategy,
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[ClassificationResult]],
        budget_manager: BudgetManager | None = None,
        estimate_cost: Callable[[ModelPoolCandidate], int] | None = None,
    ) -> ClassificationResult | Mapping[str, ClassificationResult | Exception]:
        pool_executions.append(
            (
                strategy,
                tuple(candidate.candidate_id for candidate in candidates),
                tuple(candidate.settings.get("prompt") for candidate in candidates),
            )
        )
        return await original_execute(
            executor,
            candidates,
            strategy=strategy,
            retry_policy=retry_policy,
            operation=operation,
            budget_manager=budget_manager,
            estimate_cost=estimate_cost,
        )

    monkeypatch.setattr(ModelPoolExecutor, "execute", observe_pool_execution)
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "pool": "fast_classifier",
            "input_key": "classification_request",
            "output_key": "classification_result",
        },
    )
    assert isinstance(config, ClassifyConfig)
    graph_config: JsonDict = {
        "model_pools": {
            "fast_classifier": {
                "type": "classifier",
                "strategy": "fallback",
                "models": [
                    {
                        "name": "jev/classifier",
                        "secret_ref": "TYPESAFE_API_KEY",
                        "settings": {"prompt": "Use the candidate model prompt."},
                    }
                ],
            }
        }
    }
    state = _state(_request(), graph_config=graph_config)
    node = _compiled_classify_node(registry, config, monkeypatch)

    result = await node(state, {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert pool_executions == [
        ("fallback", ("jev/classifier",), ("Use the candidate model prompt.",)),
        ("fallback", ("0:typesafe/jev-1.13.0",), (None,)),
    ]
    assert shield_paths == [("tenant-a/api_keys/TYPESAFE_API_KEY", "tenant-a")]
    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["questions"]["classification"]["instructions"] == (
        "Use the candidate model prompt.\nSelect the same item or __no_match__."
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "typesafe_key_available",
    [True, False],
    ids=["managed-key-available", "managed-key-missing"],
)
async def test_platform_classify_handles_mixed_credential_pool_candidates(
    monkeypatch: pytest.MonkeyPatch,
    typesafe_key_available: bool,
) -> None:
    requests: list[httpx.Request] = []
    authorizations: list[str] = []
    shield_paths: list[tuple[str, str]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        authorizations.append(request.headers["Authorization"])
        if str(request.url) == "https://api.typesafe.ai/v1/systemone":
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "answers": [
                    {
                        "type": "choice",
                        "name": "classification",
                        "choice": "sku-2",
                        "probabilities": [
                            {"value": "sku-1", "probability": 0.1},
                            {"value": "sku-2", "probability": 0.88},
                            {"value": "__no_match__", "probability": 0.02},
                        ],
                        "confidence": 0.84,
                    }
                ],
                "usage": {"input_tokens": 50, "output_tokens": 2},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(
            openai=OpenAIConfig(api_key=""),
            typesafe=TypeSafeConfig(
                api_key="managed-typesafe-key" if typesafe_key_available else ""
            ),
            shield_url="shield.test",
        ),
    )
    from contextunity.router.service import shield_client

    def get_secret(path: str, *, tenant_id: str, shield_url: str | None = None) -> str:
        _ = shield_url
        shield_paths.append((path, tenant_id))
        return "test-openai-key"

    monkeypatch.setattr(shield_client, "shield_get_secret", get_secret)

    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "pool": "mixed_credentials",
            "instructions": "Choose the matching option.",
            "input_key": "classification_request",
        },
    )
    assert isinstance(config, ClassifyConfig)
    graph_config: JsonDict = {
        "model_pools": {
            "mixed_credentials": {
                "type": "classifier",
                "strategy": "fallback",
                "models": [
                    {"name": "jev/classifier"},
                    {"name": "openai/decisions", "secret_ref": "OPENAI_API_KEY"},
                ],
            }
        }
    }
    node = _compiled_classify_node(registry, config, monkeypatch)

    result = await node(_state(_request(), graph_config=graph_config), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert shield_paths == [("tenant-a/api_keys/OPENAI_API_KEY", "tenant-a")]
    assert len(requests) == (2 if typesafe_key_available else 1)
    assert str(requests[-1].url) == "https://api.openai.com/v1/decisions"
    assert authorizations[-1] == "Bearer test-openai-key"
    if typesafe_key_available:
        assert str(requests[0].url) == "https://api.typesafe.ai/v1/systemone"
        assert authorizations[0] == "Bearer managed-typesafe-key"
    else:
        assert [str(request.url) for request in requests] == ["https://api.openai.com/v1/decisions"]


@pytest.mark.anyio
async def test_platform_classify_fails_before_io_when_all_managed_credentials_are_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_requests.append(request)
        return httpx.Response(200)

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(
            openai=OpenAIConfig(api_key=""),
            typesafe=TypeSafeConfig(api_key=""),
        ),
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "pool": "unavailable_classifiers",
            "instructions": "Choose the matching option.",
            "input_key": "classification_request",
        },
    )
    assert isinstance(config, ClassifyConfig)
    graph_config: JsonDict = {
        "model_pools": {
            "unavailable_classifiers": {
                "type": "classifier",
                "strategy": "fallback",
                "models": [{"name": "jev/classifier"}, {"name": "openai/decisions"}],
            }
        }
    }
    node = _compiled_classify_node(registry, config, monkeypatch)

    with pytest.raises(ConfigurationError, match="no candidates with available credentials"):
        await node(_state(_request(), graph_config=graph_config), {})

    assert provider_requests == []


@pytest.mark.anyio
async def test_platform_classify_uses_manifest_instructions_before_candidate_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {"sku-1": 0.1, "sku-2": 0.88, "__no_match__": 0.02},
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config("classify", {})
    assert isinstance(config, ClassifyConfig)
    router_manifest: dict[str, object] = {
        "tools": {
            "classify": {
                "tool": "platform:classify",
                "pool": "fast_classifier",
                "instructions": "Use the manifest-owned classification policy.",
            }
        },
        "config": {
            "model_pools": {
                "fast_classifier": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [
                        {
                            "name": "jev/classifier",
                            "settings": {"prompt": "The candidate prompt has lower priority."},
                        }
                    ],
                }
            }
        },
    }

    await registry.get("classify").executor(
        _state(_request(), router_manifest=router_manifest),
        config,
    )

    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["questions"]["classification"]["instructions"] == (
        "Use the manifest-owned classification policy.\nSelect the same item or __no_match__."
    )


@pytest.mark.parametrize(
    ("pool_models", "model_override", "error_match"),
    [
        pytest.param([], None, "must declare models", id="empty-pool"),
        pytest.param(
            [{"name": "jev/classifier"}],
            "openai/decisions",
            "outside the declared pool",
            id="model-override-outside-pool",
        ),
    ],
)
@pytest.mark.anyio
async def test_platform_classify_rejects_invalid_pool_before_model_construction(
    monkeypatch: pytest.MonkeyPatch,
    pool_models: list[JsonValue],
    model_override: str | None,
    error_match: str,
) -> None:
    provider_http_calls: list[httpx.Request] = []
    model_factory_calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503, request=request)

    def unexpected_model_factory(
        key: str,
        **_kwargs: object,
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        model_factory_calls.append(key)
        pytest.fail("invalid pool configuration must fail before model construction")

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify.model_registry,
        "create_classification_candidates",
        unexpected_model_factory,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    raw_config: JsonDict = {"pool": "fast_classifier"}
    if model_override is not None:
        raw_config["model"] = model_override
    config = registry.validate_config("classify", raw_config)
    assert isinstance(config, ClassifyConfig)
    pool_config: JsonDict = {"type": "classifier", "strategy": "fallback"}
    pool_config["models"] = pool_models
    model_pools: JsonDict = {"fast_classifier": pool_config}
    graph_config: JsonDict = {"model_pools": model_pools}

    with pytest.raises(ConfigurationError, match=error_match):
        await registry.get("classify").executor(
            _state(_request(), graph_config=graph_config),
            config,
        )

    assert model_factory_calls == []
    assert provider_http_calls == []


@pytest.mark.anyio
async def test_platform_classify_rejects_catalog_type_mismatch_before_model_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []
    model_factory_calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503, request=request)

    def unexpected_model_factory(
        key: str,
        **_kwargs: object,
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        model_factory_calls.append(key)
        pytest.fail("catalog type mismatch must fail before model construction")

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify.model_registry,
        "create_classification_candidates",
        unexpected_model_factory,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {"pool": "classifier_pool", "instructions": "Choose the matching option."},
    )
    assert isinstance(config, ClassifyConfig)
    router_manifest: dict[str, object] = {
        "tools": {},
        "config": {
            "model_pools": {
                "classifier_pool": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": "openai/gpt-6-luna"}],
                }
            }
        },
    }

    with pytest.raises(ConfigurationError, match="pool type 'classifier'.*catalog type 'llm'"):
        await registry.get("classify").executor(
            _state(_request(), router_manifest=router_manifest),
            config,
        )

    assert model_factory_calls == []
    assert provider_http_calls == []


@pytest.mark.anyio
async def test_platform_classify_rejects_llm_pool_before_model_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_factory_calls: list[str] = []

    def unexpected_model_factory(
        key: str, **_kwargs: object
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        model_factory_calls.append(key)
        pytest.fail("classify must reject an llm pool before model construction")

    monkeypatch.setattr(
        classify.model_registry,
        "create_classification_candidates",
        unexpected_model_factory,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {"pool": "llm_pool", "instructions": "Choose the matching option."},
    )
    assert isinstance(config, ClassifyConfig)
    router_manifest: dict[str, object] = {
        "config": {
            "model_pools": {
                "llm_pool": {
                    "type": "llm",
                    "strategy": "fallback",
                    "models": [{"name": "openai/gpt-6-luna"}],
                }
            }
        }
    }

    with pytest.raises(ConfigurationError, match="must have type 'classifier'"):
        await registry.get("classify").executor(
            _state(_request(), router_manifest=router_manifest),
            config,
        )

    assert model_factory_calls == []


@pytest.mark.anyio
async def test_platform_classify_rejects_unknown_catalog_candidate_before_model_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_factory_calls: list[str] = []

    def unexpected_model_factory(
        key: str, **_kwargs: object
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        model_factory_calls.append(key)
        pytest.fail("unknown catalog candidates must fail before model construction")

    monkeypatch.setattr(
        classify.model_registry,
        "create_classification_candidates",
        unexpected_model_factory,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config("classify", {"pool": "unknown_pool"})
    assert isinstance(config, ClassifyConfig)
    router_manifest: dict[str, object] = {
        "config": {
            "model_pools": {
                "unknown_pool": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [{"name": "catalog/missing-classifier"}],
                }
            }
        }
    }

    with pytest.raises(ConfigurationError, match="missing from the model catalog"):
        await registry.get("classify").executor(
            _state(_request(), router_manifest=router_manifest),
            config,
        )

    assert model_factory_calls == []


@pytest.mark.anyio
async def test_platform_classify_capacity_rejects_before_subq_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        return httpx.Response(503, request=request)

    def build_subq_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return _HTTPX_ASYNC_CLIENT(
            transport=httpx.MockTransport(respond),
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    router_config = RouterConfig(subq=SubQConfig(api_key="test-subq-key"))
    monkeypatch.setattr(classify, "get_core_config", lambda: router_config)
    monkeypatch.setattr(subq_classifier_module.httpx, "AsyncClient", build_subq_client)

    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "instructions": "Choose one of the submitted options.",
            "model": "subq/classifier",
            "max_choice_criteria": 2,
        },
    )
    assert isinstance(config, ClassifyConfig)
    node = _compiled_classify_node(registry, config, monkeypatch)

    with pytest.raises(ConfigurationError, match="including __no_match__"):
        await node(_state(_request()), {})

    assert provider_http_calls == []


@pytest.mark.anyio
async def test_compiled_platform_node_binds_node_instructions_and_preserves_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []
    authorization_before_redaction: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        authorization_before_redaction.extend(request.headers.get_list("Authorization"))
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {
                            "sku-1": 0.1,
                            "sku-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    node_instructions = "Use market-specific size and color evidence."
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-system-one-env-key")
    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    registry, config = _registered_executor(
        model_key="jev/classifier",
        instructions=node_instructions,
    )
    request = ClassificationRequest.model_validate(
        {
            "subject": "Outdoor stove, brand Acme, coyote, size small",
            "context": "The supplier listing is for the current market.",
            "options": [
                {"option_id": "sku-1", "description": "Acme stove, red, small"},
                {"option_id": "sku-2", "description": "Acme stove, coyote, small"},
            ],
        }
    )
    node = _compiled_classify_node(registry, config, monkeypatch)

    result = await node(_state(request), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["state"] == {
        "subject": request.subject,
        "context": request.context,
    }
    assert provider_payload["questions"]["classification"]["instructions"] == (
        f"{node_instructions}\nSelect the same item or __no_match__."
    )
    assert authorization_before_redaction == ["Bearer test-system-one-key"]
    assert captured[0].headers.get_list("Authorization") == ["Bearer [REDACTED:Bearer token]"]


@pytest.mark.anyio
async def test_compiled_platform_node_uses_capable_openai_json_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result_text = json.dumps(
        {
            "status": "selected",
            "selected_option_id": "sku-2",
            "reason_code": "selected",
            "confidence": 0.92,
            "margin": 0.64,
        }
    )
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(lambda _request: pytest.fail("native provider must not be called")),
        max_cost_micros=100_000_000,
    )
    openai_client = _mock_openai_chat(monkeypatch, response_text=result_text)
    registry, config = _registered_executor(
        model_key="openai/gpt-6-luna",
        instructions="Choose from the submitted supplier options.",
    )
    node = _compiled_classify_node(registry, config, monkeypatch)

    result = await node(_state(_request()), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert len(openai_client.completions.calls) == 1
    provider_call = openai_client.completions.calls[0]
    assert provider_call["model"] == "gpt-6-luna"
    assert provider_call["response_format"] == {"type": "json_object"}


@pytest.mark.anyio
async def test_compiled_platform_node_dispatches_native_openai_decisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []
    authorization: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        authorization.append(request.headers["Authorization"])
        return httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "answers": [
                    {
                        "name": "classification",
                        "type": "choice",
                        "choice": "sku-2",
                        "confidence": 0.88,
                        "probabilities": [
                            {"value": "sku-1", "probability": 0.1},
                            {"value": "sku-2", "probability": 0.88},
                            {"value": "__no_match__", "probability": 0.02},
                        ],
                    }
                ],
                "usage": {"input_tokens": 70, "output_tokens": 0},
            },
        )

    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(respond),
        max_cost_micros=100_000_000,
    )
    registry, config = _registered_executor(
        model_key="openai/decisions",
        instructions="Choose the supplier SKU that matches the catalog item.",
    )
    node = _compiled_classify_node(registry, config, monkeypatch)

    result = await node(_state(_request()), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert len(captured) == 1
    assert authorization == ["Bearer test-openai-key"]
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["model"] == "gpt-6-luna"
    assert provider_payload["questions"][0]["instructions"].startswith(
        "Choose the supplier SKU that matches the catalog item."
    )


@pytest.mark.anyio
async def test_classify_accepts_client_supplied_instructions_and_overrides_manifest_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "answers": [
                    {
                        "name": "classification",
                        "type": "choice",
                        "choice": "sku-1",
                        "confidence": 0.95,
                        "probabilities": [
                            {"value": "sku-1", "probability": 0.95},
                            {"value": "__no_match__", "probability": 0.05},
                        ],
                    }
                ],
                "usage": {"input_tokens": 50, "output_tokens": 0},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    registry, config = _registered_executor(
        model_key="openai/decisions",
        instructions="Default node manifest instructions.",
    )
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "instructions": "Client supplied custom instructions.",
            "options": [
                {"option_id": "sku-1", "description": "Canonical item one"},
            ],
        }
    )

    result = await registry.get("classify").executor(_state(request), config)
    assert is_json_dict(result)
    classification_result = result.get("classification_result")
    assert is_json_dict(classification_result)
    assert classification_result["status"] == "selected"
    assert len(captured) == 1
    provider_payload = json.loads(captured[0].content)
    assert provider_payload["questions"][0]["instructions"].startswith(
        "Client supplied custom instructions."
    )


@pytest.mark.anyio
async def test_native_classifier_budget_denial_stops_before_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(lambda _request: pytest.fail("provider must not be called")),
        max_cost_micros=1,
    )
    registry, config = _registered_executor(model_key="jev/classifier")
    node = _compiled_classify_node(registry, config, monkeypatch)

    with pytest.raises(ModelBudgetExceededError):
        await node(_state(_request()), {})


@pytest.mark.anyio
async def test_unsupported_openai_model_fails_closed_before_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(lambda _request: pytest.fail("native provider must not be called")),
    )
    openai_client = _mock_openai_chat(monkeypatch)
    registry, config = _registered_executor(model_key="openai/gpt-5-mini")

    with pytest.raises(ModelBudgetExceededError, match="Model price unavailable"):
        await registry.get("classify").executor(_state(_request()), config)
    assert openai_client.completions.calls == []


@pytest.mark.anyio
async def test_empty_option_set_returns_no_match_without_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = ClassificationRequest(subject="unmatched offer", options=[])
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(lambda _request: pytest.fail("provider must not be called")),
    )
    registry, config = _registered_executor()

    result = await registry.get("classify").executor(_state(request), config)

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "no_match"
    assert decision["selected_option_id"] is None


@pytest.mark.anyio
@pytest.mark.parametrize("status_code", [200, 400, 401, 403, 503])
@pytest.mark.parametrize("strategy", ["fallback", "first_win"])
@pytest.mark.parametrize("backup_succeeds", [False, True])
async def test_router_failure_returns_uncertain_without_local_selection(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    strategy: ModelPoolStrategy,
    backup_succeeds: bool,
) -> None:
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "api.openai.com" and backup_succeeds:
            return httpx.Response(
                200,
                json={
                    "model": "gpt-6-luna",
                    "answers": [
                        {
                            "name": "classification",
                            "type": "choice",
                            "choice": "sku-1",
                            "confidence": 0.95,
                            "probabilities": [
                                {"value": "sku-1", "probability": 0.95},
                                {"value": "sku-2", "probability": 0.03},
                                {"value": "__no_match__", "probability": 0.02},
                            ],
                        }
                    ],
                    "usage": {"input_tokens": 50, "output_tokens": 0},
                },
            )
        return httpx.Response(status_code)

    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(respond),
    )
    registry, config = _registered_executor()
    config = config.model_copy(update={"pool": "failure-pool", "model": None})
    state = _state(
        _request(),
        router_manifest={
            "config": {
                "model_pools": {
                    "failure-pool": {
                        "type": "classifier",
                        "strategy": strategy,
                        "models": [
                            {"name": "jev/classifier"},
                            {"name": "openai/decisions"},
                        ],
                    }
                }
            }
        },
    )

    expects_success = backup_succeeds and (strategy == "first_win" or status_code == 503)
    if status_code != 503 and not expects_success:
        error_type = {
            200: ModelResponseFormatError,
            400: ModelError,
            401: ModelAuthenticationError,
            403: ModelAuthenticationError,
        }[status_code]
        with pytest.raises(error_type):
            await registry.get("classify").executor(state, config)
        assert len(calls) == (1 if strategy == "fallback" else 2)
        return

    result = await registry.get("classify").executor(state, config)

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == ("selected" if expects_success else "uncertain")
    assert decision["selected_option_id"] == ("sku-1" if expects_success else None)
    assert len(calls) == 2


@pytest.mark.anyio
async def test_classify_inherits_router_default_when_node_model_is_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected: list[str] = []
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(),
    )

    def unavailable(key: str, **_kwargs: object) -> object:
        selected.append(key)
        raise ModelExhaustedError("provider unavailable")

    monkeypatch.setattr(classify.model_registry, "create_classification_candidates", unavailable)
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify", {"instructions": "Compare the submitted options."}
    )
    assert isinstance(config, ClassifyConfig)
    result = await registry.get("classify").executor(_state(_request()), config)

    assert selected == ["openai/gpt-5.6-luna"]
    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "uncertain"


@pytest.mark.parametrize(
    ("configured_model", "expected_model_key", "route"),
    [
        pytest.param(None, "openai/gpt-6-luna", "structured", id="omitted-c0-default"),
        pytest.param("jev/classifier", "jev/classifier", "jev-native", id="jev-native-alias"),
        pytest.param(
            "openai/decisions", "openai/decisions", "openai-native", id="openai-native-alias"
        ),
        pytest.param(
            "openai/gpt-6-luna",
            "openai/gpt-6-luna",
            "structured",
            id="openai-structured",
        ),
    ],
)
@pytest.mark.anyio
async def test_compiled_classify_preserves_valid_model_routes(
    monkeypatch: pytest.MonkeyPatch,
    configured_model: str | None,
    expected_model_key: str,
    route: str,
) -> None:
    provider_http_calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_http_calls.append(request)
        if route == "jev-native":
            return httpx.Response(
                200,
                json={
                    "model": "jev-1.13.0",
                    "answers": {
                        "classification": {
                            "type": "choice",
                            "choice": "sku-2",
                            "probabilities": {
                                "sku-1": 0.1,
                                "sku-2": 0.88,
                                "__no_match__": 0.02,
                            },
                            "confidence": 0.84,
                        }
                    },
                    "usage": {"input_tokens": 70, "output_tokens": 2},
                },
            )
        if route == "openai-native":
            return httpx.Response(
                200,
                json={
                    "model": "gpt-6-luna",
                    "answers": [
                        {
                            "name": "classification",
                            "type": "choice",
                            "choice": "sku-2",
                            "confidence": 0.88,
                            "probabilities": [
                                {"value": "sku-1", "probability": 0.1},
                                {"value": "sku-2", "probability": 0.88},
                                {"value": "__no_match__", "probability": 0.02},
                            ],
                        }
                    ],
                    "usage": {"input_tokens": 70, "output_tokens": 0},
                },
            )
        return httpx.Response(503)

    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(respond),
        max_cost_micros=100_000_000,
    )
    core_cfg = classify.get_core_config().model_copy(
        update={
            "models": classify.get_core_config().models.model_copy(
                update={"default_llm": "openai/gpt-6-luna"}
            )
        }
    )
    monkeypatch.setattr(classify, "get_core_config", lambda: core_cfg)
    structured_result = json.dumps(
        {
            "status": "selected",
            "selected_option_id": "sku-2",
            "reason_code": "selected",
            "confidence": 0.92,
            "margin": 0.64,
        }
    )
    openai_client = _mock_openai_chat(monkeypatch, response_text=structured_result)
    resolved_model_keys: list[str] = []
    resolve_candidates = classify.model_registry.create_classification_candidates

    def record_model_key(
        key: str,
        *,
        config: RouterConfig | None = None,
        **kwargs: object,
    ) -> tuple[BaseClassifier | BaseLLM, ...]:
        resolved_model_keys.append(key)
        return resolve_candidates(key, config=config, **kwargs)

    monkeypatch.setattr(
        classify.model_registry,
        "create_classification_candidates",
        record_model_key,
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    tool_config: JsonDict = {
        "instructions": "Choose one of the submitted options.",
    }
    if configured_model is not None:
        tool_config["model"] = configured_model
    validated = registry.validate_config("classify", tool_config)
    assert isinstance(validated, ClassifyConfig)
    node = _compiled_classify_node(registry, validated, monkeypatch)

    result = await node(_state(_request()), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "sku-2"
    assert resolved_model_keys == [expected_model_key]
    if route == "structured":
        assert provider_http_calls == []
        assert len(openai_client.completions.calls) == 1
        assert openai_client.completions.calls[0]["model"] == "gpt-6-luna"
        forwarded_output_bounds = {
            name: openai_client.completions.calls[0][name]
            for name in ("max_tokens", "max_completion_tokens")
            if name in openai_client.completions.calls[0]
        }
        assert forwarded_output_bounds == {}
    else:
        assert len(provider_http_calls) == 1
        assert openai_client.completions.calls == []


@pytest.mark.anyio
async def test_structured_classification_budget_denial_uses_catalog_output_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_http_calls: list[httpx.Request] = []
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(
            lambda request: provider_http_calls.append(request) or httpx.Response(503)
        ),
        max_cost_micros=1,
    )
    openai_client = _mock_openai_chat(monkeypatch)
    registry, config = _registered_executor(model_key="openai/gpt-6-luna")
    node = _compiled_classify_node(registry, config, monkeypatch)

    from contextunity.router.modules.models.base import BaseModel

    original_estimate_cost = BaseModel.estimate_cost
    estimated_requests: list[ModelRequest] = []

    def capture_estimate(model: BaseModel, request: ModelRequest) -> int:
        if model.model_key == "openai/gpt-6-luna":
            estimated_requests.append(request)
        return original_estimate_cost(model, request)

    monkeypatch.setattr(BaseModel, "estimate_cost", capture_estimate)

    with pytest.raises(ModelBudgetExceededError):
        await node(_state(_request()), {})

    assert estimated_requests
    assert estimated_requests[0].max_output_tokens is None
    assert estimated_requests[0].provider_config == {}
    assert provider_http_calls == []
    assert openai_client.completions.calls == []


@pytest.mark.anyio
async def test_node_local_config_needs_no_graph_profile_and_scope_denial_fails_closed() -> None:
    registry, config = _registered_executor()
    no_options = ClassificationRequest(subject="no canonical candidates", options=[])
    result = await registry.get("classify").executor(_state(no_options), config)
    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "no_match"

    denied = _state(_request(), permissions=[])
    token = denied.get("__token__")
    assert token is not None
    with pytest.raises(SecurityError):
        registry.check_scopes("classify", token)


@pytest.mark.anyio
async def test_selected_id_is_revalidated_against_original_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_system_one(monkeypatch, httpx.MockTransport(lambda _request: httpx.Response(503)))
    registry, config = _registered_executor()
    monkeypatch.setattr(
        classify,
        "_invoke_classification",
        AsyncMock(
            return_value=ClassificationResult(
                status="selected",
                selected_option_id="foreign-sku",
                reason_code="selected",
            )
        ),
    )

    with pytest.raises(PlatformServiceError, match="escaped the submitted option space"):
        await registry.get("classify").executor(_state(_request()), config)


@pytest.mark.anyio
async def test_compiled_classify_enforces_tool_choice_capacity_before_subq_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        provider_requests.append(request)
        return httpx.Response(
            200,
            json={
                "model": "subq-snap-preview",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "sku-2",
                        "probabilities": {
                            "sku-1": 0.1,
                            "sku-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.88,
                    }
                },
                "usage": {"input_tokens": 50, "output_tokens": 0},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(subq=SubQConfig(api_key="test-subq-capacity-key")),
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    validated = registry.validate_config(
        "classify",
        {
            "instructions": "Choose one of the submitted options.",
            "model": "subq/classifier",
            "max_choice_criteria": 3,
        },
    )
    assert isinstance(validated, ClassifyConfig)
    node = _compiled_classify_node(registry, validated, monkeypatch)

    accepted_request = _request()
    accepted_result = await node(_state(accepted_request), {})
    accepted_decision = accepted_result["classification_result"]
    assert is_json_dict(accepted_decision)
    assert accepted_decision["status"] == "selected"
    assert len(provider_requests) == 1
    accepted_payload: object = json.loads(provider_requests[0].content)
    assert is_json_dict(accepted_payload)
    questions = accepted_payload.get("questions")
    assert is_json_dict(questions)
    classification = questions.get("classification")
    assert is_json_dict(classification)
    criteria = classification.get("criteria")
    assert is_json_dict(criteria)
    assert set(criteria) == {"sku-1", "sku-2", "__no_match__"}

    overflow_request = ClassificationRequest.model_validate(
        {
            "subject": accepted_request.subject,
            "options": [
                {"option_id": "sku-1", "description": "First authorized item"},
                {"option_id": "sku-2", "description": "Second authorized item"},
                {"option_id": "sku-3", "description": "Third authorized item"},
            ],
        }
    )
    with pytest.raises(ConfigurationError):
        await node(_state(overflow_request), {})

    assert len(provider_requests) == 1


@pytest.mark.anyio
async def test_compiled_classify_submits_all_254_options_at_subq_api_capacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_requests: list[httpx.Request] = []
    option_ids = [f"sku-{index}" for index in range(254)]

    def respond(request: httpx.Request) -> httpx.Response:
        provider_requests.append(request)
        probabilities = {option_id: 0.0 for option_id in option_ids}
        probabilities[option_ids[0]] = 0.99
        probabilities["__no_match__"] = 0.01
        return httpx.Response(
            200,
            request=request,
            json={
                "model": "subq-snap-preview",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": option_ids[0],
                        "probabilities": probabilities,
                        "confidence": 0.99,
                    }
                },
                "usage": {"input_tokens": 50, "output_tokens": 0},
            },
        )

    _mock_system_one(monkeypatch, httpx.MockTransport(respond))
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(subq=SubQConfig(api_key="test-subq-capacity-key")),
    )
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    config = registry.validate_config(
        "classify",
        {
            "instructions": "Choose one of the submitted options.",
            "model": "subq/classifier",
            "max_choice_criteria": 255,
        },
    )
    assert isinstance(config, ClassifyConfig)
    node = _compiled_classify_node(registry, config, monkeypatch)
    request = ClassificationRequest.model_validate(
        {
            "subject": "supplier offer",
            "options": [
                {"option_id": option_id, "description": f"Catalogue item {index}"}
                for index, option_id in enumerate(option_ids)
            ],
        }
    )

    result = await node(_state(request), {})

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["selected_option_id"] == option_ids[0]
    assert len(provider_requests) == 1
    payload: object = json.loads(provider_requests[0].content)
    assert is_json_dict(payload)
    questions = payload.get("questions")
    assert is_json_dict(questions)
    classification = questions.get("classification")
    assert is_json_dict(classification)
    criteria = classification.get("criteria")
    assert is_json_dict(criteria)
    assert set(criteria) == {*option_ids, "__no_match__"}
    assert len(criteria) == 255
