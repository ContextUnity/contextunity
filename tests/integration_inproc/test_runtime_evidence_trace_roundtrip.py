"""Terminal runtime evidence through Router, Brain, and Forge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.config import get_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.narrowing import as_int
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedModelIOSettings,
)
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import is_json_dict, is_object_list
from contextunity.router.modules.models.pricing import get_default_model, get_model_price
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.modules.tools.brain_trace_tools import get_brain_trace_client
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    finalize_runtime_evidence,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    RuntimeEvidenceSetup,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteToolPayload

TENANT_ID = "test-project"
GRAPH_ID = "project:test-project:runtime-evidence-roundtrip"


def _terminal_run_and_trace_ids() -> tuple[UUID, UUID]:
    path = Path(__file__).resolve().parents[1] / "fixtures" / "phase4" / "scenarios_seed_44.json"
    payload = json_loads(path.read_text(encoding="utf-8"))
    if not is_json_dict(payload):
        raise TypeError("Phase 4 scenarios fixture must be a JSON object")
    scenarios = payload.get("scenarios")
    if not is_object_list(scenarios):
        raise TypeError("Phase 4 scenarios fixture must contain a scenarios list")
    for row in scenarios:
        if not is_json_dict(row):
            continue
        if get_str(row, "key") != "terminal_outcome.success":
            continue
        scenario_id = get_str(row, "scenario_id")
        inputs = row.get("input")
        if not scenario_id or not is_json_dict(inputs):
            raise TypeError("terminal_outcome.success identity fields must be strings")
        graph_run_id = get_str(inputs, "graph_run_id")
        if not graph_run_id:
            raise TypeError("terminal_outcome.success graph_run_id must be a string")
        return UUID(graph_run_id), UUID(scenario_id)
    raise KeyError("terminal_outcome.success")


RUN_ID, TRACE_ID = _terminal_run_and_trace_ids()


def _runtime_setup() -> tuple[RuntimeEvidenceSetup, RuntimeRunRecorder]:
    identity = ExecutionIdentity(
        tenant_id=TENANT_ID,
        principal_id="runtime-evidence-user",
        project_id=TENANT_ID,
        graph_id=GRAPH_ID,
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("d" * 64),
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )
    setup = RuntimeEvidenceSetup(
        metadata={},
        callbacks=[recorder],
        auto_tracer=recorder,
        run_recorder=recorder,
        context_token=None,
    )
    return setup, recorder


def _runtime_token(builder: TokenBuilder) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=(Permissions.TRACE_WRITE, Permissions.ADMIN_ALL),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        ttl_s=3600.0,
        agent_id="runtime-evidence-roundtrip",
    )


async def _assert_terminal_snapshot_roundtrip(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    *,
    include_control_verdict: bool = False,
) -> None:
    from contextunity.core.sdk.agentic_guidance import InvocationOrigin
    from contextunity.core.sdk.provider_usage import ProviderUsageDetails
    from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.router.core.config import RouterConfig
    from contextunity.router.core.config import reset_core_config as reset_router_config
    from contextunity.router.core.config import set_core_config as set_router_config
    from contextunity.router.core.context import reset_current_access_token, set_current_access_token
    from contextunity.router.modules.models.agentic_guidance import (
        AgenticGuidancePolicy,
        default_agentic_guidance_release,
    )

    token = _runtime_token(token_builder)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    monkeypatch.setenv(
        "CU_FORGE_BOOTSTRAP_BEARER",
        serialize_token(token, backend=HmacBackend(TENANT_ID, "test-secret-1234")),
    )
    set_router_config(RouterConfig(runtime_evidence_v1=True))
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "brain_url", brain_grpc_addr)
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")
    token_ref = set_current_access_token(token)
    metadata: ExecutionMetadata = {
        "project_id": TENANT_ID,
        "graph_name": GRAPH_ID,
        "session_id": "runtime-evidence-session",
    }
    setup, recorder = _runtime_setup()
    guidance_evidence = AgenticGuidancePolicy(default_agentic_guidance_release()).resolve(
        InvocationOrigin.GRAPH_LLM_NODE
    )
    model_attempt_id = uuid4()
    recorder.record_model_start(
        model_attempt_id,
        operation_name="runtime-evidence-model",
        guidance_evidence=guidance_evidence,
    )
    recorder.record_model_end(
        model_attempt_id,
        status="succeeded",
        input_tokens=12,
        output_tokens=5,
        cost_micros=321,
        provider_details=ProviderUsageDetails(
            schema_id="openai.responses.usage/v1",
            values={
                "openai.cached_input_tokens": 7,
                "openai.reasoning_output_tokens": 2,
            },
        ),
    )
    if include_control_verdict:
        recorder.record_control_verdict(
            uuid4(),
            action="continue",
            reason="policy_continue",
            evidence_refs=("policy:" + "e" * 64, "verifier:node:verifier"),
        )

    try:
        snapshot = await finalize_runtime_evidence(
            setup=setup,
            failure=None,
            result={},
            token=token,
            tenant_id=TENANT_ID,
            params=ExecuteAgentPayload(agent_id=GRAPH_ID, input={}),
            metadata=metadata,
            effective_user_id=None,
            graph_name=GRAPH_ID,
            wall_ms=7,
            last_user_msg="",
            guard_result=None,
            execution_input={"messages": [], "metadata": metadata},
        )
        brain_client = get_brain_trace_client(TENANT_ID)
        await brain_client.close()
    finally:
        reset_current_access_token(token_ref)
        reset_router_config()

    assert snapshot is not None
    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        search_result = await forge_client.admin_search_traces(
            tenant_id=TENANT_ID,
            hours=None,
            limit=10,
        )
        traces = search_result.get("traces")
        if not is_object_list(traces):
            pytest.fail("Forge admin_search_traces did not return a traces list")
        matching_traces = [trace for trace in traces if is_json_dict(trace) and get_str(trace, "id") == str(TRACE_ID)]
        assert len(matching_traces) == 1
        trace_summary = matching_traces[0]
        persisted_trace_id = get_str(trace_summary, "id")
        detail = await forge_client.admin_get_trace_details(persisted_trace_id)
    if not is_json_dict(detail):
        pytest.fail("Forge admin_get_trace_details did not return a JSON object")
    assert persisted_trace_id == str(TRACE_ID)
    assert get_str(detail, "graph_run_id") == str(RUN_ID)
    assert get_str(detail, "trace_schema_version") == "contextunity.execution-trace/v1"
    assert get_str(detail, "terminal_status") == "succeeded"
    assert get_str(detail, "terminal_reason") == "verified_success"
    assert isinstance(detail["payload_digest"], str)
    assert get_str(detail, "project_id") == TENANT_ID
    assert get_str(detail, "registration_hash") == "d" * 64
    token_usage = get_json_dict(detail, "token_usage")
    assert token_usage == {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321}
    steps = get_json_dict_list(detail, "steps")
    assert steps
    usage = get_json_dict(steps[0], "usage")
    assert get_json_dict(usage, "provider_details") == {
        "schema_id": "openai.responses.usage/v1",
        "values": {
            "openai.cached_input_tokens": 7,
            "openai.reasoning_output_tokens": 2,
        },
    }
    if include_control_verdict:
        assert get_str(steps[1], "kind") == "control"
        assert get_str(steps[1], "control_action") == "continue"
        assert get_str(steps[1], "control_reason") == "policy_continue"
    persisted_metadata = get_json_dict(detail, "metadata")
    assert get_str(persisted_metadata, "project_id") == TENANT_ID
    assert get_str(persisted_metadata, "registration_hash") == "d" * 64

    forge_detail = build_trace_detail_context(detail, persisted_trace_id)
    assert forge_detail["cost_usd"] == 0.000321
    displayed = forge_detail["trace"]
    assert displayed is not None
    assert as_int(displayed.get("total_tokens")) == 17
    assert displayed.get("total_usd") == 0.000321


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_terminal_snapshot_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(brain_grpc_addr, token_builder, monkeypatch)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_router_censor_trace_v1_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(
        brain_grpc_addr,
        token_builder,
        monkeypatch,
        include_control_verdict=True,
    )


def _tool_trace_token(
    builder: TokenBuilder,
    *,
    include_trace_write: bool,
    user_id: str | None = "tool-trace-user",
) -> ContextToken:
    permissions = [Permissions.ROUTER_EXECUTE_TOOL]
    if include_trace_write:
        permissions.append(Permissions.TRACE_WRITE)
    return builder.mint_root(
        user_ctx={},
        permissions=tuple(permissions),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id=user_id,
        ttl_s=3600.0,
        agent_id="tool-trace-caller",
    )


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user_id", "capture_policy"),
    (
        pytest.param("tool-trace-user", None, id="user"),
        pytest.param(None, None, id="service"),
        pytest.param(None, "required", id="service-required-capture-denied"),
        pytest.param(None, "best_effort", id="service-best-effort-capture-denied"),
    ),
)
async def test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write(
    brain_grpc_addr: str,
    router_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    user_id: str | None,
    capture_policy: Literal["required", "best_effort"] | None,
) -> None:
    """Persist public ExecuteTool outcomes through the real Brain trace RPC."""
    from contextunity.router.core.config import RouterConfig
    from contextunity.router.core.config import reset_core_config as reset_router_config
    from contextunity.router.core.config import set_core_config as set_router_config

    model_key = get_default_model(model_type="llm", tier="balanced")
    model_entry = get_model_price(model_key)
    assert model_entry is not None

    canary = "execute-tool-private-subject"
    success_trace_id = uuid4()
    denied_trace_id = uuid4()
    capture_denied = user_id is None and capture_policy is not None
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    admin_read_token = _runtime_token(token_builder)
    monkeypatch.setenv(
        "CU_FORGE_BOOTSTRAP_BEARER",
        serialize_token(
            admin_read_token,
            backend=HmacBackend(TENANT_ID, "test-secret-1234"),
        ),
    )
    router_config = RouterConfig.model_validate(
        {
            "runtime_evidence_v1": True,
            model_entry.provider: {"api_key": "test-catalog-api-key"},
        }
    )
    protected_io = ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(
            ExecutionTraceArtifactLifecycleProfile(profile_id="trace-artifacts-standard", hot_for_days=1),
        ),
    )
    set_router_config(
        router_config.model_copy(
            update={
                "observability_export": router_config.observability_export.model_copy(
                    update={"protected_model_io": protected_io}
                )
            }
        )
    )
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "local_mode", True)
    monkeypatch.setattr(core_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(core_config, "brain_url", brain_grpc_addr)
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")

    channel = grpc.aio.insecure_channel(router_grpc_addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        registration = ContextUnit(
            payload={
                "bundle": {
                    "project_id": TENANT_ID,
                    "allowed_tenants": [TENANT_ID],
                    "graph": {},
                    "tools": {
                        "classify": {
                            "tool": "platform:classify",
                            "instructions": "Classify the supplied subject.",
                            "model": model_key,
                        }
                    },
                    "policy": {},
                    "observability": {
                        "tracing": {
                            "model_io": {
                                "capture": "brain_protected",
                                "failure_policy": capture_policy,
                            }
                        }
                    }
                    if capture_policy is not None
                    else {},
                }
            },
            provenance=["inproc:execute_tool_runtime_evidence"],
        )
        register_token = token_builder.mint_root(
            user_ctx={},
            permissions=(f"tools:register:{TENANT_ID}",),
            project_binding=ProjectBound(TENANT_ID),
            allowed_tenants=(TENANT_ID,),
            user_id="tool-trace-registerer",
            ttl_s=3600.0,
        )
        registration_response = await stub.RegisterManifest(
            registration.to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(
                register_token,
                backend=get_signing_backend(),
            ),
        )
        assert get_str(ContextUnit.from_protobuf(registration_response).payload, "status") == "ok"

        tool_request = ContextUnit(
            trace_id=success_trace_id,
            payload=ExecuteToolPayload(
                tool_name="classify",
                project_id=TENANT_ID,
                payload={
                    "classification_request": {
                        "subject": canary,
                        "options": "invalid-options" if capture_denied else [],
                    }
                },
            ).model_dump(),
        ).to_protobuf(contextunit_pb2)
        success_token = _tool_trace_token(token_builder, include_trace_write=True, user_id=user_id)
        assert success_token.user_id == user_id
        if capture_denied:
            with pytest.raises(grpc.aio.AioRpcError) as capture_call:
                await stub.ExecuteTool(
                    tool_request,
                    metadata=create_grpc_metadata_with_token(
                        success_token,
                        backend=get_signing_backend(),
                    ),
                )
            assert capture_call.value.code() == grpc.StatusCode.PERMISSION_DENIED
        else:
            success_response = await stub.ExecuteTool(
                tool_request,
                metadata=create_grpc_metadata_with_token(
                    success_token,
                    backend=get_signing_backend(),
                ),
            )
            assert "output" in ContextUnit.from_protobuf(success_response).payload

            denied_request = ContextUnit(
                trace_id=denied_trace_id,
                payload=ExecuteToolPayload(
                    tool_name="classify",
                    project_id=TENANT_ID,
                    payload={"classification_request": {"subject": canary, "options": []}},
                ).model_dump(),
            ).to_protobuf(contextunit_pb2)
            tool_only_token = _tool_trace_token(token_builder, include_trace_write=False, user_id=user_id)
            with pytest.raises(grpc.aio.AioRpcError) as denied_call:
                await stub.ExecuteTool(
                    denied_request,
                    metadata=create_grpc_metadata_with_token(
                        tool_only_token,
                        backend=get_signing_backend(),
                    ),
                )
            assert denied_call.value.code() == grpc.StatusCode.INTERNAL
            denied_details = denied_call.value.details()
            assert denied_details is not None
            assert "TRACE_PERSISTENCE_UNAVAILABLE" in denied_details
    finally:
        await channel.close()
        reset_router_config()

    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        search_result = await forge_client.admin_search_traces(
            tenant_id=TENANT_ID,
            hours=None,
            limit=20,
        )
        traces = search_result.get("traces")
        if not is_object_list(traces):
            pytest.fail("Forge admin_search_traces did not return a traces list")
        success_matches = [
            trace for trace in traces if is_json_dict(trace) and get_str(trace, "id") == str(success_trace_id)
        ]
        denied_matches = [
            trace for trace in traces if is_json_dict(trace) and get_str(trace, "id") == str(denied_trace_id)
        ]
        assert denied_matches == []
        if capture_denied:
            assert success_matches == []
            return
        assert len(success_matches) == 1
        detail = await forge_client.admin_get_trace_details(get_str(success_matches[0], "id"))

    if not is_json_dict(detail):
        pytest.fail("Forge admin_get_trace_details did not return a JSON object")
    assert get_str(detail, "id") == str(success_trace_id)
    assert get_str(detail, "terminal_status") == "succeeded"
    assert get_str(detail, "project_id") == TENANT_ID
    # Brain's admin projection renders the nullable trace user as an empty string.
    assert detail.get("user_id") == (user_id or "")
    assert get_str(detail, "graph_name") == "tool:classify"
    persisted_metadata = get_json_dict(detail, "metadata")
    assert get_str(persisted_metadata, "project_id") == TENANT_ID
    assert get_str(persisted_metadata, "registration_hash")
    prompt_evidence = get_json_dict_list(detail, "prompt_evidence")
    assert prompt_evidence
    assert all(get_str(item, "redacted_preview") == USER_PROMPT_REDACTED_PREVIEW for item in prompt_evidence)
    assert canary not in json.dumps(detail, sort_keys=True)


@pytest.mark.integration_live
@pytest.mark.asyncio
async def test_terminal_snapshot_round_trips_through_postgres_brain_to_forge(
    brain_grpc_addr_postgres: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(
        brain_grpc_addr_postgres,
        token_builder,
        monkeypatch,
    )
