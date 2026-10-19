"""Seam tests for ExecuteTool RPC in Router."""

from __future__ import annotations

from collections.abc import Generator, Mapping, Sequence
from typing import Never, override

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
)
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, WireValue
from grpc.aio import Metadata

from contextunity.router.core.config import get_core_config
from contextunity.router.modules.models.base import BaseModel
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import default_dispatcher_execution_ports
from contextunity.router.service.payloads import ExecuteToolPayload

from .runtime_evidence_production_support import ServicerContext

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
def servicer(monkeypatch: pytest.MonkeyPatch) -> DispatcherService:
    # These tests cover tool behavior and authorization independently of the
    # runtime evidence contract, which has its own gate-on seam and RPC tests.
    monkeypatch.setattr(get_core_config(), "runtime_evidence_v1", False)
    service = DispatcherService(execution_ports=default_dispatcher_execution_ports())
    project_configs = getattr(service, "_project_configs")
    project_configs["tenant-test"] = {
        "project_id": "tenant-test",
        "allowed_tenants": ["tenant-test"],
        "policy": {
            "model_pools": {
                "fast_classifier": {
                    "strategy": "fallback",
                    "models": [
                        {"name": "subq/classifier", "secret_ref": "SUBQ_API_KEY"},
                        {"name": "openai/gpt-5-mini", "secret_ref": "SUBQ_API_KEY"},
                    ],
                }
            }
        },
        "standalone_tools": {
            "classify": {
                "instructions": "Default manifest instructions for classification.",
                "model": "openai/gpt-5-mini",
                "model_secret_ref": "SUBQ_API_KEY",
            },
            "matcher_classify": {
                "tool": "platform:classify",
                "pool": "fast_classifier",
                "instructions": "Matcher manifest instructions.",
            },
            "nested_classify": {
                "tool": "platform:classify",
                "model": "openai/gpt-5-mini",
                "model_secret_ref": "SUBQ_API_KEY",
                "config": {
                    "instructions": "Nested manifest instructions.",
                },
            },
        },
    }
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
    assert captured_candidates.get("key") == "openai/gpt-5-mini"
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
        config={"model": "openai/gpt-5-mini"},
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
    assert "is pinned to model 'openai/gpt-5-mini'" in ctx.recorded_details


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
async def test_execute_tool_model_shorthand_and_settings_unpacking(
    servicer: DispatcherService,
    monkeypatch: pytest.MonkeyPatch,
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
                "settings": {"max_choice_criteria": 128},
                "instructions": "Shorthand instructions.",
            }
        },
    }

    captured_candidates: dict[str, object] = {}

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
    assert captured_candidates.get("shield_key_name") == "SUBQ_SHORTHAND_KEY"
    assert captured_candidates.get("max_choice_criteria") == 128
