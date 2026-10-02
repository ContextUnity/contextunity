"""Platform-tool tests for graph-scoped typed classification."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError, SecurityError
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
)
from contextunity.core.tokens import TokenBuilder
from contextunity.core.types import is_json_dict
from pydantic import ValidationError

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.providers import TypeSafeConfig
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
from contextunity.router.cortex.types import GraphState, require_graph_state
from contextunity.router.modules.models.llm import jevai
from contextunity.router.modules.models.types import ModelError
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder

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
) -> GraphState:
    token = TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=["router:execute"] if permissions is None else permissions,
        ttl_s=3600,
        allowed_tenants=["tenant-a"],
    )
    return require_graph_state(
        {
            "__token__": token,
            "metadata": {
                "graph_name": "tenant-a:commerce_matcher",
                "project_config": {
                    "project_id": "commerce",
                    "allowed_tenants": ["tenant-a"],
                    "registration_hash": "a" * 64,
                    "graph": {
                        "commerce_matcher": {
                            "allowed_tenants": ["tenant-a"],
                            "nodes": [{"name": "classify", "type": "tool"}],
                        }
                    },
                },
            },
            "dynamic": {"classification_request": request.model_dump(mode="json")},
        }
    )


def _registered_executor() -> tuple[PlatformToolRegistry, ClassifyConfig]:
    registry = PlatformToolRegistry()
    register_classify_tool(registry)
    validated = registry.validate_config(
        "classify",
        {
            "instructions": "Choose the same item or no match.",
            "model": "typesafe/jev-1.13.0",
            "input_key": "classification_request",
            "output_key": "classification_result",
        },
    )
    assert isinstance(validated, ClassifyConfig)
    return registry, validated


def test_classify_config_requires_bounded_inline_instructions_and_rejects_profiles() -> None:
    valid = ClassifyConfig.model_validate({"instructions": "Choose the matching option."})
    assert valid.instructions == "Choose the matching option."
    assert valid.input_key == "classification_request"
    assert valid.output_key == "classification_result"

    for invalid in (
        {},
        {"instructions": ""},
        {"instructions": "x" * 2049},
        {"instructions": "Choose an option.", "profile_id": "commerce_matcher"},
    ):
        with pytest.raises(ValidationError):
            ClassifyConfig.model_validate(invalid)


def test_classify_platform_node_rejects_missing_node_instructions_during_compilation() -> None:
    node_spec: CompilerNodeSpec = {
        "name": "classify",
        "type": "tool",
        "tool_binding": "platform:classify",
        "tool_name": "classify",
        "config": {
            "tool_config": {
                "input_key": "classification_request",
                "output_key": "classification_result",
            }
        },
    }

    with pytest.raises(ConfigurationError, match="tool config is invalid"):
        make_platform_node(node_spec, ProjectManifest())


def _mock_system_one(
    monkeypatch: pytest.MonkeyPatch,
    handler: httpx.MockTransport,
) -> None:
    def build_client(*, timeout: float, follow_redirects: bool) -> httpx.AsyncClient:
        return _HTTPX_ASYNC_CLIENT(
            transport=handler,
            timeout=timeout,
            follow_redirects=follow_redirects,
        )

    monkeypatch.setattr(jevai.httpx, "AsyncClient", build_client)
    monkeypatch.setattr(
        classify,
        "get_core_config",
        lambda: RouterConfig(typesafe=TypeSafeConfig(api_key="test-system-one-key")),
    )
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
        max_cost_micros=10_752,
        max_wall_time_ms=60_000,
        stagnation_window=3,
        low_q_threshold=0.2,
        allowed_actions=frozenset({"continue", "abort_hard"}),
    )
    runtime = RouterCensorRuntime(policy=policy, identity=identity, recorder=recorder)
    from contextunity.router.service.mixins.execution import runtime_evidence_setup

    monkeypatch.setattr(runtime_evidence_setup, "get_active_router_censor", lambda: runtime)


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
        "Choose the same item or no match.\nChoose only a supplied option ID, or __no_match__."
    )
    assert "profile_id" not in provider_payload
    assert "profile_version" not in provider_payload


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
async def test_router_failure_returns_uncertain_without_local_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_system_one(
        monkeypatch,
        httpx.MockTransport(lambda _request: httpx.Response(503)),
    )
    registry, config = _registered_executor()

    result = await registry.get("classify").executor(_state(_request()), config)

    decision = result["classification_result"]
    assert is_json_dict(decision)
    assert decision["status"] == "uncertain"
    assert decision["selected_option_id"] is None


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
        raise ModelError("provider unavailable")

    monkeypatch.setattr(classify.model_registry, "create_llm", unavailable)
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
