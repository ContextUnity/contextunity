"""Seam tests for ExecuteTool RPC in Router."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence
from typing import Never, override

import grpc
import httpx
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.manifest.router import ModelPoolConfig, RetryPolicy
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict, WireValue, is_json_dict
from grpc.aio import Metadata
from pydantic import BaseModel as PydanticBaseModel
from pydantic import ConfigDict

from contextunity.router.core import RouterConfig
from contextunity.router.core.config import get_core_config
from contextunity.router.core.config.providers import OpenAIConfig, SubQConfig, TypeSafeConfig
from contextunity.router.cortex.compiler.model_pools import validate_registered_model_pools
from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
from contextunity.router.cortex.types import GraphState
from contextunity.router.modules.models.base import BaseModel
from contextunity.router.modules.models.budget import BudgetManager
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.llm import openai as openai_llm
from contextunity.router.modules.models.pool_executor import ModelPoolCandidate, ModelPoolExecutor
from contextunity.router.modules.models.types import ModelPoolStrategy, ModelRequest
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import default_dispatcher_execution_ports
from contextunity.router.service.mixins.execution import tool as execute_tool_mixin
from contextunity.router.service.payloads import ExecuteToolPayload

from .runtime_evidence_production_support import ServicerContext

# isort: split
import models.provider_test_support as provider_test_support

type GrpcMetadata = Metadata | Sequence[tuple[str, str | bytes]]


class RecordingServicerContext(ServicerContext):
    """Servicer context that records abort code and details."""

    def __init__(self) -> None:
        super().__init__()
        self.recorded_code: grpc.StatusCode | None = None
        self.recorded_details: str | None = None

    @override
    def set_code(self, code: grpc.StatusCode) -> None:
        self.recorded_code = code

    @override
    def set_details(self, details: str) -> None:
        self.recorded_details = details

    @override
    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: GrpcMetadata = (),
    ) -> Never:
        self.recorded_code = code
        self.recorded_details = details
        raise grpc.RpcError(f"{code}: {details}")


@pytest.fixture(autouse=True)
def cleanup_auth() -> Generator[None, None, None]:
    yield
    reset_auth_context()


def _set_auth(token: ContextToken) -> None:
    auth_ctx = VerifiedAuthContext.from_token(
        token, "test-token-string", project_binding=token.project_binding
    )
    set_auth_context(auth_ctx)


@pytest.fixture
def project_config() -> JsonDict:
    """Return the test-owned registered project configuration."""
    return {
        "project_id": "tenant-test",
        "allowed_tenants": ["tenant-test"],
        "policy": {
            "model_pools": {
                "fast_classifier": {
                    "type": "classifier",
                    "strategy": "fallback",
                    "models": [
                        {"name": "subq/classifier"},
                        {"name": "jev/classifier"},
                    ],
                }
            }
        },
        "standalone_tools": {
            "classify": {
                "instructions": "Default manifest instructions for classification.",
                "model": "openai/gpt-6-luna",
                "model_secret_ref": "SUBQ_API_KEY",
            },
            "matcher_classify": {
                "tool": "platform:classify",
                "pool": "fast_classifier",
                "instructions": "Matcher manifest instructions.",
            },
            "nested_classify": {
                "tool": "platform:classify",
                "model": "openai/gpt-6-luna",
                "model_secret_ref": "SUBQ_API_KEY",
                "config": {
                    "instructions": "Nested manifest instructions.",
                },
            },
        },
    }


@pytest.fixture
def servicer(
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
) -> DispatcherService:
    # These tests cover tool behavior and authorization independently of the
    # runtime evidence contract, which has its own gate-on seam and RPC tests.
    monkeypatch.setattr(get_core_config(), "runtime_evidence_v1", False)
    service = DispatcherService(execution_ports=default_dispatcher_execution_ports())
    project_configs = getattr(service, "_project_configs")
    project_configs["tenant-test"] = project_config
    return service


@pytest.mark.asyncio
async def test_execute_tool_empty_options_returns_no_match(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-1",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="classify",
        payload={
            "classification_request": {
                "subject": "Sample product for matching",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "no_match"
    assert result["selected_option_id"] is None
    assert result["reason_code"] == "no_match"
    assert response_unit.payload["tool_name"] == "classify"
    assert "execution_ms" in response_unit.payload
    assert "provenance" in response_unit.payload


@pytest.mark.asyncio
async def test_execute_tool_with_candidates_calls_gateway(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = ContextToken(
        token_id="tok-live",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    captured_request: ClassificationRequest | None = None
    captured_provider_config: Mapping[str, WireValue] | None = None

    class MockGateway:
        async def classify(
            self,
            request: ClassificationRequest,
            candidates: tuple[object, ...],
            context: ModelInvocationContext,
            retry_policy: RetryPolicy | None,
            provider_config: Mapping[str, WireValue] | None = None,
        ) -> ClassificationResult:
            nonlocal captured_provider_config, captured_request
            captured_request = request
            captured_provider_config = provider_config
            return ClassificationResult(
                status="selected",
                selected_option_id="opt-1",
                confidence=0.99,
                reason_code="selected",
            )

    def _mock_candidates(*_args: object, **_kwargs: object) -> tuple[object, ...]:
        return (BaseModel(provider="local", model_name="test-candidate"),)

    monkeypatch.setattr(
        "contextunity.router.modules.models.runtime_gateway.create_runtime_model_invocation_gateway",
        lambda: MockGateway(),
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        _mock_candidates,
    )

    payload = ExecuteToolPayload(
        tool_name="classify",
        payload={
            "classification_request": {
                "subject": "Hiking Boots Size 42",
                "options": [
                    {"option_id": "opt-1", "description": "Hiking Boots 42"},
                    {"option_id": "opt-2", "description": "Climbing Shoes 42"},
                ],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "selected"
    assert result["selected_option_id"] == "opt-1"

    # Assert provenance is returned
    provenance = response_unit.payload.get("provenance")
    assert isinstance(provenance, list)
    assert "tool:classify" in provenance

    # Assert captured request has manifest instructions
    assert captured_request is not None
    assert captured_request.instructions == "Default manifest instructions for classification."
    assert captured_provider_config == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["fallback", "first_win"])
async def test_execute_tool_preserves_pool_across_override_and_strategy_execution(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
    strategy: str,
) -> None:
    """ExecuteTool retains declared candidates, overrides, and prompts through real dispatch."""
    token = ContextToken(
        token_id="tok-pool-fallback",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    policy = project_config.get("policy")
    assert is_json_dict(policy)
    pools = policy.get("model_pools")
    assert is_json_dict(pools)
    fast_classifier = pools.get("fast_classifier")
    assert is_json_dict(fast_classifier)
    fast_classifier["strategy"] = strategy
    fast_classifier["models"] = [
        {
            "name": "subq/classifier",
            "settings": {"prompt": "Use the SubQ candidate instructions."},
        },
        {
            "name": "jev/classifier",
            "settings": {"prompt": "Use the TypeSafe fallback instructions."},
        },
    ]
    standalone_tools = project_config.get("standalone_tools")
    assert is_json_dict(standalone_tools)
    matcher_classify = standalone_tools.get("matcher_classify")
    assert is_json_dict(matcher_classify)
    matcher_classify.pop("instructions")
    declared_candidates = fast_classifier.get("models")
    assert isinstance(declared_candidates, list)
    declared_candidates_before_calls = list(declared_candidates)

    provider_requests: list[tuple[str, JsonDict]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body: object = json.loads(request.content)
        assert is_json_dict(body)
        provider_requests.append((request.headers["Authorization"], body))
        if request.headers["Authorization"] == "Bearer subq-test-key":
            return httpx.Response(429)
        return httpx.Response(
            200,
            json={
                "model": "jev-1.13.0",
                "answers": {
                    "classification": {
                        "type": "choice",
                        "choice": "opt-2",
                        "probabilities": {
                            "opt-1": 0.1,
                            "opt-2": 0.88,
                            "__no_match__": 0.02,
                        },
                        "confidence": 0.84,
                    }
                },
                "usage": {"input_tokens": 70, "output_tokens": 2},
            },
        )

    transport = httpx.MockTransport(respond)
    original_async_client = httpx.AsyncClient

    def mock_async_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return original_async_client(
            timeout=timeout,
            follow_redirects=follow_redirects,
            transport=transport,
        )

    monkeypatch.setattr(httpx, "AsyncClient", mock_async_client)
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.get_core_config",
        lambda: RouterConfig(
            subq=SubQConfig(api_key="subq-test-key"),
            typesafe=TypeSafeConfig(api_key="typesafe-test-key"),
        ),
    )

    override_payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        config={"model": "jev/classifier"},
        payload={
            "classification_request": {
                "subject": "Hiking boots for winter",
                "options": [
                    {"option_id": "opt-1", "description": "Trail running shoes"},
                    {"option_id": "opt-2", "description": "Insulated hiking boots"},
                ],
            }
        },
    ).model_dump()
    override_unit = ContextUnit(payload=override_payload).to_protobuf(contextunit_pb2)
    override_response = await servicer.ExecuteTool(
        override_unit,
        RecordingServicerContext(),
    )
    override_output = as_json_dict(
        ContextUnit.from_protobuf(override_response).payload.get("output")
    )
    override_result = as_json_dict(override_output.get("classification_result"))
    assert override_result["status"] == "selected"
    assert override_result["selected_option_id"] == "opt-2"
    assert [auth for auth, _ in provider_requests] == ["Bearer typesafe-test-key"]
    assert fast_classifier.get("models") == declared_candidates_before_calls

    default_payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        payload={
            "classification_request": {
                "subject": "Hiking boots for winter",
                "options": [
                    {"option_id": "opt-1", "description": "Trail running shoes"},
                    {"option_id": "opt-2", "description": "Insulated hiking boots"},
                ],
            }
        },
    ).model_dump()
    default_unit = ContextUnit(payload=default_payload).to_protobuf(contextunit_pb2)

    response_pb = await servicer.ExecuteTool(default_unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)
    output = as_json_dict(response_unit.payload.get("output"))
    result = as_json_dict(output.get("classification_result"))

    assert result["status"] == "selected"
    assert result["selected_option_id"] == "opt-2"
    assert {auth for auth, _ in provider_requests[1:]} == {
        "Bearer subq-test-key",
        "Bearer typesafe-test-key",
    }
    instructions: list[str] = []
    for _, body in provider_requests[1:]:
        questions = body.get("questions")
        assert is_json_dict(questions)
        classification = questions.get("classification")
        assert is_json_dict(classification)
        candidate_instructions = classification.get("instructions")
        assert isinstance(candidate_instructions, str)
        instructions.append(candidate_instructions)
    assert instructions == [
        "Use the SubQ candidate instructions.\nSelect the matching authorized option or __no_match__.",
        "Use the TypeSafe fallback instructions.\nSelect the same item or __no_match__.",
    ]
    assert fast_classifier.get("models") == declared_candidates_before_calls


@pytest.mark.asyncio
async def test_execute_tool_compiles_direct_llm_model_as_execution_local_virtual_pool(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
) -> None:
    """Direct structured LLM classification uses a generated pool without mutating registration."""
    token = ContextToken(
        token_id="tok-virtual-llm",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    standalone_tools = project_config.get("standalone_tools")
    assert is_json_dict(standalone_tools)
    standalone_tools["classify"] = {
        "tool": "platform:classify",
        "model": "openai/gpt-6-luna",
        "instructions": "Choose one submitted option or no match.",
    }
    registered_config_before_calls = json.loads(json.dumps(project_config))
    router_config = RouterConfig(openai=OpenAIConfig(api_key="openai-test-key"))
    monkeypatch.setattr(
        "contextunity.router.service.mixins.execution.tool.get_core_config",
        lambda: router_config,
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.get_core_config",
        lambda: router_config,
    )
    response_text = json.dumps(
        {
            "status": "selected",
            "selected_option_id": "opt-2",
            "reason_code": "selected",
            "confidence": 0.91,
            "margin": 0.73,
        }
    )
    openai_client = provider_test_support.RecordingOpenAIClient(
        provider_test_support.OpenAIChatCompletion(
            choices=[
                provider_test_support.OpenAIChoice(
                    message=provider_test_support.OpenAIMessage(content=response_text)
                )
            ]
        )
    )

    def client_factory(**_kwargs: object) -> provider_test_support.RecordingOpenAIClient:
        return openai_client

    monkeypatch.setattr(openai_llm, "load_async_openai_client", client_factory)

    original_compile_pool = execute_tool_mixin.compile_virtual_model_pool
    virtual_pools: list[tuple[str, ModelPoolConfig]] = []

    def observe_virtual_pool(
        tool_id: str,
        model_name: str,
        *,
        secret_ref: str | None = None,
        settings: dict[str, object] | None = None,
    ) -> tuple[str, ModelPoolConfig]:
        compiled = original_compile_pool(
            tool_id,
            model_name,
            secret_ref=secret_ref,
            settings=settings,
        )
        virtual_pools.append(compiled)
        return compiled

    monkeypatch.setattr(
        execute_tool_mixin,
        "compile_virtual_model_pool",
        observe_virtual_pool,
    )

    for _ in range(2):
        payload = ExecuteToolPayload(
            tool_name="classify",
            payload={
                "classification_request": {
                    "subject": "Hiking boots for winter",
                    "options": [
                        {"option_id": "opt-1", "description": "Trail running shoes"},
                        {"option_id": "opt-2", "description": "Insulated hiking boots"},
                    ],
                }
            },
        ).model_dump()
        response = await servicer.ExecuteTool(
            ContextUnit(payload=payload).to_protobuf(contextunit_pb2),
            RecordingServicerContext(),
        )
        output = as_json_dict(ContextUnit.from_protobuf(response).payload.get("output"))
        decision = as_json_dict(output.get("classification_result"))
        assert openai_client.completions.calls
        assert decision["status"] == "selected", openai_client.completions.calls
        assert decision["selected_option_id"] == "opt-2"

    assert len(openai_client.completions.calls) == 2
    assert [call["model"] for call in openai_client.completions.calls] == [
        "gpt-6-luna",
        "gpt-6-luna",
    ]
    assert len(virtual_pools) == 2
    for pool_id, pool in virtual_pools:
        assert pool_id == "__virtual__/classify"
        assert pool.type == "llm"
        assert pool.strategy == "fallback"
        assert [candidate.name for candidate in pool.models] == ["openai/gpt-6-luna"]
    assert virtual_pools[0][1] is not virtual_pools[1][1]
    assert project_config == registered_config_before_calls


def _configure_direct_llm_classification(
    project_config: JsonDict,
    monkeypatch: pytest.MonkeyPatch,
    provider_settings: JsonDict,
    *,
    max_cost_micros: int | None = None,
) -> provider_test_support.RecordingOpenAIClient:
    standalone_tools = project_config.get("standalone_tools")
    assert is_json_dict(standalone_tools)
    declaration: JsonDict = {
        "tool": "platform:classify",
        "model": "openai/gpt-6-luna",
        "instructions": "Choose one of the submitted options.",
        "settings": provider_settings,
    }
    if max_cost_micros is not None:
        declaration["max_cost_micros"] = max_cost_micros
    standalone_tools["classify"] = declaration

    router_config = RouterConfig(openai=OpenAIConfig(api_key="[REDACTED:API key param]"))
    monkeypatch.setattr(execute_tool_mixin, "get_core_config", lambda: router_config)
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.get_core_config",
        lambda: router_config,
    )
    response_text = json.dumps(
        {
            "status": "selected",
            "selected_option_id": "opt-2",
            "reason_code": "selected",
            "confidence": 0.92,
            "margin": 0.64,
        }
    )
    client = provider_test_support.RecordingOpenAIClient(
        provider_test_support.OpenAIChatCompletion(
            choices=[
                provider_test_support.OpenAIChoice(
                    message=provider_test_support.OpenAIMessage(content=response_text)
                )
            ]
        )
    )

    def client_factory(**_kwargs: object) -> provider_test_support.RecordingOpenAIClient:
        return client

    monkeypatch.setattr(
        openai_llm,
        "load_async_openai_client",
        client_factory,
    )
    return client


def _capture_openai_cost_requests(monkeypatch: pytest.MonkeyPatch) -> list[ModelRequest]:
    original_estimate_cost = BaseModel.estimate_cost
    requests: list[ModelRequest] = []

    def capture_estimate(model: BaseModel, request: ModelRequest) -> int:
        if model.model_key == "openai/gpt-6-luna":
            requests.append(request)
        return original_estimate_cost(model, request)

    monkeypatch.setattr(BaseModel, "estimate_cost", capture_estimate)
    return requests


def _direct_classify_payload() -> dict[str, object]:
    return ExecuteToolPayload(
        tool_name="classify",
        payload={
            "classification_request": {
                "subject": "Hiking boots for winter",
                "options": [
                    {"option_id": "opt-1", "description": "Trail running shoes"},
                    {"option_id": "opt-2", "description": "Insulated hiking boots"},
                ],
            }
        },
    ).model_dump()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setting_name", "output_limit"),
    [("max_output_tokens", 64), ("max_tokens", 96), ("max_completion_tokens", 128)],
)
async def test_execute_tool_forwards_direct_model_provider_output_settings(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
    setting_name: str,
    output_limit: int,
) -> None:
    token = ContextToken(
        token_id=f"tok-output-limit-{setting_name}",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)
    openai_client = _configure_direct_llm_classification(
        project_config,
        monkeypatch,
        {setting_name: output_limit},
    )
    estimated_requests = _capture_openai_cost_requests(monkeypatch)

    response = await servicer.ExecuteTool(
        ContextUnit(payload=_direct_classify_payload()).to_protobuf(contextunit_pb2),
        RecordingServicerContext(),
    )

    output = as_json_dict(ContextUnit.from_protobuf(response).payload.get("output"))
    decision = as_json_dict(output.get("classification_result"))
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "opt-2"
    assert estimated_requests
    assert estimated_requests[0].max_output_tokens is None
    assert estimated_requests[0].provider_config == {setting_name: output_limit}
    assert len(openai_client.completions.calls) == 1
    call = openai_client.completions.calls[0]
    forwarded = {key: call[key] for key in ("max_tokens", "max_completion_tokens") if key in call}
    assert forwarded in (
        {"max_tokens": output_limit},
        {"max_completion_tokens": output_limit},
    )


@pytest.mark.asyncio
async def test_execute_tool_preserves_provider_alias_precedence_for_direct_model_settings(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
) -> None:
    token = ContextToken(
        token_id="tok-provider-alias-precedence",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)
    openai_client = _configure_direct_llm_classification(
        project_config,
        monkeypatch,
        {
            "max_output_tokens": 64,
            "max_tokens": 96,
            "max_completion_tokens": 128,
        },
    )
    estimated_requests = _capture_openai_cost_requests(monkeypatch)

    response = await servicer.ExecuteTool(
        ContextUnit(payload=_direct_classify_payload()).to_protobuf(contextunit_pb2),
        RecordingServicerContext(),
    )

    output = as_json_dict(ContextUnit.from_protobuf(response).payload.get("output"))
    decision = as_json_dict(output.get("classification_result"))
    assert decision["status"] == "selected"
    assert decision["selected_option_id"] == "opt-2"
    assert len(estimated_requests) == 1
    assert estimated_requests[0].provider_config == {
        "max_output_tokens": 64,
        "max_tokens": 96,
        "max_completion_tokens": 128,
    }
    assert estimated_requests[0].max_output_tokens is None
    assert len(openai_client.completions.calls) == 1
    call = openai_client.completions.calls[0]
    forwarded = {key: call[key] for key in ("max_tokens", "max_completion_tokens") if key in call}
    assert forwarded in ({"max_tokens": 64}, {"max_completion_tokens": 64})


@pytest.mark.asyncio
async def test_execute_tool_budget_denial_uses_direct_model_provider_output_bound(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
) -> None:
    token = ContextToken(
        token_id="tok-direct-model-budget-denial",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)
    openai_client = _configure_direct_llm_classification(
        project_config,
        monkeypatch,
        {"max_tokens": 64},
        max_cost_micros=1,
    )
    estimated_requests = _capture_openai_cost_requests(monkeypatch)
    context = RecordingServicerContext()

    response = await servicer.ExecuteTool(
        ContextUnit(payload=_direct_classify_payload()).to_protobuf(contextunit_pb2),
        context,
    )

    error = as_json_dict(ContextUnit.from_protobuf(response).payload)
    assert error["error_type"] == "ModelBudgetExceededError"
    assert error["error"] == "Internal error: ModelBudgetExceededError"
    assert estimated_requests
    assert estimated_requests[0].provider_config == {"max_tokens": 64}
    assert estimated_requests[0].max_output_tokens is None
    assert openai_client.completions.calls == []


@pytest.mark.asyncio
async def test_execute_tool_compiles_non_classify_direct_model_as_virtual_pool(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    project_config: JsonDict,
) -> None:
    """A registered non-classify standalone tool receives a typed virtual pool."""
    token = ContextToken(
        token_id="tok-virtual-content",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL, Permissions.ROUTER_EXECUTE),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    standalone_tools = project_config.get("standalone_tools")
    assert is_json_dict(standalone_tools)
    standalone_tools["capture_model"] = {
        "tool": "platform:router_test_capture",
        "model": "openai/gpt-6-luna",
        "settings": {"max_completion_tokens": 96},
    }
    registered_config_before_calls = json.loads(json.dumps(project_config))

    class CaptureModelConfig(PydanticBaseModel):
        model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

        model: str

    captured: list[tuple[str, JsonDict]] = []

    async def capture_executor(
        state: GraphState,
        config: PydanticBaseModel,
    ) -> dict[str, object]:
        if not isinstance(config, CaptureModelConfig):
            raise AssertionError("registered tool config has the expected schema")
        metadata = as_json_dict(state.get("metadata"))
        captured.append((config.model, metadata))
        return {"generated_content": "generated"}

    registry = PlatformToolRegistry()
    registry.register("router_test_capture", capture_executor, CaptureModelConfig, [])
    monkeypatch.setattr(execute_tool_mixin, "get_platform_registry", lambda: registry)

    for caller_limit in (None, 128):
        caller_config: dict[str, WireValue] = {}
        if caller_limit is not None:
            caller_config["settings"] = {"max_completion_tokens": caller_limit}
        payload = ExecuteToolPayload(
            tool_name="capture_model",
            config=caller_config,
            payload={
                "content_input": "Write a short summary.",
                "metadata": {
                    "tool_id": "forged_tool",
                    "compiler_virtual_model_pool_id": "__virtual__/forged_tool",
                    "compiler_virtual_model_pool": {
                        "type": "llm",
                        "strategy": "fallback",
                        "models": [{"name": "openai/gpt-5-mini"}],
                    },
                },
            },
        ).model_dump()
        response = await servicer.ExecuteTool(
            ContextUnit(payload=payload).to_protobuf(contextunit_pb2),
            RecordingServicerContext(),
        )
        output = as_json_dict(ContextUnit.from_protobuf(response).payload.get("output"))
        assert output["generated_content"] == "generated"

    assert len(captured) == 2
    first_model, first_metadata = captured[0]
    second_model, second_metadata = captured[1]
    assert first_model == second_model == "openai/gpt-6-luna"
    assert first_metadata["tool_id"] == second_metadata["tool_id"] == "capture_model"
    assert first_metadata["compiler_virtual_model_pool_id"] == "__virtual__/capture_model"
    assert second_metadata["compiler_virtual_model_pool_id"] == "__virtual__/capture_model"
    first_pool = ModelPoolConfig.model_validate(first_metadata["compiler_virtual_model_pool"])
    second_pool = ModelPoolConfig.model_validate(second_metadata["compiler_virtual_model_pool"])
    assert first_pool.strategy == second_pool.strategy == "fallback"
    assert [candidate.name for candidate in first_pool.models] == ["openai/gpt-6-luna"]
    assert [candidate.name for candidate in second_pool.models] == ["openai/gpt-6-luna"]
    assert first_pool.models[0].settings == {"max_completion_tokens": 96}
    assert second_pool.models[0].settings == {"max_completion_tokens": 128}
    assert first_pool is not second_pool
    assert project_config == registered_config_before_calls


@pytest.mark.asyncio
async def test_execute_tool_with_input_alias(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-alias",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    # Use 'input' instead of 'payload'
    payload: ContextUnitPayload = {
        "tool_name": "classify",
        "input": {
            "subject": "Direct input subject alias",
            "options": [],
        },
    }

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "no_match"


@pytest.mark.asyncio
async def test_execute_tool_with_caller_instructions(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-2",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="classify",
        payload={
            "subject": "Direct payload subject without nesting",
            "instructions": "Custom instructions passed in payload",
            "options": [],
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "no_match"


@pytest.mark.asyncio
async def test_execute_tool_unregistered_tool_fails_closed(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-3",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="unknown_nonexistent_tool",
        payload={},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert ctx.recorded_details is not None
    assert (
        "is not declared in standalone_tools" in ctx.recorded_details
        or "is not registered" in ctx.recorded_details
    )


@pytest.mark.asyncio
async def test_execute_tool_missing_permission_fails_closed(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-4",
        allowed_tenants=("tenant-test",),
        permissions=("some:other_permission",),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="classify",
        payload={},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.PERMISSION_DENIED
    assert ctx.recorded_details is not None
    assert "Security request denied" in ctx.recorded_details


@pytest.mark.asyncio
async def test_execute_tool_foreign_tenant_fails_closed(servicer: DispatcherService) -> None:
    token = ContextToken(
        token_id="tok-foreign",
        allowed_tenants=("foreign-tenant",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="classify",
        payload={"options": []},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.PERMISSION_DENIED
    assert ctx.recorded_details is not None
    assert (
        "Token tenant scope" in ctx.recorded_details
        or "Security request denied" in ctx.recorded_details
    )


@pytest.mark.asyncio
async def test_execute_tool_cross_project_binding_fails_closed(servicer: DispatcherService) -> None:
    """A token bound to project-a must NOT be allowed to execute tools of project-b with shared tenant."""
    project_configs = getattr(servicer, "_project_configs")
    project_configs["project-a"] = {
        "project_id": "project-a",
        "allowed_tenants": ["tenant-test"],
        "standalone_tools": {},
    }

    token = ContextToken(
        token_id="tok-project-a",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("project-a"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        project_id="tenant-test",
        tool_name="classify",
        payload={"options": []},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.PERMISSION_DENIED
    assert ctx.recorded_details is not None
    assert "Security request denied" in ctx.recorded_details


@pytest.mark.asyncio
async def test_execute_tool_resolves_platform_tool_via_manifest_alias(
    servicer: DispatcherService,
) -> None:
    """tool_name='matcher_classify' must resolve via manifest to platform:classify."""
    token = ContextToken(
        token_id="tok-alias-test",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        payload={
            "classification_request": {
                "subject": "Sample item",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "no_match"
    assert response_unit.payload["tool_name"] == "matcher_classify"


@pytest.mark.asyncio
async def test_execute_tool_nested_config_preserves_model_keys(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tool declaration with nested 'config' block must preserve top-level model and model_secret_ref with non-empty options."""
    token = ContextToken(
        token_id="tok-nested-test",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    captured_candidates: dict[str, object] = {}

    def _mock_candidates(key: str, **kwargs: object) -> tuple[object, ...]:
        captured_candidates["key"] = key
        captured_candidates.update(kwargs)
        return (BaseModel(provider="local", model_name="test-candidate"),)

    class MockGateway:
        async def classify(self, *args: object, **kwargs: object) -> ClassificationResult:
            return ClassificationResult(
                status="selected",
                selected_option_id="opt-nested",
                confidence=0.98,
                reason_code="selected",
            )

    monkeypatch.setattr(
        "contextunity.router.modules.models.runtime_gateway.create_runtime_model_invocation_gateway",
        lambda: MockGateway(),
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        _mock_candidates,
    )

    payload = ExecuteToolPayload(
        tool_name="nested_classify",
        payload={
            "classification_request": {
                "subject": "Sample nested item",
                "options": [
                    {"option_id": "opt-nested", "description": "Nested candidate option"},
                ],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "selected"
    assert result["selected_option_id"] == "opt-nested"
    assert response_unit.payload["tool_name"] == "nested_classify"
    assert captured_candidates.get("key") == "openai/gpt-6-luna"
    assert captured_candidates.get("shield_key_name") == "SUBQ_API_KEY"


@pytest.mark.asyncio
async def test_execute_tool_pool_confinement_unauthorized_model_fails_closed(
    servicer: DispatcherService,
) -> None:
    """Caller requesting a model not in the tool's referenced pool must fail closed."""
    token = ContextToken(
        token_id="tok-pool-confine",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        config={"model": "unauthorized/rogue-model"},
        payload={
            "classification_request": {
                "subject": "Sample item",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert ctx.recorded_details is not None
    assert "not a permitted candidate in pool 'fast_classifier'" in ctx.recorded_details


@pytest.mark.asyncio
async def test_execute_tool_caller_secret_ref_override_fails_closed(
    servicer: DispatcherService,
) -> None:
    """Caller config cannot replace the manifest-owned provider credential reference."""
    token = ContextToken(
        token_id="tok-secret-ref-override",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        config={"model_secret_ref": "ATTACKER_SECRET"},
        payload={
            "classification_request": {
                "subject": "Sample item",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)

    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert ctx.recorded_details is not None
    assert "Caller cannot override model_secret_ref" in ctx.recorded_details


@pytest.mark.asyncio
async def test_execute_tool_pool_confinement_authorized_model_succeeds(
    servicer: DispatcherService,
) -> None:
    """Caller requesting an authorized candidate model from the tool's pool must succeed."""
    token = ContextToken(
        token_id="tok-pool-ok",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="matcher_classify",
        config={"model": "jev/classifier"},
        payload={
            "classification_request": {
                "subject": "Sample item",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    result = as_json_dict(output["classification_result"])
    assert result["status"] == "no_match"


@pytest.mark.asyncio
async def test_execute_tool_pinned_model_override_fails_closed(servicer: DispatcherService) -> None:
    """Caller attempting to override a pinned tool model must fail closed."""
    token = ContextToken(
        token_id="tok-pinned-fail",
        allowed_tenants=("tenant-test",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-test"),
    )
    _set_auth(token)

    payload = ExecuteToolPayload(
        tool_name="classify",
        config={"model": "anthropic/claude-3-opus"},
        payload={
            "classification_request": {
                "subject": "Sample item",
                "options": [],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert ctx.recorded_details is not None
    assert "is pinned to model 'openai/gpt-6-luna'" in ctx.recorded_details


@pytest.mark.asyncio
async def test_execute_tool_empty_model_pools_fails_closed(servicer: DispatcherService) -> None:
    """Tool referencing a pool when model_pools is empty must fail closed."""
    token = ContextToken(
        token_id="tok-empty-pool",
        allowed_tenants=("tenant-empty",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-empty"),
    )
    _set_auth(token)
    project_configs = getattr(servicer, "_project_configs")
    project_configs["tenant-empty"] = {
        "project_id": "tenant-empty",
        "allowed_tenants": ["tenant-empty"],
        "model_pools": {},
        "standalone_tools": {
            "pooled_tool": {
                "tool": "platform:classify",
                "pool": "nonexistent_pool",
            }
        },
    }

    payload = ExecuteToolPayload(
        tool_name="pooled_tool",
        payload={"classification_request": {"subject": "Test", "options": []}},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert "references unknown model pool 'nonexistent_pool'" in (ctx.recorded_details or "")


@pytest.mark.asyncio
async def test_execute_tool_pool_empty_candidates_fails_closed(servicer: DispatcherService) -> None:
    """Pool with empty models list must fail closed."""
    token = ContextToken(
        token_id="tok-empty-cand",
        allowed_tenants=("tenant-empty-cand",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-empty-cand"),
    )
    _set_auth(token)
    project_configs = getattr(servicer, "_project_configs")
    project_configs["tenant-empty-cand"] = {
        "project_id": "tenant-empty-cand",
        "allowed_tenants": ["tenant-empty-cand"],
        "model_pools": {
            "empty_pool": {
                "strategy": "fallback",
                "models": [],
            }
        },
        "standalone_tools": {
            "pooled_tool": {
                "tool": "platform:classify",
                "pool": "empty_pool",
            }
        },
    }

    payload = ExecuteToolPayload(
        tool_name="pooled_tool",
        payload={"classification_request": {"subject": "Test", "options": []}},
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    ctx = RecordingServicerContext()
    await servicer.ExecuteTool(unit, ctx)
    assert ctx.recorded_code == grpc.StatusCode.FAILED_PRECONDITION
    assert "has no permitted candidates" in (ctx.recorded_details or "")


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit_secret_ref", [None, "EXPLICIT_SUBQ_KEY"])
async def test_execute_tool_model_shorthand_and_settings_unpacking(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
    explicit_secret_ref: str | None,
) -> None:
    """Tool declaration with shorthand 'model:SECRET' and 'settings' dictionary must forward to candidate factory."""
    token = ContextToken(
        token_id="tok-shorthand",
        allowed_tenants=("tenant-shorthand",),
        permissions=(Permissions.ROUTER_EXECUTE_TOOL,),
        project_binding=ProjectBound("tenant-shorthand"),
    )
    _set_auth(token)
    project_configs = getattr(servicer, "_project_configs")
    project_configs["tenant-shorthand"] = {
        "project_id": "tenant-shorthand",
        "allowed_tenants": ["tenant-shorthand"],
        "standalone_tools": {
            "shorthand_tool": {
                "tool": "platform:classify",
                "model": "subq/classifier:SUBQ_SHORTHAND_KEY",
                "model_secret_ref": explicit_secret_ref,
                "settings": {"max_choice_criteria": 128, "max_tokens": 64},
                "instructions": "Shorthand instructions.",
            }
        },
    }
    validate_registered_model_pools(project_configs["tenant-shorthand"])

    captured_candidates: dict[str, object] = {}
    candidate_settings: list[dict[str, object]] = []

    original_pool_execute = ModelPoolExecutor.execute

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
        candidate_settings.extend(dict(candidate.settings) for candidate in candidates)
        return await original_pool_execute(
            executor,
            candidates,
            strategy=strategy,
            retry_policy=retry_policy,
            operation=operation,
            budget_manager=budget_manager,
            estimate_cost=estimate_cost,
        )

    monkeypatch.setattr(ModelPoolExecutor, "execute", observe_pool_execution)

    def _mock_candidates(key: str, **kwargs: object) -> tuple[object, ...]:
        captured_candidates["key"] = key
        captured_candidates.update(kwargs)
        return (BaseModel(provider="local", model_name="test-candidate"),)

    class MockGateway:
        async def classify(self, *args: object, **kwargs: object) -> ClassificationResult:
            return ClassificationResult(
                status="selected",
                selected_option_id="opt-short",
                confidence=0.99,
                reason_code="selected",
            )

    monkeypatch.setattr(
        "contextunity.router.modules.models.runtime_gateway.create_runtime_model_invocation_gateway",
        lambda: MockGateway(),
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.platform_tools.classify.model_registry.create_classification_candidates",
        _mock_candidates,
    )

    payload = ExecuteToolPayload(
        tool_name="shorthand_tool",
        config={"settings": {"max_tokens": 96}},
        payload={
            "classification_request": {
                "subject": "Shorthand test item",
                "options": [
                    {"option_id": "opt-short", "description": "Candidate option"},
                ],
            }
        },
    ).model_dump()

    unit = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
    response_pb = await servicer.ExecuteTool(unit, RecordingServicerContext())
    response_unit = ContextUnit.from_protobuf(response_pb)

    output = as_json_dict(response_unit.payload.get("output"))
    assert "classification_result" in output
    assert captured_candidates.get("key") == "subq/classifier"
    assert captured_candidates.get("shield_key_name") == (
        explicit_secret_ref or "SUBQ_SHORTHAND_KEY"
    )
    assert captured_candidates.get("max_choice_criteria") == 128
    assert candidate_settings == [{"max_tokens": 96.0}]
